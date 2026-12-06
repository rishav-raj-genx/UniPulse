import asyncio
import hashlib
import json
import sqlite3
import subprocess
import sys
import threading
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path
from typing import Literal
from uuid import uuid4

import jwt
import pytest
from conftest import FixedEmbeddings
from fastapi import FastAPI
from httpx2 import Response as ClientResponse
from icalendar import Calendar
from pydantic import SecretStr, TypeAdapter
from reportlab.pdfgen.canvas import Canvas
from starlette.testclient import TestClient

from unipulse.api import create_app
from unipulse.api.dependencies import ApiServices
from unipulse.attendance import calculate_attendance
from unipulse.auth import verify_token
from unipulse.config import Settings
from unipulse.db import SCHEMA_VERSION, Database, DatabaseBusyError
from unipulse.models import (
    ApiErrorResponse,
    ApiTokenResponse,
    AttendanceInput,
    AttendanceRecord,
    AttendanceResult,
    AttendanceView,
    Capabilities,
    Conflict,
    DocumentPage,
    Event,
    Occurrence,
    Principal,
    PublicPrincipal,
    Readiness,
    Role,
)
from unipulse.rag.citations import ABSTENTION
from unipulse.rag.contracts import Answer, GenerationRequest, GenerationResult, ModelCapability
from unipulse.rag.ingest import ManifestEntry
from unipulse.rag.providers import ProviderChain
from unipulse.rag.service import AnswerService, AnswerUnavailable

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def api_client(api_app: FastAPI) -> Iterator[TestClient]:
    with TestClient(api_app, raise_server_exceptions=False, client=("127.0.0.1", 50000)) as client:
        yield client


WINDOW = {"from": "2026-12-07", "to": "2026-12-09"}
COHORT = {"branch": "CSE_AIML", "semester": 3}


def login(
    client: TestClient, role: Role = "student", passcode: SecretStr | None = None
) -> ApiTokenResponse:
    payload: dict[str, object] = dict(COHORT)
    if passcode is not None:
        payload["passcode"] = passcode.get_secret_value()
    result = client.post(f"/api/v1/auth/{role}", json=payload)
    assert result.status_code == 200
    assert result.headers["cache-control"] == "private, no-store"
    return ApiTokenResponse.model_validate(result.json())


def headers(token: ApiTokenResponse) -> dict[str, str]:
    return {"Authorization": "Bearer " + token.access_token}


def assert_error(response: ClientResponse, status: int) -> ApiErrorResponse:
    assert response.status_code == status
    assert response.headers["cache-control"] == "private, no-store"
    result = ApiErrorResponse.model_validate(response.json())
    assert len(result.error.trace_id) == 32
    if status == 401:
        assert response.headers["www-authenticate"] == "Bearer"
    return result


def event_payload(**updates: object) -> dict[str, object]:
    return {
        "kind": "exam",
        "title": "Synthetic: exam",
        "provenance": "synthetic",
        "starts_at": "2026-12-07T10:00:00+05:30",
        "ends_at": "2026-12-07T11:00:00+05:30",
        **updates,
    }


def ingest_pdf(
    services: ApiServices,
    folder: Path,
    *,
    roles: tuple[Role, ...] = ("student", "cr", "faculty"),
    doc_id: str = "SYNTHETIC",
    cover: bool = True,
) -> tuple[ManifestEntry, bytes]:
    path = folder / f"{doc_id}.pdf"
    canvas = Canvas(str(path))
    if cover:
        canvas.drawString(40, 700, "Synthetic: source cover.")
        canvas.showPage()
    canvas.drawString(40, 700, "Synthetic: the laboratory target is 75%.")
    canvas.save()
    entry = ManifestEntry(
        doc_id=doc_id,
        path=path.name,
        title="Synthetic: REST fixture",
        branch="CSE_AIML",
        semester=3,
        allowed_roles=roles,
        provenance="synthetic",
    )
    asyncio.run(services.ingest.ingest(entry, input_root=folder))
    return entry, path.read_bytes()


@pytest.mark.parametrize("role", ["student", "cr", "faculty"])
def test_auth_me_logout_and_server_roles(
    api_client: TestClient, api_services: ApiServices, staff_passcode: SecretStr, role: Role
) -> None:
    token = login(api_client, role, staff_passcode if role != "student" else None)
    result = api_client.get("/api/v1/auth/me", headers=headers(token))
    public = PublicPrincipal.model_validate(result.json())
    assert public.role == role and public.subject == token.principal.subject
    assert b'"jti"' not in result.content and b'"passcode"' not in result.content
    logged_out = api_client.post("/api/v1/auth/logout", headers=headers(token))
    assert logged_out.status_code == 204 and not logged_out.content
    assert_error(api_client.get("/api/v1/auth/me", headers=headers(token)), 401)
    with api_services.database.connect() as connection:
        assert (
            connection.execute(
                "SELECT count(*) FROM auth_sessions WHERE revoked_at IS NOT NULL"
            ).fetchone()[0]
            == 1
        )


@pytest.mark.parametrize("role", ["cr", "faculty"])
def test_bad_and_disabled_staff_login(
    api_client: TestClient, api_services: ApiServices, role: Role
) -> None:
    assert_error(
        api_client.post(
            f"/api/v1/auth/{role}", json={**COHORT, "passcode": "wrong-but-long-passcode"}
        ),
        401,
    )
    api_services.settings = api_services.settings.model_copy(
        update={f"{role}_passcode_hash": SecretStr("")}
    )
    assert_error(
        api_client.post(
            f"/api/v1/auth/{role}", json={**COHORT, "passcode": "wrong-but-long-passcode"}
        ),
        503,
    )
    with api_services.database.connect() as connection:
        assert connection.execute("SELECT count(*) FROM auth_sessions").fetchone()[0] == 0


@pytest.mark.parametrize(
    "changes",
    [
        {"role": "faculty"},
        {"owner": "forged"},
        {"semester": True},
        {"semester": 3.0},
        {"semester": 9},
    ],
)
def test_auth_payload_is_closed(api_client: TestClient, changes: dict[str, object]) -> None:
    assert_error(api_client.post("/api/v1/auth/student", json=COHORT | changes), 422)


def test_other_valid_issuer_cohort_denied(api_client: TestClient) -> None:
    assert_error(
        api_client.post("/api/v1/auth/student", json={"branch": "CSE_AIML", "semester": 4}), 422
    )


@pytest.mark.parametrize(
    "method,path,body",
    [
        ("GET", "/api/v1/auth/me", None),
        ("POST", "/api/v1/auth/logout", None),
        ("GET", "/api/v1/capabilities", None),
        ("GET", "/api/v1/attendance", None),
        (
            "PUT",
            "/api/v1/attendance/MATH",
            {"classes_held": 0, "classes_attended": 0, "expected_version": 0},
        ),
        ("POST", "/api/v1/attendance/calculate", {"classes_held": 0, "classes_attended": 0}),
        ("GET", "/api/v1/schedule?from=2026-12-07&to=2026-12-08", None),
        ("POST", "/api/v1/schedule", event_payload()),
        ("PATCH", f"/api/v1/schedule/{uuid4()}", {"expected_version": 1}),
        ("DELETE", f"/api/v1/schedule/{uuid4()}?expected_version=1", None),
        ("GET", "/api/v1/conflicts?from=2026-12-07&to=2026-12-08", None),
        ("GET", "/api/v1/calendar.ics?from=2026-12-07&to=2026-12-08", None),
        ("POST", "/api/v1/chat", {"question": "target"}),
        ("GET", "/api/v1/documents/SYNTHETIC/pages/1", None),
        ("GET", "/api/v1/documents/SYNTHETIC/file", None),
    ],
)
def test_all_business_routes_require_verified_bearer(
    api_client: TestClient, method: str, path: str, body: dict[str, object] | None
) -> None:
    assert_error(
        api_client.request(
            method, path, json=body, headers={"X-Role": "faculty", "X-Owner": str(uuid4())}
        ),
        401,
    )


@pytest.mark.parametrize("attack", ["tampered", "unsigned", "role", "expired"])
def test_forged_or_expired_tokens_denied(
    api_client: TestClient, api_services: ApiServices, attack: str
) -> None:
    token = login(api_client)
    secret = api_services.settings.jwt_secret.get_secret_value()
    if attack == "tampered":
        parts = token.access_token.split(".")
        parts[2] = ("A" if parts[2][0] != "A" else "B") + parts[2][1:]
        encoded = ".".join(parts)
    else:
        payload: dict[str, object] = jwt.decode(
            token.access_token,
            secret,
            algorithms=["HS256"],
            audience=api_services.settings.jwt_audience,
        )
        if attack == "role":
            payload["role"] = "faculty"
        if attack == "expired":
            payload["exp"] = int(
                (api_services.database.clock() - timedelta(seconds=60)).timestamp()
            )
        encoded = jwt.encode(
            payload,
            "" if attack == "unsigned" else secret,
            algorithm="none" if attack == "unsigned" else "HS256",
        )
    assert_error(
        api_client.get("/api/v1/auth/me", headers={"Authorization": "Bearer " + encoded}), 401
    )


def test_owner_storage_restart_and_optimistic_versions(
    api_client: TestClient, api_services: ApiServices, embeddings: FixedEmbeddings
) -> None:
    first, second = login(api_client), login(api_client)
    payload = {
        "classes_held": 40,
        "classes_attended": 29,
        "min_required_pct": 75,
        "expected_version": 0,
    }
    saved = api_client.put("/api/v1/attendance/MATH", json=payload, headers=headers(first))
    assert saved.status_code == 200
    row = AttendanceView.model_validate(saved.json())
    assert row.version == 1 and row.calculation.recovery_classes == 4
    assert_error(
        api_client.put("/api/v1/attendance/MATH", json=payload, headers=headers(first)), 409
    )
    assert api_client.get("/api/v1/attendance", headers=headers(second)).json() == []
    payload.update(expected_version=1, classes_attended=30)
    changed = api_client.put("/api/v1/attendance/MATH", json=payload, headers=headers(first))
    assert AttendanceView.model_validate(changed.json()).version == 2
    replacement = ApiServices(
        api_services.settings,
        database=Database(api_services.database.path, clock=api_services.database.clock),
        embeddings=embeddings,
    )
    with TestClient(
        create_app(replacement.settings, services_factory=lambda _: replacement),
        client=("127.0.0.1", 50001),
    ) as restarted:
        rows = TypeAdapter(list[AttendanceView]).validate_python(
            restarted.get("/api/v1/attendance", headers=headers(first)).json()
        )
        assert len(rows) == 1 and rows[0].version == 2 and rows[0].classes_attended == 30
        assert restarted.get("/api/v1/attendance", headers=headers(second)).json() == []
    assert replacement.closed
    with api_services.database.connect() as connection:
        assert connection.execute("SELECT subject FROM attendance").fetchone()[0] == str(
            first.principal.subject
        )


@pytest.mark.parametrize(
    "held,attended,target",
    [(40, 29, 75), (40, 30, 75), (40, 32, 75), (10, 0, 75), (0, 0, 75), (1, 0, 99.9)],
)
def test_calculator_is_shared_and_does_not_persist(
    api_client: TestClient, api_services: ApiServices, held: int, attended: int, target: float
) -> None:
    token = login(api_client)
    payload = AttendanceInput(classes_held=held, classes_attended=attended, min_required_pct=target)
    response = api_client.post(
        "/api/v1/attendance/calculate", json=payload.model_dump(mode="json"), headers=headers(token)
    )
    assert AttendanceResult.model_validate(response.json()) == calculate_attendance(payload)
    with api_services.database.connect() as connection:
        assert connection.execute("SELECT count(*) FROM attendance").fetchone()[0] == 0


@pytest.mark.parametrize(
    "extra",
    [
        {"role": "faculty"},
        {"owner": str(uuid4())},
        {"subject": str(uuid4())},
        {"filter": "true"},
        {"expected_version": True},
        {"classes_held": 1.5},
    ],
)
def test_attendance_rejects_owner_role_and_non_strict_inputs(
    api_client: TestClient, extra: dict[str, object]
) -> None:
    token = login(api_client)
    payload = {"classes_held": 40, "classes_attended": 29, "expected_version": 0} | extra
    assert_error(
        api_client.put("/api/v1/attendance/MATH", json=payload, headers=headers(token)), 422
    )


def test_event_crud_roles_versions_and_visibility(
    api_client: TestClient, staff_passcode: SecretStr
) -> None:
    student = login(api_client)
    faculty = login(api_client, "faculty", staff_passcode)
    cr = login(api_client, "cr", staff_passcode)
    assert_error(
        api_client.post("/api/v1/schedule", json=event_payload(), headers=headers(student)), 403
    )
    created = api_client.post("/api/v1/schedule", json=event_payload(), headers=headers(cr))
    assert created.status_code == 201
    event = Event.model_validate(created.json())
    assert set(event.allowed_roles) == {"student", "cr", "faculty"}
    path = f"/api/v1/schedule/{event.event_id}"
    assert_error(
        api_client.patch(
            path, json={"expected_version": 1, "allowed_roles": ["cr"]}, headers=headers(cr)
        ),
        403,
    )
    assert_error(
        api_client.patch(
            path, json={"expected_version": 1, "role": "faculty"}, headers=headers(faculty)
        ),
        422,
    )
    updated = api_client.patch(
        path,
        json={
            "expected_version": 1,
            "title": "Synthetic: revised",
            "allowed_roles": ["faculty", "cr"],
        },
        headers=headers(faculty),
    )
    assert updated.status_code == 200 and Event.model_validate(updated.json()).version == 2
    assert api_client.get("/api/v1/schedule", params=WINDOW, headers=headers(student)).json() == []
    assert_error(
        api_client.patch(
            path, json={"expected_version": 1, "title": "stale"}, headers=headers(faculty)
        ),
        409,
    )
    assert_error(
        api_client.delete(path, params={"expected_version": 2}, headers=headers(student)), 403
    )
    assert_error(
        api_client.delete(path, params={"expected_version": 1}, headers=headers(faculty)), 409
    )
    deleted = api_client.delete(path, params={"expected_version": 2}, headers=headers(faculty))
    assert deleted.status_code == 204 and not deleted.content
    assert_error(
        api_client.delete(path, params={"expected_version": 2}, headers=headers(faculty)), 404
    )


@pytest.mark.parametrize(
    "extra",
    [
        {"owner": str(uuid4())},
        {"role": "faculty"},
        {"branch": "CSE_AIML"},
        {"semester": 3},
        {"event_id": str(uuid4())},
        {"version": 1},
        {"filter": "true"},
    ],
)
def test_event_payload_cannot_choose_server_fields(
    api_client: TestClient, staff_passcode: SecretStr, extra: dict[str, object]
) -> None:
    token = login(api_client, "faculty", staff_passcode)
    assert_error(
        api_client.post("/api/v1/schedule", json=event_payload(**extra), headers=headers(token)),
        422,
    )


def test_conflicts_and_calendar_share_acl_and_actual_ics(
    api_client: TestClient, staff_passcode: SecretStr
) -> None:
    faculty = login(api_client, "faculty", staff_passcode)
    student = login(api_client)
    hidden = api_client.post(
        "/api/v1/schedule",
        json=event_payload(title="Synthetic: HIDDEN_CANARY", allowed_roles=["faculty"]),
        headers=headers(faculty),
    )
    visible = api_client.post(
        "/api/v1/schedule",
        json=event_payload(kind="lab", title="Synthetic: visible lab"),
        headers=headers(faculty),
    )
    assert hidden.status_code == visible.status_code == 201
    for token, expected_events, expected_conflicts in [(student, 1, 0), (faculty, 2, 1)]:
        schedule = api_client.get("/api/v1/schedule", params=WINDOW, headers=headers(token))
        assert (
            len(TypeAdapter(list[Occurrence]).validate_python(schedule.json())) == expected_events
        )
        conflicts = api_client.get("/api/v1/conflicts", params=WINDOW, headers=headers(token))
        assert (
            len(TypeAdapter(list[Conflict]).validate_python(conflicts.json())) == expected_conflicts
        )
        exported = api_client.get("/api/v1/calendar.ics", params=WINDOW, headers=headers(token))
        assert exported.status_code == 200
        assert exported.headers["content-type"] == "text/calendar; charset=utf-8"
        assert exported.headers["content-disposition"] == 'attachment; filename="unipulse.ics"'
        assert exported.headers["cache-control"] == "private, no-store"
        parsed = Calendar.from_ical(exported.content)
        events = parsed.walk("VEVENT")
        assert len(events) == expected_events
        assert all(event.decoded("DTSTART").hour == 4 for event in events)
        if token is student:
            assert b"HIDDEN_CANARY" not in schedule.content + conflicts.content + exported.content


@pytest.mark.parametrize("route", ["schedule", "conflicts", "calendar.ics"])
@pytest.mark.parametrize(
    "params",
    [
        {"from": "2026-12-09", "to": "2026-12-07"},
        {"from": "2026-01-01", "to": "2028-01-01"},
        {"from": "2026-12-07T00:00:00Z", "to": "2026-12-08"},
        {**WINDOW, "role": "faculty"},
        {**WINDOW, "filter": "true"},
    ],
)
def test_schedule_windows_and_query_extras_are_closed(
    api_client: TestClient, route: str, params: dict[str, str]
) -> None:
    assert_error(
        api_client.get(f"/api/v1/{route}", params=params, headers=headers(login(api_client))), 422
    )


def test_actual_pdf_page_bytes_and_hidden_role_no_hierarchy(
    api_client: TestClient, api_services: ApiServices, staff_passcode: SecretStr, tmp_path: Path
) -> None:
    entry, content = ingest_pdf(api_services, tmp_path, roles=("student",))
    student, faculty = login(api_client), login(api_client, "faculty", staff_passcode)
    page = api_client.get(f"/api/v1/documents/{entry.doc_id}/pages/2", headers=headers(student))
    value = DocumentPage.model_validate(page.json())
    assert value.page == 2 and "75%" in value.text and value.provenance == "synthetic"
    assert value.document_version == 1 and value.source_url is None
    assert str(tmp_path) not in page.text and value.pdf_endpoint.endswith("/SYNTHETIC/file")
    file = api_client.get(value.pdf_endpoint, headers=headers(student))
    assert file.status_code == 200 and file.content == content and file.content.startswith(b"%PDF")
    assert file.headers["content-type"] == "application/pdf"
    assert file.headers["cache-control"] == "private, no-store"
    for path in [value.pdf_endpoint, f"/api/v1/documents/{entry.doc_id}/pages/2"]:
        assert_error(api_client.get(path, headers=headers(faculty)), 404)
    assert_error(
        api_client.get(f"/api/v1/documents/{entry.doc_id}/pages/3", headers=headers(student)), 404
    )
    assert_error(
        api_client.get(f"/api/v1/documents/{entry.doc_id}/pages/0", headers=headers(student)), 422
    )
    with api_services.database.connect() as connection:
        connection.execute(
            "UPDATE documents SET content_path='../escape.pdf' WHERE doc_id=?", (entry.doc_id,)
        )
    assert_error(api_client.get(value.pdf_endpoint, headers=headers(student)), 503)


def test_source_scope_creation_and_live_acl_rechecks(
    api_client: TestClient, api_services: ApiServices, staff_passcode: SecretStr, tmp_path: Path
) -> None:
    entry, _ = ingest_pdf(api_services, tmp_path)
    student, faculty = login(api_client), login(api_client, "faculty", staff_passcode)
    created = api_client.post(
        "/api/v1/schedule",
        json=event_payload(source_doc_id=entry.doc_id, source_page=2),
        headers=headers(faculty),
    )
    assert created.status_code == 201
    assert (
        len(api_client.get("/api/v1/schedule", params=WINDOW, headers=headers(student)).json()) == 1
    )
    narrowed = entry.model_copy(update={"allowed_roles": ("faculty",)})
    asyncio.run(api_services.ingest.ingest(narrowed, input_root=tmp_path))
    for route in ["schedule", "conflicts"]:
        assert (
            api_client.get(f"/api/v1/{route}", params=WINDOW, headers=headers(student)).json() == []
        )
    calendar = api_client.get("/api/v1/calendar.ics", params=WINDOW, headers=headers(student))
    assert not Calendar.from_ical(calendar.content).walk("VEVENT")
    assert_error(
        api_client.get(f"/api/v1/documents/{entry.doc_id}/pages/2", headers=headers(student)), 404
    )
    assert_error(
        api_client.post(
            "/api/v1/schedule",
            json=event_payload(source_doc_id=entry.doc_id, source_page=2),
            headers=headers(faculty),
        ),
        403,
    )
    assert_error(
        api_client.post(
            "/api/v1/schedule",
            json=event_payload(source_doc_id="ABSENT", source_page=1),
            headers=headers(faculty),
        ),
        404,
    )


def test_shared_rag_cache_and_no_evidence(
    api_client: TestClient, api_services: ApiServices, tmp_path: Path
) -> None:
    token = login(api_client)
    empty = api_client.post("/api/v1/chat", json={"question": "target"}, headers=headers(token))
    assert Answer.model_validate(empty.json()).text == ABSTENTION
    ingest_pdf(api_services, tmp_path)
    first = api_client.post(
        "/api/v1/chat", json={"question": "laboratory target"}, headers=headers(token)
    )
    result = Answer.model_validate(first.json())
    assert result.mode == "extractive" and not result.cache_hit and "75%" in result.text
    principal = verify_token(
        SecretStr(token.access_token),
        settings=api_services.settings,
        sessions=api_services.sessions,
    )
    direct = asyncio.run(api_services.answers.answer_question("laboratory target", principal))
    assert direct.cache_hit and direct.text == result.text and direct.citations == result.citations
    assert result.trace_id != direct.trace_id
    assert all(citation.document_version == 1 for citation in result.citations)


class InvalidCandidate:
    name: Literal["groq"] = "groq"
    enabled = True

    def __init__(self) -> None:
        self.calls = 0

    async def list_models(self) -> tuple[ModelCapability, ...]:
        return (await self.check_capability(),)

    async def check_capability(self) -> ModelCapability:
        return ModelCapability(
            provider="groq", model="audit-double", operations=("generateContent",), version="1"
        )

    async def generate(
        self, request: GenerationRequest, *, traceparent: str | None = None
    ) -> GenerationResult:
        self.calls += 1
        return GenerationResult(text="The target is 99%.", provider="groq", model="audit-double")


def test_http_bad_citation_falls_back_without_cache(
    api_client: TestClient, api_services: ApiServices, tmp_path: Path
) -> None:
    ingest_pdf(api_services, tmp_path)
    config = api_services.settings.model_copy(
        update={"llm_mode": "live", "allow_remote_ai": True, "free_tier_confirmed": True}
    )
    candidate = InvalidCandidate()
    api_services.answers = AnswerService(
        config,
        api_services.database,
        api_services.embeddings,
        local=api_services.local,
        providers=ProviderChain(config, groq=candidate),
    )
    response = api_client.post(
        "/api/v1/chat", json={"question": "target"}, headers=headers(login(api_client))
    )
    answer = Answer.model_validate(response.json())
    assert candidate.calls == 1 and answer.mode == "extractive" and "99%" not in answer.text
    assert answer.degraded_reason == "PROVIDER_INVALID_RESPONSE"
    with api_services.database.connect() as connection:
        assert connection.execute("SELECT count(*) FROM response_cache").fetchone()[0] == 0


@pytest.mark.parametrize(
    "payload",
    [
        {"question": "target", "role": "faculty"},
        {"question": "target", "provider": "groq"},
        {"question": "target", "filter": "true"},
        {"question": " "},
        {"question": "x" * 501},
    ],
)
def test_chat_rejects_overrides_and_bounds(
    api_client: TestClient, payload: dict[str, object]
) -> None:
    assert_error(
        api_client.post("/api/v1/chat", json=payload, headers=headers(login(api_client))), 422
    )


def test_health_and_capabilities_are_local_and_sanitized(
    api_client: TestClient, api_services: ApiServices, embeddings: FixedEmbeddings
) -> None:
    assert api_client.get("/health/live").json() == {"status": "ok"}
    ready = api_client.get("/health/ready")
    assert ready.status_code == 200 and Readiness.model_validate(ready.json()).database_ready
    token = login(api_client)
    capabilities = Capabilities.model_validate(
        api_client.get("/api/v1/capabilities", headers=headers(token)).json()
    )
    assert capabilities.protocols == ("rest-v1",) and not capabilities.remote_capability_verified
    embeddings.unavailable = True
    unavailable = api_client.get("/health/ready")
    assert unavailable.status_code == 503
    value = Readiness.model_validate(unavailable.json())
    assert value.database_ready and not value.local_model_ready
    assert api_client.get("/health/live").status_code == 200
    assert str(api_services.settings.model_cache_dir) not in unavailable.text
    with sqlite3.connect(api_services.database.path) as connection:
        connection.execute(f"PRAGMA user_version={SCHEMA_VERSION + 1}")
    broken = api_client.get("/health/ready")
    assert assert_error(broken, 503).error.code == "limiter_unavailable"
    assert_error(api_client.get("/api/v1/attendance", headers=headers(token)), 503)


def test_malformed_json_and_no_validation_secret_echo(api_client: TestClient) -> None:
    malformed = api_client.post(
        "/api/v1/auth/student", content=b'{"branch":', headers={"Content-Type": "application/json"}
    )
    assert_error(malformed, 400)
    canary = "BODY_SECRET_CANARY_DO_NOT_ECHO"
    response = api_client.post(
        "/api/v1/auth/faculty", json={**COHORT, "passcode": canary, "role": canary}
    )
    assert_error(response, 422)
    assert canary not in response.text and "input" not in response.json()
    assert_error(api_client.get("/absent"), 404)
    assert_error(api_client.get("/api/v1/auth/student"), 405)


def test_factory_and_import_are_lazy_and_shutdown_closes(
    api_services: ApiServices, tmp_path: Path
) -> None:
    config = api_services.settings.model_copy(update={"database_path": tmp_path / "lazy.sqlite3"})
    lazy = create_app(config)
    assert not config.database_path.exists()
    assert lazy.openapi() and not config.database_path.exists()
    resources: list[ApiServices] = []

    def factory(settings: Settings) -> ApiServices:
        result = ApiServices(settings, embeddings=FixedEmbeddings())
        resources.append(result)
        return result

    with TestClient(
        create_app(config, services_factory=factory), client=("127.0.0.1", 50000)
    ) as client:
        assert client.get("/health/ready").status_code == 200
        assert not resources[0].closed
    assert resources[0].closed


def test_startup_database_failure_keeps_liveness(api_services: ApiServices, tmp_path: Path) -> None:
    path = tmp_path / "future.sqlite3"
    with sqlite3.connect(path) as connection:
        connection.execute(f"PRAGMA user_version={SCHEMA_VERSION + 1}")
    config = api_services.settings.model_copy(update={"database_path": path})
    with TestClient(
        create_app(
            config,
            services_factory=lambda settings: ApiServices(settings, embeddings=FixedEmbeddings()),
        ),
        client=("127.0.0.1", 50000),
    ) as client:
        assert client.get("/health/live").status_code == 200
        result = client.get("/health/ready")
        assert assert_error(result, 503).error.code == "limiter_unavailable"


def test_concurrent_create_has_one_winner(api_client: TestClient) -> None:
    auth = headers(login(api_client))
    payload = {"classes_held": 10, "classes_attended": 5, "expected_version": 0}
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [
            pool.submit(api_client.put, "/api/v1/attendance/MATH", json=payload, headers=auth)
            for _ in range(2)
        ]
        assert sorted(future.result().status_code for future in futures) == [200, 409]


def test_openapi_attendance_defaults_conform_to_declared_type(api_app: FastAPI) -> None:
    from jsonschema import Draft202012Validator

    from unipulse.api.mcp import object_map

    schemas = object_map(object_map(api_app.openapi()["components"])["schemas"])
    for model in ("AttendanceInput", "AttendanceUpdate"):
        field = object_map(object_map(object_map(schemas[model])["properties"])["min_required_pct"])
        Draft202012Validator(field).validate(field["default"])


def test_openapi_matches_runtime_operations_and_is_deterministic(
    api_app: FastAPI, api_client: TestClient
) -> None:
    first = (ROOT / "docs/openapi.json").read_bytes()
    for _ in range(2):
        result = subprocess.run(
            [sys.executable, str(ROOT / "scripts/export_openapi.py"), "--check"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        assert result.returncode == 0, result.stderr
        assert hashlib.sha256(first).hexdigest() in result.stdout
    schema: dict[str, object] = api_app.openapi()
    exported: object = json.loads(first)
    assert exported == schema
    paths = schema["paths"]
    assert isinstance(paths, dict)
    operations = {
        (path, method.upper())
        for path, item in paths.items()
        for method in item
        if method in ("get", "post", "put", "patch", "delete")
    }
    assert len(operations) == 22
    for path, method in operations:
        concrete = path.replace("{course_id}", "MATH").replace("{event_id}", str(uuid4()))
        concrete = concrete.replace("{doc_id}", "SYNTHETIC").replace("{page}", "1")
        response = api_client.request(
            method,
            concrete,
            params=WINDOW,
            **({"json": {}} if method in ("POST", "PUT", "PATCH") else {}),
        )
        assert response.status_code in (200, 401, 422, 503), (path, method, response.status_code)
    assert ("/mcp", "POST") in operations
    assert ("/webhooks/telegram", "POST") in operations
    assert hashlib.sha256(first).hexdigest()


@pytest.mark.parametrize("value", ["1.0", "true", "1.5", "9223372036854775808"])
def test_versions_and_pages_reject_noninteger_query_values(
    api_client: TestClient, staff_passcode: SecretStr, value: str
) -> None:
    token = login(api_client, "faculty", staff_passcode)
    assert_error(
        api_client.delete(
            f"/api/v1/schedule/{uuid4()}",
            params={"expected_version": value},
            headers=headers(token),
        ),
        422,
    )
    assert_error(
        api_client.get(f"/api/v1/documents/SYNTHETIC/pages/{value}", headers=headers(token)), 422
    )


@pytest.mark.parametrize("field", ["role", "owner", "filter", "subject", "provider"])
def test_scope_query_overrides_rejected_on_owner_routes(api_client: TestClient, field: str) -> None:
    assert_error(
        api_client.get(
            "/api/v1/attendance", params={field: "forged"}, headers=headers(login(api_client))
        ),
        422,
    )


def test_blocking_repository_work_keeps_event_loop_live(
    api_client: TestClient, api_services: ApiServices, monkeypatch: pytest.MonkeyPatch
) -> None:
    entered, release = threading.Event(), threading.Event()
    original = api_services.attendance.list

    def blocked(principal: Principal) -> list[AttendanceRecord]:
        entered.set()
        if not release.wait(5):
            raise RuntimeError("Owned test work did not release.")
        return original(principal)

    monkeypatch.setattr(api_services.attendance, "list", blocked)
    auth = headers(login(api_client))
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(api_client.get, "/api/v1/attendance", headers=auth)
        try:
            assert entered.wait(3)
            assert api_client.get("/health/live").status_code == 200
            assert not future.done()
        finally:
            release.set()
        assert future.result(timeout=5).status_code == 200


@pytest.mark.asyncio
async def test_shutdown_drains_active_requests_before_closing(api_services: ApiServices) -> None:
    entered, release, closing = asyncio.Event(), asyncio.Event(), asyncio.Event()

    async def request() -> int:
        async with api_services.request_scope():
            entered.set()
            await release.wait()
            return await api_services.run(lambda: 7)

    async def close() -> None:
        closing.set()
        await api_services.close()

    worker = asyncio.create_task(request())
    await entered.wait()
    closer = asyncio.create_task(close())
    await closing.wait()
    assert api_services.closing and not api_services.closed and not closer.done()
    release.set()
    assert await worker == 7
    await closer
    assert api_services.closed


def test_storage_busy_and_unexpected_failures_are_sanitized(
    api_client: TestClient,
    api_services: ApiServices,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    token = login(api_client)

    def busy(principal: Principal) -> list[AttendanceRecord]:
        raise DatabaseBusyError()

    monkeypatch.setattr(api_services.attendance, "list", busy)
    assert_error(api_client.get("/api/v1/attendance", headers=headers(token)), 503)
    canary = "INTERNAL_EXCEPTION_SECRET_CANARY"

    async def broken(question: str, principal: Principal) -> Answer:
        raise RuntimeError(canary)

    monkeypatch.setattr(api_services.answers, "answer_question", broken)
    failure = api_client.post("/api/v1/chat", json={"question": "target"}, headers=headers(token))
    assert_error(failure, 500)
    assert canary not in failure.text and canary not in caplog.text


def test_rag_unavailability_maps_to_503(
    api_client: TestClient, api_services: ApiServices, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def unavailable(question: str, principal: Principal) -> Answer:
        raise AnswerUnavailable()

    monkeypatch.setattr(api_services.answers, "answer_question", unavailable)
    response = api_client.post(
        "/api/v1/chat", json={"question": "target"}, headers=headers(login(api_client))
    )
    assert assert_error(response, 503).error.code == "PROVIDER_UNAVAILABLE"


@pytest.mark.parametrize("changes", [{"title": None}, {"kind": None}, {"allowed_roles": None}, {}])
def test_invalid_patch_never_changes_version(
    api_client: TestClient, staff_passcode: SecretStr, changes: dict[str, object]
) -> None:
    token = login(api_client, "faculty", staff_passcode)
    created = api_client.post("/api/v1/schedule", json=event_payload(), headers=headers(token))
    event = Event.model_validate(created.json())
    assert_error(
        api_client.patch(
            f"/api/v1/schedule/{event.event_id}",
            json={"expected_version": 1, **changes},
            headers=headers(token),
        ),
        422,
    )
    current = TypeAdapter(list[Occurrence]).validate_python(
        api_client.get("/api/v1/schedule", params=WINDOW, headers=headers(token)).json()
    )
    assert len(current) == 1 and current[0].version == 1


def test_long_page_reconstructs_overlap_once(
    api_client: TestClient, api_services: ApiServices, tmp_path: Path
) -> None:
    source = "Synthetic: " + "x" * 1050 + "OVERLAP_CANARY" + "y" * 300 + "."
    canvas = Canvas(str(tmp_path / "long.pdf"))
    canvas.drawString(40, 700, source)
    canvas.save()
    entry = ManifestEntry(
        doc_id="LONG_PAGE",
        path="long.pdf",
        title="Synthetic: long page",
        branch="CSE_AIML",
        semester=3,
        allowed_roles=("student",),
        provenance="synthetic",
    )
    asyncio.run(api_services.ingest.ingest(entry, input_root=tmp_path))
    response = api_client.get(
        "/api/v1/documents/LONG_PAGE/pages/1", headers=headers(login(api_client))
    )
    page = DocumentPage.model_validate(response.json())
    assert page.text.strip() == source and page.text.count("OVERLAP_CANARY") == 1


def test_other_cohort_document_is_hidden_from_all_source_routes(
    api_client: TestClient, api_services: ApiServices, tmp_path: Path
) -> None:
    entry, _ = ingest_pdf(api_services, tmp_path)
    other = entry.model_copy(update={"semester": 4})
    asyncio.run(api_services.ingest.ingest(other, input_root=tmp_path))
    auth = headers(login(api_client))
    for suffix in ("file", "pages/2"):
        assert_error(
            api_client.get(f"/api/v1/documents/{entry.doc_id}/{suffix}", headers=auth), 404
        )
    answer = api_client.post("/api/v1/chat", json={"question": "target"}, headers=auth)
    assert Answer.model_validate(answer.json()).text == ABSTENTION
