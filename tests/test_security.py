import asyncio
import json
import logging
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from fastapi import FastAPI
from starlette.testclient import TestClient
from starlette.types import Message, Scope
from test_api import COHORT, InvalidCandidate, headers, ingest_pdf, login

from unipulse.api import create_app
from unipulse.api.dependencies import ApiServices
from unipulse.api.rate_limit import Bucket
from unipulse.config import HTTP_BODY_MAX_BYTES, Settings
from unipulse.errors import ConfigurationError
from unipulse.models import ApiErrorResponse, ApiTokenResponse, Principal
from unipulse.rag.contracts import Answer, GenerationRequest, GenerationResult
from unipulse.rag.providers import ProviderChain
from unipulse.rag.service import AnswerService
from unipulse.telemetry import parse_traceparent

PARENT = "00-" + "a" * 32 + "-" + "b" * 16 + "-01"
ORIGIN = "http://localhost:5173"


@pytest.fixture
def client(api_app: FastAPI) -> Iterator[TestClient]:
    with TestClient(api_app, raise_server_exceptions=False, client=("127.0.0.1", 50000)) as result:
        yield result


@dataclass
class Clock:
    value: datetime

    def __call__(self) -> datetime:
        return self.value


@dataclass(frozen=True)
class RawResult:
    status: int
    headers: dict[str, str]
    body: bytes


async def raw_request(
    app: FastAPI,
    *,
    chunks: list[bytes],
    raw_headers: list[tuple[bytes, bytes]],
    path: str = "/api/v1/auth/student",
    method: str = "POST",
    peer: str = "127.0.0.1",
) -> RawResult:
    scope: Scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "query_string": b"",
        "root_path": "",
        "server": ("testserver", 80),
        "client": (peer, 50000),
        "headers": raw_headers,
    }
    index = 0
    messages: list[Message] = []

    async def receive() -> Message:
        nonlocal index
        if index >= len(chunks):
            return {"type": "http.disconnect"}
        chunk = chunks[index]
        index += 1
        return {"type": "http.request", "body": chunk, "more_body": index < len(chunks)}

    async def send(message: Message) -> None:
        messages.append(message)

    await app(scope, receive, send)
    start = next(message for message in messages if message["type"] == "http.response.start")
    return RawResult(
        start["status"],
        {name.decode().lower(): value.decode() for name, value in start["headers"]},
        b"".join(
            message.get("body", b"")
            for message in messages
            if message["type"] == "http.response.body"
        ),
    )


def stored(database: ApiServices, bucket: Bucket) -> int:
    with database.database.connect() as connection:
        value: int = connection.execute(
            "SELECT count(*) FROM rate_events WHERE key_hash=?", (bucket.key,)
        ).fetchone()[0]
        return value


def test_auth_attempts_share_all_login_routes_and_expire_exactly(
    client: TestClient, api_services: ApiServices, now: datetime
) -> None:
    clock = Clock(now)
    api_services.limiter.clock = clock
    for role in ("student", "cr", "faculty", "student", "faculty"):
        assert client.post(f"/api/v1/auth/{role}", json={}).status_code == 422
    denied = client.post("/api/v1/auth/student", json=COHORT)
    assert denied.status_code == 429 and denied.headers["retry-after"] == "60"
    assert stored(api_services, Bucket("auth_ip", "127.0.0.1")) == 5
    with api_services.database.connect() as connection:
        assert connection.execute("SELECT count(*) FROM auth_sessions").fetchone()[0] == 0
    clock.value = now + timedelta(seconds=59, microseconds=500000)
    assert client.post("/api/v1/auth/student", json=COHORT).headers["retry-after"] == "1"
    clock.value = now + timedelta(seconds=60)
    assert client.post("/api/v1/auth/student", json=COHORT).status_code == 200


def test_subject_60_and_ip_120_prevent_new_token_and_forwarded_ip_bypass(
    client: TestClient, api_services: ApiServices
) -> None:
    first, second, third = login(client), login(client), login(client)
    for token in (first, second):
        for _ in range(60):
            assert client.get("/api/v1/auth/me", headers=headers(token)).status_code == 200
    denied = client.get(
        "/api/v1/auth/me", headers={**headers(third), "X-Forwarded-For": "192.0.2.123"}
    )
    assert denied.status_code == 429 and denied.headers["retry-after"] == "60"
    assert stored(api_services, Bucket("request_ip", "127.0.0.1")) == 120
    assert stored(api_services, Bucket("request_ip", "192.0.2.123")) == 0
    assert stored(api_services, Bucket("request_subject", str(third.principal.subject))) == 1
    assert client.get("/health/live").status_code == 200


def test_subject_limit_does_not_bypass_ip_bucket_on_denial(
    client: TestClient, api_services: ApiServices
) -> None:
    token = login(client)
    for _ in range(60):
        assert client.get("/api/v1/auth/me", headers=headers(token)).status_code == 200
    assert client.get("/api/v1/auth/me", headers=headers(token)).status_code == 429
    assert stored(api_services, Bucket("request_ip", "127.0.0.1")) == 61
    assert stored(api_services, Bucket("request_subject", str(token.principal.subject))) == 60


def test_chat_ten_per_subject_and_thirty_per_ip(
    client: TestClient, api_services: ApiServices
) -> None:
    tokens = [login(client) for _ in range(4)]
    for token in tokens[:3]:
        for _ in range(10):
            result = client.post(
                "/api/v1/chat",
                json={"question": "synthetic missing policy"},
                headers=headers(token),
            )
            assert (
                result.status_code == 200
                and Answer.model_validate(result.json()).mode == "abstained"
            )
    denied = client.post("/api/v1/chat", json={"question": "target"}, headers=headers(tokens[3]))
    assert denied.status_code == 429
    assert stored(api_services, Bucket("chat_ip", "127.0.0.1")) == 30
    assert stored(api_services, Bucket("request_ip", "127.0.0.1")) == 31
    assert stored(api_services, Bucket("chat_subject", str(tokens[3].principal.subject))) == 1


def test_missing_bearer_and_unsupported_methods_are_safe_and_charged(
    client: TestClient, api_services: ApiServices
) -> None:
    assert client.get("/api/v1/auth/me").status_code == 401
    assert client.request("TRACE", "/api/v1/auth/student").status_code == 405
    assert client.post("/mcp", json={}).status_code == 401
    assert client.post("/webhooks/telegram", json={}).status_code == 503
    assert stored(api_services, Bucket("request_ip", "127.0.0.1")) == 3
    assert stored(api_services, Bucket("auth_ip", "127.0.0.1")) == 0


def test_routing_headers_do_not_select_chat_cost_before_protocol_validation(
    client: TestClient, api_services: ApiServices
) -> None:
    token = login(client)
    for _ in range(11):
        result = client.get(
            "/api/v1/auth/me",
            headers={**headers(token), "Mcp-Method": "tools/call", "Mcp-Name": "campus_ask"},
        )
        assert result.status_code == 200
    assert stored(api_services, Bucket("chat_ip", "127.0.0.1")) == 0


def test_health_has_separate_120_window(
    client: TestClient, api_services: ApiServices, now: datetime
) -> None:
    clock = Clock(now)
    api_services.limiter.clock = clock
    for _ in range(120):
        assert client.get("/health/live").status_code == 200
    assert client.get("/health/ready").status_code == 429
    assert stored(api_services, Bucket("request_ip", "127.0.0.1")) == 0
    assert client.post("/api/v1/auth/student", json=COHORT).status_code == 200
    clock.value += timedelta(seconds=60)
    assert client.get("/health/live").status_code == 200


@pytest.mark.parametrize(
    "origin",
    [
        "null",
        "https://evil.example",
        "http://localhost:5173.evil.example",
        "",
        "http://localhost:5173/",
    ],
)
def test_bad_origin_blocks_simple_post_before_auth_side_effects(
    client: TestClient, api_services: ApiServices, origin: str
) -> None:
    result = client.post("/api/v1/auth/student", json=COHORT, headers={"Origin": origin})
    assert result.status_code == 403 and "access-control-allow-origin" not in result.headers
    with api_services.database.connect() as connection:
        assert connection.execute("SELECT count(*) FROM auth_sessions").fetchone()[0] == 0


def test_allowed_origin_native_requests_and_preflight_headers(client: TestClient) -> None:
    preflight = client.options(
        "/api/v1/chat",
        headers={
            "Origin": ORIGIN,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": (
                "Authorization, CONTENT-TYPE, traceparent, "
                "MCP-Protocol-Version, Mcp-Method, Mcp-Name"
            ),
        },
    )
    assert preflight.status_code == 204
    assert preflight.headers["access-control-allow-origin"] == ORIGIN
    assert "access-control-allow-credentials" not in preflight.headers
    assert set(preflight.headers["access-control-expose-headers"].lower().split(", ")) == {
        "retry-after",
        "traceparent",
        "content-disposition",
    }
    response = client.post("/api/v1/auth/student", json=COHORT, headers={"Origin": ORIGIN})
    assert response.status_code == 200 and response.headers["access-control-allow-origin"] == ORIGIN
    assert (
        "Origin" in response.headers["vary"]
        and response.headers["cache-control"] == "private, no-store"
    )
    native = client.get("/api/v1/auth/me")
    assert native.status_code == 401 and "access-control-allow-origin" not in native.headers


@pytest.mark.parametrize("name", ["Cookie", "X-Role", "baggage", "Mcp-Param-Owner"])
def test_forbidden_cors_headers_are_denied(client: TestClient, name: str) -> None:
    result = client.options(
        "/api/v1/chat",
        headers={
            "Origin": ORIGIN,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": name,
        },
    )
    assert result.status_code == 403 and name not in result.text


def test_preflight_unknown_method_and_null_origin_are_denied(client: TestClient) -> None:
    for origin, method in [(ORIGIN, "TRACE"), ("null", "POST")]:
        assert (
            client.options(
                "/api/v1/chat", headers={"Origin": origin, "Access-Control-Request-Method": method}
            ).status_code
            == 403
        )


@pytest.mark.parametrize(
    "host",
    [
        "evil.example",
        "testserver.evil.example",
        "testserver@evil.example",
        "testserver.",
        "testserver:99999",
        "testserver/path",
        "testserver,evil.example",
    ],
)
def test_host_validation_is_exact_and_not_reflected(client: TestClient, host: str) -> None:
    result = client.get("/health/live", headers={"Host": host})
    assert result.status_code == 400 and host not in result.text


@pytest.mark.parametrize(
    "media",
    [
        "text/plain",
        "application/x-www-form-urlencoded",
        "application/json; charset=iso-8859-1",
        "application/problem+json",
    ],
)
def test_only_declared_json_content_type_is_accepted(client: TestClient, media: str) -> None:
    result = client.post(
        "/api/v1/auth/student", content=json.dumps(COHORT), headers={"Content-Type": media}
    )
    assert result.status_code == 415


def test_bad_json_and_oversized_declared_body_fail_without_auth_side_effects(
    client: TestClient, api_services: ApiServices
) -> None:
    assert (
        client.post(
            "/api/v1/auth/student",
            content=b'{"branch":',
            headers={"Content-Type": "application/json"},
        ).status_code
        == 400
    )
    too_large = client.post(
        "/api/v1/auth/student",
        content=b"x" * (HTTP_BODY_MAX_BYTES + 1),
        headers={"Content-Type": "application/json"},
    )
    assert too_large.status_code == 413
    with api_services.database.connect() as connection:
        assert connection.execute("SELECT count(*) FROM auth_sessions").fetchone()[0] == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("extra", [0, 1])
async def test_chunked_body_boundary_without_content_length(
    api_app: FastAPI, api_services: ApiServices, extra: int
) -> None:
    body = json.dumps(COHORT).encode()
    body += b" " * (HTTP_BODY_MAX_BYTES - len(body) + extra)
    async with api_app.router.lifespan_context(api_app):
        result = await raw_request(
            api_app,
            chunks=[body[:20000], body[20000:50000], body[50000:]],
            raw_headers=[
                (b"host", b"testserver"),
                (b"content-type", b"application/json"),
                (b"transfer-encoding", b"chunked"),
            ],
        )
    assert result.status == (200 if extra == 0 else 413)
    with api_services.database.connect() as connection:
        assert connection.execute("SELECT count(*) FROM auth_sessions").fetchone()[0] == (
            1 if extra == 0 else 0
        )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "pairs",
    [
        [(b"content-length", b"1")],
        [(b"content-length", b"-1")],
        [(b"content-length", b"2"), (b"content-length", b"2")],
        [(b"content-length", b"2"), (b"transfer-encoding", b"chunked")],
        [(b"authorization", b"Bearer one"), (b"authorization", b"Bearer two")],
        [(b"origin", ORIGIN.encode()), (b"origin", ORIGIN.encode())],
    ],
)
async def test_ambiguous_or_false_length_headers_rejected(
    api_app: FastAPI, pairs: list[tuple[bytes, bytes]]
) -> None:
    async with api_app.router.lifespan_context(api_app):
        result = await raw_request(
            api_app,
            chunks=[b"{}"],
            raw_headers=[(b"host", b"testserver"), (b"content-type", b"application/json"), *pairs],
        )
    assert result.status == 400 and parse_traceparent(result.headers["traceparent"]) is not None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "forwarded",
    ["192.0.2.1, 192.0.2.2", "unknown", "_hidden", "192.0.2.1:80", "fe80::1%eth0", " 192.0.2.1"],
)
async def test_trusted_proxy_rejects_ambiguous_forwarded_identity(
    api_services: ApiServices, forwarded: str
) -> None:
    config = api_services.settings.model_copy(update={"trusted_proxy_cidrs": ("10.0.0.0/24",)})
    app = create_app(config, services_factory=lambda _: api_services)
    async with app.router.lifespan_context(app):
        result = await raw_request(
            app,
            chunks=[b""],
            raw_headers=[(b"host", b"testserver"), (b"x-forwarded-for", forwarded.encode())],
            path="/health/live",
            method="GET",
            peer="10.0.0.2",
        )
    assert result.status == 400


@pytest.mark.asyncio
async def test_only_trusted_peer_can_select_forwarded_client(api_services: ApiServices) -> None:
    config = api_services.settings.model_copy(update={"trusted_proxy_cidrs": ("10.0.0.0/24",)})
    app = create_app(config, services_factory=lambda _: api_services)
    async with app.router.lifespan_context(app):
        for peer in ("10.0.0.2", "192.0.2.50"):
            response = await raw_request(
                app,
                chunks=[b""],
                raw_headers=[(b"host", b"testserver"), (b"x-forwarded-for", b"198.51.100.7")],
                path="/health/live",
                method="GET",
                peer=peer,
            )
            assert response.status == 200
    assert stored(api_services, Bucket("health_ip", "198.51.100.7")) == 1
    assert stored(api_services, Bucket("health_ip", "192.0.2.50")) == 1
    assert stored(api_services, Bucket("health_ip", "10.0.0.2")) == 0


def test_w3c_request_and_rag_child_spans_preserve_parent(
    client: TestClient, api_services: ApiServices
) -> None:
    token = login(client)
    result = client.post(
        "/api/v1/chat",
        json={"question": "missing synthetic policy"},
        headers={**headers(token), "TraceParent": PARENT},
    )
    context = parse_traceparent(result.headers["traceparent"])
    assert context is not None and context.trace_id == "a" * 32 and context.span_id != "b" * 16
    assert Answer.model_validate(result.json()).trace_id == context.trace_id
    with api_services.database.connect() as connection:
        rows = connection.execute(
            "SELECT name,trace_id,span_id,parent_span_id FROM spans WHERE trace_id=?",
            (context.trace_id,),
        ).fetchall()
    server = next(row for row in rows if row["name"] == "http.request")
    child = next(row for row in rows if row["name"] == "rag.answer")
    assert (
        server["parent_span_id"] == "b" * 16
        and child["parent_span_id"] == server["span_id"] == context.span_id
    )


@pytest.mark.parametrize("parent", ["not-a-context", "00-" + "0" * 32 + "-" + "b" * 16 + "-01"])
def test_invalid_trace_context_starts_fresh_root(
    client: TestClient, api_services: ApiServices, parent: str
) -> None:
    result = client.get("/health/live", headers={"traceparent": parent})
    context = parse_traceparent(result.headers["traceparent"])
    assert context is not None and context.trace_id != "0" * 32
    with api_services.database.connect() as connection:
        assert (
            connection.execute(
                "SELECT parent_span_id FROM spans WHERE span_id=?", (context.span_id,)
            ).fetchone()[0]
            is None
        )
    assert "invalid_context" in {code.value for code in api_services.telemetry.diagnostics}


def test_sensitive_payload_canaries_absent_from_errors_logs_spans_and_cache(
    client: TestClient, api_services: ApiServices, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    token = login(client)
    ingest_pdf(api_services, tmp_path)
    canary = "PROMPT_CREDENTIAL_SECRET_CANARY"
    rejected_credentials = client.post("/api/v1/auth/faculty", json={**COHORT, "passcode": canary})
    assert rejected_credentials.status_code == 401 and canary not in rejected_credentials.text
    response = client.post("/api/v1/chat", json={"question": canary}, headers=headers(token))
    assert response.status_code == 200 and canary not in response.text
    invalid = client.post(
        "/api/v1/chat", json={"question": "target", "owner": canary}, headers=headers(token)
    )
    error = ApiErrorResponse.model_validate(invalid.json())
    context = parse_traceparent(invalid.headers["traceparent"])
    assert (
        invalid.status_code == 422
        and context is not None
        and error.error.trace_id == context.trace_id
    )
    assert canary not in invalid.text and token.access_token not in invalid.text + caplog.text
    with api_services.database.connect() as connection:
        persisted = str([tuple(row) for row in connection.execute("SELECT attributes FROM spans")])
        cached = str([tuple(row) for row in connection.execute("SELECT * FROM response_cache")])
    assert (
        canary not in persisted + cached + caplog.text
        and token.access_token not in persisted + cached
    )
    assert logging.getLogger("uvicorn.access").disabled


def test_rejected_origin_and_rate_errors_have_safe_trace_and_no_credentials(
    client: TestClient,
) -> None:
    result = client.post(
        "/api/v1/auth/student", json=COHORT, headers={"Origin": "null", "traceparent": PARENT}
    )
    context = parse_traceparent(result.headers["traceparent"])
    assert result.status_code == 403 and context is not None
    assert ApiErrorResponse.model_validate(result.json()).error.trace_id == context.trace_id
    assert result.headers["cache-control"] == "private, no-store"


def test_real_mcp_admission_charges_all_buckets_before_work(
    api_app: FastAPI, api_services: ApiServices, monkeypatch: pytest.MonkeyPatch
) -> None:
    effects: list[bool] = []

    async def forbidden(question: str, principal: Principal) -> Answer:
        effects.append(True)
        raise AssertionError("Tool work must not run after admission denial.")

    with TestClient(api_app, client=("127.0.0.1", 50000)) as connection:
        token = login(connection)
        auth = headers(token)
        for _ in range(10):
            assert (
                connection.post(
                    "/api/v1/chat", json={"question": "missing"}, headers=auth
                ).status_code
                == 200
            )
        monkeypatch.setattr(api_services.answers, "answer_question", forbidden)
        payload = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {"name": "campus_ask", "arguments": {"question": "missing"}},
        }
        routing = {"MCP-Protocol-Version": "2025-11-25", "Mcp-Method": "tools/call"}
        mismatched = connection.post(
            "/mcp",
            json=payload,
            headers={**auth, **routing, "Mcp-Name": "attendance_calculate"},
        )
        assert mismatched.status_code == 400 and not effects
        assert stored(api_services, Bucket("chat_ip", "127.0.0.1")) == 10
        denied = connection.post(
            "/mcp", json=payload, headers={**auth, **routing, "Mcp-Name": "campus_ask"}
        )
        assert denied.status_code == 429 and not effects
        assert stored(api_services, Bucket("request_ip", "127.0.0.1")) == 12
        assert stored(api_services, Bucket("chat_ip", "127.0.0.1")) == 11
        assert connection.post("/mcp", json={}).status_code == 401


def test_real_telegram_admission_charges_verified_sender_before_queue(
    api_services: ApiServices,
) -> None:
    from pydantic import SecretStr

    from unipulse.api.telegram import TelegramDispatcher

    secret = "test_webhook_" + "x" * 40
    api_services.settings = api_services.settings.model_copy(
        update={
            "telegram_bot_token": SecretStr("123456:test_token"),
            "telegram_webhook_secret": SecretStr(secret),
        }
    )
    app = create_app(
        api_services.settings,
        services_factory=lambda _: api_services,
        telegram_factory=lambda services: TelegramDispatcher(services, background=False),
    )
    with TestClient(app, client=("127.0.0.1", 50000)) as connection:
        for index in range(11):
            response = connection.post(
                "/webhooks/telegram",
                json={
                    "update_id": index,
                    "message": {
                        "chat": {"id": 42, "type": "private"},
                        "from": {"id": 42, "is_bot": False},
                        "text": "missing",
                    },
                },
                headers={"X-Telegram-Bot-Api-Secret-Token": secret},
            )
            assert response.status_code == (200 if index < 10 else 429)
        with api_services.database.connect() as database:
            assert database.execute("SELECT count(*) FROM telegram_updates").fetchone()[0] == 10
            assert database.execute("SELECT count(*) FROM telegram_outbox").fetchone()[0] == 10
            assert (
                database.execute("SELECT count(*) FROM spans WHERE name='rag.answer'").fetchone()[0]
                == 0
            )
        assert stored(api_services, Bucket("request_ip", "127.0.0.1")) == 11


@pytest.mark.asyncio
async def test_mapped_ipv4_and_ordinary_ipv4_share_proxy_budget(api_services: ApiServices) -> None:
    config = api_services.settings.model_copy(update={"trusted_proxy_cidrs": ("10.0.0.0/24",)})
    app = create_app(config, services_factory=lambda _: api_services)
    async with app.router.lifespan_context(app):
        for value in (b"192.0.2.1", b"::ffff:192.0.2.1"):
            response = await raw_request(
                app,
                chunks=[b""],
                raw_headers=[(b"host", b"testserver"), (b"x-forwarded-for", value)],
                path="/health/live",
                method="GET",
                peer="10.0.0.2",
            )
            assert response.status == 200
    assert stored(api_services, Bucket("health_ip", "192.0.2.1")) == 2


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "extra",
    [
        [(b"forwarded", b"for=192.0.2.1")],
        [(b"x-forwarded-for", b"192.0.2.1"), (b"x-forwarded-for", b"192.0.2.2")],
        [(b"x-forwarded-for", b"192.0.2.1"), (b"x-forwarded-host", b"evil.example")],
        [(b"x-forwarded-for", b"192.0.2.1"), (b"x-forwarded-proto", b"ftp")],
    ],
)
async def test_proxy_format_conflicts_rejected(
    api_services: ApiServices, extra: list[tuple[bytes, bytes]]
) -> None:
    app = create_app(
        api_services.settings.model_copy(update={"trusted_proxy_cidrs": ("10.0.0.0/24",)}),
        services_factory=lambda _: api_services,
    )
    async with app.router.lifespan_context(app):
        response = await raw_request(
            app,
            chunks=[b""],
            raw_headers=[(b"host", b"testserver"), *extra],
            path="/health/live",
            method="GET",
            peer="10.0.0.2",
        )
    assert response.status == 400


def test_actual_cors_request_rejects_unapproved_custom_headers(client: TestClient) -> None:
    response = client.post(
        "/api/v1/auth/student", json=COHORT, headers={"Origin": ORIGIN, "X-Role": "faculty"}
    )
    assert response.status_code == 403


def test_provider_child_trace_is_forwarded_without_payload_attributes(
    client: TestClient, api_services: ApiServices, tmp_path: Path
) -> None:
    observed: list[str | None] = []

    class ProviderFixture(InvalidCandidate):
        async def generate(
            self, request: GenerationRequest, *, traceparent: str | None = None
        ) -> GenerationResult:
            observed.append(traceparent)
            return await super().generate(request, traceparent=traceparent)

    ingest_pdf(api_services, tmp_path)
    live = api_services.settings.model_copy(
        update={"llm_mode": "live", "allow_remote_ai": True, "free_tier_confirmed": True}
    )
    chain = ProviderChain(live, groq=ProviderFixture(), telemetry=api_services.telemetry)
    api_services.answers = AnswerService(
        live,
        api_services.database,
        api_services.embeddings,
        local=api_services.local,
        providers=chain,
        telemetry=api_services.telemetry,
    )
    response = client.post(
        "/api/v1/chat",
        json={"question": "target"},
        headers={**headers(login(client)), "traceparent": PARENT},
    )
    assert response.status_code == 200 and len(observed) == 1
    provider = parse_traceparent(observed[0])
    assert provider is not None and provider.trace_id == "a" * 32
    with api_services.database.connect() as connection:
        records = connection.execute(
            "SELECT name,span_id,parent_span_id FROM spans WHERE trace_id=?", (provider.trace_id,)
        ).fetchall()
    rag = next(row for row in records if row["name"] == "rag.answer")
    generating = next(row for row in records if row["name"] == "rag.groq.generate")
    assert (
        generating["span_id"] == provider.span_id and generating["parent_span_id"] == rag["span_id"]
    )


def test_limiter_clock_failure_is_503_and_does_not_issue_token(
    client: TestClient, api_services: ApiServices
) -> None:
    api_services.limiter.clock = lambda: datetime(2026, 1, 1)
    result = client.post("/api/v1/auth/student", json=COHORT)
    assert result.status_code == 503
    with api_services.database.connect() as connection:
        assert connection.execute("SELECT count(*) FROM auth_sessions").fetchone()[0] == 0
    assert client.get("/health/live").status_code == 200
    ready = client.get("/health/ready")
    assert ready.status_code == 503
    assert ApiErrorResponse.model_validate(ready.json()).error.code == "limiter_unavailable"


@pytest.mark.asyncio
async def test_cancelled_http_request_resets_trace_context_and_records_failure(
    api_app: FastAPI, api_services: ApiServices, monkeypatch: pytest.MonkeyPatch
) -> None:
    entered = asyncio.Event()
    wait = asyncio.Event()

    async def pending(question: str, principal: Principal) -> Answer:
        assert api_services.telemetry.current is not None
        entered.set()
        await wait.wait()
        raise AssertionError("Synthetic pending request should be cancelled.")

    monkeypatch.setattr(api_services.answers, "answer_question", pending)
    async with api_app.router.lifespan_context(api_app):
        issued = await raw_request(
            api_app,
            chunks=[json.dumps(COHORT).encode()],
            raw_headers=[(b"host", b"testserver"), (b"content-type", b"application/json")],
        )
        token = ApiTokenResponse.model_validate_json(issued.body)
        operation = asyncio.create_task(
            raw_request(
                api_app,
                path="/api/v1/chat",
                chunks=[b'{"question":"pending"}'],
                raw_headers=[
                    (b"host", b"testserver"),
                    (b"content-type", b"application/json"),
                    (b"authorization", ("Bearer " + token.access_token).encode()),
                    (b"traceparent", PARENT.encode()),
                ],
            )
        )
        async with asyncio.timeout(3):
            await entered.wait()
        operation.cancel()
        with pytest.raises(asyncio.CancelledError):
            await operation
        assert api_services.telemetry.current is None
        fresh = await raw_request(
            api_app,
            path="/health/live",
            method="GET",
            chunks=[b""],
            raw_headers=[(b"host", b"testserver")],
        )
        next_context = parse_traceparent(fresh.headers["traceparent"])
        assert next_context is not None and next_context.trace_id != "a" * 32
    with api_services.database.connect() as connection:
        failed = connection.execute(
            "SELECT status,parent_span_id FROM spans WHERE trace_id=? AND name='http.request'",
            ("a" * 32,),
        ).fetchone()
        assert tuple(failed) == ("error", "b" * 16)


@pytest.mark.asyncio
async def test_preflight_streamed_body_limit_cannot_be_bypassed(api_app: FastAPI) -> None:
    async with api_app.router.lifespan_context(api_app):
        result = await raw_request(
            api_app,
            method="OPTIONS",
            path="/api/v1/chat",
            chunks=[b" " * 32000, b" " * (HTTP_BODY_MAX_BYTES - 32000 + 1)],
            raw_headers=[
                (b"host", b"testserver"),
                (b"origin", ORIGIN.encode()),
                (b"access-control-request-method", b"POST"),
                (b"content-type", b"application/json"),
                (b"transfer-encoding", b"chunked"),
            ],
        )
    assert result.status == 413


@pytest.mark.asyncio
async def test_http_entry_without_header_does_not_inherit_ambient_service_span(
    api_app: FastAPI, api_services: ApiServices
) -> None:
    async with api_app.router.lifespan_context(api_app):
        async with api_services.telemetry.astart_span("synthetic.outer") as outer:
            response = await raw_request(
                api_app,
                path="/health/live",
                method="GET",
                chunks=[b""],
                raw_headers=[(b"host", b"testserver")],
            )
            context = parse_traceparent(response.headers["traceparent"])
            assert context is not None and context.trace_id != outer.trace_id
            assert api_services.telemetry.current == outer
    assert api_services.telemetry.current is None


@pytest.mark.parametrize("media", ["text/plain", "application/json; charset=iso-8859-1"])
def test_explicit_unsupported_media_rejected_even_with_empty_body(
    client: TestClient, media: str
) -> None:
    response = client.post("/api/v1/auth/student", content=b"", headers={"Content-Type": media})
    assert response.status_code == 415


@pytest.mark.asyncio
@pytest.mark.parametrize("peer", ["10.0.0.2", "::ffff:10.0.0.2"])
async def test_mapped_proxy_cidr_and_peer_spellings_have_identical_trust(
    api_services: ApiServices, peer: str
) -> None:
    config = Settings(
        app_env="test",
        jwt_secret=api_services.settings.jwt_secret,
        trusted_proxy_cidrs=("::ffff:10.0.0.0/120",),
        telemetry_backend="local",
    )
    assert config.trusted_proxy_cidrs == ("10.0.0.0/24",)
    app = create_app(config, services_factory=lambda _: api_services)
    async with app.router.lifespan_context(app):
        response = await raw_request(
            app,
            path="/health/live",
            method="GET",
            chunks=[b""],
            peer=peer,
            raw_headers=[(b"host", b"testserver"), (b"x-forwarded-for", b"198.51.100.7")],
        )
        assert response.status == 200
    assert stored(api_services, Bucket("health_ip", "198.51.100.7")) == 1
    assert stored(api_services, Bucket("health_ip", "10.0.0.2")) == 0


def test_mapped_public_proxy_network_is_not_classified_as_private(
    api_services: ApiServices,
) -> None:
    with pytest.raises(ConfigurationError):
        Settings(
            app_env="test",
            jwt_secret=api_services.settings.jwt_secret,
            trusted_proxy_cidrs=("::ffff:8.8.8.0/120",),
        )
