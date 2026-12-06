import asyncio
import hashlib
import json
import sqlite3
import unicodedata
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import partial
from typing import Annotated, Literal

from pydantic import Field, ValidationError, field_validator

from unipulse.config import (
    CACHE_MAX_ROWS,
    CACHE_SINGLE_FLIGHT_LIMIT,
    CACHE_SINGLE_FLIGHT_SECONDS,
    RESPONSE_CACHE_SECONDS,
    Settings,
)
from unipulse.db import Database, transaction, utc_text
from unipulse.models import Principal, StrictInteger
from unipulse.rag.citations import CITATION_RULE_VERSION, validate_answer
from unipulse.rag.contracts import (
    _CITATION_AUTHORITY,
    Answer,
    BlockingRunner,
    Chunk,
    Fingerprint,
    FrozenModel,
    ValidatedAnswer,
)


class ProviderConfiguration(FrozenModel):
    llm_mode: Literal["extractive", "live"] = "extractive"
    gemini_model: Annotated[str, Field(strict=True, max_length=128)] = ""
    groq_model: Annotated[str, Field(strict=True, max_length=128)] = ""
    remote_embeddings: Annotated[str, Field(strict=True, max_length=128)] = ""
    allow_remote_ai: bool = False
    free_tier_confirmed: bool = False

    @classmethod
    def from_settings(cls, settings: Settings) -> "ProviderConfiguration":
        return cls(
            llm_mode=settings.llm_mode,
            gemini_model=settings.gemini_chat_model,
            groq_model=settings.groq_chat_model,
            remote_embeddings=settings.gemini_embedding_model,
            allow_remote_ai=settings.allow_remote_ai,
            free_tier_confirmed=settings.free_tier_confirmed,
        )

    @property
    def fingerprint(self) -> str:
        return hashlib.sha256(json.dumps(self.model_dump(), sort_keys=True).encode()).hexdigest()


class CacheKey(FrozenModel):
    question: Annotated[str, Field(strict=True, min_length=1, max_length=500, repr=False)]
    principal: Principal = Field(repr=False)
    generation: Annotated[StrictInteger, Field(ge=0)]
    embedding_fingerprint: Fingerprint
    configuration: ProviderConfiguration
    prompt_version: Annotated[StrictInteger, Field(ge=1)] = 1
    citation_version: Annotated[StrictInteger, Field(ge=1)] = CITATION_RULE_VERSION

    @field_validator("question", mode="before")
    @classmethod
    def normalized(cls, value: object) -> str:
        if not isinstance(value, str):
            raise ValueError("Question required.")
        return " ".join(unicodedata.normalize("NFC", value).split())

    @property
    def digest(self) -> str:
        data = {
            "question": self.question,
            "subject": str(self.principal.subject),
            "role": self.principal.role,
            "branch": self.principal.branch,
            "semester": self.principal.semester,
            "generation": self.generation,
            "embedding": self.embedding_fingerprint,
            "configuration": self.configuration.model_dump(),
            "prompt": self.prompt_version,
            "citations": self.citation_version,
        }
        return hashlib.sha256(
            json.dumps(data, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()

    def __repr__(self) -> str:
        return "CacheKey(<redacted>)"

    def __str__(self) -> str:
        return repr(self)


class CacheRejected(Exception):
    def __init__(self) -> None:
        super().__init__("Validated current answer required.")


class CacheBusy(Exception):
    def __init__(self) -> None:
        super().__init__("Cache concurrency limit reached.")


class CacheProductionError(Exception):
    def __init__(self) -> None:
        super().__init__("Answer production failed.")


@dataclass
class _Flight:
    future: asyncio.Future[ValidatedAnswer]
    waiters: int = 0


class ResponseCache:
    def __init__(self, database: Database) -> None:
        self.database = database
        self._runner = BlockingRunner()
        self._lock = asyncio.Lock()
        self._flights: dict[str, _Flight] = {}

    @staticmethod
    def _key(key: CacheKey) -> CacheKey:
        return CacheKey.model_validate(key.model_dump())

    def _valid(
        self,
        connection: sqlite3.Connection,
        key: CacheKey,
        answer: Answer,
        *,
        cacheable: bool = True,
    ) -> bool:
        now = self.database.clock()
        if key.principal.expires_at <= now or answer.corpus_generation != key.generation:
            return False
        state: sqlite3.Row = connection.execute(
            "SELECT generation,embedding_fingerprint FROM corpus_state WHERE singleton=1"
        ).fetchone()
        if state[0] != key.generation or state[1] != key.embedding_fingerprint:
            return False
        if cacheable and (
            answer.mode not in ("generated", "extractive")
            or not answer.citations
            or answer.degraded_reason is not None
        ):
            return False
        if cacheable and answer.mode == "generated":
            if not key.configuration.allow_remote_ai or not key.configuration.free_tier_confirmed:
                return False
            expected = (
                key.configuration.gemini_model
                if answer.provider == "gemini"
                else key.configuration.groq_model
                if answer.provider == "groq"
                else None
            )
            if not expected or not answer.model or key.configuration.llm_mode != "live":
                return False
        elif answer.mode != "generated" and (
            answer.provider is not None or answer.model is not None
        ):
            return False
        chunks: list[Chunk] = []
        for citation in answer.citations:
            row: sqlite3.Row | None = connection.execute(
                """SELECT c.payload FROM chunks c JOIN documents d ON d.doc_id=c.doc_id
                WHERE c.chunk_id=? AND c.doc_id=? AND c.page=? AND c.document_version=?
                AND c.document_version=d.version AND d.active=1 AND d.branch=? AND d.semester=?
                AND EXISTS(SELECT 1 FROM json_each(d.allowed_roles) WHERE value=?)""",
                (
                    citation.chunk_id,
                    citation.doc_id,
                    citation.page,
                    citation.document_version,
                    key.principal.branch,
                    key.principal.semester,
                    key.principal.role,
                ),
            ).fetchone()
            if row is None:
                return False
            chunk = Chunk.model_validate_json(str(row[0]))
            chunks.append(chunk)
            if (
                chunk.embedding_fingerprint != key.embedding_fingerprint
                or citation.title != chunk.title
                or citation.excerpt not in chunk.text
            ):
                return False
        return validate_answer(answer, chunks)

    def _get(self, key: CacheKey) -> Answer | None:
        with self.database.connect() as connection, transaction(connection):
            row: sqlite3.Row | None = connection.execute(
                """SELECT * FROM response_cache WHERE key_hash=?
                AND subject=? AND role=? AND branch=? AND semester=? AND generation=?
                AND embedding_fingerprint=? AND provider_fingerprint=?
                AND prompt_version=? AND citation_version=?""",
                (
                    key.digest,
                    str(key.principal.subject),
                    key.principal.role,
                    key.principal.branch,
                    key.principal.semester,
                    key.generation,
                    key.embedding_fingerprint,
                    key.configuration.fingerprint,
                    key.prompt_version,
                    key.citation_version,
                ),
            ).fetchone()
            if row is None:
                return None
            try:
                answer = Answer.model_validate_json(str(row["answer_json"]))
                created = datetime.fromisoformat(str(row["created_at"]))
                expires = utc_text(created + timedelta(seconds=RESPONSE_CACHE_SECONDS))
                now = utc_text(self.database.clock())
                valid = (
                    utc_text(created) == str(row["created_at"])
                    and expires == str(row["expires_at"])
                    and str(row["created_at"]) <= now < expires
                    and self._valid(connection, key, answer)
                )
            except (ValidationError, ValueError):
                valid = False
            if not valid:
                connection.execute("DELETE FROM response_cache WHERE key_hash=?", (key.digest,))
                return None
            return answer

    def _current(self, key: CacheKey, answer: Answer, *, cacheable: bool = True) -> bool:
        with self.database.connect() as connection:
            connection.execute("BEGIN")
            return self._valid(connection, key, answer, cacheable=cacheable)

    async def get(self, key: CacheKey) -> ValidatedAnswer | None:
        checked = self._key(key)
        answer = await self._runner.run(partial(self._get, checked))
        if answer is None or not await self._runner.run(partial(self._current, checked, answer)):
            return None
        restored = Answer.model_validate(answer.model_dump() | {"cache_hit": True})
        return ValidatedAnswer(restored, checked.digest, authority=_CITATION_AUTHORITY)

    async def put(self, key: CacheKey, answer: ValidatedAnswer) -> bool:
        if type(answer) is not ValidatedAnswer:
            raise TypeError("ValidatedAnswer required.")
        checked = self._key(key)
        if answer.cache_digest != checked.digest or answer.answer.cache_hit:
            return False
        return await self._runner.run(partial(self._put, checked, answer.answer))

    def _put(self, key: CacheKey, answer: Answer) -> bool:
        with self.database.connect() as connection, transaction(connection):
            if not self._valid(connection, key, answer):
                return False
            now = self.database.clock()
            self._cleanup(connection, utc_text(now), 100)
            existing: sqlite3.Row | None = connection.execute(
                "SELECT 1 FROM response_cache WHERE key_hash=?", (key.digest,)
            ).fetchone()
            if existing is not None:
                return True
            count: int = connection.execute("SELECT count(*) FROM response_cache").fetchone()[0]
            if count >= CACHE_MAX_ROWS:
                connection.execute(
                    "DELETE FROM response_cache WHERE key_hash IN "
                    "(SELECT key_hash FROM response_cache ORDER BY expires_at,key_hash LIMIT 100)"
                )
            connection.execute(
                """INSERT INTO response_cache VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(key_hash) DO NOTHING""",
                (
                    key.digest,
                    str(key.principal.subject),
                    key.principal.role,
                    key.principal.branch,
                    key.principal.semester,
                    key.generation,
                    key.embedding_fingerprint,
                    key.configuration.fingerprint,
                    key.prompt_version,
                    key.citation_version,
                    answer.model_dump_json(),
                    utc_text(now),
                    utc_text(now + timedelta(seconds=RESPONSE_CACHE_SECONDS)),
                ),
            )
            return True

    @staticmethod
    def _cleanup(connection: sqlite3.Connection, now: str, limit: int) -> int:
        return connection.execute(
            "DELETE FROM response_cache WHERE key_hash IN (SELECT key_hash FROM response_cache "
            "WHERE expires_at<=? ORDER BY expires_at,key_hash LIMIT ?)",
            (now, limit),
        ).rowcount

    async def cleanup(self, limit: int = 100) -> int:
        if type(limit) is not int or not 1 <= limit <= 1000:
            raise ValueError("Invalid cleanup bound.")

        def clean() -> int:
            with self.database.connect() as connection, transaction(connection):
                return self._cleanup(connection, utc_text(self.database.clock()), limit)

        return await self._runner.run(clean)

    async def resolve(
        self, key: CacheKey, producer: Callable[[], Awaitable[ValidatedAnswer]]
    ) -> ValidatedAnswer:
        checked = self._key(key)
        cached = await self.get(checked)
        if cached is not None:
            return cached
        async with self._lock:
            flight = self._flights.get(checked.digest)
            owner = flight is None
            if flight is None:
                if len(self._flights) >= CACHE_SINGLE_FLIGHT_LIMIT:
                    raise CacheBusy()
                flight = _Flight(asyncio.get_running_loop().create_future())
                self._flights[checked.digest] = flight
            elif flight.waiters >= CACHE_SINGLE_FLIGHT_LIMIT:
                raise CacheBusy()
            flight.waiters += 1
        if not owner:
            try:
                result = await asyncio.shield(flight.future)
                if not await self._runner.run(
                    partial(self._current, checked, result.answer, cacheable=False)
                ):
                    raise CacheRejected()
                return result
            finally:
                async with self._lock:
                    flight.waiters -= 1
        try:
            cached_again = await self.get(checked)
            if cached_again is not None:
                flight.future.set_result(cached_again)
                return cached_again
            async with asyncio.timeout(CACHE_SINGLE_FLIGHT_SECONDS):
                result = await producer()
            if type(result) is not ValidatedAnswer or result.cache_digest != checked.digest:
                raise CacheRejected()
            await self.put(checked, result)
            if not await self._runner.run(
                partial(self._current, checked, result.answer, cacheable=False)
            ):
                raise CacheRejected()
            flight.future.set_result(result)
            return result
        except asyncio.CancelledError:
            flight.future.cancel()
            raise
        except Exception:
            error = CacheProductionError()
            flight.future.set_exception(error)
            flight.future.exception()
            raise error from None
        except BaseException:
            flight.future.cancel()
            raise
        finally:
            async with self._lock:
                self._flights.pop(checked.digest, None)
