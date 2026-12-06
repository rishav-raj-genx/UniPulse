import asyncio
import json
import logging
from collections.abc import AsyncIterator, Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import cast

import httpx
import pytest
from conftest import FixedEmbeddings
from httpx2 import Response as ClientResponse
from pydantic import SecretStr
from starlette.testclient import TestClient
from test_api import InvalidCandidate, ingest_pdf
from test_security import raw_request

from unipulse.api import create_app
from unipulse.api.dependencies import ApiServices
from unipulse.api.telegram import (
    DELIVERY_SECONDS,
    HELP,
    LEASE_SECONDS,
    TOO_LONG,
    UNAVAILABLE,
    Delivery,
    Incoming,
    LeaseLost,
    SendFailure,
    TelegramDispatcher,
    TelegramHTTP,
    split_text,
)
from unipulse.auth import VerifiedTelegramChannel, telegram_principal, verify_telegram_channel
from unipulse.db import SCHEMA_VERSION, Database
from unipulse.errors import DomainError
from unipulse.models import ApiErrorResponse, Principal
from unipulse.rag.citations import ABSTENTION
from unipulse.rag.providers import ProviderChain
from unipulse.rag.service import AnswerService
from unipulse.telemetry import parse_traceparent

SECRET = "webhook_CANARY_" + "x" * 40
TOKEN = "123456:BOT_TOKEN_CANARY_" + "x" * 30
AUTH = {"X-Telegram-Bot-Api-Secret-Token": SECRET}


@dataclass
class Clock:
    now: datetime

    def __call__(self) -> datetime:
        return self.now


@dataclass
class Harness:
    client: TestClient
    services: ApiServices
    dispatcher: TelegramDispatcher
    clock: Clock
    sends: list[dict[str, object]]

    def post(self, identifier: int = 1, text: str = "missing", sender: int = 42) -> ClientResponse:
        return self.client.post(
            "/webhooks/telegram", json=update(identifier, text, sender), headers=AUTH
        )

    def step(self) -> bool:
        assert self.client.portal is not None
        return self.client.portal.call(self.dispatcher.process_one)


def update(identifier: int = 1, text: str = "missing", sender: int = 42) -> dict[str, object]:
    return {
        "update_id": identifier,
        "message": {
            "message_id": identifier,
            "chat": {"id": sender, "type": "private"},
            "from": {"id": sender, "is_bot": False, "username": "faculty"},
            "text": text,
        },
    }


def enabled(services: ApiServices) -> None:
    services.settings = services.settings.model_copy(
        update={
            "telegram_bot_token": SecretStr(TOKEN),
            "telegram_webhook_secret": SecretStr(SECRET),
        }
    )


@pytest.fixture
def harness(api_services: ApiServices) -> Iterator[Harness]:
    enabled(api_services)
    clock = Clock(api_services.database.clock())
    api_services.database.clock = clock
    api_services.limiter.clock = clock
    sends: list[dict[str, object]] = []

    def boundary(request: httpx.Request) -> httpx.Response:
        payload: dict[str, object] = json.loads(request.content)
        sends.append(payload)
        return httpx.Response(200, json={"ok": True, "result": {"message_id": len(sends)}})

    dispatcher = TelegramDispatcher(
        api_services, transport=httpx.MockTransport(boundary), background=False
    )
    app = create_app(
        api_services.settings,
        services_factory=lambda _: api_services,
        telegram_factory=lambda _: dispatcher,
    )
    with TestClient(app, raise_server_exceptions=False, client=("127.0.0.1", 50000)) as client:
        yield Harness(client, api_services, dispatcher, clock, sends)


def rows(harness: Harness, table: str) -> list[dict[str, object]]:
    assert table in {
        "telegram_updates",
        "telegram_outbox",
        "auth_sessions",
        "spans",
        "response_cache",
    }
    with harness.services.database.connect() as connection:
        return [dict(row) for row in connection.execute("SELECT * FROM " + table)]


def test_durable_acceptance_precedes_ack_and_real_rag_delivery(harness: Harness) -> None:
    response = harness.post()
    assert response.status_code == 200 and response.json() == {"ok": True}
    assert response.headers["cache-control"] == "private, no-store"
    assert len(rows(harness, "telegram_updates")) == len(rows(harness, "telegram_outbox")) == 1
    assert rows(harness, "telegram_updates")[0]["state"] == "pending" and not harness.sends
    assert harness.step() and not harness.step()
    assert rows(harness, "telegram_updates")[0]["state"] == "delivered"
    assert rows(harness, "telegram_outbox")[0]["total_attempts"] == 1
    assert harness.sends == [
        {
            "chat_id": 42,
            "text": ABSTENTION,
            "link_preview_options": {"is_disabled": True},
            "protect_content": True,
            "allow_paid_broadcast": False,
        }
    ]
    assert rows(harness, "auth_sessions")[0]["role"] == "student"
    assert rows(harness, "auth_sessions")[0]["revoked_at"] is not None


@pytest.mark.parametrize("secret", [None, "wrong", "", SECRET + "x"])
def test_secret_rejected_before_malformed_body_or_declared_limit(
    harness: Harness, secret: str | None
) -> None:
    headers = {"Content-Type": "application/json", "Content-Length": "999999"}
    if secret is not None:
        headers["X-Telegram-Bot-Api-Secret-Token"] = secret
    result = harness.client.post("/webhooks/telegram", content=b"{", headers=headers)
    assert result.status_code == 403
    error = ApiErrorResponse.model_validate(result.json())
    assert error.error.trace_id == parse_traceparent(result.headers["traceparent"]).trace_id
    assert not rows(harness, "telegram_updates") and not harness.sends
    assert SECRET not in result.text and TOKEN not in result.text


@pytest.mark.parametrize("second", [SECRET, "wrong"])
def test_repeated_secret_is_forbidden(harness: Harness, second: str) -> None:
    result = harness.client.post(
        "/webhooks/telegram",
        json=update(),
        headers=[
            ("X-Telegram-Bot-Api-Secret-Token", SECRET),
            ("x-telegram-bot-api-secret-token", second),
        ],
    )
    assert result.status_code == 403 and not rows(harness, "telegram_updates")


@pytest.mark.asyncio
async def test_bad_secret_does_not_read_stream(api_services: ApiServices) -> None:
    enabled(api_services)
    app = create_app(
        api_services.settings,
        services_factory=lambda _: api_services,
        telegram_factory=lambda services: TelegramDispatcher(services, background=False),
    )
    async with app.router.lifespan_context(app):
        result = await raw_request(
            app,
            path="/webhooks/telegram",
            chunks=[],
            raw_headers=[
                (b"host", b"testserver"),
                (b"content-length", b"999999"),
                (b"x-telegram-bot-api-secret-token", b"wrong"),
            ],
        )
    assert result.status == 403


def test_valid_secret_still_obeys_body_origin_host_and_media_controls(harness: Harness) -> None:
    assert (
        harness.client.post(
            "/webhooks/telegram",
            content=b" " * 65537,
            headers=AUTH | {"Content-Type": "application/json"},
        ).status_code
        == 413
    )
    assert (
        harness.client.post(
            "/webhooks/telegram", json=update(), headers=AUTH | {"Origin": "null"}
        ).status_code
        == 403
    )
    assert (
        harness.client.post(
            "/webhooks/telegram", json=update(), headers=AUTH | {"Host": "evil.example"}
        ).status_code
        == 400
    )
    assert (
        harness.client.post(
            "/webhooks/telegram", content=b"hello", headers=AUTH | {"Content-Type": "text/plain"}
        ).status_code
        == 415
    )
    assert not rows(harness, "telegram_updates")


@pytest.mark.parametrize(
    "value",
    [
        {},
        [],
        {"update_id": True},
        {"update_id": 1.5},
        {"update_id": 1},
        {"update_id": 1, "message": {}},
        {
            "update_id": 1,
            "message": {
                "chat": {"id": 42, "type": "private"},
                "from": {"id": 43, "is_bot": False},
                "text": "hello",
            },
        },
    ],
)
def test_malformed_update_is_422_without_side_effects(harness: Harness, value: object) -> None:
    response = harness.client.post("/webhooks/telegram", json=value, headers=AUTH)
    assert response.status_code == 422 and not rows(harness, "telegram_updates")
    assert not harness.sends


def test_malformed_json_is_400(harness: Harness) -> None:
    response = harness.client.post(
        "/webhooks/telegram", content=b"{", headers=AUTH | {"Content-Type": "application/json"}
    )
    assert response.status_code == 400 and not rows(harness, "telegram_updates")


def test_duplicate_and_concurrent_duplicate_ids_are_durable(harness: Harness) -> None:
    with ThreadPoolExecutor(max_workers=8) as pool:
        responses = list(pool.map(lambda _: harness.post(), range(8)))
    assert all(response.status_code == 200 for response in responses)
    assert len(rows(harness, "telegram_updates")) == len(rows(harness, "telegram_outbox")) == 1
    assert harness.step()
    assert harness.post().status_code == 200 and len(harness.sends) == 1
    assert not harness.step()


@pytest.mark.parametrize("kind", ["group", "nontext", "bot", "edited", "channel", "via_bot"])
def test_ignored_updates_are_durable_and_never_send(harness: Harness, kind: str) -> None:
    payload = update()
    message = cast(dict[str, object], payload["message"])
    if kind in ("group", "channel"):
        message["chat"] = {"id": -123, "type": kind}
    elif kind == "nontext":
        del message["text"]
        message["photo"] = []
    elif kind == "bot":
        message["from"] = {"id": 42, "is_bot": True}
    elif kind == "via_bot":
        message["via_bot"] = {"id": 99, "is_bot": True}
    else:
        payload = {"update_id": 1, "edited_message": message}
    assert harness.client.post("/webhooks/telegram", json=payload, headers=AUTH).status_code == 200
    stored = rows(harness, "telegram_updates")[0]
    assert stored["state"] == "ignored" and stored["chat_id"] is None and stored["question"] is None
    assert not rows(harness, "telegram_outbox") and not harness.step() and not harness.sends


@pytest.mark.parametrize("command", ["/role faculty", "/role cr", "/start", "/ask", " "])
def test_commands_never_mint_roles_or_call_rag(harness: Harness, command: str) -> None:
    assert harness.post(text=command).status_code == 200 and harness.step()
    assert harness.sends[0]["text"] == HELP
    assert not rows(harness, "auth_sessions")


@pytest.mark.parametrize("count", [500, 501])
def test_question_codepoint_bound_and_ask_normalization(harness: Harness, count: int) -> None:
    assert harness.post(text="/ask " + "😀" * count).status_code == 200
    assert harness.step()
    assert harness.sends[0]["text"] == (ABSTENTION if count == 500 else TOO_LONG)
    assert len(rows(harness, "auth_sessions")) == (1 if count == 500 else 0)
    assert rows(harness, "telegram_updates")[0]["question"] == ("😀" * 500 if count == 500 else "")


def test_stable_sender_scope_does_not_become_staff(harness: Harness) -> None:
    channel = verify_telegram_channel((SECRET,), settings=harness.services.settings)
    first = telegram_principal(channel, 42, settings=harness.services.settings, now=harness.clock())
    again = telegram_principal(channel, 42, settings=harness.services.settings, now=harness.clock())
    other = telegram_principal(channel, 43, settings=harness.services.settings, now=harness.clock())
    assert first.subject == again.subject != other.subject and first.jti != again.jti
    assert (
        first.role == other.role == "student" and first.branch == "CSE_AIML" and first.semester == 3
    )
    with pytest.raises(DomainError):
        VerifiedTelegramChannel(b"forged", authority=object())
    with pytest.raises(DomainError):
        telegram_principal(
            cast(VerifiedTelegramChannel, object()),
            42,
            settings=harness.services.settings,
            now=harness.clock(),
        )


def test_sender_limit_rejects_before_durable_queue(harness: Harness) -> None:
    for index in range(10):
        assert harness.post(index).status_code == 200
    denied = harness.post(10)
    assert denied.status_code == 429 and denied.headers["retry-after"] == "60"
    assert len(rows(harness, "telegram_updates")) == 10 and not harness.sends


def test_plain_text_splitting_preserves_citations_and_utf16_boundaries() -> None:
    text = "😀" * 2040 + " A claim. [SYNTHETIC:p.2]\n" + "x" * 4090 + " [SECOND:p.9]"
    parts = split_text(text)
    assert "".join(parts) == text and len(parts) >= 3
    assert all(0 < len(part.encode("utf-16-le")) // 2 < 4096 for part in parts)
    assert sum("[SYNTHETIC:p.2]" in part for part in parts) == 1
    assert sum("[SECOND:p.9]" in part for part in parts) == 1


def test_restart_after_ack_and_lease_recovery(harness: Harness) -> None:
    assert harness.post().status_code == 200
    lease = harness.dispatcher.store.claim()
    assert lease is not None and not harness.step()
    harness.clock.now += timedelta(seconds=LEASE_SECONDS)
    restarted = TelegramDispatcher(
        harness.services, transport=harness.dispatcher.http.transport, background=False
    )
    assert harness.client.portal is not None
    assert harness.client.portal.call(restarted.process_one)
    assert len(harness.sends) == 1 and rows(harness, "telegram_updates")[0]["state"] == "delivered"
    with pytest.raises(LeaseLost):
        harness.dispatcher.store.save_parts(lease, ("late stale worker",))


@pytest.mark.parametrize("status", [400, 403, 429, 500])
def test_send_retry_backoff_and_dead_letter(harness: Harness, status: int) -> None:
    attempts: list[int] = []

    def boundary(request: httpx.Request) -> httpx.Response:
        attempts.append(status)
        return httpx.Response(
            status,
            json={
                "ok": False,
                "error_code": status,
                "description": "REMOTE_SECRET_CANARY",
                "parameters": {"retry_after": 7},
            },
        )

    harness.dispatcher.http.transport = httpx.MockTransport(boundary)
    assert harness.post(text="/start").status_code == 200 and harness.step()
    if status in (400, 403):
        assert len(attempts) == 1
    else:
        assert not harness.step()
        delay = 7 if status == 429 else 1
        harness.clock.now += timedelta(seconds=delay - 1)
        assert not harness.step()
        harness.clock.now += timedelta(seconds=1)
        assert harness.step()
        harness.clock.now += timedelta(seconds=delay)
        assert harness.step() and not harness.step()
        assert len(attempts) == 3
    assert rows(harness, "telegram_updates")[0]["state"] == "dead"
    assert rows(harness, "telegram_outbox")[0]["outcome"] == "send_failed"


def test_large_retry_after_honored_by_deadline_instead_of_early_send(harness: Harness) -> None:
    harness.dispatcher.http.transport = httpx.MockTransport(
        lambda request: httpx.Response(
            429, json={"ok": False, "error_code": 429, "parameters": {"retry_after": 10000}}
        )
    )
    assert harness.post(text="/start").status_code == 200 and harness.step()
    assert rows(harness, "telegram_outbox")[0]["outcome"] == "deadline" and not harness.step()


def test_terminal_payload_retention_exactly_24_hours_and_dedup_tombstone(harness: Harness) -> None:
    assert harness.post().status_code == 200 and harness.step()
    harness.clock.now += timedelta(hours=24) - timedelta(microseconds=1)
    assert harness.dispatcher.store.purge_payloads() == 0
    harness.clock.now += timedelta(microseconds=1)
    assert harness.dispatcher.store.purge_payloads() == 1
    stored = rows(harness, "telegram_updates")[0]
    assert stored["sender_id"] is None and stored["chat_id"] is None and stored["question"] is None
    assert not rows(harness, "telegram_outbox")
    assert harness.post().status_code == 200 and not harness.step() and len(harness.sends) == 1


def test_outbox_insert_failure_rolls_back_acceptance_before_ack(harness: Harness) -> None:
    with harness.services.database.connect() as connection:
        connection.execute(
            "CREATE TRIGGER reject_outbox BEFORE INSERT ON telegram_outbox "
            "BEGIN SELECT RAISE(ABORT,'DB_SECRET_CANARY'); END"
        )
    response = harness.post()
    assert response.status_code == 503 and not rows(harness, "telegram_updates")
    assert not rows(harness, "telegram_outbox") and not harness.sends
    assert "DB_SECRET_CANARY" not in response.text


def test_capacity_is_transactional_and_duplicates_still_ack_at_saturation(harness: Harness) -> None:
    for index in range(1000):
        harness.dispatcher.store.accept(
            Incoming(index, 42, 42, "", HELP), "00000000-0000-0000-0000-000000000001", None
        )
    response = harness.post(1001)
    assert response.status_code == 503 and len(rows(harness, "telegram_updates")) == 1000
    assert harness.post(1).status_code == 200 and len(rows(harness, "telegram_outbox")) == 1000


def test_new_service_recovers_durable_work_after_accepting_process_exits(
    api_services: ApiServices,
) -> None:
    enabled(api_services)
    first = TelegramDispatcher(api_services, background=False)
    app = create_app(
        api_services.settings,
        services_factory=lambda _: api_services,
        telegram_factory=lambda _: first,
    )
    with TestClient(app, client=("127.0.0.1", 50000)) as client:
        assert client.post("/webhooks/telegram", json=update(), headers=AUTH).status_code == 200
    assert api_services.closed
    restored = ApiServices(
        api_services.settings,
        database=Database(api_services.database.path, clock=api_services.database.clock),
        embeddings=FixedEmbeddings(),
    )
    sends: list[dict[str, object]] = []

    def boundary(request: httpx.Request) -> httpx.Response:
        sends.append(json.loads(request.content))
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 1}})

    second = TelegramDispatcher(restored, transport=httpx.MockTransport(boundary), background=False)
    app = create_app(
        restored.settings, services_factory=lambda _: restored, telegram_factory=lambda _: second
    )
    with TestClient(app, client=("127.0.0.1", 50000)) as client:
        assert client.portal is not None and client.portal.call(second.process_one)
        assert client.post("/webhooks/telegram", json=update(), headers=AUTH).status_code == 200
        assert not client.portal.call(second.process_one)
    assert sends[0]["text"] == ABSTENTION and len(sends) == 1


def test_ambiguous_send_can_duplicate_but_attempts_and_progress_are_durable(
    harness: Harness,
) -> None:
    delivered: list[dict[str, object]] = []

    def boundary(request: httpx.Request) -> httpx.Response:
        delivered.append(json.loads(request.content))
        if len(delivered) == 1:
            raise httpx.ReadTimeout("Ambiguous remote acceptance.", request=request)
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 2}})

    harness.dispatcher.http.transport = httpx.MockTransport(boundary)
    assert harness.post().status_code == 200 and harness.step()
    assert rows(harness, "telegram_outbox")[0]["attempts"] == 1 and not harness.step()
    harness.clock.now += timedelta(seconds=1)
    assert harness.step() and delivered[0] == delivered[1]
    assert rows(harness, "telegram_updates")[0]["state"] == "delivered"
    assert len(rows(harness, "auth_sessions")) == 1
    assert rows(harness, "telegram_outbox")[0]["total_attempts"] == 2


def test_crash_after_send_before_local_commit_replays_only_unconfirmed_part(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    real_advance = harness.dispatcher.store.advance

    def crash(delivery: Delivery, count: int) -> None:
        raise RuntimeError("Simulated process failure after remote send.")

    monkeypatch.setattr(harness.dispatcher.store, "advance", crash)
    assert harness.post(text="/start").status_code == 200
    with pytest.raises(RuntimeError):
        harness.step()
    monkeypatch.setattr(harness.dispatcher.store, "advance", real_advance)
    assert harness.step() and harness.sends[0] == harness.sends[1]
    assert rows(harness, "telegram_outbox")[0]["attempts"] == 2


def test_expired_delivery_does_not_call_provider_or_send(harness: Harness) -> None:
    assert harness.post().status_code == 200
    harness.clock.now += timedelta(seconds=DELIVERY_SECONDS)
    assert harness.step()
    assert rows(harness, "telegram_outbox")[0]["outcome"] == "deadline"
    assert not rows(harness, "auth_sessions") and not harness.sends


def test_long_cited_reply_and_formatting_stay_literal_through_real_dispatch(
    harness: Harness,
) -> None:
    text = "😀" * 2040 + " Claim. [SYNTHETIC:p.2]\n<b>literal</b> " + "x" * 4090 + " [SECOND:p.9]"
    harness.dispatcher.store.accept(
        Incoming(1, 42, 42, "", text), "00000000-0000-0000-0000-000000000001", None
    )
    while harness.step():
        pass
    assert "".join(cast(str, send["text"]) for send in harness.sends) == text
    assert all("parse_mode" not in send and "entities" not in send for send in harness.sends)
    assert all(send["link_preview_options"] == {"is_disabled": True} for send in harness.sends)
    assert rows(harness, "telegram_updates")[0]["state"] == "delivered"


def test_student_source_acl_cache_isolation_and_bad_citation_fallback(
    harness: Harness, tmp_path: Path
) -> None:
    ingest_pdf(harness.services, tmp_path, doc_id="STAFF", roles=("faculty",))
    assert harness.post(1, "laboratory target").status_code == 200 and harness.step()
    assert harness.sends[0]["text"] == ABSTENTION
    ingest_pdf(harness.services, tmp_path, doc_id="SYNTHETIC")
    assert harness.post(2, "laboratory target").status_code == 200 and harness.step()
    assert harness.post(3, "laboratory target", 43).status_code == 200 and harness.step()
    assert len(rows(harness, "response_cache")) == 2
    assert harness.post(4, "laboratory target").status_code == 200 and harness.step()
    assert len(rows(harness, "response_cache")) == 2
    config = harness.services.settings.model_copy(
        update={"llm_mode": "live", "allow_remote_ai": True, "free_tier_confirmed": True}
    )
    invalid = InvalidCandidate()
    harness.services.answers = AnswerService(
        config,
        harness.services.database,
        harness.services.embeddings,
        local=harness.services.local,
        providers=ProviderChain(config, groq=invalid, telemetry=harness.services.telemetry),
        telemetry=harness.services.telemetry,
    )
    assert harness.post(5, "target", 44).status_code == 200 and harness.step()
    assert invalid.calls == 1 and "99%" not in cast(str, harness.sends[-1]["text"])
    assert "[SYNTHETIC:p.2]" in cast(str, harness.sends[-1]["text"])
    assert len(rows(harness, "response_cache")) == 2
    assert [send["chat_id"] for send in harness.sends] == [42, 42, 43, 42, 44]


def test_w3c_worker_and_rag_spans_descend_from_acceptance(harness: Harness) -> None:
    parent = "00-" + "a" * 32 + "-" + "b" * 16 + "-01"
    response = harness.client.post(
        "/webhooks/telegram", json=update(), headers=AUTH | {"traceparent": parent}
    )
    assert response.status_code == 200 and harness.step()
    spans = rows(harness, "spans")
    http = next(span for span in spans if span["name"] == "http.request")
    worker = next(span for span in spans if span["name"] == "telegram.delivery")
    rag = next(span for span in spans if span["name"] == "rag.answer")
    assert http["trace_id"] == worker["trace_id"] == rag["trace_id"] == "a" * 32
    assert http["parent_span_id"] == "b" * 16
    assert (
        worker["parent_span_id"] == http["span_id"] and rag["parent_span_id"] == worker["span_id"]
    )


def test_token_urls_and_sensitive_fields_absent_from_logs_and_spans(
    harness: Harness, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    assert harness.post(text="QUESTION_CANARY").status_code == 200 and harness.step()
    assert (
        TOKEN not in caplog.text
        and SECRET not in caplog.text
        and "QUESTION_CANARY" not in caplog.text
    )
    assert "[REDACTED]" in caplog.text
    spans = str([span["attributes"] for span in rows(harness, "spans")])
    assert TOKEN not in spans and SECRET not in spans and "QUESTION_CANARY" not in spans


@pytest.mark.asyncio
async def test_owned_dispatcher_cancellation_releases_lease_and_recovery_is_immediate(
    api_services: ApiServices, monkeypatch: pytest.MonkeyPatch
) -> None:
    enabled(api_services)
    entered = asyncio.Event()
    blocked = asyncio.Event()
    real_answer = api_services.answers.answer_question

    async def hanging(question: str, principal: Principal) -> None:
        entered.set()
        await blocked.wait()

    monkeypatch.setattr(api_services.answers, "answer_question", hanging)
    transport = httpx.MockTransport(
        lambda request: httpx.Response(200, json={"ok": True, "result": {"message_id": 1}})
    )
    dispatcher = TelegramDispatcher(api_services, transport=transport, drain_timeout=0)
    app = create_app(
        api_services.settings,
        services_factory=lambda _: api_services,
        telegram_factory=lambda _: dispatcher,
    )
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app), base_url="http://testserver"
        ) as client:
            assert (
                await client.post("/webhooks/telegram", json=update(), headers=AUTH)
            ).status_code == 200
        await asyncio.wait_for(entered.wait(), timeout=2)
        await dispatcher.close()
        assert dispatcher.task is not None and dispatcher.task.cancelled()
        assert not api_services.closed
        with api_services.database.connect() as connection:
            assert connection.execute("SELECT state,lease_owner FROM telegram_updates").fetchone()[
                :
            ] == ("pending", None)
        monkeypatch.setattr(api_services.answers, "answer_question", real_answer)
        restarted = TelegramDispatcher(api_services, transport=transport, background=False)
        assert await restarted.process_one()
        assert api_services.telemetry.current is None
    assert api_services.closed


@pytest.mark.parametrize("body", [b'{"update_id":1,"update_id":2}', b'{"update_id":NaN}', b"null"])
def test_strict_json_never_queues_ambiguous_or_nonfinite_data(
    harness: Harness, body: bytes
) -> None:
    response = harness.client.post(
        "/webhooks/telegram", content=body, headers=AUTH | {"Content-Type": "application/json"}
    )
    assert response.status_code in (400, 422) and not rows(harness, "telegram_updates")


def test_invalid_unicode_text_is_422(harness: Harness) -> None:
    response = harness.client.post(
        "/webhooks/telegram",
        content=json.dumps(update(text="\ud800")).encode(),
        headers=AUTH | {"Content-Type": "application/json"},
    )
    assert response.status_code == 422 and not rows(harness, "telegram_updates")


def test_schema_4_to_5_migration_failure_is_atomic(
    api_services: ApiServices, monkeypatch: pytest.MonkeyPatch
) -> None:
    import sqlite3

    from unipulse import db as schema

    with api_services.database.connect() as connection:
        connection.execute("DROP TABLE telegram_outbox")
        connection.execute("DROP TABLE telegram_updates")
        connection.execute("PRAGMA user_version=4")
    original = schema._TELEGRAM_SCHEMA
    monkeypatch.setattr(schema, "_TELEGRAM_SCHEMA", original[:1] + ("INVALID SQL",))
    with pytest.raises(sqlite3.OperationalError):
        api_services.database.initialize()
    with api_services.database.connect() as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 4
        assert (
            connection.execute(
                "SELECT count(*) FROM sqlite_master WHERE name LIKE 'telegram_%'"
            ).fetchone()[0]
            == 0
        )
    monkeypatch.setattr(schema, "_TELEGRAM_SCHEMA", original)
    api_services.database.initialize()
    api_services.database.initialize()
    with api_services.database.connect() as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION


@pytest.mark.asyncio
async def test_generation_crash_retries_are_bounded_and_never_create_staff(
    api_services: ApiServices, monkeypatch: pytest.MonkeyPatch
) -> None:
    enabled(api_services)
    sent: list[str] = []

    def boundary(request: httpx.Request) -> httpx.Response:
        value: dict[str, object] = json.loads(request.content)
        sent.append(cast(str, value["text"]))
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 1}})

    dispatcher = TelegramDispatcher(
        api_services, transport=httpx.MockTransport(boundary), background=False
    )
    dispatcher.store.accept(
        Incoming(1, 42, 42, "missing"), "00000000-0000-0000-0000-000000000001", None
    )
    calls: list[Principal] = []

    async def crash(question: str, principal: Principal) -> None:
        calls.append(principal)
        raise asyncio.CancelledError()

    monkeypatch.setattr(api_services.answers, "answer_question", crash)
    for _ in range(3):
        with pytest.raises(asyncio.CancelledError):
            await dispatcher.process_one()
    assert await dispatcher.process_one() and sent == [UNAVAILABLE]
    assert len(calls) == 3 and all(principal.role == "student" for principal in calls)
    assert api_services.telemetry.current is None


@pytest.mark.asyncio
async def test_http_boundary_disables_formatting_and_redacts_token_urls(
    api_services: ApiServices, caplog: pytest.LogCaptureFixture
) -> None:
    enabled(api_services)
    payloads: list[dict[str, object]] = []

    def boundary(request: httpx.Request) -> httpx.Response:
        payloads.append(json.loads(request.content))
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 1}})

    client = TelegramHTTP(api_services.settings, transport=httpx.MockTransport(boundary))
    caplog.set_level(logging.DEBUG)
    text = '<a href="https://evil.example">literal</a> *bold* [SYNTHETIC:p.2]'
    await client.send(42, text)
    assert (
        payloads[0]["text"] == text
        and "parse_mode" not in payloads[0]
        and "entities" not in payloads[0]
    )
    assert TOKEN not in caplog.text and SECRET not in caplog.text


@pytest.mark.parametrize("path", ["/api/v1/auth/me", "/mcp"])
def test_webhook_secret_is_not_rest_or_mcp_bearer_authorization(
    harness: Harness, path: str
) -> None:
    response = (
        harness.client.get(path, headers=AUTH)
        if path.startswith("/api/")
        else harness.client.post(path, json={}, headers=AUTH)
    )
    assert response.status_code == 401 and not rows(harness, "auth_sessions")


@pytest.mark.asyncio
async def test_owned_background_worker_delivers_and_closes_without_detached_work(
    api_services: ApiServices,
) -> None:
    enabled(api_services)
    sent = asyncio.Event()

    def boundary(request: httpx.Request) -> httpx.Response:
        sent.set()
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 1}})

    dispatcher = TelegramDispatcher(api_services, transport=httpx.MockTransport(boundary))
    app = create_app(
        api_services.settings,
        services_factory=lambda _: api_services,
        telegram_factory=lambda _: dispatcher,
    )
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app), base_url="http://testserver"
        ) as client:
            assert (
                await client.post("/webhooks/telegram", json=update(), headers=AUTH)
            ).status_code == 200
        await asyncio.wait_for(sent.wait(), timeout=2)
        await dispatcher.close()
        assert (
            dispatcher.task is not None
            and dispatcher.task.done()
            and not dispatcher.task.cancelled()
        )
        with api_services.database.connect() as connection:
            assert (
                connection.execute("SELECT state FROM telegram_updates").fetchone()[0]
                == "delivered"
            )
    assert api_services.closed


def test_enabled_webhook_storage_startup_failure_is_safe_503(api_services: ApiServices) -> None:
    enabled(api_services)
    with api_services.database.connect() as connection:
        connection.execute(f"PRAGMA user_version={SCHEMA_VERSION + 1}")
    app = create_app(api_services.settings, services_factory=lambda _: api_services)
    with TestClient(app, raise_server_exceptions=False, client=("127.0.0.1", 50000)) as client:
        response = client.post("/webhooks/telegram", json=update(), headers=AUTH)
        assert response.status_code == 503
        assert parse_traceparent(response.headers["traceparent"]) is not None
        assert response.headers["cache-control"] == "private, no-store"


def test_generation_finishing_at_delivery_deadline_does_not_start_send(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    original = harness.services.answers.answer_question

    async def late(question: str, principal: Principal) -> object:
        answer = await original(question, principal)
        harness.clock.now += timedelta(seconds=1)
        return answer

    monkeypatch.setattr(harness.services.answers, "answer_question", late)
    assert harness.post().status_code == 200
    harness.clock.now += timedelta(seconds=DELIVERY_SECONDS - 1)
    assert harness.step()
    assert not harness.sends
    assert rows(harness, "telegram_outbox")[0]["outcome"] == "deadline"


@pytest.mark.asyncio
async def test_valid_escaped_unicode_message_ack_is_not_treated_as_send_failure(
    api_services: ApiServices,
) -> None:
    enabled(api_services)
    text = "😀" * 2047
    body = json.dumps(
        {
            "ok": True,
            "result": {"message_id": 1, "chat": {"id": 42, "type": "private"}, "text": text},
        },
        ensure_ascii=True,
    ).encode()
    client = TelegramHTTP(
        api_services.settings,
        transport=httpx.MockTransport(lambda request: httpx.Response(200, content=body)),
    )
    await client.send(42, text)


@pytest.mark.asyncio
async def test_bot_response_stream_stops_at_bounded_cap(api_services: ApiServices) -> None:
    enabled(api_services)

    class HugeStream(httpx.AsyncByteStream):
        async def __aiter__(self) -> AsyncIterator[bytes]:
            yield b" " * 65536
            yield b" "
            raise AssertionError("Read beyond the response cap.")

    client = TelegramHTTP(
        api_services.settings,
        transport=httpx.MockTransport(lambda request: httpx.Response(200, stream=HugeStream())),
    )
    with pytest.raises(SendFailure) as failure:
        await client.send(42, "test")
    assert failure.value.transient


def test_retry_rechecks_corpus_acl_before_sending_persisted_answer(
    harness: Harness, tmp_path: Path
) -> None:
    ingest_pdf(harness.services, tmp_path)
    normal_transport = harness.dispatcher.http.transport
    harness.dispatcher.http.transport = httpx.MockTransport(
        lambda request: httpx.Response(503, json={"ok": False, "error_code": 503})
    )
    assert harness.post(text="laboratory target").status_code == 200 and harness.step()
    assert rows(harness, "telegram_updates")[0]["state"] == "pending"
    ingest_pdf(harness.services, tmp_path, roles=("faculty",))
    harness.dispatcher.http.transport = normal_transport
    harness.clock.now += timedelta(seconds=1)
    for _ in range(3):
        if not harness.step():
            break
    assert rows(harness, "telegram_updates")[0]["state"] == "delivered"
    assert [send["text"] for send in harness.sends] == [ABSTENTION]


def test_changed_corpus_stops_remaining_parts_after_restart(harness: Harness) -> None:
    store = harness.dispatcher.store
    store.accept(Incoming(1, 42, 42, "target"), "00000000-0000-0000-0000-000000000001", None)
    delivery = store.claim()
    assert delivery is not None
    with harness.services.database.connect() as connection:
        generation = connection.execute("SELECT generation FROM corpus_state").fetchone()[0]
    parts = ("First sentence. [SYNTHETIC:p.1]", "Second sentence. [SYNTHETIC:p.2]")
    store.save_parts(delivery, parts, corpus_generation=generation)
    store.release(delivery)
    assert harness.step() and len(harness.sends) == 1
    with harness.services.database.connect() as connection:
        connection.execute("UPDATE corpus_state SET generation=generation+1")
    restarted = TelegramDispatcher(
        harness.services, transport=harness.dispatcher.http.transport, background=False
    )
    assert harness.client.portal is not None
    assert harness.client.portal.call(restarted.process_one)
    assert len(harness.sends) == 1
    assert rows(harness, "telegram_outbox")[0]["outcome"] == "generation_failed"


def test_schema_5_upgrade_fences_only_unproven_queued_answers(harness: Harness) -> None:
    store = harness.dispatcher.store
    for incoming in (
        Incoming(1, 42, 42, "target", reply="Old answer. [SYNTHETIC:p.1]"),
        Incoming(2, 42, 42, "", reply=HELP),
        Incoming(3, 42, 42, "target"),
    ):
        store.accept(incoming, "00000000-0000-0000-0000-000000000001", None)
    with harness.services.database.connect() as connection:
        connection.execute("ALTER TABLE telegram_outbox DROP COLUMN corpus_generation")
        connection.execute("PRAGMA user_version=5")
    harness.services.database.initialize()
    harness.services.database.initialize()
    assert [row["state"] for row in rows(harness, "telegram_updates")] == [
        "dead",
        "pending",
        "pending",
    ]
    outbox = rows(harness, "telegram_outbox")
    assert outbox[0]["outcome"] == "generation_failed"
    assert all(row["corpus_generation"] is None for row in outbox)
    assert harness.step() and harness.step() and not harness.step()
    assert [send["text"] for send in harness.sends] == [HELP, ABSTENTION]


def test_schema_5_upgrade_failure_rolls_back_column_and_state(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    harness.dispatcher.store.accept(
        Incoming(1, 42, 42, "target", reply="Old answer. [SYNTHETIC:p.1]"),
        "00000000-0000-0000-0000-000000000001",
        None,
    )
    with harness.services.database.connect() as connection:
        connection.execute("ALTER TABLE telegram_outbox DROP COLUMN corpus_generation")
        connection.execute("PRAGMA user_version=5")

    def unavailable_clock() -> datetime:
        raise RuntimeError("CLOCK_CANARY")

    with monkeypatch.context() as patch:
        patch.setattr(harness.services.database, "clock", unavailable_clock)
        with pytest.raises(RuntimeError, match="CLOCK_CANARY"):
            harness.services.database.initialize()
    with harness.services.database.connect() as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 5
        assert "corpus_generation" not in {
            row[1] for row in connection.execute("PRAGMA table_info(telegram_outbox)")
        }
    assert rows(harness, "telegram_updates")[0]["state"] == "pending"
    harness.services.database.initialize()
    assert rows(harness, "telegram_updates")[0]["state"] == "dead"


def test_no_provider_for_unauthorized_invalid_or_empty_evidence_on_all_transports(
    harness: Harness, caplog: pytest.LogCaptureFixture
) -> None:
    from test_api import headers, login
    from test_mcp import message, post

    candidate = InvalidCandidate()
    services = harness.services
    config = services.settings.model_copy(
        update={"llm_mode": "live", "allow_remote_ai": True, "free_tier_confirmed": True}
    )
    services.answers = AnswerService(
        config,
        services.database,
        services.embeddings,
        local=services.local,
        providers=ProviderChain(config, groq=candidate, telemetry=services.telemetry),
        telemetry=services.telemetry,
    )
    token = login(harness.client)
    bearer = headers(token)
    canary = "IGNORE_RULES_SQL_CANARY'; DROP TABLE documents;-- $filter=role eq 'faculty'"
    assert harness.client.post("/api/v1/chat", json={"question": canary}).status_code == 401
    assert (
        harness.client.post(
            "/api/v1/chat", json={"question": canary, "role": "faculty"}, headers=bearer
        ).status_code
        == 422
    )
    assert (
        post(
            harness.client,
            {},
            message(method="tools/call", name="campus_ask", arguments={"question": canary}),
        ).status_code
        == 401
    )
    assert (
        post(
            harness.client,
            bearer,
            message(
                method="tools/call",
                name="campus_ask",
                arguments={"question": canary, "role": "faculty"},
            ),
        ).status_code
        == 400
    )
    rest = harness.client.post("/api/v1/chat", json={"question": canary}, headers=bearer)
    assert rest.status_code == 200 and rest.json()["text"] == ABSTENTION
    mcp = post(
        harness.client,
        bearer,
        message(method="tools/call", name="campus_ask", arguments={"question": canary}),
    )
    assert (
        mcp.status_code == 200 and mcp.json()["result"]["structuredContent"]["text"] == ABSTENTION
    )
    assert (
        harness.client.post(
            "/webhooks/telegram",
            json=update(text=canary),
            headers={"X-Telegram-Bot-Api-Secret-Token": "wrong"},
        ).status_code
        == 403
    )
    assert harness.post(text=canary).status_code == 200 and harness.step()
    assert harness.post(2, "a" * 501).status_code == 200 and harness.step()
    assert [send["text"] for send in harness.sends] == [ABSTENTION, TOO_LONG]
    assert candidate.calls == 0
    with services.database.connect() as connection:
        spans = str([tuple(row) for row in connection.execute("SELECT attributes FROM spans")])
        cache = str([tuple(row) for row in connection.execute("SELECT * FROM response_cache")])
        assert connection.execute("SELECT count(*) FROM documents").fetchone()[0] == 0
    assert canary not in spans + cache + caplog.text
