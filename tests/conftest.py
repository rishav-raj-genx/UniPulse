import secrets
from collections.abc import Iterator, Sequence
from datetime import UTC, datetime, timedelta, tzinfo
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi import FastAPI
from pydantic import SecretStr
from starlette.testclient import TestClient

from unipulse import Settings
from unipulse.api import create_app
from unipulse.api.dependencies import ApiServices
from unipulse.db import Database
from unipulse.models import Principal
from unipulse.rag.contracts import DegradedReason, RetrievalError, Vector
from unipulse.rag.local_search import LocalSearch
from unipulse.repositories import SessionRepository


@pytest.fixture(autouse=True)
def isolated_environment(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    import os

    names = {name.upper() for name in Settings.model_fields}
    for name in tuple(os.environ):
        if name.upper() in names:
            monkeypatch.delenv(name)
    monkeypatch.chdir(tmp_path)


@pytest.fixture
def jwt_secret() -> SecretStr:
    return SecretStr(secrets.token_urlsafe(32))


@pytest.fixture
def now() -> datetime:
    return datetime(2026, 12, 6, 0, 0, tzinfo=UTC)


@pytest.fixture
def principal(now: datetime) -> Principal:
    return Principal(
        subject=uuid4(),
        role="student",
        branch="CSE_AIML",
        semester=3,
        jti=uuid4(),
        expires_at=now + timedelta(hours=1),
    )


@pytest.fixture
def database(tmp_path: Path, now: datetime) -> Database:
    database = Database(tmp_path / "test.sqlite3", clock=lambda: now)
    database.initialize()
    return database


@pytest.fixture
def seed_path() -> Path:
    return Path(__file__).resolve().parents[1] / "data" / "seed.json"


@pytest.fixture
def auth_settings(jwt_secret: SecretStr) -> Settings:
    return Settings(jwt_secret=jwt_secret, app_env="test")


@pytest.fixture
def staff_passcode() -> SecretStr:
    return SecretStr(secrets.token_urlsafe(24))


@pytest.fixture
def staff_settings(auth_settings: Settings, staff_passcode: SecretStr) -> Settings:
    from argon2 import PasswordHasher

    encoded = PasswordHasher().hash(staff_passcode.get_secret_value())
    return Settings(
        jwt_secret=auth_settings.jwt_secret,
        app_env="test",
        cr_passcode_hash=encoded,
        faculty_passcode_hash=encoded,
    )


@pytest.fixture
def auth_sessions(database: Database, monkeypatch: pytest.MonkeyPatch) -> SessionRepository:
    import jwt.api_jwt

    class FixedDatetime(datetime):
        @classmethod
        def now(cls, tz: tzinfo | None = None) -> datetime:
            value = database.clock()
            return value.astimezone(tz) if tz is not None else value.replace(tzinfo=None)

    monkeypatch.setattr(jwt.api_jwt, "datetime", FixedDatetime)
    return SessionRepository(database)


@pytest.fixture
def api_services(
    database: Database,
    auth_sessions: SessionRepository,
    staff_settings: Settings,
    embeddings: "FixedEmbeddings",
    tmp_path: Path,
) -> ApiServices:
    config = staff_settings.model_copy(
        update={
            "database_path": database.path,
            "document_root": tmp_path / "documents",
            "model_cache_dir": tmp_path / "models",
            "telemetry_backend": "local",
        }
    )
    return ApiServices(config, database=database, embeddings=embeddings)


@pytest.fixture
def api_app(api_services: ApiServices) -> FastAPI:
    return create_app(api_services.settings, services_factory=lambda _: api_services)


@pytest.fixture
def api_client(api_app: FastAPI) -> Iterator[TestClient]:
    with TestClient(api_app, raise_server_exceptions=False) as client:
        yield client


class FixedEmbeddings:
    """Explicit unit-test vector injection; no semantic-model evidence."""

    dimension = 2
    fingerprint = "a" * 64

    def __init__(self) -> None:
        self.unavailable = False

    async def embed_query(self, text: str) -> Vector:
        if self.unavailable:
            raise RetrievalError(DegradedReason.LOCAL_MODEL_UNAVAILABLE)
        return (0.0, 1.0) if text == "vertical" else (1.0, 0.0)

    async def embed_documents(self, texts: Sequence[str]) -> tuple[Vector, ...]:
        return tuple([await self.embed_query(text) for text in texts])


@pytest.fixture
def embeddings() -> FixedEmbeddings:
    return FixedEmbeddings()


@pytest.fixture
def local_search(database: Database, embeddings: FixedEmbeddings) -> LocalSearch:
    return LocalSearch(database, embeddings)


def _clear_e2e_environment() -> None:
    import os

    for name in tuple(os.environ):
        if name.upper() in {field.upper() for field in Settings.model_fields}:
            os.environ.pop(name)


def e2e_control(folder: Path, action: str, argument: str = "") -> object:
    """Out-of-band test setup/inspection, never an application REST substitute."""
    import json
    import sqlite3

    _clear_e2e_environment()
    state_file = folder / "state.json"
    if state_file.is_file() and action not in ("parse-ics", "parse-pdf"):
        import subprocess
        import sys

        root = Path(__file__).resolve().parents[1]
        result = subprocess.run(
            [
                sys.executable,
                str(root / "scripts/smoke.py"),
                "--state",
                str(state_file),
                "--control",
                action,
            ],
            cwd=root,
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
        if result.returncode:
            raise RuntimeError("Container E2E control failed; private output withheld")
        return json.loads(result.stdout)
    target = folder / "browser.sqlite3"
    if action == "reset":
        with sqlite3.connect(folder / "baseline.sqlite3") as source:
            with sqlite3.connect(target) as destination:
                source.backup(destination)
        return {"reset": True}
    if action == "snapshot":
        with sqlite3.connect(target) as connection:
            connection.row_factory = sqlite3.Row
            return {
                "attendance": [
                    dict(row)
                    for row in connection.execute(
                        "SELECT subject,course_id,held,attended,target,version "
                        "FROM attendance ORDER BY subject,course_id"
                    )
                ],
                "events": [
                    dict(row)
                    for row in connection.execute(
                        "SELECT event_id,title,version FROM events ORDER BY event_id"
                    )
                ],
                "sessions": connection.execute("SELECT count(*) FROM auth_sessions").fetchone()[0],
                "revoked": connection.execute(
                    "SELECT count(*) FROM auth_sessions WHERE revoked_at IS NOT NULL"
                ).fetchone()[0],
                "cache": connection.execute("SELECT count(*) FROM response_cache").fetchone()[0],
                "documents": [
                    dict(row)
                    for row in connection.execute(
                        "SELECT doc_id,version,allowed_roles,active FROM documents ORDER BY doc_id"
                    )
                ],
                "generation": connection.execute(
                    "SELECT generation FROM corpus_state WHERE singleton=1"
                ).fetchone()[0],
            }
    if action == "expired":
        from unipulse.auth import issue_student_token
        from unipulse.models import StudentTokenRequest

        secret = json.loads((folder / "secrets.json").read_text())["jwt"]
        settings = Settings(jwt_secret=SecretStr(secret), app_env="test")
        database = Database(target, clock=lambda: datetime.now(UTC) - timedelta(hours=2))
        issued = issue_student_token(
            StudentTokenRequest(branch="CSE_AIML", semester=3),
            settings=settings,
            sessions=SessionRepository(database),
        )
        return issued.access_token.get_secret_value()
    if action == "hide-public":
        import asyncio

        from unipulse.rag.ingest import ManifestEntry

        root = Path(__file__).resolve().parents[1]
        secret = json.loads((folder / "secrets.json").read_text())["jwt"]
        services = ApiServices(
            Settings(
                jwt_secret=SecretStr(secret),
                app_env="test",
                database_path=target,
                document_root=folder / "documents",
                model_cache_dir=root / "var/models",
                llm_mode="extractive",
                allow_remote_ai=False,
                telemetry_backend="local",
            )
        )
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
                await services.ingest.ingest(entry, input_root=folder)
            finally:
                await services.close()

        asyncio.run(narrow())
        return {"hidden": True}
    if action == "parse-ics":
        from icalendar import Calendar

        calendar = Calendar.from_ical(Path(argument).read_bytes())
        return [
            {
                "uid": str(item["UID"]),
                "start": item.decoded("DTSTART").isoformat(),
                "end": item.decoded("DTEND").isoformat(),
            }
            for item in calendar.walk("VEVENT")
        ]
    if action == "parse-pdf":
        from pypdf import PdfReader

        reader = PdfReader(argument)
        return {"pages": len(reader.pages), "text": [page.extract_text() for page in reader.pages]}
    raise ValueError("Unknown E2E control action")


def e2e_server() -> None:
    import asyncio
    import json
    import os
    import signal
    import sqlite3
    import subprocess
    import tempfile

    import uvicorn
    from argon2 import PasswordHasher
    from reportlab.pdfgen.canvas import Canvas

    from unipulse.rag.ingest import ManifestEntry
    from unipulse.seed import seed_database

    root = Path(__file__).resolve().parents[1]
    descriptor = root / "web/playwright-report/harness.json"
    # Inherited operator credentials/configuration must never enter this harness.
    _clear_e2e_environment()
    preview: subprocess.Popen[bytes] | None = None
    with tempfile.TemporaryDirectory(prefix="unipulse-browser-") as temporary:
        folder = Path(temporary)
        passcode = secrets.token_urlsafe(24)
        secret = secrets.token_urlsafe(48)
        encoded = PasswordHasher().hash(passcode)
        settings = Settings(
            app_env="test",
            jwt_secret=SecretStr(secret),
            database_path=folder / "browser.sqlite3",
            document_root=folder / "documents",
            model_cache_dir=root / "var/models",
            faculty_passcode_hash=SecretStr(encoded),
            cr_passcode_hash=SecretStr(encoded),
            cors_origins=("https://127.0.0.1:4173",),
            llm_mode="extractive",
            allow_remote_ai=False,
            free_tier_confirmed=False,
            telemetry_backend="local",
        )
        services = ApiServices(settings)
        services.database.initialize()
        seed = json.loads((root / "data/seed.json").read_text())
        seed["events"][0]["description"] = (
            '<img src=x onerror="window.__hostile=1"> Synthetic: inert hostile text.'
        )
        seed_path = folder / "seed.json"
        seed_path.write_text(json.dumps(seed))
        seed_database(services.database, seed_path)
        for doc_id, text, roles in (
            (
                "BROWSER_PUBLIC",
                "Synthetic: the laboratory attendance target is 73%.",
                ["student", "cr", "faculty"],
            ),
            (
                "BROWSER_PRIVATE",
                "Synthetic: the confidential fellowship deadline is 91 days.",
                ["faculty"],
            ),
        ):
            pdf = folder / f"{doc_id}.pdf"
            canvas = Canvas(str(pdf))
            canvas.drawString(40, 700, "Synthetic: browser corpus cover.")
            canvas.showPage()
            canvas.drawString(40, 700, text)
            canvas.save()
            entry = ManifestEntry(
                doc_id=doc_id,
                path=pdf.name,
                title=(
                    "Synthetic: <script>window.__hostile=1</script> lab circular"
                    if doc_id == "BROWSER_PUBLIC"
                    else "Synthetic: private fellowship circular"
                ),
                branch="CSE_AIML",
                semester=3,
                allowed_roles=roles,
                provenance="synthetic",
            )
            asyncio.run(services.ingest.ingest(entry, input_root=folder))
        with (
            services.database.connect() as source,
            sqlite3.connect(folder / "baseline.sqlite3") as baseline,
        ):
            source.backup(baseline)
        (folder / "secrets.json").write_text(json.dumps({"jwt": secret, "passcode": passcode}))
        (folder / "secrets.json").chmod(0o600)
        subprocess.run(
            [
                "openssl",
                "req",
                "-x509",
                "-newkey",
                "rsa:2048",
                "-nodes",
                "-days",
                "1",
                "-keyout",
                str(folder / "key.pem"),
                "-out",
                str(folder / "cert.pem"),
                "-subj",
                "/CN=127.0.0.1",
                "-addext",
                "subjectAltName=IP:127.0.0.1",
            ],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        child_env = {
            **os.environ,
            "VITE_API_BASE_URL": "https://127.0.0.1:4173",
            "UNIPULSE_E2E_CERT_DIR": str(folder),
            "VITE_UNUSED_SECRET": secret,
            "E2E_SERVER_ONLY_CANARY": passcode,
        }
        descriptor.parent.mkdir(parents=True, exist_ok=True)
        descriptor.write_text(json.dumps({"folder": str(folder)}))
        server = uvicorn.Server(
            uvicorn.Config(
                create_app(settings, services_factory=lambda _: services),
                host="127.0.0.1",
                port=4174,
                access_log=False,
                log_level="warning",
                proxy_headers=False,
            )
        )

        def stop(_signum: int, _frame: object) -> None:
            server.should_exit = True

        signal.signal(signal.SIGTERM, stop)
        signal.signal(signal.SIGINT, stop)
        try:
            subprocess.run(["pnpm", "--dir", "web", "build"], cwd=root, env=child_env, check=True)
            for asset in (root / "web/dist").rglob("*"):
                if asset.is_file() and asset.suffix in {".js", ".css", ".html", ".json"}:
                    content = asset.read_bytes()
                    if secret.encode() in content or passcode.encode() in content:
                        raise RuntimeError("Server-only canary leaked into production assets")
            preview = subprocess.Popen(
                ["pnpm", "--dir", "web", "preview", "--host", "127.0.0.1"], cwd=root, env=child_env
            )
            server.run()
        finally:
            if preview is not None:
                preview.terminate()
                try:
                    preview.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    preview.kill()
                    preview.wait(timeout=5)
            descriptor.unlink(missing_ok=True)


if __name__ == "__main__":
    import json
    import sys

    if sys.argv[1:] == ["--e2e-server"]:
        e2e_server()
    elif len(sys.argv) in (4, 5) and sys.argv[1] == "--e2e-control":
        print(
            json.dumps(
                e2e_control(
                    Path(sys.argv[2]), sys.argv[3], sys.argv[4] if len(sys.argv) == 5 else ""
                )
            )
        )
    else:
        raise SystemExit("Use --e2e-server or --e2e-control folder action [argument]")
