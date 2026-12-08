"""Real SQLite/model/app recovery; provider HTTP responses are explicit test fixtures."""

import hashlib
import importlib.util
import json
import shutil
import socket
import sqlite3
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import ModuleType

import httpx
import pytest
import uvicorn
from pydantic import SecretStr
from starlette.testclient import TestClient

from unipulse.api import create_app
from unipulse.api.dependencies import ApiServices
from unipulse.config import Settings
from unipulse.db import Database, SchemaVersionError, utc_text
from unipulse.telemetry import DiagnosticCode, Telemetry

ROOT = Path(__file__).resolve().parents[1]
IMAGE = "sha256:" + "a" * 64
SOURCE = "b" * 40


def script(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / (name + ".py"))
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


backup = script("backup")
smoke = script("smoke")


@pytest.fixture(scope="module")
def prepared(tmp_path_factory: pytest.TempPathFactory) -> Path:
    folder = tmp_path_factory.mktemp("system-parent") / "fixture"
    smoke.prepare_local(folder, ROOT / "var/models", project="unipulse-p54-unit")
    return folder


@pytest.fixture
def data(prepared: Path, tmp_path: Path) -> Path:
    target = tmp_path / "data"
    shutil.copytree(prepared / "data", target)
    # Store bindings/locks are process-local metadata, not portable backup state.
    for path in (target / "documents").glob(".*"):
        path.unlink()
    return target


def settings(prepared: Path, data: Path) -> Settings:
    secret = json.loads((prepared / "secrets.json").read_text())["jwt"]
    return Settings(
        app_env="test",
        jwt_secret=SecretStr(secret),
        database_path=data / "unipulse.sqlite3",
        document_root=data / "documents",
        model_cache_dir=data / "models",
        telemetry_backend="local",
    )


def app_client(prepared: Path, data: Path) -> TestClient:
    config = settings(prepared, data)
    return TestClient(
        create_app(config), raise_server_exceptions=False, client=("127.0.0.1", 32000)
    )


def snapshot(data: Path, output: Path) -> object:
    return backup.create_snapshot(
        data, output, source_sha=SOURCE, image_digest=IMAGE, quiesced=True
    )


def login(client: TestClient) -> str:
    response = client.post("/api/v1/auth/student", json={"branch": "CSE_AIML", "semester": 3})
    assert response.status_code == 200
    return str(response.json()["access_token"])


def test_snapshot_online_wal_restores_identity_attendance_cache_acl_and_pdf(
    prepared: Path, data: Path, tmp_path: Path
) -> None:
    with app_client(prepared, data) as client:
        token = login(client)
        headers = {"Authorization": "Bearer " + token}
        response = client.put(
            "/api/v1/attendance/RESTORE",
            headers=headers,
            json={"classes_held": 40, "classes_attended": 29, "expected_version": 0},
        )
        assert response.status_code == 200
        saved = response.json()
        answer = client.post("/api/v1/chat", headers=headers, json={"question": smoke.QUESTION})
        assert answer.status_code == 200 and answer.json()["cache_hit"] is False
        assert "73%" in answer.json()["text"]
        with sqlite3.connect(data / "unipulse.sqlite3") as connection:
            assert connection.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
            assert connection.execute("SELECT count(*) FROM response_cache").fetchone()[0] == 1
        snap = tmp_path / "snapshot"
        original = snapshot(data, snap)
        restored = tmp_path / "restored"
        backup.restore_snapshot(snap, restored, expected_image=IMAGE)
        assert backup.check_database(restored / "unipulse.sqlite3") == original.state
    with app_client(prepared, restored) as client:
        assert client.get("/health/ready").status_code == 200
        assert client.get("/api/v1/auth/me", headers=headers).status_code == 200
        assert client.get("/api/v1/attendance", headers=headers).json() == [saved]
        hit = client.post("/api/v1/chat", headers=headers, json={"question": smoke.QUESTION})
        assert hit.status_code == 200 and hit.json()["cache_hit"] is True
        assert hit.json()["corpus_generation"] == answer.json()["corpus_generation"]
        pdf = client.get("/api/v1/documents/BROWSER_PUBLIC/file", headers=headers)
        assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF-")
        assert (
            client.get("/api/v1/documents/BROWSER_PRIVATE/file", headers=headers).status_code == 404
        )
    assert (snap.stat().st_mode & 0o777) == 0o700
    assert all((p.stat().st_mode & 0o077) == 0 for p in snap.rglob("*") if p.is_file())
    expected_binding = (
        hashlib.sha256(str(restored / "unipulse.sqlite3").encode()).hexdigest().encode()
    )
    assert (restored / "documents/.database").read_bytes() == expected_binding


def test_standalone_backup_and_verify_commands(prepared: Path, data: Path, tmp_path: Path) -> None:
    snap, restored = tmp_path / "standalone", tmp_path / "restored"
    for args in (
        [
            "scripts/backup.py",
            "--data",
            str(data),
            "--output",
            str(snap),
            "--source-sha",
            SOURCE,
            "--image-digest",
            IMAGE,
            "--quiesced",
        ],
        [
            "scripts/verify_backup.py",
            "--snapshot",
            str(snap),
            "--restore",
            str(restored),
            "--expected-image",
            IMAGE,
        ],
    ):
        result = subprocess.run(
            [sys.executable, *args], cwd=ROOT, text=True, capture_output=True, timeout=60
        )
        assert result.returncode == 0, "Standalone backup/restore failed; output withheld"
        assert json.loads(result.stdout)
    assert backup.check_database(restored / "unipulse.sqlite3") == backup.check_database(
        snap / "database.sqlite3"
    )


@pytest.mark.parametrize("failure", ["pdf", "model", "database", "symlink", "extra", "path"])
def test_snapshot_corruption_and_path_changes_fail_closed(
    data: Path, tmp_path: Path, failure: str
) -> None:
    snap = tmp_path / "snapshot"
    snapshot(data, snap)
    manifest = json.loads((snap / "snapshot.json").read_text())
    if failure in ("pdf", "model", "database"):
        path = next(
            p
            for p in snap.rglob("*")
            if p.is_file()
            and (
                p.suffix == ".pdf"
                if failure == "pdf"
                else p.suffix == ".onnx"
                if failure == "model"
                else p.name == "database.sqlite3"
            )
        )
        with path.open("ab") as out:
            out.write(b"corruption")
    elif failure == "symlink":
        target = next((snap / "documents").glob("*.pdf"))
        target.unlink()
        target.symlink_to(data / "documents" / target.name)
    elif failure == "extra":
        (snap / "private.env").write_text("synthetic-canary")
    else:
        manifest["files"]["../escape"] = "a" * 64
        (snap / "snapshot.json").write_text(json.dumps(manifest))
    with pytest.raises((ValueError, OSError)):
        backup.restore_snapshot(snap, tmp_path / "rejected", expected_image=IMAGE)
    assert not (tmp_path / "rejected").exists()


def test_backup_requires_quiescence_and_existing_outputs_are_never_deleted(
    data: Path, tmp_path: Path
) -> None:
    existing = tmp_path / "existing"
    existing.mkdir()
    sentinel = existing / "preserve"
    sentinel.write_text("owned-by-user")
    with pytest.raises(ValueError):
        snapshot(data, existing)
    assert sentinel.read_text() == "owned-by-user"
    with pytest.raises(ValueError):
        backup.create_snapshot(
            data, tmp_path / "not-quiesced", source_sha=SOURCE, image_digest=IMAGE, quiesced=False
        )


def test_matching_image_required_and_failed_migration_recovers_previous_state(
    data: Path, tmp_path: Path
) -> None:
    snap = tmp_path / "snapshot"
    saved = snapshot(data, snap)
    with pytest.raises(ValueError):
        backup.restore_snapshot(snap, tmp_path / "wrong-image", expected_image="sha256:" + "c" * 64)
    with sqlite3.connect(data / "unipulse.sqlite3") as db:
        db.execute("PRAGMA user_version=7")
    with pytest.raises(SchemaVersionError):
        Database(data / "unipulse.sqlite3").initialize()
    restored = tmp_path / "rollback"
    backup.restore_snapshot(snap, restored, expected_image=IMAGE)
    Database(restored / "unipulse.sqlite3").initialize()
    assert backup.check_database(restored / "unipulse.sqlite3") == saved.state
    with sqlite3.connect(data / "unipulse.sqlite3") as failed:
        assert failed.execute("PRAGMA user_version").fetchone()[0] == 7


def test_backup_write_reservation_blocks_other_writers(
    data: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    original = backup.copy_private
    observed: list[bool] = []

    def copying(source: Path, target: Path) -> None:
        if not observed:
            with sqlite3.connect(data / "unipulse.sqlite3", timeout=0.01) as writer:
                with pytest.raises(sqlite3.OperationalError, match="locked"):
                    writer.execute("BEGIN IMMEDIATE")
            observed.append(True)
        original(source, target)

    monkeypatch.setattr(backup, "copy_private", copying)
    snapshot(data, tmp_path / "snapshot")
    assert observed == [True]


def test_lock_contention_leaves_no_partial_snapshot(data: Path, tmp_path: Path) -> None:
    with sqlite3.connect(data / "unipulse.sqlite3") as writer:
        writer.execute("BEGIN IMMEDIATE")
        with pytest.raises(sqlite3.OperationalError):
            snapshot(data, tmp_path / "rejected")
    assert not (tmp_path / "rejected").exists()


def test_cache_expiry_is_a_real_sqlite_miss(prepared: Path, data: Path) -> None:
    with app_client(prepared, data) as client:
        headers = {"Authorization": "Bearer " + login(client)}
        first = client.post("/api/v1/chat", headers=headers, json={"question": smoke.QUESTION})
        second = client.post("/api/v1/chat", headers=headers, json={"question": smoke.QUESTION})
        assert first.json()["cache_hit"] is False and second.json()["cache_hit"] is True
        with sqlite3.connect(data / "unipulse.sqlite3") as db:
            db.execute(
                "UPDATE response_cache SET created_at=?,expires_at=?",
                (
                    utc_text(datetime.now(UTC) - timedelta(days=2)),
                    utc_text(datetime.now(UTC) - timedelta(days=1)),
                ),
            )
        expired = client.post("/api/v1/chat", headers=headers, json={"question": smoke.QUESTION})
        assert expired.status_code == 200 and expired.json()["cache_hit"] is False


def test_read_only_telemetry_database_does_not_replace_business_result(
    prepared: Path, data: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    readonly = sqlite3.connect(
        (data / "unipulse.sqlite3").as_uri() + "?mode=ro", uri=True, check_same_thread=False
    )
    telemetry_database = Database(data / "unipulse.sqlite3")

    @contextmanager
    def connect_readonly() -> Iterator[sqlite3.Connection]:
        yield readonly

    monkeypatch.setattr(telemetry_database, "connect", connect_readonly)
    config = settings(prepared, data)
    services = ApiServices(config)
    services.telemetry = Telemetry(telemetry_database, backend="local")
    with TestClient(
        create_app(config, services_factory=lambda _: services), client=("127.0.0.1", 32000)
    ) as client:
        response = client.post("/api/v1/auth/student", json={"branch": "CSE_AIML", "semester": 3})
        assert response.status_code == 200
        assert DiagnosticCode.STORAGE_FAILED in services.telemetry.diagnostics
    readonly.close()


@pytest.mark.parametrize("failure", ["read-only", "missing-model"])
def test_actual_runtime_storage_failures_do_not_start_or_download(
    tmp_path: Path, failure: str
) -> None:
    env = tmp_path / "runtime.env"
    import secrets

    env.write_text(
        "JWT_SECRET="
        + secrets.token_urlsafe(48)
        + "\nAPP_ENV=test\nDATABASE_PATH=/data/new.sqlite3\nMODEL_CACHE_DIR=/data/models\n"
    )
    env.chmod(0o600)
    arguments = [
        "docker",
        "run",
        "--pull",
        "never",
        "--rm",
        "--network",
        "none",
        "--read-only",
        "--cap-drop",
        "ALL",
        "--security-opt",
        "no-new-privileges:true",
        "--env-file",
        str(env),
        "--tmpfs",
        "/tmp:mode=1777,size=16777216",
        "--tmpfs",
        "/data:uid=10001,gid=10001,mode=" + ("0555" if failure == "read-only" else "0700"),
        "unipulse-api:local-test",
        "unipulse",
        *(["db", "init"] if failure == "read-only" else ["models", "verify"]),
    ]
    result = subprocess.run(arguments, text=True, capture_output=True, timeout=30)
    assert result.returncode != 0 and "Downloading" not in result.stdout + result.stderr


@pytest.mark.parametrize(
    "url,profile",
    [
        ("http://public.example.org", "production"),
        ("https://localhost", "production"),
        ("http://127.0.0.1:8080/api", "local"),
        ("http://user:password@127.0.0.1:8080", "local"),
        ("http://127.0.0.1:8080?token=private", "local"),
        ("http://192.0.2.1:8080", "local"),
    ],
)
def test_smoke_url_validation_before_network(url: str, profile: str) -> None:
    with pytest.raises(ValueError):
        smoke.validate_url(url, profile)


@pytest.mark.loopback
def test_actual_loopback_http_public_smoke_is_read_only_and_both_mcp_profiles_work(
    prepared: Path, data: Path
) -> None:
    config = settings(prepared, data)
    app = create_app(config)
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    server = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=port, access_log=False, log_level="error")
    )
    thread = threading.Thread(target=lambda: server.run(sockets=[sock]), daemon=True)
    thread.start()
    try:
        deadline = time.monotonic() + 15
        while not server.started:
            assert time.monotonic() < deadline and thread.is_alive()
            threading.Event().wait(0.01)
        verbs: list[str] = []
        with httpx.Client(
            base_url=f"http://127.0.0.1:{port}",
            trust_env=False,
            event_hooks={"request": [lambda request: verbs.append(request.method)]},
        ) as client:
            with sqlite3.connect(data / "unipulse.sqlite3") as connection:
                before = backup.state(connection)
            assert smoke.public_smoke(client, None)["health"] == "ready"
            assert set(verbs) == {"GET"}
            with sqlite3.connect(data / "unipulse.sqlite3") as connection:
                assert backup.state(connection) == before
            issued = client.post("/api/v1/auth/student", json={"branch": "CSE_AIML", "semester": 3})
            assert issued.status_code == 200
            for modern in (False, True):
                smoke.mcp(client, issued.json()["access_token"], modern)
    finally:
        server.should_exit = True
        thread.join(15)
        sock.close()
    assert not thread.is_alive()


@pytest.mark.asyncio
async def test_provider_exhaustion_with_explicit_sdk_http_fixtures(
    auth_settings: Settings, now: datetime
) -> None:
    from test_providers import TEST_MODEL, Wire, adapters, request

    from unipulse.rag.providers import ProviderChain, ProviderCode

    config = auth_settings.model_copy(
        update={
            "allow_remote_ai": True,
            "free_tier_confirmed": True,
            "llm_mode": "live",
            "gemini_api_key": SecretStr("synthetic-provider-key"),
            "groq_api_key": SecretStr("synthetic-provider-key"),
            "gemini_chat_model": TEST_MODEL,
        }
    )
    wire = Wire()
    gemini, groq = await adapters(config, now, wire)
    wire.failures = {"gemini": [503], "groq": [429]}
    chain = ProviderChain(config, gemini=gemini, groq=groq)
    assert (await chain.generate(request())).candidate is None
    assert [call[0] for call in wire.calls] == ["gemini", "groq"]
    assert (await chain.generate(request())).degraded_reason == ProviderCode.CIRCUIT_OPEN
    assert len(wire.calls) == 2


def test_enabled_telegram_wrong_secret_is_rejected_before_malformed_json(
    api_services: ApiServices,
) -> None:
    config = Settings(
        app_env="test",
        jwt_secret=api_services.settings.jwt_secret,
        database_path=api_services.database.path,
        document_root=api_services.settings.document_root,
        model_cache_dir=api_services.settings.model_cache_dir,
        telemetry_backend="local",
        telegram_bot_token=SecretStr("123456:synthetic-test-token"),
        telegram_webhook_secret=SecretStr("synthetic-test-secret-which-is-at-least32"),
    )
    services = ApiServices(
        config, database=api_services.database, embeddings=api_services.embeddings
    )
    with TestClient(
        create_app(config, services_factory=lambda _: services), client=("127.0.0.1", 32000)
    ) as client:
        response = client.post(
            "/webhooks/telegram",
            content=b"{",
            headers={
                "Content-Type": "application/json",
                "X-Telegram-Bot-Api-Secret-Token": "wrong",
            },
        )
        assert response.status_code == 403
        with services.database.connect() as db:
            assert db.execute("SELECT count(*) FROM telegram_updates").fetchone()[0] == 0
            assert db.execute("SELECT count(*) FROM telegram_outbox").fetchone()[0] == 0


def test_production_entrypoint_only_performs_bounded_read_only_requests(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[str] = []

    def respond(request: httpx.Request) -> httpx.Response:
        calls.append(request.method)
        payload = (
            {"status": "ok"}
            if request.url.path == "/health/live"
            else {"status": "ready", "database_ready": True, "local_model_ready": True}
        )
        return httpx.Response(
            200,
            json=payload,
            headers={
                "Cache-Control": "private, no-store",
                "X-Content-Type-Options": "nosniff",
                "X-Frame-Options": "DENY",
                "Strict-Transport-Security": "max-age=31536000",
            },
        )

    client = httpx.Client(
        base_url="https://api.example.org", transport=httpx.MockTransport(respond)
    )
    monkeypatch.setattr(smoke.httpx, "Client", lambda **kwargs: client)
    monkeypatch.delenv("UNIPULSE_ACCESS_TOKEN", raising=False)
    monkeypatch.setattr(
        sys,
        "argv",
        ["smoke.py", "--base-url", "https://api.example.org", "--profile", "production"],
    )
    assert smoke.main() == 0
    assert calls and set(calls) == {"GET"}


def test_actual_docker_rollback_subpath_metadata_and_model_cache(
    data: Path, tmp_path: Path
) -> None:
    import io
    import tarfile
    from uuid import uuid4

    snap, restored = tmp_path / "snapshot", tmp_path / "restored"
    snapshot(data, snap)
    backup.restore_snapshot(snap, restored, expected_image=IMAGE)
    identity = uuid4().hex
    volume, container = "unipulse-p54-test-" + identity, "unipulse-p54-probe-" + identity
    subpath = ".rollback-1-1"

    def docker(*args: str, input_bytes: bytes | None = None) -> bytes:
        result = subprocess.run(
            ["docker", *args], input=input_bytes, capture_output=True, timeout=45
        )
        assert result.returncode == 0, "Owned restore-container operation failed; output withheld"
        return result.stdout

    docker("volume", "create", "--label", "unipulse.test=" + identity, volume)
    created = False
    try:
        archive = io.BytesIO()
        with tarfile.open(fileobj=archive, mode="w") as target:
            target.add(restored, arcname=subpath)
        docker(
            "run",
            "--pull",
            "never",
            "--rm",
            "--read-only",
            "--network",
            "none",
            "-i",
            "--mount",
            f"type=volume,src={volume},dst=/data",
            "unipulse-api:local-test",
            "tar",
            "-xf",
            "-",
            "-C",
            "/data",
            input_bytes=archive.getvalue(),
        )
        docker(
            "create",
            "--pull",
            "never",
            "--name",
            container,
            "--read-only",
            "--network",
            "none",
            "--tmpfs",
            "/tmp:mode=1777,size=16777216",
            "--mount",
            f"type=volume,src={volume},dst=/data,volume-subpath={subpath}",
            "unipulse-api:local-test",
            "python",
            "-c",
            "import asyncio; from pathlib import Path; "
            "from unipulse.rag.embeddings import LocalEmbeddings; "
            "from unipulse.db import Database; "
            "d=Database(Path('/data/unipulse.sqlite3')); d.initialize(); "
            "print(len(asyncio.run(LocalEmbeddings(Path('/data/models'))"
            ".embed_query('synthetic restore'))))",
        )
        created = True
        info = json.loads(docker("inspect", container))[0]
        mount = next(item for item in info["Mounts"] if item["Destination"] == "/data")
        options = next(item for item in info["HostConfig"]["Mounts"] if item["Target"] == "/data")
        assert options["VolumeOptions"]["Subpath"] == subpath
        mountpoint = json.loads(docker("volume", "inspect", volume))[0]["Mountpoint"]
        assert mount["Source"] in (mountpoint, mountpoint + "/" + subpath)
        assert info["Config"]["User"] == "10001:10001"
        assert docker("start", "-a", container).strip() == b"384"
    finally:
        if created:
            docker("rm", "-f", container)
        labels = json.loads(docker("volume", "inspect", volume))[0]["Labels"]
        assert labels["unipulse.test"] == identity
        docker("volume", "rm", volume)


def test_real_migration_failure_rolls_back_partial_schema_and_rows(
    prepared: Path, data: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with app_client(prepared, data) as client:
        bearer = login(client)
        assert (
            client.put(
                "/api/v1/attendance/MIGRATION",
                headers={"Authorization": "Bearer " + bearer},
                json={"classes_held": 40, "classes_attended": 29, "expected_version": 0},
            ).status_code
            == 200
        )
    path = data / "unipulse.sqlite3"
    with sqlite3.connect(path) as connection:
        connection.execute("ALTER TABLE telegram_outbox DROP COLUMN corpus_generation")
        connection.execute("PRAGMA user_version=5")
        before = backup.state(connection)

    class FailingMigration(sqlite3.Connection):
        def execute(self, statement: str, parameters: tuple[object, ...] = ()) -> sqlite3.Cursor:
            if statement.startswith("UPDATE telegram_outbox SET"):
                raise sqlite3.OperationalError("Synthetic migration failure after ALTER")
            return super().execute(statement, parameters)

    @contextmanager
    def connection() -> Iterator[sqlite3.Connection]:
        handle = sqlite3.connect(path, isolation_level=None, factory=FailingMigration)
        try:
            handle.execute("PRAGMA foreign_keys=ON")
            yield handle
        finally:
            handle.close()

    database = Database(path)
    monkeypatch.setattr(database, "connect", connection)
    with pytest.raises(sqlite3.OperationalError, match="Synthetic migration"):
        database.initialize()
    with sqlite3.connect(path) as handle:
        assert handle.execute("PRAGMA user_version").fetchone()[0] == 5
        assert "corpus_generation" not in {
            row[1] for row in handle.execute("PRAGMA table_info(telegram_outbox)")
        }
        assert backup.state(handle) == before
