from typing import Literal
from uuid import uuid4

from unipulse.auth import AuthenticationError, AuthErrorCode
from unipulse.config import Settings
from unipulse.db import Database
from unipulse.models import Principal
from unipulse.rag.cache import (
    CacheBusy,
    CacheKey,
    CacheProductionError,
    CacheRejected,
    ProviderConfiguration,
    ResponseCache,
)
from unipulse.rag.citations import (
    ABSTENTION,
    extractive_answer,
    noUncitedPolicyClaim,
    seal_answer,
)
from unipulse.rag.contracts import (
    Answer,
    BlockingRunner,
    Chunk,
    DegradedReason,
    EmbeddingProvider,
    GenerationRequest,
    Scope,
    SearchProvider,
    ValidatedAnswer,
    check_query,
)
from unipulse.rag.local_search import LocalSearch
from unipulse.rag.providers import ProviderChain
from unipulse.repositories import SessionRepository
from unipulse.telemetry import Telemetry


class AnswerUnavailable(Exception):
    status_code = 503

    def __init__(self, code: DegradedReason = DegradedReason.PROVIDER_UNAVAILABLE) -> None:
        self.code = code
        super().__init__(code.value)


class _Changed(Exception):
    pass


class AnswerService:
    def __init__(
        self,
        settings: Settings,
        database: Database,
        embeddings: EmbeddingProvider,
        *,
        local: LocalSearch | None = None,
        search: SearchProvider | None = None,
        providers: ProviderChain | None = None,
        cache: ResponseCache | None = None,
        telemetry: Telemetry | None = None,
    ) -> None:
        self.settings, self.database = settings, database
        self.local = local if local is not None else LocalSearch(database, embeddings)
        self.search = search if search is not None else self.local
        self.telemetry = (
            telemetry if telemetry is not None else Telemetry.from_settings(settings, database)
        )
        self.providers = (
            providers
            if providers is not None
            else ProviderChain(settings, telemetry=self.telemetry)
        )
        self.cache = cache if cache is not None else ResponseCache(database)
        self._runner = BlockingRunner()

    async def _authenticate(self, principal: Principal) -> None:
        if not await self._runner.run(
            lambda: SessionRepository(self.database).is_active(principal)
        ):
            raise AuthenticationError(AuthErrorCode.INVALID_TOKEN)

    async def _current(
        self, principal: Principal, scope: Scope, generation: int, chunks: tuple[Chunk, ...]
    ) -> None:
        await self._authenticate(principal)
        current, authorized = await self.local.authorized_chunks(scope)
        if current != generation or any(authorized.get(c.chunk_id) != c for c in chunks):
            raise _Changed()

    async def answer_question(self, question: str, principal: Principal) -> Answer:
        checked = Principal.model_validate(principal.model_dump())
        scope = Scope(role=checked.role, branch=checked.branch, semester=checked.semester)
        question, scope = check_query(question, scope, 8)
        await self._authenticate(checked)
        async with self.telemetry.astart_span(
            "rag.answer", "internal", attributes={"component": "rag"}
        ):
            context = self.telemetry.current
            trace_id = context.trace_id if context is not None else uuid4().hex
            for attempt in range(2):
                try:
                    return await self._answer(question, checked, scope, trace_id)
                except _Changed:
                    if attempt == 1:
                        raise AnswerUnavailable(DegradedReason.CORPUS_CHANGED) from None
            raise AssertionError("Unreachable bounded retry.")

    async def _answer(
        self, question: str, principal: Principal, scope: Scope, trace_id: str
    ) -> Answer:
        result = await self.search.search(question, scope)
        chunks = tuple(hit.chunk for hit in result.hits)
        await self._current(principal, scope, result.generation, chunks)
        state = await self._runner.run(self.local.state)
        if state[0] != result.generation:
            raise _Changed()
        key = (
            CacheKey(
                question=question,
                principal=principal,
                generation=result.generation,
                embedding_fingerprint=state[1],
                configuration=ProviderConfiguration.from_settings(self.settings),
            )
            if state[1] is not None and chunks
            else None
        )

        async def produce() -> ValidatedAnswer:
            await self._current(principal, scope, result.generation, chunks)
            text, provider, model = "", None, None
            degradation = result.degraded_reason
            provider_failed = False
            if chunks and self.settings.llm_mode == "live":
                outcome = await self.providers.generate(
                    GenerationRequest(question=question, scope=scope, chunks=chunks)
                )
                await self._current(principal, scope, result.generation, chunks)
                if outcome.degraded_reason is not None:
                    degradation = DegradedReason(outcome.degraded_reason.value)
                candidate = outcome.candidate
                provider_failed = candidate is None and outcome.degraded_reason is not None
                if candidate is not None:
                    verdict = noUncitedPolicyClaim(candidate.text, chunks)
                    if verdict.valid:
                        text, provider, model = candidate.text, candidate.provider, candidate.model
                    else:
                        degradation = DegradedReason.PROVIDER_INVALID_RESPONSE
            if not text:
                text = extractive_answer(question, chunks)
            mode: Literal["generated", "extractive", "abstained"]
            if text == ABSTENTION:
                provider, model = None, None
                mode = "abstained"
                if provider_failed and degradation is not None:
                    raise AnswerUnavailable(degradation)
            else:
                mode = "generated" if provider is not None else "extractive"
            verdict = noUncitedPolicyClaim(text, chunks)
            answer = Answer(
                text=text,
                citations=verdict.citations,
                mode=mode,
                provider=provider,
                model=model,
                cache_hit=False,
                corpus_generation=result.generation,
                degraded_reason=degradation,
                trace_id=trace_id,
            )
            await self._current(principal, scope, result.generation, chunks)
            return seal_answer(answer, chunks, cache_digest=key.digest if key is not None else "")

        try:
            proof = await self.cache.resolve(key, produce) if key is not None else await produce()
        except (CacheProductionError, CacheRejected):
            await self._current(principal, scope, result.generation, chunks)
            raise AnswerUnavailable() from None
        except CacheBusy:
            raise AnswerUnavailable() from None
        await self._current(principal, scope, result.generation, chunks)
        answer = Answer.model_validate(
            proof.answer.model_dump()
            | {
                "trace_id": trace_id,
                "degraded_reason": proof.answer.degraded_reason or result.degraded_reason,
            }
        )
        # A hit can have cited a different subset than this retrieval; only this request's
        # authorized evidence may attest its output. Recompute rather than widen evidence.
        try:
            return seal_answer(answer, chunks, cache_digest=proof.cache_digest).answer
        except ValueError:
            if answer.cache_hit:
                return (await produce()).answer
            raise AnswerUnavailable() from None


async def answer_question(question: str, principal: Principal, *, service: AnswerService) -> Answer:
    return await service.answer_question(question, principal)
