import json
import sqlite3
from collections.abc import Callable
from itertools import product
from typing import Literal

import pytest
import requests
from azure.core.pipeline.transport import RequestsTransport
from conftest import FixedEmbeddings
from pydantic import SecretStr, TypeAdapter, ValidationError

from unipulse.config import Settings
from unipulse.db import Database
from unipulse.models import Role, Semester
from unipulse.rag.azure_search import API_VERSION, AzureSearch, scope_filter
from unipulse.rag.contracts import (
    Chunk,
    DegradedReason,
    EmbeddingProvider,
    RetrievalError,
    Scope,
    SearchProvider,
)
from unipulse.rag.local_search import LocalSearch

FINGERPRINT = "a" * 64


def chunk(name: str = "A", **changes: object) -> Chunk:
    return Chunk.model_validate(
        {
            "chunk_id": name,
            "doc_id": "DOC_" + name,
            "document_version": 1,
            "page": 1,
            "ordinal": 0,
            "title": "Synthetic: retrieval fixture",
            "text": "alpha campus",
            "branch": "CSE_AIML",
            "semester": 3,
            "allowed_roles": ["student"],
            "page_count": 1,
            "content_hash": "b" * 64,
            "provenance": "synthetic",
            "vector": [1.0, 0.0],
            "embedding_fingerprint": FINGERPRINT,
            **changes,
        }
    )


def scope(role: Role = "student", semester: Semester = 3) -> Scope:
    return Scope(role=role, branch="CSE_AIML", semester=semester)


def ids(result: object) -> list[str]:
    from unipulse.rag.contracts import SearchResult

    assert isinstance(result, SearchResult)
    return [hit.chunk.chunk_id for hit in result.hits]


@pytest.mark.parametrize("role,semester", list(product(("student", "cr", "faculty"), range(1, 9))))
@pytest.mark.asyncio
async def test_all_scope_combinations(
    local_search: LocalSearch, role: Role, semester: Semester
) -> None:
    records = [
        chunk(f"{r.upper()}_{s}", allowed_roles=[r], semester=s)
        for r, s in product(("student", "cr", "faculty"), range(1, 9))
    ]
    await local_search.upsert(records)
    result = await local_search.search("alpha", scope(role, semester))
    assert ids(result) == [f"{role.upper()}_{semester}"]


@pytest.mark.asyncio
async def test_rankings_and_stable_rrf(local_search: LocalSearch) -> None:
    await local_search.upsert(
        [
            chunk("A", text="alpha alpha", vector=[0.0, 1.0]),
            chunk("B", text="other", vector=[1.0, 0.0]),
        ]
    )
    result = await local_search.search("alpha", scope())
    assert ids(result) == ["A", "B"]
    assert result.hits[0].score == pytest.approx(1 / 61 + 1 / 62)
    assert result.hits[1].score == pytest.approx(1 / 61)
    assert ids(await local_search.search("vertical", scope())) == ["A", "B"]
    assert result.backend == "local_hybrid" and result.degraded_reason is None


@pytest.mark.asyncio
async def test_rrf_ties_are_key_sorted(local_search: LocalSearch) -> None:
    await local_search.upsert(
        [
            chunk("B", text="alpha alpha", vector=[0.0, 1.0]),
            chunk("A", text="alpha", vector=[1.0, 0.0]),
        ]
    )
    result = await local_search.search("alpha", scope())
    assert ids(result) == ["A", "B"]
    assert result.hits[0].score == result.hits[1].score


@pytest.mark.asyncio
async def test_acl_before_top_k_and_scoring(local_search: LocalSearch, database: Database) -> None:
    await local_search.upsert(
        [chunk(f"PRIVATE_{n}", allowed_roles=["faculty"], text="alpha " * 20) for n in range(40)]
        + [chunk("PUBLIC")]
    )
    with database.connect() as connection:
        connection.execute("UPDATE chunks SET payload='{}' WHERE chunk_id LIKE 'PRIVATE_%'")
    assert ids(await local_search.search("alpha", scope())) == ["PUBLIC"]
    assert ids(await local_search.search("alpha", scope("cr"))) == []


@pytest.mark.parametrize(
    "query",
    [
        '" OR * NEAR(',
        "alpha'); DROP TABLE documents;--",
        "alpha OR NOT faculty",
        "*",
        "r: r eq 'faculty'",
        "😀",
    ],
)
@pytest.mark.asyncio
async def test_query_is_data(local_search: LocalSearch, query: str) -> None:
    await local_search.upsert([chunk(), chunk("SECRET", allowed_roles=["faculty"])])
    result = await local_search.search(query, scope())
    assert set(ids(result)) <= {"A"}
    assert len((await local_search.authorized_chunks(scope()))[1]) == 1


@pytest.mark.asyncio
async def test_lexical_degradation(local_search: LocalSearch, embeddings: FixedEmbeddings) -> None:
    await local_search.upsert([chunk()])
    embeddings.unavailable = True
    result = await local_search.search("alpha", scope())
    assert ids(result) == ["A"] and result.backend == "local_lexical"
    assert result.degraded_reason == DegradedReason.LOCAL_MODEL_UNAVAILABLE


@pytest.mark.asyncio
async def test_embedding_mismatch_never_scores(
    local_search: LocalSearch, embeddings: FixedEmbeddings
) -> None:
    await local_search.upsert([chunk()])
    embeddings.fingerprint = "c" * 64
    result = await local_search.search("alpha", scope())
    assert (
        result.backend == "local_lexical"
        and result.degraded_reason == DegradedReason.EMBEDDING_MISMATCH
    )
    with pytest.raises(RetrievalError):
        await local_search.upsert([chunk("B", embedding_fingerprint="c" * 64)])


@pytest.mark.asyncio
async def test_atomic_replace_delete_and_fts(local_search: LocalSearch, database: Database) -> None:
    await local_search.upsert([chunk("A"), chunk("B", doc_id="DOC_A", ordinal=1, text="retired")])
    initial = local_search.state()[0]
    await local_search.upsert([chunk("A"), chunk("B", doc_id="DOC_A", ordinal=1, text="retired")])
    assert local_search.state()[0] == initial
    await local_search.upsert([chunk("C", doc_id="DOC_A", document_version=2, text="replacement")])
    assert ids(await local_search.search("retired", scope())) == ["C"]
    with database.connect() as connection:
        assert (
            connection.execute(
                "SELECT count(*) FROM chunks_fts WHERE chunks_fts MATCH 'retired'"
            ).fetchone()[0]
            == 0
        )
    with pytest.raises((ValueError, sqlite3.IntegrityError)):
        await local_search.upsert(
            [
                chunk("D", doc_id="DOC_A", document_version=3),
                chunk("E", doc_id="DOC_A", document_version=3),
            ]
        )
    assert ids(await local_search.search("replacement", scope())) == ["C"]
    await local_search.delete_doc("DOC_A")
    assert ids(await local_search.search("replacement", scope())) == []
    assert local_search.state()[1] is None


@pytest.mark.parametrize(
    "changes",
    [
        {"role": "faculty' or true"},
        {"branch": "CSE"},
        {"semester": True},
        {"semester": "3"},
        {"semester": 0},
        {"extra": "x"},
    ],
)
def test_hostile_scope_rejected(changes: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        Scope.model_validate(scope().model_dump() | changes)


@pytest.mark.parametrize(
    "query,limit", [("", 8), ("x" * 501, 8), ("alpha", 0), ("alpha", 9), ("alpha", True)]
)
@pytest.mark.asyncio
async def test_query_bounds(local_search: LocalSearch, query: str, limit: int) -> None:
    with pytest.raises(ValueError):
        await local_search.search(query, scope(), limit)


class FakeSession(requests.Session):
    def __init__(self) -> None:
        super().__init__()
        self.payloads: list[dict[str, object]] = []
        self.replies: list[tuple[int, dict[str, object]] | requests.exceptions.Timeout] = []
        self.hook: Callable[[], None] | None = None

    def send(self, request: requests.PreparedRequest, **kwargs: object) -> requests.Response:
        assert API_VERSION in str(request.url)
        body = request.body
        assert isinstance(body, (str, bytes))
        self.payloads.append(TypeAdapter(dict[str, object]).validate_json(body))
        if self.hook:
            self.hook()
        assert self.replies, "Unexpected extra SDK attempt"
        reply = self.replies.pop(0)
        if isinstance(reply, requests.exceptions.Timeout):
            raise reply
        status, content = reply
        response = requests.Response()
        response.status_code = status
        response._content = json.dumps(content).encode()
        from io import BytesIO

        from urllib3.response import HTTPResponse

        response.raw = HTTPResponse(body=BytesIO(response._content), preload_content=False)
        response._content_consumed = True
        response.headers["Content-Type"] = "application/json"
        response.request = request
        response.url = request.url
        return response


def azure(
    local: LocalSearch,
    secret: SecretStr,
    session: FakeSession,
    semantic: Literal["off", "free"] = "off",
) -> AzureSearch:
    settings = Settings(
        app_env="test",
        jwt_secret=secret,
        azure_search_endpoint="https://example.search.windows.net",
        azure_search_api_key=SecretStr("test-only-not-real"),
        free_tier_confirmed=True,
        azure_search_semantic=semantic,
    )
    return AzureSearch(
        settings, local, transport=RequestsTransport(session=session, session_owner=False)
    )


def remote(name: str = "A", generation: int = 1, **changes: object) -> dict[str, object]:
    return {
        "chunk_id": name,
        "document_version": 1,
        "generation": generation,
        "embedding_fingerprint": FINGERPRINT,
        "@search.score": 1.0,
        **changes,
    }


def synced(database: Database) -> None:
    with database.connect() as connection:
        connection.execute("UPDATE corpus_state SET azure_generation=generation")


@pytest.mark.asyncio
async def test_azure_request_prefilter_and_canonical_text(
    local_search: LocalSearch, database: Database, jwt_secret: SecretStr
) -> None:
    await local_search.upsert([chunk()])
    synced(database)
    session = FakeSession()
    session.replies = [(200, {"value": [remote(text="untrusted remote replacement")]})]
    result = await azure(local_search, jwt_secret, session).search("alpha", scope())
    assert result.backend == "azure_hybrid" and result.hits[0].chunk.text == "alpha campus"
    request = session.payloads[0]
    assert request["vectorFilterMode"] == "preFilter" and request["top"] == 30
    assert request["filter"] == scope_filter(scope(), 1, FINGERPRINT)
    assert "semanticConfiguration" not in request
    assert len(session.payloads) == 1


@pytest.mark.parametrize(
    "code", ["SemanticSearchNotEnabled", "SemanticQuotaExceeded", "SemanticQueriesNotAvailable"]
)
@pytest.mark.asyncio
async def test_semantic_downgrade_payload(
    local_search: LocalSearch, database: Database, jwt_secret: SecretStr, code: str
) -> None:
    await local_search.upsert([chunk()])
    synced(database)
    session = FakeSession()
    session.replies = [
        (400, {"error": {"code": code, "message": "private provider detail"}}),
        (200, {"value": [remote()]}),
    ]
    result = await azure(local_search, jwt_secret, session, "free").search("alpha", scope())
    assert (
        result.backend == "azure_hybrid"
        and result.degraded_reason == DegradedReason.SEMANTIC_UNAVAILABLE
    )
    assert len(session.payloads) == 2
    assert session.payloads[0]["queryType"] == "semantic"
    assert (
        session.payloads[1]["queryType"] == "simple"
        and "semanticConfiguration" not in session.payloads[1]
    )
    assert session.payloads[0]["filter"] == session.payloads[1]["filter"]


@pytest.mark.parametrize(
    "status,reason",
    [
        (401, DegradedReason.AZURE_CONFIGURATION),
        (403, DegradedReason.AZURE_CONFIGURATION),
        (400, DegradedReason.AZURE_CONFIGURATION),
        (404, DegradedReason.AZURE_CONFIGURATION),
        (429, DegradedReason.AZURE_UNAVAILABLE),
        (503, DegradedReason.AZURE_UNAVAILABLE),
    ],
)
@pytest.mark.asyncio
async def test_azure_failure_is_visible_local_fallback(
    local_search: LocalSearch,
    database: Database,
    jwt_secret: SecretStr,
    status: int,
    reason: DegradedReason,
) -> None:
    await local_search.upsert([chunk()])
    synced(database)
    session = FakeSession()
    session.replies = [(status, {"error": {"code": "other", "message": "provider secret"}})]
    result = await azure(local_search, jwt_secret, session).search("alpha", scope())
    assert (
        ids(result) == ["A"]
        and result.backend == "local_hybrid"
        and result.degraded_reason == reason
    )
    assert len(session.payloads) == 1 and "provider secret" not in result.model_dump_json()


@pytest.mark.asyncio
async def test_timeout_no_sdk_retry(
    local_search: LocalSearch, database: Database, jwt_secret: SecretStr
) -> None:
    await local_search.upsert([chunk()])
    synced(database)
    session = FakeSession()
    session.replies = [requests.exceptions.Timeout("private")]
    result = await azure(local_search, jwt_secret, session).search("alpha", scope())
    assert ids(result) == ["A"] and result.degraded_reason == DegradedReason.AZURE_UNAVAILABLE
    assert len(session.payloads) == 1


@pytest.mark.parametrize(
    "hit",
    [
        remote(generation=0),
        remote(document_version=2),
        remote(embedding_fingerprint="c" * 64),
        remote(name="SECRET"),
    ],
)
@pytest.mark.asyncio
async def test_stale_or_unauthorized_cloud_results_fail_closed(
    local_search: LocalSearch, database: Database, jwt_secret: SecretStr, hit: dict[str, object]
) -> None:
    await local_search.upsert([chunk(), chunk("SECRET", allowed_roles=["faculty"])])
    synced(database)
    session = FakeSession()
    session.replies = [(200, {"value": [hit]})]
    result = await azure(local_search, jwt_secret, session).search("alpha", scope())
    assert ids(result) == ["A"] and result.degraded_reason == DegradedReason.AZURE_STALE


@pytest.mark.asyncio
async def test_stale_generation_avoids_cloud(
    local_search: LocalSearch, jwt_secret: SecretStr
) -> None:
    await local_search.upsert([chunk()])
    session = FakeSession()
    result = await azure(local_search, jwt_secret, session).search("alpha", scope())
    assert ids(result) == ["A"] and session.payloads == []
    assert result.degraded_reason == DegradedReason.AZURE_STALE


@pytest.mark.asyncio
async def test_cloud_sync_acknowledgement_and_partial_failure(
    local_search: LocalSearch, database: Database, jwt_secret: SecretStr
) -> None:
    await local_search.upsert([chunk()])
    session = FakeSession()
    session.replies = [
        (200, {"value": []}),
        (200, {"value": [{"key": "A", "status": True, "errorMessage": None, "statusCode": 201}]}),
    ]
    provider = azure(local_search, jwt_secret, session)
    await provider.upsert([chunk()])
    assert (await provider.health()).available
    assert session.payloads[1]["value"] == [
        chunk().model_dump(mode="json")
        | {"@search.action": "upload", "active": True, "generation": 1}
    ]
    session.replies = [
        (200, {"value": [remote()]}),
        (
            200,
            {
                "value": [
                    {"key": "A", "status": False, "errorMessage": "private", "statusCode": 500}
                ]
            },
        ),
    ]
    with pytest.raises(RetrievalError):
        await provider.upsert([chunk()])
    assert not (await provider.health()).available


def test_protocol_assignments(local_search: LocalSearch, embeddings: FixedEmbeddings) -> None:
    provider: SearchProvider = local_search
    embedder: EmbeddingProvider = embeddings
    assert provider is local_search and embedder is embeddings


@pytest.mark.parametrize("bound", ["_MAX_PAYLOAD", "_MAX_CORPUS_BYTES"])
@pytest.mark.asyncio
async def test_cloud_limits_checked_before_remote_delete(
    local_search: LocalSearch, jwt_secret: SecretStr, monkeypatch: pytest.MonkeyPatch, bound: str
) -> None:
    import unipulse.rag.azure_search as module

    await local_search.upsert([chunk()])
    session = FakeSession()
    monkeypatch.setattr(module, bound, 1)
    with pytest.raises(ValueError):
        await azure(local_search, jwt_secret, session).upsert([chunk()])
    assert session.payloads == []


@pytest.mark.parametrize("role,semester", list(product(("student", "cr", "faculty"), range(1, 9))))
@pytest.mark.asyncio
async def test_azure_scopes_at_http_boundary(
    local_search: LocalSearch,
    database: Database,
    jwt_secret: SecretStr,
    role: Role,
    semester: Semester,
) -> None:
    await local_search.upsert([chunk(allowed_roles=[role], semester=semester)])
    synced(database)
    session = FakeSession()
    session.replies = [(200, {"value": [remote()]})]
    result = await azure(local_search, jwt_secret, session).search("alpha", scope(role, semester))
    assert result.backend == "azure_hybrid" and ids(result) == ["A"]
    assert session.payloads[0]["filter"] == scope_filter(scope(role, semester), 1, FINGERPRINT)


@pytest.mark.asyncio
async def test_second_semantic_failure_falls_back_once(
    local_search: LocalSearch,
    database: Database,
    jwt_secret: SecretStr,
) -> None:
    await local_search.upsert([chunk()])
    synced(database)
    session = FakeSession()
    session.replies = [
        (429, {"error": {"code": "SemanticQuotaExceeded", "message": "quota"}}),
        (503, {"error": {"code": "Unavailable", "message": "private"}}),
    ]
    result = await azure(local_search, jwt_secret, session, "free").search("alpha", scope())
    assert ids(result) == ["A"] and result.backend == "local_hybrid"
    assert result.degraded_reason == DegradedReason.AZURE_UNAVAILABLE
    assert len(session.payloads) == 2


@pytest.mark.asyncio
async def test_zero_authorized_cloud_hits(
    local_search: LocalSearch,
    database: Database,
    jwt_secret: SecretStr,
) -> None:
    await local_search.upsert([chunk(allowed_roles=["faculty"])])
    synced(database)
    session = FakeSession()
    session.replies = [(200, {"value": []})]
    result = await azure(local_search, jwt_secret, session).search("alpha", scope())
    assert result.hits == () and result.backend == "azure_hybrid"


@pytest.mark.asyncio
async def test_generation_change_during_cloud_request(
    local_search: LocalSearch,
    database: Database,
    jwt_secret: SecretStr,
) -> None:
    await local_search.upsert([chunk()])
    synced(database)

    def narrow_acl() -> None:
        with database.connect() as connection:
            connection.execute("UPDATE documents SET active=0")
            connection.execute(
                "UPDATE corpus_state SET generation=generation+1,azure_generation=-1"
            )

    session = FakeSession()
    session.replies = [(200, {"value": [remote()]})]
    session.hook = narrow_acl
    result = await azure(local_search, jwt_secret, session).search("alpha", scope())
    assert result.hits == () and result.generation == 2
    assert result.degraded_reason == DegradedReason.AZURE_STALE


@pytest.mark.asyncio
async def test_local_authorization_recheck_requeries_once(
    local_search: LocalSearch,
    database: Database,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from unipulse.rag.contracts import SearchResult

    await local_search.upsert([chunk()])
    checks: list[int] = []
    original = local_search._recheck

    def recheck(result: SearchResult, visibility: Scope) -> bool:
        checks.append(result.generation)
        if len(checks) == 1:
            with database.connect() as connection:
                connection.execute("UPDATE documents SET active=0")
                connection.execute("UPDATE corpus_state SET generation=generation+1")
        return original(result, visibility)

    monkeypatch.setattr(local_search, "_recheck", recheck)
    result = await local_search.search("alpha", scope())
    assert result.hits == () and checks == [1, 2]


@pytest.mark.asyncio
async def test_repeated_corpus_churn_is_visible(
    local_search: LocalSearch,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from unipulse.rag.contracts import SearchResult

    await local_search.upsert([chunk()])
    checks: list[int] = []

    def recheck(result: SearchResult, visibility: Scope) -> bool:
        checks.append(result.generation)
        return False

    monkeypatch.setattr(local_search, "_recheck", recheck)
    with pytest.raises(RetrievalError) as caught:
        await local_search.search("alpha", scope())
    assert caught.value.code == DegradedReason.CORPUS_CHANGED and len(checks) == 2


@pytest.mark.asyncio
async def test_cloud_delete_ack_then_current_corpus(
    local_search: LocalSearch,
    database: Database,
    jwt_secret: SecretStr,
) -> None:
    await local_search.upsert([chunk()])
    synced(database)
    await local_search.delete_doc("DOC_A")
    session = FakeSession()
    session.replies = [
        (200, {"value": [remote()]}),
        (200, {"value": [{"key": "A", "status": True, "statusCode": 200, "errorMessage": None}]}),
    ]
    provider = azure(local_search, jwt_secret, session)
    await provider.delete_doc("DOC_A")
    assert (await provider.health()).available
    assert session.payloads[0]["filter"] == "doc_id eq 'DOC_A'"
    assert session.payloads[1]["value"] == [{"@search.action": "delete", "chunk_id": "A"}]


@pytest.mark.asyncio
async def test_schema_error_does_not_leak_provider_text(
    local_search: LocalSearch,
    database: Database,
    jwt_secret: SecretStr,
) -> None:
    await local_search.upsert([chunk()])
    synced(database)
    session = FakeSession()
    session.replies = [(200, {"value": [{"chunk_id": "private bogus"}]})]
    result = await azure(local_search, jwt_secret, session).search("alpha", scope())
    assert ids(result) == ["A"] and result.degraded_reason == DegradedReason.AZURE_CONFIGURATION


@pytest.mark.asyncio
async def test_health_exposes_known_configuration_failure(
    local_search: LocalSearch, database: Database, jwt_secret: SecretStr
) -> None:
    await local_search.upsert([chunk()])
    synced(database)
    session = FakeSession()
    session.replies = [(401, {"error": {"code": "Unauthorized", "message": "private"}})]
    provider = azure(local_search, jwt_secret, session)
    await provider.search("alpha", scope())
    health = await provider.health()
    assert not health.available and health.degraded_reason == DegradedReason.AZURE_CONFIGURATION


@pytest.mark.parametrize(
    "changes", [{"generation": True}, {"generation": -1}, {"fingerprint": "' or true"}]
)
def test_filter_compiler_rejects_invalid_identity(changes: dict[str, object]) -> None:
    from typing import Annotated

    from pydantic import BaseModel, ConfigDict, Field

    class Identity(BaseModel):
        model_config = ConfigDict(strict=True)
        generation: Annotated[int, Field(ge=0)] = 1
        fingerprint: str = FINGERPRINT

    with pytest.raises(ValueError):
        values = Identity.model_validate(changes)
        scope_filter(scope(), values.generation, values.fingerprint)


@pytest.mark.asyncio
async def test_azure_inflight_sync_disables_response(
    local_search: LocalSearch, database: Database, jwt_secret: SecretStr
) -> None:
    await local_search.upsert([chunk()])
    synced(database)
    session = FakeSession()

    def begin_sync() -> None:
        with database.connect() as connection:
            connection.execute("UPDATE corpus_state SET azure_generation=-1")

    session.hook = begin_sync
    session.replies = [(200, {"value": [remote()]})]
    result = await azure(local_search, jwt_secret, session).search("alpha", scope())
    assert ids(result) == ["A"] and result.backend == "local_hybrid"
    assert result.degraded_reason == DegradedReason.AZURE_STALE


@pytest.mark.asyncio
async def test_health_discloses_mismatched_active_embedding_space(
    local_search: LocalSearch, embeddings: FixedEmbeddings
) -> None:
    await local_search.upsert([chunk()])
    embeddings.fingerprint = "c" * 64
    health = await local_search.health()
    assert health.available and health.degraded_reason == DegradedReason.EMBEDDING_MISMATCH
