import asyncio
from datetime import datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest
import pytest_asyncio
from pydantic import SecretStr
from reportlab.pdfgen.canvas import Canvas
from test_search import chunk

from unipulse.config import Settings
from unipulse.db import Database
from unipulse.models import Principal
from unipulse.rag.cache import (
    CacheBusy,
    CacheKey,
    CacheProductionError,
    ProviderConfiguration,
    ResponseCache,
)
from unipulse.rag.contracts import (
    _CITATION_AUTHORITY,
    Answer,
    Chunk,
    Citation,
    DegradedReason,
    ValidatedAnswer,
)
from unipulse.rag.ingest import IngestService, ManifestEntry
from unipulse.rag.local_search import LocalSearch


@pytest.fixture
def cache(database: Database) -> ResponseCache:
    return ResponseCache(database)


@pytest.fixture
def key(principal: Principal) -> CacheKey:
    return CacheKey(
        question=" Synthetic   question ",
        principal=principal,
        generation=1,
        embedding_fingerprint="a" * 64,
        configuration=ProviderConfiguration(),
    )


@pytest.fixture
def document() -> Chunk:
    return chunk(text="Synthetic: cached evidence.")


@pytest_asyncio.fixture
async def seeded(local_search: LocalSearch, document: Chunk) -> None:
    await local_search.upsert([document])


def proof(key: CacheKey, document: Chunk, **changes: object) -> ValidatedAnswer:
    """Synthetic citation-gate attestation only; does not test sentence correctness."""
    answer = Answer.model_validate(
        {
            "text": document.text + f" [{document.doc_id}:p.{document.page}]",
            "citations": [
                Citation(
                    doc_id=document.doc_id,
                    page=document.page,
                    chunk_id=document.chunk_id,
                    document_version=document.document_version,
                    title=document.title,
                    excerpt=document.text,
                )
            ],
            "mode": "extractive",
            "provider": None,
            "model": None,
            "cache_hit": False,
            "corpus_generation": key.generation,
            "degraded_reason": None,
            "trace_id": "a" * 32,
            **changes,
        }
    )
    return ValidatedAnswer(answer, key.digest, authority=_CITATION_AUTHORITY)


@pytest.mark.asyncio
async def test_validated_roundtrip_and_no_ttl_refresh(
    cache: ResponseCache, key: CacheKey, document: Chunk, seeded: None, database: Database
) -> None:
    value = proof(key, document)
    assert await cache.put(key, value)
    result = await cache.get(key)
    assert (
        result is not None and result.answer.cache_hit and result.answer.text == value.answer.text
    )
    with database.connect() as connection:
        first = tuple(
            connection.execute("SELECT created_at,expires_at FROM response_cache").fetchone()
        )
    assert not await cache.put(key, result)
    assert await cache.put(key, value)
    with database.connect() as connection:
        assert (
            tuple(connection.execute("SELECT created_at,expires_at FROM response_cache").fetchone())
            == first
        )


@pytest.mark.asyncio
async def test_raw_answer_and_fake_authority_rejected(
    cache: ResponseCache, key: CacheKey, document: Chunk, seeded: None
) -> None:
    value = proof(key, document)
    with pytest.raises(TypeError):
        ValidatedAnswer(value.answer, key.digest, authority=object())
    with pytest.raises(TypeError):
        await cache.put(key, value.answer)
    assert await cache.get(key) is None
    assert "cached evidence" not in repr(value) and "Synthetic" not in repr(key)


@pytest.mark.parametrize(
    "offset,hit", [(86399.999999, True), (86400, False), (86400.000001, False)]
)
@pytest.mark.asyncio
async def test_exact_expiry_boundary(
    cache: ResponseCache,
    key: CacheKey,
    document: Chunk,
    seeded: None,
    database: Database,
    now: datetime,
    offset: float,
    hit: bool,
) -> None:
    principal = key.principal.model_copy(update={"expires_at": now + timedelta(days=2)})
    key = key.model_copy(update={"principal": principal})
    assert await cache.put(key, proof(key, document))
    database.clock = lambda: now + timedelta(seconds=offset)
    assert (await cache.get(key) is not None) == hit


@pytest.mark.parametrize(
    "change",
    [
        "subject",
        "role",
        "semester",
        "generation",
        "embedding",
        "models",
        "prompt",
        "citations",
        "question",
    ],
)
@pytest.mark.asyncio
async def test_key_scope_configuration_and_versions_isolate(
    cache: ResponseCache, key: CacheKey, document: Chunk, seeded: None, change: str
) -> None:
    assert await cache.put(key, proof(key, document))
    if change in ("subject", "role", "semester"):
        fields = (
            {"subject": uuid4()}
            if change == "subject"
            else {"role": "faculty"}
            if change == "role"
            else {"semester": 4}
        )
        other = key.model_copy(update={"principal": key.principal.model_copy(update=fields)})
    else:
        fields = (
            {"generation": 2}
            if change == "generation"
            else {"embedding_fingerprint": "b" * 64}
            if change == "embedding"
            else {"configuration": ProviderConfiguration(groq_model="other-model")}
            if change == "models"
            else {"prompt_version": 2}
            if change == "prompt"
            else {"citation_version": key.citation_version + 1}
            if change == "citations"
            else {"question": "different question"}
        )
        other = key.model_copy(update=fields)
    assert other.digest != key.digest and await cache.get(other) is None
    assert not await cache.put(other, proof(key, document))


def test_normalization_preserves_case_and_principal_session_independence(key: CacheKey) -> None:
    same = key.model_copy(
        update={
            "question": "Synthetic question",
            "principal": key.principal.model_copy(update={"jti": uuid4()}),
        }
    )
    assert same.digest == key.digest
    assert key.model_copy(update={"question": "synthetic question"}).digest != key.digest


@pytest.mark.parametrize(
    "change",
    [
        {"degraded_reason": DegradedReason.AZURE_UNAVAILABLE},
        {"mode": "abstained", "text": "Not specified in indexed circulars.", "citations": []},
        {"corpus_generation": 2},
        {"cache_hit": True},
        {"provider": "gemini", "model": "not-actual"},
    ],
)
@pytest.mark.asyncio
async def test_non_success_and_transient_degradation_not_cached(
    cache: ResponseCache, key: CacheKey, document: Chunk, seeded: None, change: dict[str, object]
) -> None:
    assert not await cache.put(key, proof(key, document, **change))
    assert await cache.get(key) is None


@pytest.mark.asyncio
async def test_active_chunk_and_acl_rechecked_without_generation_hint(
    cache: ResponseCache, key: CacheKey, document: Chunk, seeded: None, database: Database
) -> None:
    assert await cache.put(key, proof(key, document))
    with database.connect() as connection:
        connection.execute("UPDATE documents SET allowed_roles='[\"faculty\"]'")
    assert await cache.get(key) is None
    with database.connect() as connection:
        assert connection.execute("SELECT count(*) FROM response_cache").fetchone()[0] == 0


@pytest.mark.asyncio
async def test_expired_principal_cannot_hit_cache(
    cache: ResponseCache, key: CacheKey, document: Chunk, seeded: None, now: datetime
) -> None:
    assert await cache.put(key, proof(key, document))
    expired = key.model_copy(
        update={"principal": key.principal.model_copy(update={"expires_at": now})}
    )
    assert await cache.get(expired) is None


@pytest.mark.parametrize("change", ["pdf", "acl", "delete"])
@pytest.mark.asyncio
async def test_real_ingest_invalidates_cache(
    cache: ResponseCache,
    key: CacheKey,
    document: Chunk,
    seeded: None,
    local_search: LocalSearch,
    tmp_path: Path,
    jwt_secret: SecretStr,
    change: str,
) -> None:
    assert await cache.put(key, proof(key, document))
    service = IngestService(
        Settings(app_env="test", jwt_secret=jwt_secret, document_root=tmp_path / "managed"),
        local_search,
        local_embeddings=local_search.embeddings,
    )
    if change == "delete":
        await service.delete_doc(document.doc_id)
    else:
        path = tmp_path / "synthetic.pdf"
        canvas = Canvas(str(path))
        canvas.drawString(20, 400, "Synthetic: changed cached PDF text.")
        canvas.save()
        entry = ManifestEntry(
            doc_id=document.doc_id,
            path=path.name,
            title=document.title,
            branch="CSE_AIML",
            semester=3,
            allowed_roles=("faculty",) if change == "acl" else ("student",),
            provenance="synthetic",
        )
        await service.ingest(entry, input_root=tmp_path)
    assert await cache.get(key) is None
    with cache.database.connect() as connection:
        assert connection.execute("SELECT count(*) FROM response_cache").fetchone()[0] == 0


async def joined(cache: ResponseCache, key: CacheKey, count: int) -> None:
    changed = asyncio.Event()
    release = cache._lock.release

    def notify() -> None:
        release()
        changed.set()

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(cache._lock, "release", notify)
        async with asyncio.timeout(2):
            while key.digest not in cache._flights or cache._flights[key.digest].waiters < count:
                changed.clear()
                await changed.wait()


@pytest.mark.asyncio
async def test_single_flight_one_producer_and_unrelated_keys_progress(
    cache: ResponseCache, key: CacheKey, document: Chunk, seeded: None
) -> None:
    entered = asyncio.Event()
    release = asyncio.Event()
    calls: list[int] = []

    async def produce() -> ValidatedAnswer:
        calls.append(1)
        entered.set()
        await release.wait()
        return proof(key, document)

    owner = asyncio.create_task(cache.resolve(key, produce))
    await entered.wait()
    waiter = asyncio.create_task(cache.resolve(key, produce))
    await joined(cache, key, 2)
    other = key.model_copy(update={"question": "unrelated"})

    async def other_producer() -> ValidatedAnswer:
        return proof(other, document)

    assert (await cache.resolve(other, other_producer)).answer.corpus_generation == 1
    release.set()
    results = await asyncio.gather(owner, waiter)
    assert calls == [1] and results[0].answer == results[1].answer and cache._flights == {}


@pytest.mark.asyncio
async def test_cancelled_owner_releases_waiters_and_next_request(
    cache: ResponseCache, key: CacheKey, document: Chunk, seeded: None
) -> None:
    entered = asyncio.Event()

    async def producer() -> ValidatedAnswer:
        entered.set()
        await asyncio.Event().wait()
        return proof(key, document)

    owner = asyncio.create_task(cache.resolve(key, producer))
    await entered.wait()
    waiter = asyncio.create_task(cache.resolve(key, producer))
    await joined(cache, key, 2)
    owner.cancel()
    with pytest.raises(asyncio.CancelledError):
        await owner
    with pytest.raises(asyncio.CancelledError):
        await waiter
    assert cache._flights == {} and await cache.get(key) is None

    async def good() -> ValidatedAnswer:
        return proof(key, document)

    assert (await cache.resolve(key, good)).answer.corpus_generation == 1


@pytest.mark.asyncio
async def test_cancelled_waiter_does_not_cancel_producer(
    cache: ResponseCache, key: CacheKey, document: Chunk, seeded: None
) -> None:
    entered = asyncio.Event()
    release = asyncio.Event()

    async def producer() -> ValidatedAnswer:
        entered.set()
        await release.wait()
        return proof(key, document)

    owner = asyncio.create_task(cache.resolve(key, producer))
    await entered.wait()
    waiter = asyncio.create_task(cache.resolve(key, producer))
    await joined(cache, key, 2)
    waiter.cancel()
    with pytest.raises(asyncio.CancelledError):
        await waiter
    assert not owner.done()
    release.set()
    await owner
    assert await cache.get(key) is not None


@pytest.mark.asyncio
async def test_inflight_pdf_ingest_cannot_publish_old_answer(
    cache: ResponseCache,
    key: CacheKey,
    document: Chunk,
    seeded: None,
    local_search: LocalSearch,
    tmp_path: Path,
    jwt_secret: SecretStr,
) -> None:
    entered = asyncio.Event()
    release = asyncio.Event()

    async def producer() -> ValidatedAnswer:
        entered.set()
        await release.wait()
        return proof(key, document)

    task = asyncio.create_task(cache.resolve(key, producer))
    await entered.wait()
    path = tmp_path / "synthetic.pdf"
    canvas = Canvas(str(path))
    canvas.drawString(20, 400, "Synthetic: corpus changed during generation.")
    canvas.save()
    service = IngestService(
        Settings(app_env="test", jwt_secret=jwt_secret, document_root=tmp_path / "managed"),
        local_search,
        local_embeddings=local_search.embeddings,
    )
    entry = ManifestEntry(
        doc_id=document.doc_id,
        path=path.name,
        title=document.title,
        branch="CSE_AIML",
        semester=3,
        allowed_roles=("student",),
        provenance="synthetic",
    )
    await service.ingest(entry, input_root=tmp_path)
    release.set()
    with pytest.raises(CacheProductionError):
        await task
    assert await cache.get(key) is None and cache._flights == {}


@pytest.mark.asyncio
async def test_cleanup_is_bounded(
    cache: ResponseCache,
    key: CacheKey,
    document: Chunk,
    seeded: None,
    now: datetime,
    database: Database,
) -> None:
    key = key.model_copy(
        update={
            "principal": key.principal.model_copy(update={"expires_at": now + timedelta(days=3)})
        }
    )
    for index in range(7):
        other = key.model_copy(update={"question": str(index)})
        assert await cache.put(other, proof(other, document))
    database.clock = lambda: now + timedelta(days=1)
    assert await cache.cleanup(limit=3) == 3
    with database.connect() as connection:
        assert connection.execute("SELECT count(*) FROM response_cache").fetchone()[0] == 4
    assert await cache.cleanup() == 4


@pytest.mark.asyncio
async def test_single_flight_capacity_and_producer_error_are_bounded(
    cache: ResponseCache,
    key: CacheKey,
    document: Chunk,
    seeded: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import unipulse.rag.cache as module

    monkeypatch.setattr(module, "CACHE_SINGLE_FLIGHT_LIMIT", 1)
    entered = asyncio.Event()
    release = asyncio.Event()

    async def producer() -> ValidatedAnswer:
        entered.set()
        await release.wait()
        return proof(key, document)

    task = asyncio.create_task(cache.resolve(key, producer))
    await entered.wait()
    with pytest.raises(CacheBusy):
        await cache.resolve(key.model_copy(update={"question": "another"}), producer)
    with pytest.raises(CacheBusy):
        await cache.resolve(key, producer)
    release.set()
    await task

    async def broken() -> ValidatedAnswer:
        raise RuntimeError("CANARY-private-error")

    with pytest.raises(CacheProductionError) as caught:
        await cache.resolve(key.model_copy(update={"question": "failure"}), broken)
    assert "CANARY" not in repr(caught.value) and cache._flights == {}


@pytest.mark.asyncio
async def test_flight_timeout_cancels_owned_producer(
    cache: ResponseCache, key: CacheKey, seeded: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    import unipulse.rag.cache as module

    monkeypatch.setattr(module, "CACHE_SINGLE_FLIGHT_SECONDS", 0.02)
    cancelled = asyncio.Event()

    async def producer() -> ValidatedAnswer:
        try:
            await asyncio.Event().wait()
        finally:
            cancelled.set()
        raise AssertionError("unreachable")

    with pytest.raises(CacheProductionError):
        await cache.resolve(key, producer)
    assert cancelled.is_set() and cache._flights == {}


@pytest.mark.parametrize(
    "mutation",
    [
        "UPDATE response_cache SET expires_at='2026-12-08T00:00:00.000000Z'",
        "UPDATE response_cache SET created_at='2026-12-06T01:00:00.000000Z',"
        "expires_at='2026-12-07T01:00:00.000000Z'",
    ],
)
@pytest.mark.asyncio
async def test_malformed_or_future_ttl_not_accepted(
    cache: ResponseCache,
    key: CacheKey,
    document: Chunk,
    seeded: None,
    database: Database,
    mutation: str,
) -> None:
    assert await cache.put(key, proof(key, document))
    with database.connect() as connection:
        connection.execute(mutation)
    assert await cache.get(key) is None


@pytest.mark.asyncio
async def test_commit_between_initial_miss_and_flight_registration_does_not_regenerate(
    cache: ResponseCache,
    key: CacheKey,
    document: Chunk,
    seeded: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    original = cache.get
    calls: list[int] = []

    async def get_after_other_commit(checked: CacheKey) -> ValidatedAnswer | None:
        result = await original(checked)
        calls.append(1)
        if len(calls) == 1:
            assert result is None
            assert await cache.put(checked, proof(checked, document))
        return result

    monkeypatch.setattr(cache, "get", get_after_other_commit)

    async def forbidden() -> ValidatedAnswer:
        raise AssertionError("Duplicate provider work")

    result = await cache.resolve(key, forbidden)
    assert result.answer.cache_hit and len(calls) == 2


@pytest.mark.asyncio
async def test_row_capacity_is_bounded(
    cache: ResponseCache,
    key: CacheKey,
    document: Chunk,
    seeded: None,
    database: Database,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import unipulse.rag.cache as module

    monkeypatch.setattr(module, "CACHE_MAX_ROWS", 3)
    for index in range(8):
        other = key.model_copy(update={"question": f"question {index}"})
        assert await cache.put(other, proof(other, document))
        with database.connect() as connection:
            assert connection.execute("SELECT count(*) FROM response_cache").fetchone()[0] <= 3


@pytest.mark.asyncio
async def test_transient_provider_degradation_not_cached(
    cache: ResponseCache, key: CacheKey, document: Chunk, seeded: None
) -> None:
    assert not await cache.put(
        key, proof(key, document, degraded_reason=DegradedReason.PROVIDER_503)
    )
    assert await cache.get(key) is None


@pytest.mark.asyncio
async def test_existing_entry_at_capacity_keeps_original_expiry_and_other_rows(
    cache: ResponseCache,
    key: CacheKey,
    document: Chunk,
    seeded: None,
    database: Database,
    now: datetime,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import unipulse.rag.cache as module

    monkeypatch.setattr(module, "CACHE_MAX_ROWS", 2)
    other = key.model_copy(update={"question": "another question"})
    assert await cache.put(key, proof(key, document))
    assert await cache.put(other, proof(other, document))
    with database.connect() as connection:
        expiry = connection.execute(
            "SELECT expires_at FROM response_cache WHERE key_hash=?", (key.digest,)
        ).fetchone()[0]
    database.clock = lambda: now + timedelta(seconds=10)
    assert await cache.put(key, proof(key, document))
    assert await cache.get(other) is not None
    with database.connect() as connection:
        assert (
            connection.execute(
                "SELECT expires_at FROM response_cache WHERE key_hash=?", (key.digest,)
            ).fetchone()[0]
            == expiry
        )


@pytest.mark.asyncio
async def test_generated_answer_retains_actual_model_under_bound_request_configuration(
    cache: ResponseCache, key: CacheKey, document: Chunk, seeded: None
) -> None:
    configuration = ProviderConfiguration(
        llm_mode="live",
        gemini_model="unit-requested-alias",
        allow_remote_ai=True,
        free_tier_confirmed=True,
    )
    key = key.model_copy(update={"configuration": configuration})
    value = proof(key, document, mode="generated", provider="gemini", model="unit-actual-version")
    assert await cache.put(key, value)
    restored = await cache.get(key)
    assert (
        restored is not None
        and restored.answer.provider == "gemini"
        and restored.answer.model == "unit-actual-version"
    )
