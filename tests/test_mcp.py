import asyncio
import base64
import hashlib
import json
import socket
from collections.abc import Iterator
from pathlib import Path
from typing import cast

import pytest
import uvicorn
from fastapi import FastAPI, Request
from httpx2 import Response as ClientResponse
from icalendar import Calendar
from jsonschema import Draft202012Validator
from mcp import Client
from pydantic import SecretStr
from starlette.testclient import TestClient
from test_api import WINDOW, InvalidCandidate, event_payload, headers, ingest_pdf, login

from unipulse.api.dependencies import ApiServices
from unipulse.api.mcp import LEGACY, MODERN, PREFIX, TOOLS, Invocation, object_map
from unipulse.api.rate_limit import Bucket
from unipulse.errors import DomainError, ErrorCode
from unipulse.models import AttendanceInput, AttendanceResult, Role, StudentTokenRequest
from unipulse.rag.citations import ABSTENTION
from unipulse.rag.providers import ProviderChain
from unipulse.rag.service import AnswerService
from unipulse.telemetry import DiagnosticCode, parse_traceparent

FIXTURES = Path(__file__).resolve().parent / "fixtures"
PARENT = "00-" + "a" * 32 + "-" + "b" * 16 + "-01"


@pytest.fixture
def client(api_app: FastAPI) -> Iterator[TestClient]:
    with TestClient(api_app, raise_server_exceptions=False, client=("127.0.0.1", 50000)) as value:
        yield value


def message(
    version: str = MODERN,
    method: str = "tools/list",
    *,
    name: str | None = None,
    arguments: object = None,
    identifier: object = "request-1",
) -> dict[str, object]:
    params: dict[str, object] = {}
    if version == MODERN:
        params["_meta"] = {
            PREFIX + "protocolVersion": version,
            PREFIX + "clientInfo": {"name": "UniPulse conformance fixture", "version": "1"},
            PREFIX + "clientCapabilities": {},
        }
    if method == "initialize":
        params.update(
            protocolVersion=version, capabilities={}, clientInfo={"name": "test", "version": "1"}
        )
    if name is not None:
        params.update(name=name, arguments=arguments if arguments is not None else {})
    return {"jsonrpc": "2.0", "id": identifier, "method": method, "params": params}


def routing(payload: dict[str, object], version: str = MODERN) -> dict[str, str]:
    params = object_map(payload.get("params", {}))
    result = {
        "MCP-Protocol-Version": version,
        "Mcp-Method": str(payload["method"]),
        "Accept": "application/json, text/event-stream",
    }
    if "name" in params:
        result["Mcp-Name"] = str(params["name"])
    return result


def post(
    client: TestClient,
    token_headers: dict[str, str],
    payload: dict[str, object],
    version: str = MODERN,
) -> ClientResponse:
    response = client.post("/mcp", json=payload, headers=token_headers | routing(payload, version))
    assert response.headers["cache-control"] == "private, no-store"
    assert parse_traceparent(response.headers["traceparent"]) is not None
    assert "mcp-session-id" not in response.headers
    return response


def result(response: ClientResponse) -> dict[str, object]:
    assert response.status_code == 200, response.text
    return object_map(object_map(response.json())["result"])


def error(response: ClientResponse, status: int, code: int) -> dict[str, object]:
    assert response.status_code == status, response.text
    body = object_map(response.json())
    assert body["jsonrpc"] == "2.0" and "result" not in body
    assert object_map(body["error"])["code"] == code
    checked = dict(body)
    if checked.get("id", "absent") is None:
        del checked["id"]
    schema_check(MODERN, "JSONRPCErrorResponse", checked)
    if code in (-32020, -32022):
        schema_check(
            MODERN,
            "HeaderMismatchError" if code == -32020 else "UnsupportedProtocolVersionError",
            checked,
        )
    return body


def schema_check(version: str, name: str, value: object) -> None:
    schema: dict[str, object] = json.loads(
        (FIXTURES / ("mcp_modern.json" if version == MODERN else "mcp_legacy.json")).read_text()
    )
    Draft202012Validator({"$ref": "#/$defs/" + name, "$defs": schema["$defs"]}).validate(value)


@pytest.mark.parametrize(
    "version,digest",
    [
        (LEGACY, "4e01628360a2149892eab8f298ceee626d24a58862184eb8ec85d95b8f353e31"),
        (MODERN, "2e3a8972df2154523045cd33e388f8856b3505cbcd7d38d048f3cd3cf6c5d937"),
    ],
)
def test_pinned_schema_bytes(version: str, digest: str) -> None:
    path = FIXTURES / ("mcp_modern.json" if version == MODERN else "mcp_legacy.json")
    assert hashlib.sha256(path.read_bytes()).hexdigest() == digest


@pytest.mark.parametrize("version", [LEGACY, MODERN])
@pytest.mark.parametrize("role", ["student", "cr", "faculty"])
def test_both_profiles_schema_conformance_and_shared_math(
    client: TestClient, staff_passcode: SecretStr, version: str, role: Role
) -> None:
    token = login(client, role, staff_passcode if role != "student" else None)
    auth = headers(token)
    if version == LEGACY:
        initialize = message(LEGACY, "initialize")
        response = client.post("/mcp", json=initialize, headers=auth)
        initialized = result(response)
        schema_check(LEGACY, "InitializeResult", initialized)
        assert initialized["protocolVersion"] == LEGACY and initialized["capabilities"] == {
            "tools": {}
        }
        assert not {"ttlMs", "cacheScope", "resultType"} & initialized.keys()
        notification = {"jsonrpc": "2.0", "method": "notifications/initialized"}
        accepted = post(client, auth, notification, LEGACY)
        assert accepted.status_code == 202 and not accepted.content
    else:
        discovered = result(post(client, auth, message(method="server/discover")))
        schema_check(MODERN, "DiscoverResult", discovered)
        assert discovered["supportedVersions"] == [MODERN, LEGACY]
        assert discovered["capabilities"] == {"tools": {}}
        assert "serverInfo" not in discovered
        assert object_map(discovered["_meta"])[PREFIX + "serverInfo"] == {
            "name": "UniPulse",
            "version": "0.1.0",
        }
    listed = result(post(client, auth, message(version), version))
    schema_check(version, "ListToolsResult", listed)
    tools = cast(list[dict[str, object]], listed["tools"])
    assert [tool["name"] for tool in tools] == list(TOOLS)
    assert (
        object_map(
            object_map(object_map(tools[0]["inputSchema"])["properties"])["min_required_pct"]
        )["default"]
        == 75.0
    )
    for tool in tools:
        assert role in str(tool["description"])
        assert (
            not {"role", "owner", "subject", "filter", "provider"}
            & object_map(object_map(tool["inputSchema"])["properties"]).keys()
        )
        assert object_map(tool["inputSchema"])["additionalProperties"] is False
        Draft202012Validator.check_schema(tool["inputSchema"])
        Draft202012Validator.check_schema(tool["outputSchema"])
        assert object_map(tool["annotations"])["openWorldHint"] == (tool["name"] == "campus_ask")
    if version == MODERN:
        assert (
            listed["ttlMs"] == 300000
            and listed["cacheScope"] == "private"
            and listed["resultType"] == "complete"
        )
    else:
        assert not {"ttlMs", "cacheScope", "resultType"} & listed.keys()
    args = {"classes_held": 40, "classes_attended": 29}
    request = message(
        version, "tools/call", name="attendance_calculate", arguments=args, identifier=17
    )
    called = post(client, auth, request, version)
    assert object_map(called.json())["id"] == 17
    value = result(called)
    schema_check(version, "CallToolResult", value)
    structured = object_map(value["structuredContent"])
    actual = AttendanceResult.model_validate(structured)
    assert actual.recovery_classes == 4 and actual.margin_classes == -1
    rest = client.post("/api/v1/attendance/calculate", json=args, headers=auth)
    assert rest.json() == structured and value["isError"] is False
    Draft202012Validator(tools[0]["outputSchema"]).validate(structured)
    assert not {"ttlMs", "cacheScope"} & value.keys()


@pytest.mark.parametrize("missing", ["MCP-Protocol-Version", "Mcp-Method", "Mcp-Name"])
def test_modern_missing_headers(client: TestClient, missing: str) -> None:
    payload = message(
        method="tools/call",
        name="attendance_calculate",
        arguments={"classes_held": 0, "classes_attended": 0},
    )
    auth = headers(login(client)) | routing(payload)
    del auth[missing]
    response = client.post("/mcp", json=payload, headers=auth)
    assert error(response, 400, -32020)["id"] == "request-1"


@pytest.mark.parametrize("missing", ["protocolVersion", "clientInfo", "clientCapabilities"])
def test_modern_metadata_is_per_request_not_initialization_state(
    client: TestClient, missing: str
) -> None:
    auth = headers(login(client))
    assert post(client, auth, message(method="server/discover")).status_code == 200
    payload = message()
    meta = object_map(object_map(payload["params"])["_meta"])
    del meta[PREFIX + missing]
    payload["params"] = {"_meta": meta}
    error(post(client, auth, payload), 400, -32602)


@pytest.mark.parametrize(
    "key,value",
    [
        ("Mcp-Method", "TOOLS/LIST"),
        ("Mcp-Name", "wrong"),
        ("MCP-Protocol-Version", LEGACY),
        ("Mcp-Name", "=?base64?%%%?="),
    ],
)
def test_header_body_disagreement_never_dispatches(
    client: TestClient,
    api_services: ApiServices,
    monkeypatch: pytest.MonkeyPatch,
    key: str,
    value: str,
) -> None:
    def forbidden(_: AttendanceInput) -> AttendanceResult:
        raise AssertionError("Tool side effect")

    monkeypatch.setattr("unipulse.api.mcp.calculate_attendance", forbidden)
    payload = message(
        method="tools/call",
        name="attendance_calculate",
        arguments={"classes_held": 0, "classes_attended": 0},
    )
    response = client.post(
        "/mcp", json=payload, headers=headers(login(client)) | routing(payload) | {key: value}
    )
    error(response, 400, -32020)
    with api_services.database.connect() as connection:
        assert (
            connection.execute(
                "SELECT count(*) FROM rate_events WHERE key_hash=?",
                (Bucket("chat_ip", "127.0.0.1").key,),
            ).fetchone()[0]
            == 0
        )


def test_header_names_ignore_case_and_base64_name_is_decoded(client: TestClient) -> None:
    payload = message(
        method="tools/call",
        name="attendance_calculate",
        arguments={"classes_held": 1, "classes_attended": 0, "min_required_pct": 99.9},
    )
    hdr = {key.swapcase(): value for key, value in routing(payload).items()}
    hdr["mCP-nAME"] = "=?base64?" + base64.b64encode(b"attendance_calculate").decode() + "?="
    output = result(client.post("/mcp", json=payload, headers=headers(login(client)) | hdr))
    assert object_map(output["structuredContent"])["recovery_classes"] == 999


@pytest.mark.parametrize("version", [LEGACY, MODERN])
def test_unsupported_versions_and_unknown_methods(client: TestClient, version: str) -> None:
    auth = headers(login(client))
    payload = message(version, "initialize" if version == LEGACY else "tools/list")
    params = object_map(payload["params"])
    if version == LEGACY:
        params["protocolVersion"] = "2099-01-01"
    else:
        meta = object_map(params["_meta"])
        meta[PREFIX + "protocolVersion"] = "2099-01-01"
        params["_meta"] = meta
    payload["params"] = params
    response = client.post("/mcp", json=payload, headers=auth | routing(payload, "2099-01-01"))
    failure = object_map(error(response, 400, -32022)["error"])
    assert failure["data"] == {"supported": [MODERN, LEGACY], "requested": "2099-01-01"}
    unknown = message(version, "unknown/method")
    error(post(client, auth, unknown, version), 404, -32601)


@pytest.mark.parametrize("identifier", [None, 1.5, True, {}, []])
@pytest.mark.parametrize("version", [LEGACY, MODERN])
def test_invalid_ids_never_echo_unreadable_values(
    client: TestClient, identifier: object, version: str
) -> None:
    response = post(
        client, headers(login(client)), message(version, identifier=identifier), version
    )
    value = error(response, 400, -32600)
    assert ("id" not in value) if version == MODERN else value["id"] is None


@pytest.mark.parametrize(
    "raw,code",
    [
        (b"{", -32700),
        (b"[]", -32600),
        (b"[{},{}]", -32600),
        (b'{"id":1,"id":2}', -32600),
        (b'{"jsonrpc":"2.0","id":NaN}', -32700),
    ],
)
@pytest.mark.parametrize("version", [LEGACY, MODERN])
def test_malformed_json_batch_and_duplicate_keys(
    client: TestClient, raw: bytes, code: int, version: str
) -> None:
    response = client.post(
        "/mcp",
        content=raw,
        headers=headers(login(client))
        | {"Content-Type": "application/json", "MCP-Protocol-Version": version},
    )
    value = error(response, 400, code)
    assert ("id" not in value) if version == MODERN else value["id"] is None


@pytest.mark.parametrize(
    "name,args",
    [
        ("unknown", {}),
        ("attendance_calculate", {"classes_held": 1, "classes_attended": 2}),
        ("attendance_calculate", {"classes_held": 1, "classes_attended": 0, "role": "faculty"}),
        ("campus_ask", {"question": "x" * 501}),
        ("campus_ask", {"question": "x", "filter": "1=1"}),
        ("calendar_export", {"from": "2026-12-09", "to": "2026-12-07"}),
        ("schedule_conflicts", {"from": "2026-12-07", "to": "2029-12-07"}),
    ],
)
def test_tool_input_errors_are_protocol_errors(
    client: TestClient, name: str, args: dict[str, object]
) -> None:
    response = post(
        client, headers(login(client)), message(method="tools/call", name=name, arguments=args)
    )
    assert error(response, 400, -32602)["id"] == "request-1"


@pytest.mark.parametrize("field", ["role", "result", "error"])
def test_unknown_envelope_fields_rejected(client: TestClient, field: str) -> None:
    payload = message()
    payload[field] = "CANARY_UNKNOWN_FIELD"
    response = post(client, headers(login(client)), payload)
    error(response, 400, -32600)
    assert "CANARY_UNKNOWN_FIELD" not in response.text


@pytest.mark.parametrize("method", ["GET", "DELETE"])
def test_no_stream_or_session_endpoint(client: TestClient, method: str) -> None:
    response = client.request(method, "/mcp", headers=headers(login(client)))
    error(response, 405, 1405)
    assert response.headers["allow"] == "POST"


def test_auth_origin_streaming_cap_and_duplicate_routing(client: TestClient) -> None:
    payload = message()
    unauthorized = post(client, {}, payload)
    error(unauthorized, 401, 1401)
    assert unauthorized.headers["www-authenticate"] == "Bearer"
    auth = headers(login(client))
    error(
        client.post("/mcp", json=payload, headers=auth | routing(payload) | {"Origin": "null"}),
        403,
        1403,
    )
    error(
        client.post(
            "/mcp",
            content=b" " * 65537,
            headers=auth | {"Content-Type": "application/json", "MCP-Protocol-Version": MODERN},
        ),
        413,
        1413,
    )
    raw_headers = list((auth | routing(payload)).items()) + [("mcp-method", "tools/call")]
    error(client.post("/mcp", json=payload, headers=raw_headers), 400, -32020)


@pytest.mark.parametrize(
    "meta_parent,http_parent", [(PARENT, None), (PARENT, PARENT), ("invalid", None)]
)
def test_metadata_and_http_trace_ancestry(
    client: TestClient, api_services: ApiServices, meta_parent: str, http_parent: str | None
) -> None:
    payload = message(
        method="tools/call", name="campus_ask", arguments={"question": "missing synthetic policy"}
    )
    params = object_map(payload["params"])
    meta = object_map(params["_meta"])
    meta["traceparent"] = meta_parent
    params["_meta"] = meta
    payload["params"] = params
    auth = headers(login(client))
    response = post(client, auth | ({"traceparent": http_parent} if http_parent else {}), payload)
    value = object_map(result(response)["structuredContent"])
    context = parse_traceparent(response.headers["traceparent"])
    assert context is not None and value["trace_id"] == context.trace_id
    if meta_parent == "invalid":
        assert (
            context.trace_id != "a" * 32
            and DiagnosticCode.INVALID_CONTEXT in api_services.telemetry.diagnostics
        )
    else:
        assert context.trace_id == "a" * 32
        with api_services.database.connect() as connection:
            rows = connection.execute(
                "SELECT name,span_id,parent_span_id FROM spans WHERE trace_id=?",
                (context.trace_id,),
            ).fetchall()
        server = next(row for row in rows if row["name"] == "http.request")
        child = next(row for row in rows if row["name"] == "rag.answer")
        assert server["parent_span_id"] == "b" * 16 and child["parent_span_id"] == server["span_id"]


def test_valid_trace_conflict_blocks_tool_and_provider(
    client: TestClient, api_services: ApiServices, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def forbidden(question: str, principal: object) -> None:
        raise AssertionError("Provider side effect")

    monkeypatch.setattr(api_services.answers, "answer_question", forbidden)
    payload = message(method="tools/call", name="campus_ask", arguments={"question": "missing"})
    params = object_map(payload["params"])
    meta = object_map(params["_meta"])
    meta["traceparent"] = PARENT.replace("a", "c")
    params["_meta"] = meta
    payload["params"] = params
    error(post(client, headers(login(client)) | {"traceparent": PARENT}, payload), 400, 1400)


def test_chat_costs_shared_with_rest_and_identity_state_does_not_leak(client: TestClient) -> None:
    first, second = login(client), login(client)
    question = message(method="tools/call", name="campus_ask", arguments={"question": "missing"})
    for _ in range(10):
        assert result(post(client, headers(first), question))["isError"] is False
    denied = client.post("/api/v1/chat", json={"question": "missing"}, headers=headers(first))
    assert denied.status_code == 429 and denied.headers["retry-after"] == "60"
    assert (
        object_map(result(post(client, headers(second), question))["structuredContent"])[
            "cache_hit"
        ]
        is False
    )
    denied_mcp = post(client, headers(first), question)
    error(denied_mcp, 429, 1429)
    assert denied_mcp.headers["retry-after"] == "60"
    assert result(post(client, headers(first), message()))["cacheScope"] == "private"


def test_calendar_conflicts_and_rag_acl_match_rest(
    client: TestClient, api_services: ApiServices, staff_passcode: SecretStr, tmp_path: Path
) -> None:
    faculty, student = login(client, "faculty", staff_passcode), login(client)
    auth = headers(faculty)
    assert (
        client.post(
            "/api/v1/schedule",
            json=event_payload(title="Synthetic HIDDEN", allowed_roles=["faculty"]),
            headers=auth,
        ).status_code
        == 201
    )
    assert (
        client.post(
            "/api/v1/schedule",
            json=event_payload(kind="lab", title="Synthetic visible"),
            headers=auth,
        ).status_code
        == 201
    )
    ingest_pdf(api_services, tmp_path, roles=("faculty",))
    for token, count, conflict_count in ((faculty, 2, 1), (student, 1, 0)):
        auth = headers(token)
        calendar = object_map(
            result(
                post(
                    client,
                    auth,
                    message(method="tools/call", name="calendar_export", arguments=WINDOW),
                )
            )["structuredContent"]
        )
        assert (
            calendar["filename"] == "unipulse.ics"
            and calendar["media_type"] == "text/calendar; charset=utf-8"
        )
        content = cast(str, calendar["content"])
        assert content.startswith("BEGIN:VCALENDAR\r\n")
        assert len(Calendar.from_ical(content).walk("VEVENT")) == count
        assert ("HIDDEN" in content) == (token is faculty)
        assert (
            content.encode()
            == client.get("/api/v1/calendar.ics", params=WINDOW, headers=auth).content
        )
        conflicts = object_map(
            result(
                post(
                    client,
                    auth,
                    message(method="tools/call", name="schedule_conflicts", arguments=WINDOW),
                )
            )["structuredContent"]
        )
        assert len(cast(list[object], conflicts["conflicts"])) == conflict_count
        assert (
            conflicts["conflicts"]
            == client.get("/api/v1/conflicts", params=WINDOW, headers=auth).json()
        )
        answer = object_map(
            result(
                post(
                    client,
                    auth,
                    message(
                        method="tools/call",
                        name="campus_ask",
                        arguments={"question": "laboratory target"},
                    ),
                )
            )["structuredContent"]
        )
        if token is student:
            assert answer["text"] == ABSTENTION and answer["citations"] == []
        else:
            assert "[SYNTHETIC:p.2]" in cast(str, answer["text"])


def test_internal_exception_keeps_id_and_hides_secret(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(_: AttendanceInput) -> AttendanceResult:
        raise RuntimeError("INTERNAL_SECRET_CANARY")

    monkeypatch.setattr("unipulse.api.mcp.calculate_attendance", fail)
    response = post(
        client,
        headers(login(client)),
        message(
            method="tools/call",
            name="attendance_calculate",
            arguments={"classes_held": 0, "classes_attended": 0},
            identifier="retained",
        ),
    )
    assert error(response, 500, -32603)["id"] == "retained"
    assert "INTERNAL_SECRET_CANARY" not in response.text


def test_bad_citation_is_discarded_by_shared_rag_before_mcp_return(
    client: TestClient, api_services: ApiServices, tmp_path: Path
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
        telemetry=api_services.telemetry,
    )
    value = object_map(
        result(
            post(
                client,
                headers(login(client)),
                message(method="tools/call", name="campus_ask", arguments={"question": "target"}),
            )
        )["structuredContent"]
    )
    assert candidate.calls == 1 and value["mode"] == "extractive"
    assert "99%" not in str(value["text"]) and "[SYNTHETIC:p.2]" in str(value["text"])
    assert value["degraded_reason"] == "PROVIDER_INVALID_RESPONSE"
    with api_services.database.connect() as connection:
        assert connection.execute("SELECT count(*) FROM response_cache").fetchone()[0] == 0


def test_cached_answers_remain_subject_scoped_across_profiles(
    client: TestClient, api_services: ApiServices, tmp_path: Path
) -> None:
    ingest_pdf(api_services, tmp_path)
    first, second = login(client), login(client)

    def ask(auth: dict[str, str], version: str) -> dict[str, object]:
        return object_map(
            result(
                post(
                    client,
                    auth,
                    message(
                        version, "tools/call", name="campus_ask", arguments={"question": "target"}
                    ),
                    version,
                )
            )["structuredContent"]
        )

    assert ask(headers(first), MODERN)["cache_hit"] is False
    assert ask(headers(first), LEGACY)["cache_hit"] is True
    assert ask(headers(second), MODERN)["cache_hit"] is False
    assert ask(headers(second), LEGACY)["cache_hit"] is True


@pytest.mark.parametrize("version", [LEGACY, MODERN])
def test_business_failure_uses_is_error_and_declared_output_schema(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, version: str
) -> None:
    def denied(_: AttendanceInput) -> AttendanceResult:
        raise DomainError(ErrorCode.FORBIDDEN)

    monkeypatch.setattr("unipulse.api.mcp.calculate_attendance", denied)
    auth = headers(login(client))
    listed = result(post(client, auth, message(version), version))
    value = result(
        post(
            client,
            auth,
            message(
                version,
                "tools/call",
                name="attendance_calculate",
                arguments={"classes_held": 0, "classes_attended": 0},
            ),
            version,
        )
    )
    assert value["isError"] is True
    assert object_map(value["structuredContent"])["error"] == "forbidden"
    tool = cast(list[dict[str, object]], listed["tools"])[0]
    Draft202012Validator(tool["outputSchema"]).validate(value["structuredContent"])
    schema_check(version, "CallToolResult", value)


@pytest.mark.parametrize("header", ["MCP-Protocol-Version", "Mcp-Method", "Mcp-Name"])
def test_identical_duplicate_routing_headers_rejected(client: TestClient, header: str) -> None:
    payload = message(
        method="tools/call",
        name="attendance_calculate",
        arguments={"classes_held": 0, "classes_attended": 0},
    )
    auth = headers(login(client)) | routing(payload)
    response = client.post(
        "/mcp", json=payload, headers=list(auth.items()) + [(header.lower(), auth[header])]
    )
    error(response, 400, -32020)


@pytest.mark.parametrize("kind", ["depth", "nodes"])
def test_bounded_json_structure_before_dispatch(client: TestClient, kind: str) -> None:
    value: object = []
    if kind == "depth":
        for _ in range(40):
            value = [value]
    else:
        value = [0] * 8200
    payload = message()
    params = object_map(payload["params"])
    params["unrecognized"] = value
    payload["params"] = params
    error(post(client, headers(login(client)), payload), 400, -32600)


def test_protocol_failures_charge_ordinary_not_header_selected_chat(
    client: TestClient, api_services: ApiServices
) -> None:
    auth = headers(login(client))
    error(
        client.post(
            "/mcp",
            content=b"{",
            headers=auth
            | {
                "Content-Type": "application/json",
                "MCP-Protocol-Version": MODERN,
                "Mcp-Method": "tools/call",
                "Mcp-Name": "campus_ask",
            },
        ),
        400,
        -32700,
    )
    error(client.post("/mcp", json={}, headers=auth), 400, -32600)
    with api_services.database.connect() as connection:
        for name, expected in (("request_ip", 2), ("chat_ip", 0)):
            assert (
                connection.execute(
                    "SELECT count(*) FROM rate_events WHERE key_hash=?",
                    (Bucket(name, "127.0.0.1").key,),
                ).fetchone()[0]
                == expected
            )


def test_tool_exception_canary_absent_from_logs_and_trace(
    client: TestClient,
    api_services: ApiServices,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    def fail(_: AttendanceInput) -> AttendanceResult:
        raise RuntimeError("MCP_INTERNAL_CANARY")

    monkeypatch.setattr("unipulse.api.mcp.calculate_attendance", fail)
    response = post(
        client,
        headers(login(client)),
        message(
            method="tools/call",
            name="attendance_calculate",
            arguments={"classes_held": 0, "classes_attended": 0},
        ),
    )
    error(response, 500, -32603)
    with api_services.database.connect() as connection:
        values = connection.execute("SELECT attributes FROM spans").fetchall()
    assert "MCP_INTERNAL_CANARY" not in response.text + caplog.text + str(
        [tuple(row) for row in values]
    )


@pytest.mark.parametrize("version", [LEGACY, MODERN])
@pytest.mark.parametrize(
    "name,args",
    [
        ("calendar_export", WINDOW),
        ("schedule_conflicts", WINDOW),
        ("campus_ask", {"question": "missing"}),
    ],
)
def test_every_tool_result_matches_pinned_and_advertised_schema(
    client: TestClient, version: str, name: str, args: dict[str, object]
) -> None:
    auth = headers(login(client))
    listed = result(post(client, auth, message(version), version))
    tool = next(
        tool for tool in cast(list[dict[str, object]], listed["tools"]) if tool["name"] == name
    )
    output = result(
        post(client, auth, message(version, "tools/call", name=name, arguments=args), version)
    )
    schema_check(version, "CallToolResult", output)
    Draft202012Validator(tool["outputSchema"]).validate(output["structuredContent"])
    text = object_map(cast(list[object], output["content"])[0])["text"]
    assert json.loads(cast(str, text)) == output["structuredContent"]


@pytest.mark.asyncio
async def test_streamed_mcp_body_enforces_cap_without_content_length(
    api_app: FastAPI, api_services: ApiServices
) -> None:
    from test_security import raw_request

    from unipulse.auth import issue_student_token

    token = issue_student_token(
        StudentTokenRequest(branch="CSE_AIML", semester=3),
        settings=api_services.settings,
        sessions=api_services.sessions,
    )
    async with api_app.router.lifespan_context(api_app):
        response = await raw_request(
            api_app,
            path="/mcp",
            chunks=[b" " * 32768, b" " * 32769],
            raw_headers=[
                (b"host", b"testserver"),
                (b"authorization", ("Bearer " + token.access_token.get_secret_value()).encode()),
                (b"content-type", b"application/json"),
                (b"mcp-protocol-version", MODERN.encode()),
                (b"transfer-encoding", b"chunked"),
            ],
        )
    assert response.status == 413 and "id" not in object_map(json.loads(response.body))
    assert response.headers["cache-control"] == "private, no-store"


@pytest.mark.parametrize("version", [LEGACY, MODERN])
def test_invalid_chat_business_arguments_still_consume_all_applicable_buckets(
    client: TestClient, api_services: ApiServices, version: str
) -> None:
    token = login(client)
    payload = message(version, "tools/call", name="campus_ask", arguments={"question": "x" * 501})
    for _ in range(10):
        error(post(client, headers(token), payload, version), 400, -32602)
    for _ in range(2):
        error(post(client, headers(token), payload, version), 429, 1429)
    with api_services.database.connect() as connection:
        buckets = (
            (Bucket("request_ip", "127.0.0.1"), 12),
            (Bucket("request_subject", str(token.principal.subject)), 12),
            (Bucket("chat_ip", "127.0.0.1"), 12),
            (Bucket("chat_subject", str(token.principal.subject)), 10),
        )
        for bucket, expected in buckets:
            assert (
                connection.execute(
                    "SELECT count(*) FROM rate_events WHERE key_hash=?", (bucket.key,)
                ).fetchone()[0]
                == expected
            )
        assert (
            connection.execute("SELECT count(*) FROM spans WHERE name='rag.answer'").fetchone()[0]
            == 0
        )


def test_limiter_unavailable_before_deferred_fallback_preserves_safe_trace(
    client: TestClient, api_services: ApiServices
) -> None:
    api_services.startup_failed = True
    response = client.post("/mcp", json=message(), headers=routing(message()))
    assert response.status_code == 503
    assert response.headers["cache-control"] == "private, no-store"
    assert parse_traceparent(response.headers["traceparent"]) is not None


def test_disallowed_origin_wins_before_metadata_trace_conflict(client: TestClient) -> None:
    payload = message()
    params = object_map(payload["params"])
    metadata = object_map(params["_meta"])
    metadata["traceparent"] = PARENT.replace("a", "c")
    params["_meta"] = metadata
    payload["params"] = params
    response = client.post(
        "/mcp",
        json=payload,
        headers=headers(login(client))
        | routing(payload)
        | {"Origin": "https://evil.example", "traceparent": PARENT},
    )
    assert response.status_code == 403


@pytest.mark.loopback
@pytest.mark.asyncio
async def test_official_client_legacy_interoperability_real_server(
    api_app: FastAPI, api_services: ApiServices, monkeypatch: pytest.MonkeyPatch
) -> None:
    from httpx2 import AsyncClient
    from mcp.client.streamable_http import streamable_http_client

    from unipulse.api import mcp as gateway
    from unipulse.auth import issue_student_token

    actual_invocation = gateway.invocation
    observed: list[str] = []

    def record(request: Request) -> Invocation:
        call = actual_invocation(request)
        observed.append(call.method)
        return call

    monkeypatch.setattr(gateway, "invocation", record)

    token = issue_student_token(
        StudentTokenRequest(branch="CSE_AIML", semester=3),
        settings=api_services.settings,
        sessions=api_services.sessions,
    )
    started = asyncio.Event()

    class ReadyServer(uvicorn.Server):
        async def startup(self, sockets: list[socket.socket] | None = None) -> None:
            await super().startup(sockets=sockets)
            started.set()

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen(128)
        port = listener.getsockname()[1]
        server = ReadyServer(
            uvicorn.Config(
                api_app,
                host="127.0.0.1",
                port=port,
                log_level="critical",
                access_log=False,
                proxy_headers=False,
                lifespan="on",
            )
        )
        running = asyncio.create_task(server.serve(sockets=[listener]))
        try:
            await asyncio.wait_for(started.wait(), timeout=5)
            async with (
                AsyncClient(
                    headers={"Authorization": "Bearer " + token.access_token.get_secret_value()}
                ) as http_client,
                Client(
                    streamable_http_client(
                        f"http://127.0.0.1:{port}/mcp",
                        http_client=http_client,
                        terminate_on_close=False,
                    ),
                    mode="legacy",
                    read_timeout_seconds=5,
                ) as official,
            ):
                assert official.protocol_version == LEGACY
                listed = await official.list_tools()
                assert [tool.name for tool in listed.tools] == list(TOOLS)
                called = await official.call_tool(
                    "attendance_calculate", {"classes_held": 40, "classes_attended": 29}
                )
                assert called.is_error is False
                assert object_map(called.structured_content)["recovery_classes"] == 4
            assert observed == [
                "initialize",
                "notifications/initialized",
                "tools/list",
                "tools/call",
            ]
        finally:
            server.should_exit = True
            await asyncio.wait_for(running, timeout=10)
