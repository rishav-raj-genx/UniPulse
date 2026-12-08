import json
import secrets
import stat
from pathlib import Path

import httpx
import pytest
from argon2 import PasswordHasher
from conftest import FixedEmbeddings
from reportlab.pdfgen.canvas import Canvas
from typer.testing import CliRunner

from unipulse import cli
from unipulse.db import SCHEMA_VERSION, Database
from unipulse.rag.contracts import Answer

RUNNER = CliRunner()


@pytest.fixture
def cli_environment(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("JWT_SECRET", secrets.token_urlsafe(48))
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "cli.sqlite3"))
    monkeypatch.setenv("DOCUMENT_ROOT", str(tmp_path / "documents"))
    monkeypatch.setenv("MODEL_CACHE_DIR", str(tmp_path / "missing-models"))
    monkeypatch.setenv("TELEMETRY_BACKEND", "local")
    return tmp_path


def command(arguments: list[str], *, input_text: str | None = None, expected: int = 0) -> str:
    result = RUNNER.invoke(cli.app, arguments, input=input_text)
    assert result.exit_code == expected, result.output + repr(result.exception)
    return result.output


def pdf(path: Path, text: str) -> None:
    canvas = Canvas(str(path))
    canvas.drawString(40, 700, text)
    canvas.save()


def manifest(path: Path) -> None:
    path.write_text(
        json.dumps(
            [
                dict(
                    doc_id="SYNTHETIC",
                    path="synthetic.pdf",
                    title="Synthetic: CLI fixture",
                    branch="CSE_AIML",
                    semester=3,
                    allowed_roles=["student"],
                    provenance="synthetic",
                )
            ]
        )
    )


@pytest.mark.parametrize(
    "arguments",
    [
        ["--help"],
        ["doctor", "--help"],
        ["serve", "--help"],
        ["db", "--help"],
        ["db", "init", "--help"],
        ["seed", "--help"],
        ["auth", "--help"],
        ["auth", "student", "--help"],
        ["auth", "cr", "--help"],
        ["auth", "faculty", "--help"],
        ["auth", "hash-passcode", "--help"],
        ["models", "--help"],
        ["models", "list", "--help"],
        ["models", "verify", "--help"],
        ["models", "prepare-local", "--help"],
        ["ingest", "--help"],
        ["delete-doc", "--help"],
        ["ask", "--help"],
        ["maintenance", "--help"],
    ],
)
def test_help_needs_no_config_and_has_no_side_effects(arguments: list[str], tmp_path: Path) -> None:
    assert "Usage:" in command(arguments)
    assert list(tmp_path.iterdir()) == []


def test_init_opt_in_seed_and_counts_only_maintenance(cli_environment: Path) -> None:
    command(["db", "init"])
    command(["seed"], expected=2)
    assert "5" in command(["seed", "--demo"])
    assert "0" in command(["seed", "--demo"])
    result = json.loads(command(["maintenance", "--limit", "1"]))
    assert result == dict(
        expired_cache=0,
        expired_sessions=0,
        expired_spans=0,
        detached_span_links=0,
        expired_telegram_payloads=0,
    )
    command(["maintenance", "--limit", "1001"], expected=2)


@pytest.mark.parametrize("role", ["student", "cr", "faculty"])
def test_auth_hidden_and_token_private_file_only(
    cli_environment: Path, monkeypatch: pytest.MonkeyPatch, role: str
) -> None:
    passcode = secrets.token_urlsafe(24)
    monkeypatch.setenv("CR_PASSCODE_HASH", PasswordHasher().hash(passcode))
    monkeypatch.setenv("FACULTY_PASSCODE_HASH", PasswordHasher().hash(passcode))
    path = cli_environment / "access-token"
    output = command(
        ["auth", role, "--token-file", str(path)],
        input_text=passcode + "\n" if role != "student" else None,
    )
    token = path.read_text()
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert token not in output and passcode not in output and len(token) > 100
    from pydantic import SecretStr

    from unipulse.auth import verify_token
    from unipulse.repositories import SessionRepository

    config = cli.settings()
    principal = verify_token(
        SecretStr(token), settings=config, sessions=SessionRepository(cli.database(config))
    )
    assert principal.role == role
    command(["auth", role, "--token-file", str(path)], expected=2)
    assert path.read_text() == token


def test_staff_bad_or_disabled_never_writes_file(
    cli_environment: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = cli_environment / "no-token"
    command(
        ["auth", "faculty", "--token-file", str(path)],
        input_text="incorrect-passcode\n",
        expected=3,
    )
    monkeypatch.setenv("CR_PASSCODE_HASH", PasswordHasher().hash("valid-fixture-passcode"))
    output = command(
        ["auth", "cr", "--token-file", str(path)], input_text="incorrect-passcode\n", expected=2
    )
    assert "incorrect-passcode" not in output and not path.exists()
    command(["auth", "student"], expected=2)


def test_hash_passcode_hidden(cli_environment: Path) -> None:
    passcode = secrets.token_urlsafe(24)
    output = command(["auth", "hash-passcode"], input_text=f"{passcode}\n{passcode}\n")
    assert passcode not in output
    encoded = next(line for line in output.splitlines() if line.startswith("$argon2id$"))
    assert PasswordHasher().verify(encoded, passcode)


def test_missing_model_gate_fails_without_network_or_implicit_download(
    cli_environment: Path,
) -> None:
    command(["models", "verify"], expected=3)
    command(["doctor"], expected=3)
    assert not (cli_environment / "missing-models").exists()
    assert "unverified" in command(["models", "list"])
    command(["models", "list", "--live"], expected=3)
    command(["models", "verify", "--live"], expected=3)


def test_cli_real_storage_pdf_auth_and_cache_with_explicit_test_vectors(
    cli_environment: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cli, "LocalEmbeddings", lambda directory: FixedEmbeddings())
    command(["db", "init"])
    command(["seed", "--demo"])
    path = cli_environment / "manifest.json"
    manifest(path)
    pdf(cli_environment / "synthetic.pdf", "Synthetic: the target is 75%.")
    first_ingest = json.loads(command(["ingest", "--manifest", str(path)]))
    assert first_ingest["document_version"] == 1 and first_ingest["chunk_count"] == 1
    token_path = cli_environment / "token"
    command(["auth", "student", "--token-file", str(token_path)])
    args = ["ask", "--question", "target", "--token-file", str(token_path)]
    first = Answer.model_validate_json(command(args))
    second = Answer.model_validate_json(command(args))
    assert "75%" in first.text and second.cache_hit
    pdf(cli_environment / "synthetic.pdf", "Synthetic: the target is 80%.")
    command(["ingest", "--manifest", str(path)])
    changed = Answer.model_validate_json(command(args))
    assert "80%" in changed.text and "75%" not in changed.text and not changed.cache_hit
    command(["delete-doc", "--doc-id", "SYNTHETIC"])
    assert Answer.model_validate_json(command(args)).mode == "abstained"


def test_ask_private_environment_hidden_prompt_and_no_role_escalation(
    cli_environment: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cli, "LocalEmbeddings", lambda directory: FixedEmbeddings())
    token_path = cli_environment / "token"
    command(["auth", "student", "--token-file", str(token_path)])
    token = token_path.read_text()
    monkeypatch.setenv("UNIPULSE_ACCESS_TOKEN", token)
    output = command(["ask", "--question", "anything"])
    assert Answer.model_validate_json(output).mode == "abstained" and token not in output
    monkeypatch.delenv("UNIPULSE_ACCESS_TOKEN")
    output = command(["ask", "--question", "anything"], input_text=token + "\n")
    assert token not in output and "Not specified" in output
    command(["ask", "--question", "anything", "--role", "faculty"], expected=2)
    token_path.chmod(0o644)
    command(["ask", "--question", "anything", "--token-file", str(token_path)], expected=2)


def test_forged_token_and_symlink_rejected(cli_environment: Path) -> None:
    token = cli_environment / "token"
    token.write_text("invalid-private-bearer")
    token.chmod(0o600)
    output = command(["ask", "--question", "target", "--token-file", str(token)], expected=2)
    assert "invalid-private-bearer" not in output
    link = cli_environment / "link"
    link.symlink_to(token)
    command(["ask", "--question", "target", "--token-file", str(link)], expected=3)
    command(["auth", "student", "--token-file", str(link)], expected=2)


def test_maintenance_bounded_expired_session_cleanup(cli_environment: Path) -> None:
    command(["db", "init"])
    from datetime import UTC, datetime, timedelta
    from uuid import uuid4

    from unipulse.models import Principal
    from unipulse.repositories import SessionRepository

    historical = datetime.now(UTC) - timedelta(hours=2)
    store = Database(cli_environment / "cli.sqlite3", clock=lambda: historical)
    for _ in range(3):
        principal = Principal(
            subject=uuid4(),
            jti=uuid4(),
            role="student",
            branch="CSE_AIML",
            semester=3,
            expires_at=store.clock() + timedelta(hours=1),
        )
        SessionRepository(store).create(principal, issued_at=store.clock() - timedelta(hours=1))
    assert json.loads(command(["maintenance", "--limit", "2"]))["expired_sessions"] == 2
    assert json.loads(command(["maintenance", "--limit", "2"]))["expired_sessions"] == 1


def test_model_download_checksum_redirect_and_size_bound(tmp_path: Path) -> None:
    import hashlib
    import time

    data = b"genuine test artifact bytes"
    expected = cli.ModelFile(size=len(data), sha256=hashlib.sha256(data).hexdigest())
    requests: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(str(request.url))
        return httpx.Response(200, content=data)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        cli._download(
            client,
            "https://huggingface.co/test",
            tmp_path / "artifact",
            expected,
            time.monotonic() + 10,
        )
        assert (tmp_path / "artifact").read_bytes() == data
        with pytest.raises(ValueError, match="checksum"):
            cli._download(
                client,
                "https://huggingface.co/test",
                tmp_path / "bad",
                expected.model_copy(update={"sha256": "a" * 64}),
                time.monotonic() + 10,
            )
        with pytest.raises(ValueError, match="Untrusted"):
            cli._download(
                client, "https://localhost/secret", tmp_path / "no", expected, time.monotonic() + 10
            )
    assert len(requests) == 2


def test_workflow_structure_and_named_l1_gate() -> None:
    import re

    import yaml

    workflow = Path(__file__).resolve().parents[1] / ".github/workflows/ci.yml"
    content = yaml.load(workflow.read_text(), Loader=yaml.BaseLoader)
    assert "pull_request" in content["on"]
    assert content["permissions"] == {"contents": "read"}
    steps = content["jobs"]["python"]["steps"]
    actions = [step["uses"] for step in steps if "uses" in step]
    assert len(actions) >= 2 and all(
        re.fullmatch(r"[^@]+@[0-9a-f]{40}", action) for action in actions
    )
    assert any(action.startswith("actions/checkout@") for action in actions)
    assert any(action.startswith("astral-sh/setup-uv@") for action in actions)
    commands = "\n".join(step.get("run", "") for step in steps)
    assert "uv sync --frozen --group dev" in commands
    assert "tests/test_citations.py -k noUncitedPolicyClaim" in commands
    assert "tests/integration/test_local_embeddings.py" in commands
    assert "secrets." not in workflow.read_text().replace("secrets.token_urlsafe", "")
    assert "pull_request_target" not in workflow.read_text()


def test_future_database_schema_is_unavailable_and_preserved(cli_environment: Path) -> None:
    import sqlite3

    path = cli_environment / "cli.sqlite3"
    with sqlite3.connect(path) as connection:
        connection.execute(f"PRAGMA user_version={SCHEMA_VERSION + 1}")
        connection.execute("CREATE TABLE future_sentinel(value TEXT)")
        connection.execute("INSERT INTO future_sentinel VALUES('preserved')")
    command(["db", "init"], expected=3)
    with sqlite3.connect(path) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION + 1
        assert connection.execute("SELECT value FROM future_sentinel").fetchone()[0] == "preserved"


@pytest.mark.parametrize("action", ["webhook-register", "webhook-remove"])
def test_webhook_commands_are_disabled_by_default(
    cli_environment: Path, monkeypatch: pytest.MonkeyPatch, action: str
) -> None:
    def forbidden(config: object) -> None:
        raise AssertionError("No network without explicit deployment flag.")

    monkeypatch.setattr(cli, "TelegramHTTP", forbidden)
    assert "Disabled by default" in command([action])


@pytest.mark.parametrize(
    "action,method", [("webhook-register", "setWebhook"), ("webhook-remove", "deleteWebhook")]
)
def test_webhook_operator_calls_use_configured_url_secret_and_mocked_http(
    cli_environment: Path, monkeypatch: pytest.MonkeyPatch, action: str, method: str
) -> None:
    from unipulse.api.telegram import TelegramHTTP
    from unipulse.config import Settings

    token = "123456:CLI_TOKEN_CANARY"
    secret = "cli_webhook_" + "x" * 40
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", token)
    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", secret)
    monkeypatch.setenv("PUBLIC_API_URL", "https://api.example.test")
    requests: list[httpx.Request] = []

    def boundary(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json={"ok": True, "result": True})

    def client(config: Settings) -> TelegramHTTP:
        return TelegramHTTP(config, transport=httpx.MockTransport(boundary))

    monkeypatch.setattr(cli, "TelegramHTTP", client)
    output = command([action, "--live"])
    assert len(requests) == 1 and requests[0].url.path == f"/bot{token}/{method}"
    payload = json.loads(requests[0].content)
    assert payload["drop_pending_updates"] is False
    if action == "webhook-register":
        assert payload == {
            "url": "https://api.example.test/webhooks/telegram",
            "secret_token": secret,
            "allowed_updates": ["message"],
            "max_connections": 1,
            "drop_pending_updates": False,
        }
    assert token not in output and secret not in output


def test_webhook_register_requires_configured_https_before_network(
    cli_environment: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123456:CLI_TOKEN_CANARY")
    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", "x" * 40)

    def forbidden(config: object) -> None:
        raise AssertionError("No request without a configured HTTPS origin.")

    monkeypatch.setattr(cli, "TelegramHTTP", forbidden)
    command(["webhook-register", "--live"], expected=2)


@pytest.mark.parametrize("production", [False, True])
def test_serve_is_lazy_and_forces_one_worker(
    cli_environment: Path,
    monkeypatch: pytest.MonkeyPatch,
    production: bool,
) -> None:
    import uvicorn
    from fastapi import FastAPI

    captured: list[tuple[FastAPI, dict[str, object]]] = []

    def launch(app: FastAPI, **options: object) -> None:
        captured.append((app, options))

    monkeypatch.setattr(uvicorn, "run", launch)
    monkeypatch.setenv("WEB_CONCURRENCY", "8")
    if production:
        values = {
            "APP_ENV": "production",
            "DATABASE_PATH": "/data/unipulse.sqlite3",
            "DOCUMENT_ROOT": "/data/documents",
            "MODEL_CACHE_DIR": "/data/models",
            "ALLOWED_HOSTS": '["api.example.test"]',
            "CORS_ORIGINS": '["https://web.example.test"]',
            "PUBLIC_API_URL": "https://api.example.test",
            "PUBLIC_WEB_URL": "https://web.example.test",
            "VITE_API_BASE_URL": "https://api.example.test",
        }
        for name, value in values.items():
            monkeypatch.setenv(name, value)
    command(["serve", "--host", "127.0.0.1", "--port", "8123"])
    assert len(captured) == 1
    application, options = captured[0]
    assert options == {
        "host": "127.0.0.1",
        "port": 8123,
        "workers": 1,
        "limit_concurrency": 64,
        "proxy_headers": False,
        "server_header": False,
    }
    assert application.title == "UniPulse REST API" and list(cli_environment.iterdir()) == []


@pytest.mark.parametrize(
    "arguments",
    [
        ["--workers", "2"],
        ["--reload"],
        ["--port", "0"],
        ["--port", "65536"],
        ["--host", "invalid/bind"],
    ],
)
def test_serve_rejects_unsupported_or_invalid_options(
    cli_environment: Path, arguments: list[str]
) -> None:
    command(["serve", *arguments], expected=2)
    assert list(cli_environment.iterdir()) == []
