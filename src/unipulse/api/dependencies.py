import asyncio
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from functools import partial
from typing import Annotated, TypeVar
from uuid import UUID

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import SecretStr

from unipulse.api.rate_limit import (
    DeferredAdmission,
    McpMethod,
    RateLimiter,
    RateLimitExceeded,
    ToolName,
)
from unipulse.auth import AuthenticationError, AuthErrorCode, verify_token
from unipulse.config import CHUNK_OVERLAP_CHARS, Settings
from unipulse.db import SCHEMA_VERSION, Database, transaction
from unipulse.errors import DomainError, ErrorCode
from unipulse.models import (
    DocumentPage,
    Event,
    EventUpdate,
    Occurrence,
    Principal,
    ScheduleQuery,
    ScheduleWindow,
)
from unipulse.rag.azure_search import AzureSearch
from unipulse.rag.contracts import BlockingRunner, EmbeddingProvider, RetrievalError, SearchProvider
from unipulse.rag.embeddings import LocalEmbeddings
from unipulse.rag.ingest import IngestService
from unipulse.rag.local_search import LocalSearch
from unipulse.rag.providers import GeminiAdapter, GroqAdapter, ProviderChain
from unipulse.rag.service import AnswerService
from unipulse.repositories import (
    AttendanceRepository,
    DocumentRepository,
    EventRepository,
    SessionRepository,
    VersionConflict,
)
from unipulse.schedule import expand_events
from unipulse.telemetry import Telemetry

T = TypeVar("T")
bearer = HTTPBearer(auto_error=False)


class ServiceUnavailable(Exception):
    pass


class ApiServices:
    def __init__(
        self,
        settings: Settings,
        *,
        database: Database | None = None,
        embeddings: EmbeddingProvider | None = None,
        answers: AnswerService | None = None,
    ) -> None:
        self.settings = settings
        self.database = database if database is not None else Database(settings.database_path)
        self.embeddings = (
            embeddings if embeddings is not None else LocalEmbeddings(settings.model_cache_dir)
        )
        self.local = LocalSearch(self.database, self.embeddings)
        self.telemetry = Telemetry.from_settings(settings, self.database)
        self.sessions = SessionRepository(self.database)
        self.limiter = RateLimiter(self.database)
        self.attendance = AttendanceRepository(self.database)
        self.events = EventRepository(self.database)
        self.documents = DocumentRepository(self.database, context="local-ingest")
        search: SearchProvider = (
            AzureSearch(settings, self.local) if settings.search_backend == "azure" else self.local
        )
        chain = ProviderChain(
            settings,
            gemini=GeminiAdapter(settings),
            groq=GroqAdapter(settings),
            telemetry=self.telemetry,
        )
        self.answers = (
            answers
            if answers is not None
            else AnswerService(
                settings,
                self.database,
                self.embeddings,
                local=self.local,
                search=search,
                providers=chain,
                telemetry=self.telemetry,
            )
        )
        self.ingest = IngestService(settings, self.local, local_embeddings=self.embeddings)
        self.runner = BlockingRunner()
        self._slots = asyncio.Semaphore(32)
        self._requests: set[asyncio.Task[object]] = set()
        self.closed = False
        self.closing = False
        self.startup_failed = False

    async def run(self, operation: Callable[[], T]) -> T:
        if self.closed or self.startup_failed:
            raise ServiceUnavailable()
        return await self.runner.run(operation)

    async def admit_mcp(
        self, request: Request, *, method: McpMethod, name: ToolName | None = None
    ) -> None:
        admission: object = getattr(request.state, "deferred_admission", None)
        if not isinstance(admission, DeferredAdmission) or admission.limiter is not self.limiter:
            raise ServiceUnavailable()
        if admission.principal is None:
            raise AuthenticationError(AuthErrorCode.INVALID_TOKEN)
        decision = await self.run(partial(admission.mcp, method, name))
        if not decision.allowed:
            raise RateLimitExceeded(decision.retry_after)

    async def admit_telegram(
        self, request: Request, *, verified_sender: str, principal: Principal | None = None
    ) -> None:
        admission: object = getattr(request.state, "deferred_admission", None)
        if not isinstance(admission, DeferredAdmission) or admission.limiter is not self.limiter:
            raise ServiceUnavailable()
        decision = await self.run(partial(admission.telegram, verified_sender, principal))
        if not decision.allowed:
            raise RateLimitExceeded(decision.retry_after)

    @asynccontextmanager
    async def request_scope(self) -> AsyncIterator[None]:
        async with self._slots:
            if self.closed or self.closing:
                raise ServiceUnavailable()
            task: asyncio.Task[object] | None = asyncio.current_task()
            if task is None:
                raise ServiceUnavailable()
            self._requests.add(task)
            try:
                yield
            finally:
                self._requests.discard(task)

    async def close(self) -> None:
        self.closing = True
        current: asyncio.Task[object] | None = asyncio.current_task()
        tasks = [task for task in self._requests if task is not current and not task.done()]
        if tasks:
            _, pending = await asyncio.wait(tasks, timeout=25)
            for task in pending:
                task.cancel()
            if pending:
                await asyncio.gather(*pending, return_exceptions=True)
        self.closed = True
        # DB connections and provider HTTP clients have operation-scoped context managers.

    def database_ready(self) -> bool:
        if self.startup_failed:
            return False
        with self.database.connect() as connection:
            return bool(
                connection.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
                and connection.execute("PRAGMA quick_check").fetchone()[0] == "ok"
                and connection.execute("SELECT count(*) FROM corpus_state").fetchone()[0] == 1
            )

    async def model_ready(self) -> bool:
        try:
            await self.embeddings.embed_query("Local readiness check.")
            health = await self.local.health()
            return health.available and health.degraded_reason is None
        except RetrievalError:
            return False

    def occurrences(self, principal: Principal, query: ScheduleQuery) -> list[Occurrence]:
        events = self.events.list(principal)
        if query.kind is not None:
            events = [event for event in events if event.kind == query.kind]
        return expand_events(
            events, ScheduleWindow.from_dates(query.from_date, query.to_date), principal=principal
        )

    def update_event(self, principal: Principal, event_id: UUID, payload: EventUpdate) -> Event:
        if "allowed_roles" in payload.model_fields_set and principal.role != "faculty":
            raise DomainError(ErrorCode.FORBIDDEN)
        stored = self.events.get(principal, event_id)
        updated = Event.model_validate(
            stored.model_dump()
            | payload.model_dump(
                exclude_unset=True,
                exclude={"expected_version"},
            )
        )
        return self.events.update(principal, updated, expected_version=payload.expected_version)

    def delete_event(self, principal: Principal, event_id: UUID, expected_version: int) -> None:
        if principal.role not in ("cr", "faculty"):
            raise DomainError(ErrorCode.FORBIDDEN)
        with self.database.connect() as connection, transaction(connection):
            # The write lock keeps source ACL/version checks and deletion atomic.
            event = self.events.get(principal, event_id)
            if event.version != expected_version:
                raise VersionConflict()
            cursor = connection.execute(
                "DELETE FROM events WHERE event_id=? AND branch=? AND semester=? AND version=?",
                (str(event_id), principal.branch, principal.semester, expected_version),
            )
            if cursor.rowcount != 1:
                raise VersionConflict()

    def page(self, principal: Principal, doc_id: str, page: int) -> DocumentPage:
        with self.database.connect() as connection:
            connection.execute("BEGIN")
            record = self.documents.get(principal, doc_id)
            if page > record.page_count:
                raise DomainError(ErrorCode.NOT_FOUND)
            rows = connection.execute(
                """SELECT c.text,c.ordinal FROM chunks c JOIN documents d ON d.doc_id=c.doc_id
                WHERE c.doc_id=? AND c.page=? AND d.version=?
                AND c.document_version=d.version AND d.active=1
                AND d.branch=? AND d.semester=?
                AND EXISTS(SELECT 1 FROM json_each(d.allowed_roles) WHERE value=?)
                ORDER BY c.ordinal""",
                (
                    doc_id,
                    page,
                    record.version,
                    principal.branch,
                    principal.semester,
                    principal.role,
                ),
            ).fetchall()
            if not rows:
                raise DomainError(ErrorCode.NOT_FOUND)
            text = ""
            previous: int | None = None
            for row in rows:
                ordinal: int = row["ordinal"]
                body: str = row["text"]
                contiguous = previous is not None and ordinal == previous + 1
                overlap = (
                    CHUNK_OVERLAP_CHARS
                    if contiguous and text.endswith(body[:CHUNK_OVERLAP_CHARS])
                    else 0
                )
                text += ("\n" if previous is not None and not overlap else "") + body[overlap:]
                previous = ordinal
            return DocumentPage(
                doc_id=record.doc_id,
                page=page,
                document_version=record.version,
                title=record.title,
                text=text,
                provenance=record.provenance,
                source_url=record.source_url,
                pdf_endpoint=f"/api/v1/documents/{record.doc_id}/file",
            )


async def get_services(request: Request) -> AsyncIterator[ApiServices]:
    services: object = getattr(request.app.state, "services", None)
    if not isinstance(services, ApiServices):
        raise ServiceUnavailable()
    async with services.request_scope():
        yield services


Services = Annotated[ApiServices, Depends(get_services)]


async def current_principal(
    request: Request,
    services: Services,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> Principal:
    checked: object = getattr(request.state, "authentication_checked", False)
    if checked is True:
        principal: object = getattr(request.state, "verified_principal", None)
        if isinstance(principal, Principal):
            return principal
        error: object = getattr(request.state, "authentication_error", None)
        if isinstance(error, AuthenticationError):
            raise error
        raise AuthenticationError(AuthErrorCode.INVALID_TOKEN)
    if credentials is None:
        raise AuthenticationError(AuthErrorCode.INVALID_TOKEN)
    return await services.run(
        partial(
            verify_token,
            SecretStr(credentials.credentials),
            settings=services.settings,
            sessions=services.sessions,
        )
    )


CurrentPrincipal = Annotated[Principal, Depends(current_principal)]


async def staff_principal(principal: CurrentPrincipal) -> Principal:
    if principal.role not in ("cr", "faculty"):
        raise DomainError(ErrorCode.FORBIDDEN)
    return principal


StaffPrincipal = Annotated[Principal, Depends(staff_principal)]
