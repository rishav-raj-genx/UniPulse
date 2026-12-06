import asyncio
import fcntl
import hashlib
import ipaddress
import json
import os
import sqlite3
import stat
import time
from collections.abc import Callable
from datetime import UTC, datetime
from functools import wraps
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Annotated, Literal
from urllib.parse import urlsplit

import httpx
import typer
from argon2 import PasswordHasher
from pydantic import Field, SecretStr, TypeAdapter

from unipulse.api.telegram import SendFailure, TelegramHTTP, TelegramStore
from unipulse.auth import (
    AuthenticationError,
    issue_staff_token,
    issue_student_token,
    verify_token,
)
from unipulse.config import Settings
from unipulse.db import (
    SCHEMA_VERSION,
    Database,
    DatabaseBusyError,
    SchemaVersionError,
    transaction,
    utc_text,
)
from unipulse.errors import DomainError
from unipulse.models import StaffTokenRequest, StudentTokenRequest
from unipulse.rag.azure_search import AzureSearch
from unipulse.rag.cache import ResponseCache
from unipulse.rag.contracts import Fingerprint, FrozenModel, RetrievalError
from unipulse.rag.embeddings import LocalEmbeddings, ModelManifest
from unipulse.rag.ingest import IngestError, IngestService
from unipulse.rag.local_search import LocalSearch
from unipulse.rag.providers import (
    FreeTierEvidence,
    GeminiAdapter,
    GroqAdapter,
    ProviderChain,
    ProviderError,
)
from unipulse.rag.service import AnswerService, AnswerUnavailable
from unipulse.repositories import SessionRepository, SpanRepository
from unipulse.seed import packaged_data, seed_database
from unipulse.telemetry import Telemetry

app = typer.Typer(
    help="UniPulse trusted local operator CLI.",
    no_args_is_help=True,
    pretty_exceptions_enable=False,
)
auth = typer.Typer(help="Issue server-authorized tokens to private files.")
models = typer.Typer(help="Inspect or explicitly prepare local models.")
db = typer.Typer(help="Initialize the local SQLite schema.")
app.add_typer(auth, name="auth")
app.add_typer(models, name="models")
app.add_typer(db, name="db")
TokenFile = Annotated[
    Path, typer.Option(help="Explicit private token output file; never overwritten.")
]
EligibilityFile = Annotated[
    Path | None, typer.Option(help="Private independent free-tier evidence.")
]


def guarded[**P, T](function: Callable[P, T]) -> Callable[P, T]:
    @wraps(function)
    def execute(*args: P.args, **kwargs: P.kwargs) -> T:
        try:
            return function(*args, **kwargs)
        except AuthenticationError as error:
            typer.echo(
                "Authorization unavailable."
                if error.status_code == 503
                else "Invalid authorization or input.",
                err=True,
            )
            raise typer.Exit(3 if error.status_code == 503 else 2) from None
        except (DatabaseBusyError, SchemaVersionError):
            typer.echo("Database capability unavailable.", err=True)
            raise typer.Exit(3) from None
        except DomainError:
            typer.echo("Invalid authorization or configuration.", err=True)
            raise typer.Exit(2) from None
        except SendFailure:
            typer.echo("Telegram request failed.", err=True)
            raise typer.Exit(3) from None
        except (ProviderError, RetrievalError, AnswerUnavailable):
            typer.echo("Capability unavailable; no paid fallback was attempted.", err=True)
            raise typer.Exit(3) from None
        except IngestError as error:
            typer.echo(error.code.value, err=True)
            raise typer.Exit(3 if error.code.value.endswith(("FAILED", "TIMEOUT")) else 2) from None
        except ValueError:
            typer.echo("Invalid input or configuration.", err=True)
            raise typer.Exit(2) from None
        except (OSError, sqlite3.Error, httpx.HTTPError, TimeoutError):
            typer.echo(
                "Local storage, model preparation or configured capability unavailable.", err=True
            )
            raise typer.Exit(3) from None

    return execute


def settings() -> Settings:
    # Only the explicit operator command boundary opts into the working-directory file.
    env_file = Path.cwd() / ".env"
    return Settings.load(env_file=env_file if env_file.is_file() else None)


def database(config: Settings) -> Database:
    result = Database(config.database_path)
    result.initialize()
    return result


def private_read(path: Path, limit: int = 16384) -> bytes:
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        info = os.fstat(descriptor)
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_nlink != 1
            or stat.S_IMODE(info.st_mode) & 0o077
            or info.st_size > limit
        ):
            raise ValueError("Private regular file required.")
        with os.fdopen(descriptor, "rb", closefd=False) as source:
            content = source.read(limit + 1)
        if len(content) > limit:
            raise ValueError("File bound exceeded.")
        return content
    finally:
        os.close(descriptor)


def write_token(path: Path, token: SecretStr) -> None:
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    try:
        os.fchmod(descriptor, 0o600)
        with os.fdopen(descriptor, "w", closefd=False) as target:
            target.write(token.get_secret_value())
            target.flush()
            os.fsync(descriptor)
    except BaseException:
        path.unlink(missing_ok=True)
        raise
    finally:
        os.close(descriptor)


def _issue(role: Literal["student", "cr", "faculty"], path: Path) -> None:
    if path.exists() or path.is_symlink():
        raise ValueError("Token destination exists.")
    config = settings()
    sessions = SessionRepository(database(config))
    if role == "student":
        result = issue_student_token(
            StudentTokenRequest(branch="CSE_AIML", semester=3), settings=config, sessions=sessions
        )
    else:
        passcode = SecretStr(typer.prompt("Staff passcode", hide_input=True))
        result = issue_staff_token(
            StaffTokenRequest(branch="CSE_AIML", semester=3, passcode=passcode),
            role=role,
            settings=config,
            sessions=sessions,
        )
    try:
        write_token(path, result.access_token)
    except BaseException:
        principal = verify_token(result.access_token, settings=config, sessions=sessions)
        sessions.revoke(principal)
        raise
    typer.echo("Token saved to the selected private file.")


@auth.command("student")
@guarded
def auth_student(token_file: TokenFile) -> None:
    """Issue a one-hour guest student token for CSE_AIML/3."""
    _issue("student", token_file)


@auth.command("cr")
@guarded
def auth_cr(token_file: TokenFile) -> None:
    """Verify the hidden CR passcode and issue a scoped token."""
    _issue("cr", token_file)


@auth.command("faculty")
@guarded
def auth_faculty(token_file: TokenFile) -> None:
    """Verify the hidden faculty passcode and issue a scoped token."""
    _issue("faculty", token_file)


@auth.command("hash-passcode")
@guarded
def hash_passcode() -> None:
    """Print an Argon2id hash of hidden, confirmed terminal input."""
    passcode = typer.prompt("Passcode", hide_input=True, confirmation_prompt=True)
    if not 12 <= len(passcode) <= 128:
        raise ValueError("Passcode bounds.")
    typer.echo(PasswordHasher().hash(passcode))


@db.command("init")
@guarded
def db_init() -> None:
    """Create or transactionally migrate the local schema."""
    database(settings())
    typer.echo(f"Database ready: schema {SCHEMA_VERSION}.")


@app.command("seed")
@guarded
def seed(
    demo: Annotated[bool, typer.Option(help="Explicitly load labeled synthetic events.")] = False,
) -> None:
    """Opt into idempotent synthetic demo events; never official policy."""
    if not demo:
        raise ValueError("Explicit demo option required.")
    count = seed_database(database(settings()), packaged_data("seed.json"))
    typer.echo(f"Synthetic events inserted: {count}.")


async def _adapters(config: Settings, path: Path | None) -> tuple[GeminiAdapter | GroqAdapter, ...]:
    if not (config.allow_remote_ai and config.free_tier_confirmed) or path is None:
        raise AnswerUnavailable()
    proofs = TypeAdapter(tuple[FreeTierEvidence, ...]).validate_json(private_read(path))
    now = datetime.now(UTC)
    result: list[GeminiAdapter | GroqAdapter] = []
    for proof in proofs:
        requested = (
            config.gemini_chat_model if proof.provider == "gemini" else config.groq_chat_model
        )
        if (
            proof.model != requested
            or "generateContent" not in proof.operations
            or not proof.verified_at <= now < proof.expires_at
        ):
            raise ValueError("Current matching free-tier evidence required.")
        adapter = (
            GeminiAdapter(config, evidence=proof)
            if proof.provider == "gemini"
            else GroqAdapter(config, evidence=proof)
        )
        if not adapter.enabled or any(previous.name == adapter.name for previous in result):
            raise AnswerUnavailable()
        result.append(adapter)
    if not result:
        raise AnswerUnavailable()
    return tuple(result)


async def _live_models(config: Settings, path: Path | None, verify: bool) -> None:
    adapters = await _adapters(config, path)
    for adapter in adapters:
        capabilities = (
            (await adapter.check_capability(),) if verify else await adapter.list_models()
        )
        for capability in capabilities:
            typer.echo(
                f"{capability.provider}: {capability.model} ({','.join(capability.operations)})"
            )
    typer.echo("Model listings prove capabilities only; they do not prove free eligibility.")


@models.command("list")
@guarded
def models_list(live: bool = False, eligibility_file: EligibilityFile = None) -> None:
    """List pinned local identity; live metadata needs independent free evidence."""
    config = settings()
    if live:
        asyncio.run(_live_models(config, eligibility_file, False))
    else:
        lock = ModelLock.model_validate_json(packaged_data("models.lock.json").read_bytes())
        typer.echo(f"Local: {lock.model}; revision {lock.revision}; license {lock.license}.")
        typer.echo("Remote access/free eligibility: unverified; no live request made.")


async def _verify_local(config: Settings) -> str:
    embedding = LocalEmbeddings(config.model_cache_dir)
    await embedding.embed_query("Local model readiness check.")
    return embedding.fingerprint


@models.command("verify")
@guarded
def models_verify(live: bool = False, eligibility_file: EligibilityFile = None) -> None:
    """Verify real cache-only inference, or explicitly check eligible remote models."""
    config = settings()
    if live:
        asyncio.run(_live_models(config, eligibility_file, True))
    else:
        typer.echo("Local model ready: " + asyncio.run(_verify_local(config)))


class ModelFile(FrozenModel):
    sha256: Fingerprint
    size: Annotated[int, Field(strict=True, ge=1, le=128 * 1024 * 1024)]


class ModelLock(FrozenModel):
    version: Literal[1]
    model: Literal["BAAI/bge-small-en-v1.5"]
    repository: Literal["Qdrant/bge-small-en-v1.5-onnx-Q"]
    revision: Annotated[str, Field(pattern=r"^[a-f0-9]{40}$")]
    license: Literal["MIT"]
    dimension: Literal[384]
    resolved_on: str
    source: str
    files: dict[str, ModelFile]


def _download(
    client: httpx.Client, url: str, target: Path, expected: ModelFile, deadline: float
) -> None:
    for _ in range(6):
        if time.monotonic() >= deadline:
            raise TimeoutError("Model preparation deadline.")
        parsed = urlsplit(url)
        host = parsed.hostname or ""
        if (
            parsed.scheme != "https"
            or parsed.username
            or parsed.password
            or not (host == "huggingface.co" or host.endswith((".huggingface.co", ".hf.co")))
        ):
            raise ValueError("Untrusted model host.")
        with client.stream("GET", url) as response:
            if response.is_redirect:
                url = str(response.url.join(response.headers["location"]))
                continue
            response.raise_for_status()
            size = 0
            digest = hashlib.sha256()
            with target.open("xb") as output:
                os.chmod(target, 0o600)
                for block in response.iter_bytes(1024 * 1024):
                    size += len(block)
                    if size > expected.size or time.monotonic() >= deadline:
                        raise TimeoutError("Model download bound.")
                    digest.update(block)
                    output.write(block)
            if size != expected.size or digest.hexdigest() != expected.sha256:
                raise ValueError("Model checksum mismatch.")
            return
    raise ValueError("Model redirect limit.")


def prepare_local(config: Settings) -> str:
    lock = ModelLock.model_validate_json(packaged_data("models.lock.json").read_bytes())
    if set(lock.files) != {
        "model_optimized.onnx",
        "tokenizer.json",
        "config.json",
        "tokenizer_config.json",
        "special_tokens_map.json",
        "README.md",
    }:
        raise ValueError("Incomplete pinned snapshot.")
    manifest = ModelManifest(
        version=1,
        model=lock.model,
        revision=lock.revision,
        dimension=lock.dimension,
        files={name: file.sha256 for name, file in lock.files.items()},
    )
    directory = config.model_cache_dir.absolute()
    if any(path.is_symlink() for path in (directory, *directory.parents)):
        raise ValueError("Symlink model directory.")
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    descriptor = os.open(directory / ".prepare.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX)
        present = directory / "manifest.json"
        if present.is_file() and not present.is_symlink():
            try:
                cached = ModelManifest.model_validate_json(private_read(present, 65536))
                if cached == manifest:
                    return asyncio.run(_verify_local(config))
            except (ValueError, RetrievalError):
                pass
        with TemporaryDirectory(prefix=".prepare-", dir=directory.parent) as temporary:
            stage = Path(temporary)
            deadline = time.monotonic() + 600
            with httpx.Client(timeout=30, trust_env=False, follow_redirects=False) as client:
                for name, expected in lock.files.items():
                    _download(
                        client,
                        f"https://huggingface.co/{lock.repository}/resolve/{lock.revision}/{name}",
                        stage / name,
                        expected,
                        deadline,
                    )
            staged_manifest = stage / "manifest.json"
            staged_manifest.write_text(manifest.model_dump_json())
            staged_manifest.chmod(0o600)
            staged_config = config.model_copy(update={"model_cache_dir": stage})
            # Inference must succeed before publishing any prepared snapshot.
            fingerprint = asyncio.run(_verify_local(staged_config))
            for name in (*lock.files, "manifest.json"):
                os.replace(stage / name, directory / name)
            return fingerprint
    finally:
        os.close(descriptor)


@models.command("prepare-local")
@guarded
def models_prepare_local() -> None:
    """Explicitly download/check pinned public MIT weights and run CPU inference."""
    typer.echo("Local model prepared: " + prepare_local(settings()))


@app.command("doctor")
@guarded
def doctor(live: bool = False, eligibility_file: EligibilityFile = None) -> None:
    """Offline schema/model readiness by default; never downloads weights implicitly."""
    config = settings()
    database(config)
    fingerprint = asyncio.run(_verify_local(config))
    typer.echo(f"Database schema {SCHEMA_VERSION}; real local embeddings ready: " + fingerprint)
    if live:
        asyncio.run(_live_models(config, eligibility_file, True))
    else:
        typer.echo("Offline/extractive available; remote capability/free eligibility unverified.")


@app.command("serve")
@guarded
def serve(
    host: Annotated[str, typer.Option(help="Explicit bind address.")] = "127.0.0.1",
    port: Annotated[int, typer.Option(min=1, max=65535)] = 8000,
) -> None:
    """Serve REST with one worker and no trusted forwarded headers."""
    import uvicorn

    from unipulse.api import create_app

    if host != "localhost":
        ipaddress.ip_address(host)
    config = settings()
    uvicorn.run(
        create_app(config),
        host=host,
        port=port,
        workers=1,
        limit_concurrency=64,
        proxy_headers=False,
        server_header=False,
    )


def _corpus(
    config: Settings, store: Database
) -> tuple[LocalEmbeddings, LocalSearch, AzureSearch | None]:
    embedding = LocalEmbeddings(config.model_cache_dir)
    local = LocalSearch(store, embedding)
    cloud = AzureSearch(config, local) if config.search_backend == "azure" else None
    return embedding, local, cloud


@app.command("ingest")
@guarded
def ingest(
    manifest: Annotated[Path, typer.Option(help="Trusted local manifest, relative PDFs only.")],
) -> None:
    """Ingest bounded local PDFs using canonical local vectors."""
    config = settings()
    embedding, local, cloud = _corpus(config, database(config))
    service = IngestService(config, local, local_embeddings=embedding, cloud=cloud)
    reports = asyncio.run(
        service.ingest_manifest(manifest.name, input_root=manifest.absolute().parent)
    )
    for report in reports:
        typer.echo(report.model_dump_json())


@app.command("delete-doc")
@guarded
def delete_doc(doc_id: Annotated[str, typer.Option(help="Canonical document ID.")]) -> None:
    """Delete a document as the trusted local operator."""
    config = settings()
    embedding, local, cloud = _corpus(config, database(config))
    asyncio.run(
        IngestService(config, local, local_embeddings=embedding, cloud=cloud).delete_doc(doc_id)
    )
    typer.echo("Document deletion completed.")


@app.command("ask")
@guarded
def ask(
    question: Annotated[str, typer.Option(help="Question, 1–500 Unicode code points.")],
    token_file: Annotated[Path | None, typer.Option(help="Private bearer token file.")] = None,
    eligibility_file: EligibilityFile = None,
) -> None:
    """Ask through verified server auth and the shared deterministic citation gate."""
    config = settings()
    store = database(config)
    token = (
        SecretStr(private_read(token_file).decode().strip())
        if token_file is not None
        else config.unipulse_access_token
    )
    if not token.get_secret_value():
        token = SecretStr(typer.prompt("Access token", hide_input=True))
    principal = verify_token(token, settings=config, sessions=SessionRepository(store))
    embedding, local, cloud = _corpus(config, store)
    telemetry = Telemetry.from_settings(config, store)

    async def answer() -> str:
        adapters = await _adapters(config, eligibility_file) if eligibility_file is not None else ()
        for adapter in adapters:
            await adapter.check_capability()
        chain = ProviderChain(
            config,
            telemetry=telemetry,
            gemini=next((a for a in adapters if isinstance(a, GeminiAdapter)), None),
            groq=next((a for a in adapters if isinstance(a, GroqAdapter)), None),
        )
        service = AnswerService(
            config,
            store,
            embedding,
            local=local,
            search=cloud,
            telemetry=telemetry,
            providers=chain,
        )
        return (await service.answer_question(question, principal)).model_dump_json()

    typer.echo(asyncio.run(answer()))


@app.command("maintenance")
@guarded
def maintenance(limit: Annotated[int, typer.Option(min=1, max=1000)] = 100) -> None:
    """Boundedly remove expired cache/session/trace records; report counts only."""
    store = database(settings())
    cached = asyncio.run(ResponseCache(store).cleanup(limit))
    spans = SpanRepository(store, context="local-telemetry").purge_expired(
        now=store.clock(), limit=limit
    )
    telegram = TelegramStore(store).purge_payloads(limit)
    with store.connect() as connection, transaction(connection):
        sessions = connection.execute(
            "DELETE FROM auth_sessions WHERE jti IN (SELECT jti FROM auth_sessions "
            "WHERE expires_at<=? ORDER BY expires_at,jti LIMIT ?)",
            (utc_text(store.clock()), limit),
        ).rowcount
    typer.echo(
        json.dumps(
            {
                "expired_cache": cached,
                "expired_sessions": sessions,
                "expired_spans": spans.removed,
                "detached_span_links": spans.detached_links,
                "expired_telegram_payloads": telegram,
            }
        )
    )


@app.command("webhook-register")
@guarded
def webhook_register(live: bool = False) -> None:
    """Register only during an explicitly requested deployment action."""
    if not live:
        typer.echo("Disabled by default; --live requires an explicit deployment action.")
        return
    config = settings()
    origin = urlsplit(config.public_api_url)
    if (
        origin.scheme != "https"
        or not origin.hostname
        or origin.username is not None
        or origin.password is not None
        or origin.query
        or origin.fragment
        or origin.path not in ("", "/")
        or not config.telegram_bot_token.get_secret_value()
        or not config.telegram_webhook_secret.get_secret_value()
    ):
        raise ValueError("Configured HTTPS API and Telegram secrets required.")
    asyncio.run(
        TelegramHTTP(config).call(
            "setWebhook",
            {
                "url": config.public_api_url.rstrip("/") + "/webhooks/telegram",
                "secret_token": config.telegram_webhook_secret.get_secret_value(),
                "allowed_updates": ["message"],
                "max_connections": 1,
                "drop_pending_updates": False,
            },
        )
    )
    typer.echo("Telegram webhook registered.")


@app.command("webhook-remove")
@guarded
def webhook_remove(live: bool = False) -> None:
    """Remove only during an explicitly requested deployment action."""
    if not live:
        typer.echo("Disabled by default; --live requires an explicit deployment action.")
        return
    config = settings()
    asyncio.run(TelegramHTTP(config).call("deleteWebhook", {"drop_pending_updates": False}))
    typer.echo("Telegram webhook removed.")
