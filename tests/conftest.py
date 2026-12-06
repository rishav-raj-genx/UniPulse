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
