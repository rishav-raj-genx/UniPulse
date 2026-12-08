"""Bounded HTTP smoke checks; destructive checks require an owned disposable local stack."""

import argparse
import asyncio
import hashlib
import io
import ipaddress
import json
import math
import os
import platform
import re
import secrets
import shutil
import sqlite3
import statistics
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Literal, cast
from urllib.parse import urlsplit

import httpx
from pydantic import BaseModel, ConfigDict, Field, SecretStr, TypeAdapter

from unipulse.api.dependencies import ApiServices
from unipulse.auth import issue_student_token
from unipulse.cli import ModelLock
from unipulse.config import Settings
from unipulse.db import Database
from unipulse.models import (
    ApiErrorResponse,
    ApiTokenResponse,
    AttendanceView,
    Conflict,
    DocumentPage,
    Liveness,
    PublicPrincipal,
    Readiness,
    Role,
    StudentTokenRequest,
)
from unipulse.rag.contracts import Answer
from unipulse.rag.embeddings import ModelManifest
from unipulse.rag.ingest import ManifestEntry
from unipulse.repositories import SessionRepository
from unipulse.seed import packaged_data, seed_database

ROOT = Path(__file__).resolve().parents[1]
PURPOSE: Literal["unipulse-disposable-system-test"] = "unipulse-disposable-system-test"
QUESTION = "What is the synthetic laboratory attendance target?"
WINDOW = {"from": "2030-01-07", "to": "2030-01-12"}


class LocalState(BaseModel):
    model_config = ConfigDict(extra="forbid")
    purpose: Literal["unipulse-disposable-system-test"]
    project: str = Field(pattern=r"^unipulse-p54(?:-[a-z0-9]+)*$")
    folder: Path
    runtime: Path


def object_map(value: object) -> dict[str, object]:
    if not isinstance(value, dict) or not all(isinstance(key, str) for key in value):
        raise ValueError("Expected object")
    return cast(dict[str, object], value)


def load_state(path: Path) -> LocalState:
    if path.is_symlink() or path.stat().st_mode & 0o077:
        raise ValueError("Private owned local state required")
    state = LocalState.model_validate_json(path.read_bytes())
    if (
        state.folder.is_symlink()
        or state.runtime.is_symlink()
        or state.runtime.stat().st_mode & 0o077
    ):
        raise ValueError("Unsafe local state")
    return state


def command(state: LocalState, arguments: list[str], *, text: str | None = None) -> str:
    result = subprocess.run(
        [
            "docker",
            "compose",
            "-p",
            state.project,
            "-f",
            str(ROOT / "deploy/compose.yaml"),
            "-f",
            str(ROOT / "deploy/compose.local.yaml"),
            *arguments,
        ],
        env=dict(os.environ, UNIPULSE_LOCAL_ENV_FILE=str(state.runtime)),
        input=text,
        text=True,
        capture_output=True,
        timeout=120,
        check=False,
    )
    if result.returncode:
        raise RuntimeError("Owned local Compose operation failed; output withheld")
    return result.stdout


def remote_control(state: LocalState, action: str) -> object:
    source = Path(__file__).read_text()
    output = command(state, ["exec", "-T", "api", "python", "-", "--control", action], text=source)
    return TypeAdapter(object).validate_json(output)


def owned_root(root: Path) -> dict[str, object]:
    marker = root / ".unipulse-smoke.json"
    if root.is_symlink() or marker.is_symlink():
        raise ValueError("Unsafe test root")
    value = object_map(TypeAdapter(object).validate_json(marker.read_bytes()))
    if value.get("purpose") != PURPOSE or not re.fullmatch(
        r"unipulse-p54(?:-[a-z0-9]+)*", str(value.get("project", ""))
    ):
        raise ValueError("Disposable test ownership required")
    return value


def control(root: Path, action: str) -> object:
    owned_root(root)
    path = root / "unipulse.sqlite3"
    if action == "reset":
        with sqlite3.connect(root / "baseline.sqlite3") as source, sqlite3.connect(path) as target:
            source.backup(target)
        return {"reset": True}
    if action == "snapshot":
        with sqlite3.connect(path) as db:
            db.row_factory = sqlite3.Row
            return {
                "attendance": [
                    dict(row)
                    for row in db.execute(
                        "SELECT subject,course_id,held,attended,target,version "
                        "FROM attendance ORDER BY subject,course_id"
                    )
                ],
                "events": [
                    dict(row)
                    for row in db.execute(
                        "SELECT event_id,title,version FROM events ORDER BY event_id"
                    )
                ],
                "sessions": db.execute("SELECT count(*) FROM auth_sessions").fetchone()[0],
                "revoked": db.execute(
                    "SELECT count(*) FROM auth_sessions WHERE revoked_at IS NOT NULL"
                ).fetchone()[0],
                "cache": db.execute("SELECT count(*) FROM response_cache").fetchone()[0],
                "generation": db.execute("SELECT generation FROM corpus_state").fetchone()[0],
                "documents": [
                    dict(row)
                    for row in db.execute(
                        "SELECT doc_id,version,allowed_roles,active FROM documents ORDER BY doc_id"
                    )
                ],
                "spans": db.execute("SELECT count(*) FROM spans").fetchone()[0],
                "correlated_spans": db.execute(
                    "SELECT count(*) FROM spans WHERE trace_id=?", ("a" * 32,)
                ).fetchone()[0],
            }
    settings = Settings(env_file=None)
    settings = settings.model_copy(
        update={"database_path": path, "document_root": root / "documents"}
    )
    if action in ("expired", "preissue"):
        database = Database(
            path,
            clock=(lambda: datetime.now(UTC) - timedelta(hours=2))
            if action == "expired"
            else lambda: datetime.now(UTC),
        )
        issued = [
            issue_student_token(
                StudentTokenRequest(branch="CSE_AIML", semester=3),
                settings=settings,
                sessions=SessionRepository(database),
            ).access_token.get_secret_value()
            for _ in range(1 if action == "expired" else 10)
        ]
        if action == "preissue":
            with database.connect() as db:
                db.execute("DELETE FROM rate_events")
        return issued[0] if action == "expired" else issued
    if action == "hide-public":
        services = ApiServices(settings)
        entry = ManifestEntry(
            doc_id="BROWSER_PUBLIC",
            path="BROWSER_PUBLIC.pdf",
            title="Synthetic: <script>window.__hostile=1</script> lab circular",
            branch="CSE_AIML",
            semester=3,
            allowed_roles=("faculty",),
            provenance="synthetic",
        )

        async def narrow() -> None:
            try:
                await services.ingest.ingest(entry, input_root=root / "input")
            finally:
                await services.close()

        asyncio.run(narrow())
        return {"hidden": True}
    raise ValueError("Unknown local control")


def prepare_local(folder: Path, models: Path, *, project: str = "unipulse-p54") -> LocalState:
    from argon2 import PasswordHasher
    from reportlab.pdfgen.canvas import Canvas  # type: ignore[import-untyped]

    if folder.exists() or folder.is_symlink():
        raise ValueError("New disposable folder required")
    state = LocalState(
        purpose=PURPOSE,
        project=project,
        folder=folder.absolute(),
        runtime=folder.absolute() / "runtime.env",
    )
    folder.mkdir(mode=0o700)
    data = folder / "data"
    data.mkdir(mode=0o700)
    (data / "input").mkdir(mode=0o700)
    secret, passcode = secrets.token_urlsafe(48), secrets.token_urlsafe(24)
    encoded = PasswordHasher().hash(passcode)
    state.runtime.write_text(
        f"JWT_SECRET={secret}\nFACULTY_PASSCODE_HASH={encoded}\nCR_PASSCODE_HASH={encoded}\n"
    )
    state.runtime.chmod(0o600)
    (folder / "secrets.json").write_text(json.dumps({"jwt": secret, "passcode": passcode}))
    (folder / "secrets.json").chmod(0o600)
    (data / ".unipulse-smoke.json").write_text(json.dumps({"purpose": PURPOSE, "project": project}))
    (data / ".unipulse-smoke.json").chmod(0o600)
    model = ModelManifest.model_validate_json((models / "manifest.json").read_bytes())
    lock = ModelLock.model_validate_json(packaged_data("models.lock.json").read_bytes())
    if (
        model.model != lock.model
        or model.revision != lock.revision
        or model.files != {name: item.sha256 for name, item in lock.files.items()}
    ):
        raise ValueError("Fixture requires the exact pinned model")
    files = model.files
    for name, expected in files.items():
        file_source = models / name
        if file_source.is_symlink() or file_source.resolve().parent != models.resolve():
            raise ValueError("Unsafe fixture model file")
        with file_source.open("rb") as incoming:
            if hashlib.file_digest(incoming, "sha256").hexdigest() != expected:
                raise ValueError("Fixture model checksum mismatch")
    (data / "models").mkdir(mode=0o700)
    for name in ("manifest.json", *files):
        shutil.copyfile(models / name, data / "models" / name)
        (data / "models" / name).chmod(0o600)
    defaults = {
        name: field.get_default(call_default_factory=True)
        for name, field in Settings.model_fields.items()
    }
    settings = Settings(
        env_file=None,
        **(
            defaults
            | dict(
                app_env="test",
                jwt_secret=SecretStr(secret),
                database_path=data / "unipulse.sqlite3",
                document_root=data / "documents",
                model_cache_dir=data / "models",
                faculty_passcode_hash=SecretStr(encoded),
                cr_passcode_hash=SecretStr(encoded),
                telemetry_backend="local",
            )
        ),
    )
    services = ApiServices(settings)
    services.database.initialize()
    seed = object_map(TypeAdapter(object).validate_json(packaged_data("seed.json").read_bytes()))
    events = seed["events"]
    if not isinstance(events, list) or not events:
        raise ValueError("Missing seed events")
    object_map(events[0])["description"] = (
        '<img src=x onerror="window.__hostile=1"> Synthetic: inert hostile text.'
    )
    (folder / "seed.json").write_text(json.dumps(seed))
    seed_database(services.database, folder / "seed.json")

    async def ingest() -> None:
        try:
            for doc_id, sentence, roles in (
                (
                    "BROWSER_PUBLIC",
                    "Synthetic: the laboratory attendance target is 73%.",
                    ("student", "cr", "faculty"),
                ),
                (
                    "BROWSER_PRIVATE",
                    "Synthetic: the confidential fellowship deadline is 91 days.",
                    ("faculty",),
                ),
            ):
                pdf = data / "input" / (doc_id + ".pdf")
                canvas = Canvas(str(pdf))
                canvas.drawString(40, 700, "Synthetic: browser corpus cover.")
                canvas.showPage()
                canvas.drawString(40, 700, sentence)
                canvas.save()
                entry = ManifestEntry(
                    doc_id=doc_id,
                    path=pdf.name,
                    title="Synthetic: <script>window.__hostile=1</script> lab circular"
                    if doc_id == "BROWSER_PUBLIC"
                    else "Synthetic: private fellowship circular",
                    branch="CSE_AIML",
                    semester=3,
                    allowed_roles=cast(tuple[Role, ...], roles),
                    provenance="synthetic",
                )
                await services.ingest.ingest(entry, input_root=data / "input")
        finally:
            await services.close()

    asyncio.run(ingest())
    with (
        sqlite3.connect(data / "unipulse.sqlite3") as source,
        sqlite3.connect(data / "baseline.sqlite3") as target,
    ):
        source.backup(target)
    (data / "baseline.sqlite3").chmod(0o600)
    (folder / "state.json").write_text(state.model_dump_json())
    (folder / "state.json").chmod(0o600)
    return state


def validate_url(value: str, profile: str) -> str:
    parsed = urlsplit(value)
    if (
        parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
        or parsed.path not in ("", "/")
    ):
        raise ValueError("Exact origin required")
    if not parsed.hostname or parsed.port == 0:
        raise ValueError("Invalid origin")
    loopback = parsed.hostname in ("127.0.0.1", "localhost", "::1")
    if profile == "local" and (not loopback or parsed.scheme != "http" or parsed.port != 8080):
        raise ValueError("Local smoke requires the explicit loopback8080 stack")
    try:
        address = ipaddress.ip_address(parsed.hostname)
    except ValueError:
        address = None
    reserved = parsed.hostname.endswith((".invalid", ".test", ".example", ".localhost"))
    if profile == "production" and (
        parsed.scheme != "https"
        or loopback
        or reserved
        or (address is not None and not address.is_global)
    ):
        raise ValueError("Production smoke requires public HTTPS")
    return value.rstrip("/")


def request(
    client: httpx.Client,
    method: str,
    path: str,
    *,
    token: str | None = None,
    payload: object = None,
    expected: int = 200,
    extra: dict[str, str] | None = None,
) -> httpx.Response:
    headers = {} if token is None else {"Authorization": "Bearer " + token}
    if extra:
        headers.update(extra)
    if not path.startswith("/") or path.startswith("//") or urlsplit(path).netloc:
        raise ValueError("Relative same-origin API path required")
    deadline = time.monotonic() + 20
    content = bytearray()
    with client.stream(method, path, headers=headers, json=payload) as incoming:
        for chunk in incoming.iter_bytes():
            content.extend(chunk)
            if len(content) > 20 * 1024 * 1024 or time.monotonic() > deadline:
                raise ValueError("Smoke response exceeded bound")
        response = httpx.Response(
            incoming.status_code,
            headers=incoming.headers,
            content=bytes(content),
            request=incoming.request,
        )
    if response.status_code != expected:
        raise ValueError(f"Unexpected HTTP status for {method} {path.split('?')[0]}")
    if path.startswith(("/api", "/health", "/mcp", "/webhooks")):
        if "no-store" not in response.headers.get("cache-control", ""):
            raise ValueError("Private endpoint cached")
    if expected >= 400 and path.startswith("/api"):
        ApiErrorResponse.model_validate_json(response.content)
    return response


def public_smoke(
    client: httpx.Client, token: str | None, *, production: bool = False
) -> dict[str, object]:
    Liveness.model_validate_json(request(client, "GET", "/health/live").content)
    ready = Readiness.model_validate_json(request(client, "GET", "/health/ready").content)
    if production:
        response = request(client, "GET", "/health/live")
        if (
            response.headers.get("x-content-type-options") != "nosniff"
            or response.headers.get("x-frame-options") != "DENY"
            or "max-age=31536000" not in response.headers.get("strict-transport-security", "")
        ):
            raise ValueError("Production security headers missing")
    if ready.status != "ready" or not ready.database_ready or not ready.local_model_ready:
        raise ValueError("Required local service not ready")
    report: dict[str, object] = {"health": "ready", "authenticated_reads": False}
    if token:
        PublicPrincipal.model_validate_json(
            request(client, "GET", "/api/v1/auth/me", token=token).content
        )
        TypeAdapter(list[AttendanceView]).validate_json(
            request(client, "GET", "/api/v1/attendance", token=token).content
        )
        report["authenticated_reads"] = True
    return report


def mcp(client: httpx.Client, token: str, modern: bool) -> None:
    version = "2026-07-28" if modern else "2025-11-25"
    meta = {
        "io.modelcontextprotocol/protocolVersion": version,
        "io.modelcontextprotocol/clientInfo": {"name": "UniPulse smoke", "version": "1"},
        "io.modelcontextprotocol/clientCapabilities": {},
    }
    if not modern:
        legacy_response = request(
            client,
            "POST",
            "/mcp",
            token=token,
            payload={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": version,
                    "capabilities": {},
                    "clientInfo": {"name": "smoke", "version": "1"},
                },
            },
        )
        if (
            object_map(
                object_map(TypeAdapter(object).validate_json(legacy_response.content))["result"]
            )["protocolVersion"]
            != version
        ):
            raise ValueError("Legacy negotiation failed")
        request(
            client,
            "POST",
            "/mcp",
            token=token,
            extra={"MCP-Protocol-Version": version},
            payload={"jsonrpc": "2.0", "method": "notifications/initialized"},
            expected=202,
        )
    params: dict[str, object] = {
        "name": "attendance_calculate",
        "arguments": {"classes_held": 40, "classes_attended": 29},
    }
    if modern:
        params["_meta"] = meta
    headers = {
        "MCP-Protocol-Version": version,
        "Mcp-Method": "tools/call",
        "Mcp-Name": "attendance_calculate",
    }
    body = {"jsonrpc": "2.0", "id": "smoke", "method": "tools/call", "params": params}
    response = request(client, "POST", "/mcp", token=token, payload=body, extra=headers)
    result = object_map(object_map(TypeAdapter(object).validate_json(response.content))["result"])
    if object_map(result["structuredContent"])["recovery_classes"] != 4:
        raise ValueError("MCP calculation mismatch")
    if modern and result.get("resultType") != "complete":
        raise ValueError("Modern result not complete")
    if modern:
        request(
            client,
            "POST",
            "/mcp",
            token=token,
            payload=body,
            extra=headers | {"Mcp-Name": "campus_ask"},
            expected=400,
        )


def local_smoke(client: httpx.Client, local: LocalState) -> dict[str, object]:
    from icalendar import Calendar
    from pypdf import PdfReader

    # Confirm container identity before any state-changing control or HTTP mutation.
    identity = command(local, ["ps", "-q", "api"]).strip()
    if not re.fullmatch("[a-f0-9]{64}", identity):
        raise ValueError("Owned local stack unavailable")
    remote_control(local, "reset")
    issued = ApiTokenResponse.model_validate_json(
        request(
            client, "POST", "/api/v1/auth/student", payload={"branch": "CSE_AIML", "semester": 3}
        ).content
    )
    token = issued.access_token
    parent = "00-" + "a" * 32 + "-" + "b" * 16 + "-01"
    update = {
        "classes_held": 40,
        "classes_attended": 29,
        "min_required_pct": 75,
        "expected_version": 0,
    }
    saved = AttendanceView.model_validate_json(
        request(
            client,
            "PUT",
            "/api/v1/attendance/SYSTEM_SMOKE",
            token=token,
            payload=update,
            extra={"traceparent": parent},
        ).content
    )
    if saved.calculation.recovery_classes != 4 or saved.version != 1:
        raise ValueError("Attendance golden mismatch")
    command(local, ["restart", "api"])
    deadline = time.monotonic() + 45
    while True:
        try:
            response = client.get("/health/ready")
            if response.status_code == 200:
                Readiness.model_validate_json(response.content)
                break
        except httpx.TransportError:
            pass
        if time.monotonic() >= deadline:
            raise TimeoutError("Restart readiness deadline")
        time.sleep(0.2)
    rows = TypeAdapter(list[AttendanceView]).validate_json(
        request(client, "GET", "/api/v1/attendance", token=token).content
    )
    if rows != [saved]:
        raise ValueError("Same-session restart durability failed")
    request(
        client, "PUT", "/api/v1/attendance/SYSTEM_SMOKE", token=token, payload=update, expected=409
    )
    other = ApiTokenResponse.model_validate_json(
        request(
            client, "POST", "/api/v1/auth/student", payload={"branch": "CSE_AIML", "semester": 3}
        ).content
    )
    if request(client, "GET", "/api/v1/attendance", token=other.access_token).json() != []:
        raise ValueError("Cross-owner leak")
    conflicts = TypeAdapter(list[Conflict]).validate_json(
        request(
            client, "GET", "/api/v1/conflicts?from=2030-01-07&to=2030-01-12", token=token
        ).content
    )
    if len(conflicts) != 3:
        raise ValueError("Synthetic conflict fixture mismatch")
    response = request(
        client, "GET", "/api/v1/calendar.ics?from=2030-01-07&to=2030-01-12", token=token
    )
    calendar = Calendar.from_ical(response.content)
    events = calendar.walk("VEVENT")
    if (
        len(events) != 6
        or len({str(item["UID"]) for item in events}) != 6
        or "text/calendar" not in response.headers.get("content-type", "")
    ):
        raise ValueError("ICS parse or content type mismatch")
    answer = Answer.model_validate_json(
        request(client, "POST", "/api/v1/chat", token=token, payload={"question": QUESTION}).content
    )
    if answer.mode != "extractive" or not answer.citations or "73%" not in answer.text:
        raise ValueError("Cited extractive answer missing")
    source = DocumentPage.model_validate_json(
        request(client, "GET", "/api/v1/documents/BROWSER_PUBLIC/pages/2", token=token).content
    )
    if source.pdf_endpoint != "/api/v1/documents/BROWSER_PUBLIC/file":
        raise ValueError("Unexpected private PDF endpoint")
    pdf = request(client, "GET", source.pdf_endpoint, token=token)
    parsed = PdfReader(io.BytesIO(pdf.content))
    if (
        len(parsed.pages) != 2
        or "73%" not in (parsed.pages[1].extract_text() or "")
        or "content-security-policy" in pdf.headers
    ):
        raise ValueError("Private source PDF boundary failed")
    for modern in (False, True):
        mcp(client, token, modern)
    request(
        client,
        "POST",
        "/api/v1/chat",
        token=token,
        payload={"question": QUESTION, "role": "faculty", "filter": "x or 1=1"},
        expected=422,
    )
    request(client, "GET", "/api/v1/attendance", token="forged.signature.token", expected=401)
    expired = remote_control(local, "expired")
    if not isinstance(expired, str):
        raise ValueError("Invalid private control result")
    request(client, "GET", "/api/v1/attendance", token=expired, expected=401)
    request(
        client,
        "GET",
        "/api/v1/attendance",
        token=token,
        extra={"Origin": "https://hostile.invalid"},
        expected=403,
    )
    request(
        client,
        "GET",
        "/api/v1/attendance",
        token=token,
        extra={"Host": "hostile.invalid"},
        expected=400,
    )
    disabled = client.post(
        "/webhooks/telegram", content=b"{", headers={"Content-Type": "application/json"}
    )
    if disabled.status_code != 503:
        raise ValueError("Disabled webhook parsed malformed input")
    request(
        client,
        "POST",
        "/api/v1/schedule",
        token=token,
        payload={
            "kind": "exam",
            "title": "Synthetic denied event",
            "provenance": "manual",
            "starts_at": "2030-01-08T09:00:00+05:30",
            "ends_at": "2030-01-08T10:00:00+05:30",
        },
        expected=403,
    )
    for _ in range(65):
        response = client.get("/api/v1/attendance", headers={"Authorization": "Bearer " + token})
        if response.status_code == 429:
            retry = response.headers.get("retry-after", "")
            if not retry.isdigit() or not 1 <= int(retry) <= 60:
                raise ValueError("Invalid limiter retry")
            break
    else:
        raise ValueError("Limiter not enforced")
    tokens = TypeAdapter(list[str]).validate_python(remote_control(local, "preissue"))

    def measure(index: int) -> float:
        started = time.perf_counter()
        request(client, "GET", "/api/v1/attendance", token=tokens[index // 10])
        return (time.perf_counter() - started) * 1000

    # Interleave ten requests per identity across the fixed ten-worker pool.
    order = [subject * 10 + request_id for request_id in range(10) for subject in range(10)]
    with ThreadPoolExecutor(max_workers=10) as pool:
        timings = list(pool.map(measure, order))
    p95 = sorted(timings)[math.ceil(0.95 * len(timings)) - 1]
    snapshot = object_map(remote_control(local, "snapshot"))
    if not isinstance(snapshot["correlated_spans"], int) or snapshot["correlated_spans"] < 1:
        raise ValueError("Correlated local spans missing")
    return {
        "attendance_restart": "same-session40/29/v1",
        "authenticated_reads": True,
        "conflicts": len(conflicts),
        "ics_events": len(events),
        "source_pdf_pages": len(parsed.pages),
        "mcp_profiles": 2,
        "limiter": "enforced",
        "telegram": "disabled503-before-parse",
        "correlated_spans": snapshot["correlated_spans"],
        "requests": 100,
        "concurrency": 10,
        "p95_ms": round(p95, 3),
        "median_ms": round(statistics.median(timings), 3),
        "target_ms": 200,
        "target_met": p95 < 200,
        "machine": platform.machine(),
        "cpu_count": os.cpu_count(),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url")
    parser.add_argument("--profile", choices=("local", "production"))
    parser.add_argument("--state", type=Path, default=os.environ.get("UNIPULSE_SMOKE_STATE"))
    parser.add_argument("--prepare-local", type=Path)
    parser.add_argument(
        "--control", choices=("reset", "snapshot", "expired", "hide-public", "preissue", "restart")
    )
    parser.add_argument("--control-root", type=Path, default=Path("/data"))
    args = parser.parse_args()
    try:
        if args.prepare_local:
            prepare_local(args.prepare_local, ROOT / "var/models")
            print('{"prepared":"disposable-local-state"}')
            return 0
        if args.control == "restart" and args.state:
            local = load_state(args.state)
            command(local, ["restart", "api"])
            with httpx.Client(
                base_url="http://127.0.0.1:8080", timeout=3, trust_env=False
            ) as client:
                deadline = time.monotonic() + 45
                while time.monotonic() < deadline:
                    try:
                        if client.get("/health/ready").status_code == 200:
                            print('{"restarted":true}')
                            return 0
                    except httpx.HTTPError:
                        pass
                    time.sleep(0.2)
            raise TimeoutError("Restart deadline")
        if args.control:
            result = (
                remote_control(load_state(args.state), args.control)
                if args.state
                else control(args.control_root, args.control)
            )
            print(json.dumps(result))
            return 0
        if not args.profile or not args.base_url:
            raise ValueError("Profile and base URL required")
        origin = validate_url(args.base_url, args.profile)
        with httpx.Client(
            base_url=origin,
            timeout=httpx.Timeout(15, connect=3),
            follow_redirects=False,
            trust_env=False,
            limits=httpx.Limits(max_connections=10),
        ) as client:
            report = public_smoke(
                client,
                os.environ.get("UNIPULSE_ACCESS_TOKEN"),
                production=args.profile == "production",
            )
            if args.profile == "local":
                if args.state is None:
                    raise ValueError("Owned local state descriptor required")
                report.update(local_smoke(client, load_state(args.state)))
        report["profile"] = args.profile
        print(json.dumps(report, sort_keys=True))
        return 0 if report.get("target_met", True) else 1
    except (OSError, ValueError, RuntimeError, httpx.HTTPError, sqlite3.Error, TimeoutError):
        print('{"smoke":"failed","details":"withheld"}')
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
