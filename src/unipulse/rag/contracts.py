import asyncio
import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Annotated, Literal, Protocol, TypeVar

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from unipulse.config import CHUNK_CHARS, PDF_MAX_PAGES, QUESTION_MAX_CHARS, RETRIEVAL_TOP_K
from unipulse.models import Branch, Role, StrictInteger, StrictSemester

Vector = tuple[float, ...]
SafeId = Annotated[str, Field(strict=True, pattern=r"^[A-Z0-9_-]{1,64}$")]
Fingerprint = Annotated[str, Field(strict=True, pattern=r"^[a-f0-9]{64}$")]
T = TypeVar("T")


class FrozenModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)


class Scope(FrozenModel):
    role: Role
    branch: Branch
    semester: StrictSemester


class Chunk(FrozenModel):
    chunk_id: SafeId
    doc_id: SafeId
    document_version: Annotated[StrictInteger, Field(ge=1)]
    page: Annotated[StrictInteger, Field(ge=1, le=PDF_MAX_PAGES)]
    ordinal: Annotated[StrictInteger, Field(ge=0, lt=5000)]
    title: Annotated[str, Field(strict=True, min_length=1, max_length=120)]
    text: Annotated[str, Field(strict=True, min_length=1, max_length=CHUNK_CHARS)]
    branch: Branch
    semester: StrictSemester
    allowed_roles: tuple[Role, ...]
    page_count: Annotated[StrictInteger, Field(ge=1, le=PDF_MAX_PAGES)]
    content_hash: Fingerprint
    provenance: Literal["synthetic", "manual", "official"]
    source_url: str | None = None
    content_path: str | None = None
    vector: Vector
    embedding_fingerprint: Fingerprint

    @field_validator("allowed_roles")
    @classmethod
    def roles(cls, value: tuple[Role, ...]) -> tuple[Role, ...]:
        if not value or len(set(value)) != len(value):
            raise ValueError("Unique explicit roles required.")
        return tuple(sorted(value))

    @field_validator("vector", mode="before")
    @classmethod
    def vector_values(cls, value: object) -> Vector:
        if not isinstance(value, (tuple, list)):
            raise ValueError("Vector required.")
        return validate_vector(value)

    @model_validator(mode="after")
    def metadata(self) -> "Chunk":
        from urllib.parse import urlsplit

        if self.page > self.page_count:
            raise ValueError("Physical page out of range.")
        if self.source_url is not None:
            url = urlsplit(self.source_url)
            if (
                url.scheme != "https"
                or not url.hostname
                or url.username
                or url.password
                or url.fragment
                or any(c.isspace() for c in self.source_url)
            ):
                raise ValueError("Approved HTTPS source required.")
        if self.provenance == "official" and self.source_url is None:
            raise ValueError("Official source URL required.")
        if self.content_path is not None:
            from pathlib import PurePosixPath

            path = PurePosixPath(self.content_path)
            if path.is_absolute() or ".." in path.parts or "\\" in self.content_path:
                raise ValueError("Relative content path required.")
        return self


def validate_vector(values: Sequence[object], dimension: int | None = None) -> Vector:
    if not 1 <= len(values) <= 4096 or (dimension is not None and len(values) != dimension):
        raise ValueError("Invalid embedding dimension.")
    if any(type(value) not in (int, float) for value in values):
        raise ValueError("Numeric vector required.")
    result = tuple(float(value) for value in values if isinstance(value, (int, float)))
    norm = math.hypot(*result)
    if not all(math.isfinite(value) for value in result) or not math.isfinite(norm) or norm == 0:
        raise ValueError("Finite nonzero vector required.")
    return result


class DegradedReason(StrEnum):
    PROVIDER_UNAVAILABLE = "PROVIDER_UNAVAILABLE"
    PROVIDER_CONFIGURATION = "PROVIDER_CONFIGURATION"
    PROVIDER_DISABLED = "PROVIDER_DISABLED"
    FREE_ELIGIBILITY_UNVERIFIED = "FREE_ELIGIBILITY_UNVERIFIED"
    MODEL_CAPABILITY_UNVERIFIED = "MODEL_CAPABILITY_UNVERIFIED"
    PROVIDER_RATE_LIMIT = "PROVIDER_RATE_LIMIT"
    PROVIDER_503 = "PROVIDER_503"
    PROVIDER_TIMEOUT = "PROVIDER_TIMEOUT"
    PROVIDER_INVALID_RESPONSE = "PROVIDER_INVALID_RESPONSE"
    PROVIDER_CIRCUIT_OPEN = "PROVIDER_CIRCUIT_OPEN"
    CORPUS_CHANGED = "CORPUS_CHANGED"
    LOCAL_MODEL_UNAVAILABLE = "LOCAL_MODEL_UNAVAILABLE"
    EMBEDDING_MISMATCH = "EMBEDDING_MISMATCH"
    AZURE_UNAVAILABLE = "AZURE_UNAVAILABLE"
    AZURE_CONFIGURATION = "AZURE_CONFIGURATION"
    AZURE_STALE = "AZURE_STALE"
    SEMANTIC_UNAVAILABLE = "SEMANTIC_UNAVAILABLE"


class RetrievalError(Exception):
    def __init__(self, code: DegradedReason) -> None:
        self.code = code
        super().__init__(code.value)


class SearchHit(FrozenModel):
    chunk: Chunk
    score: Annotated[float, Field(allow_inf_nan=False, ge=0)]


class SearchResult(FrozenModel):
    hits: Annotated[tuple[SearchHit, ...], Field(max_length=8)]
    backend: Literal["local_hybrid", "local_lexical", "azure_hybrid"]
    degraded_reason: DegradedReason | None = None
    generation: Annotated[StrictInteger, Field(ge=0)]


class ProviderHealth(FrozenModel):
    available: bool
    degraded_reason: DegradedReason | None = None
    generation: Annotated[StrictInteger, Field(ge=0)]


class IngestReport(FrozenModel):
    doc_id: SafeId
    document_version: Annotated[StrictInteger, Field(ge=1)]
    page_count: Annotated[StrictInteger, Field(ge=1, le=300)]
    chunk_count: Annotated[StrictInteger, Field(ge=1, le=5000)]
    generation: Annotated[StrictInteger, Field(ge=0)]
    warnings: tuple[str, ...] = ()


class Citation(FrozenModel):
    doc_id: SafeId
    page: Annotated[StrictInteger, Field(ge=1, le=300)]
    chunk_id: SafeId
    document_version: Annotated[StrictInteger, Field(ge=1)]
    title: Annotated[str, Field(min_length=1, max_length=120)]
    excerpt: Annotated[str, Field(min_length=1, max_length=CHUNK_CHARS)]


class Answer(FrozenModel):
    """Wire shape; only the deterministic citation gate issues ValidatedAnswer."""

    text: Annotated[str, Field(min_length=1, max_length=4000)]
    citations: Annotated[tuple[Citation, ...], Field(max_length=64)]
    mode: Literal["generated", "extractive", "abstained"]
    provider: str | None
    model: str | None
    cache_hit: bool
    corpus_generation: Annotated[StrictInteger, Field(ge=0)]
    degraded_reason: DegradedReason | None
    trace_id: Annotated[str, Field(pattern=r"^[a-f0-9]{32}$")]


_CITATION_AUTHORITY = object()


@dataclass(frozen=True, init=False, repr=False)
class ValidatedAnswer:
    """Internal proof issued by the deterministic citation gate."""

    answer: Answer
    cache_digest: str

    def __init__(self, answer: Answer, cache_digest: str, *, authority: object) -> None:
        if authority is not _CITATION_AUTHORITY:
            raise TypeError("Only the citation gate may issue validated answers.")
        object.__setattr__(self, "answer", Answer.model_validate(answer.model_dump()))
        object.__setattr__(self, "cache_digest", cache_digest)

    def __repr__(self) -> str:
        return "ValidatedAnswer(<redacted>)"


ProviderName = Literal["gemini", "groq"]
Operation = Literal["generateContent", "embedContent"]


class ModelCapability(FrozenModel):
    provider: ProviderName
    model: str
    operations: tuple[Operation, ...]
    version: str


class GenerationRequest(FrozenModel):
    question: Annotated[str, Field(strict=True, min_length=1, max_length=500)]
    scope: Scope
    chunks: Annotated[tuple[Chunk, ...], Field(max_length=8)]

    @field_validator("question", mode="before")
    @classmethod
    def trimmed_question(cls, value: object) -> str:
        if not isinstance(value, str):
            raise ValueError("Question required.")
        return value.strip()

    @model_validator(mode="after")
    def authorized(self) -> "GenerationRequest":
        if not self.question.strip() or any(
            c.branch != self.scope.branch
            or c.semester != self.scope.semester
            or self.scope.role not in c.allowed_roles
            for c in self.chunks
        ):
            raise ValueError("Authorized evidence required.")
        return self


class GenerationResult(FrozenModel):
    """Unvalidated candidate, never acceptable to response-cache writes."""

    text: Annotated[str, Field(strict=True, min_length=1, max_length=4000)]
    provider: ProviderName
    model: Annotated[str, Field(strict=True, min_length=1, max_length=128)]
    input_tokens: Annotated[StrictInteger, Field(ge=0, le=9223372036854775807)] = 0
    output_tokens: Annotated[StrictInteger, Field(ge=0, le=9223372036854775807)] = 0


class ChatProvider(Protocol):
    @property
    def name(self) -> ProviderName: ...
    @property
    def enabled(self) -> bool: ...
    async def list_models(self) -> tuple[ModelCapability, ...]: ...
    async def check_capability(self) -> ModelCapability: ...
    async def generate(
        self, request: GenerationRequest, *, traceparent: str | None = None
    ) -> GenerationResult: ...


class EmbeddingProvider(Protocol):
    @property
    def dimension(self) -> int: ...
    @property
    def fingerprint(self) -> str: ...
    async def embed_documents(self, texts: Sequence[str]) -> tuple[Vector, ...]: ...
    async def embed_query(self, text: str) -> Vector: ...


class SearchProvider(Protocol):
    async def search(self, query: str, scope: Scope, limit: int = 8) -> SearchResult: ...
    async def upsert(self, chunks: Sequence[Chunk]) -> None: ...
    async def delete_doc(self, doc_id: str) -> None: ...
    async def health(self) -> ProviderHealth: ...


def check_query(query: str, scope: Scope, limit: int) -> tuple[str, Scope]:
    if type(query) is not str or not 1 <= len(query.strip()) <= QUESTION_MAX_CHARS:
        raise ValueError("Invalid query length.")
    if type(limit) is not int or not 1 <= limit <= RETRIEVAL_TOP_K:
        raise ValueError("Invalid result limit.")
    return query.strip(), Scope.model_validate(scope.model_dump())


class BlockingRunner:
    def __init__(self) -> None:
        self._slots = asyncio.Semaphore(4)

    async def run(self, operation: Callable[[], T]) -> T:
        async with self._slots:
            task = asyncio.create_task(asyncio.to_thread(operation))
            try:
                return await asyncio.shield(task)
            except asyncio.CancelledError:
                # Keep the slot until the owned worker has actually finished.
                try:
                    await task
                finally:
                    raise
