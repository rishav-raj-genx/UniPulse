import json
import re
import sqlite3
from collections.abc import Sequence
from functools import partial
from threading import Lock
from typing import Annotated

from azure.core.credentials import AzureKeyCredential
from azure.core.exceptions import AzureError, HttpResponseError
from azure.core.pipeline.transport import RequestsTransport
from azure.core.rest import HttpRequest
from azure.search.documents import SearchClient
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from unipulse.config import PDF_MAX_CHUNKS, RETRIEVAL_CANDIDATES, Settings
from unipulse.db import transaction
from unipulse.rag.contracts import (
    BlockingRunner,
    Chunk,
    DegradedReason,
    FrozenModel,
    ProviderHealth,
    RetrievalError,
    SafeId,
    Scope,
    SearchHit,
    SearchResult,
    check_query,
    validate_vector,
)
from unipulse.rag.local_search import LocalSearch

API_VERSION = "2026-10-01"
_MAX_PAYLOAD = 8 * 1024 * 1024
_MAX_CORPUS_BYTES = 25 * 1024 * 1024
_SYNC_LOCK = Lock()


class _RemoteHit(BaseModel):
    model_config = ConfigDict(extra="ignore", hide_input_in_errors=True)
    chunk_id: SafeId
    document_version: Annotated[int, Field(strict=True, ge=1)]
    generation: Annotated[int, Field(strict=True, ge=0)]
    embedding_fingerprint: str
    score: Annotated[float, Field(alias="@search.score", allow_inf_nan=False, ge=0)] = 0


class _Response(BaseModel):
    model_config = ConfigDict(extra="ignore", hide_input_in_errors=True)
    value: list[_RemoteHit]


class _Acknowledgement(FrozenModel):
    key: str
    status: bool
    errorMessage: str | None = None
    statusCode: int


class _Acknowledgements(BaseModel):
    model_config = ConfigDict(extra="ignore", hide_input_in_errors=True)
    value: list[_Acknowledgement]


def scope_filter(scope: Scope, generation: int, fingerprint: str) -> str:
    checked = Scope.model_validate(scope.model_dump())
    if (
        type(generation) is not int
        or generation < 0
        or re.fullmatch("[a-f0-9]{64}", fingerprint) is None
    ):
        raise ValueError("Invalid corpus identity.")
    return (
        f"active eq true and branch eq '{checked.branch}' and semester eq {checked.semester} "
        f"and allowed_roles/any(r: r eq '{checked.role}') and generation eq {generation} "
        f"and embedding_fingerprint eq '{fingerprint}'"
    )


class AzureSearch:
    """F0 data-plane adapter. Never creates a service or changes billing/SKU."""

    def __init__(
        self, settings: Settings, local: LocalSearch, *, transport: RequestsTransport | None = None
    ) -> None:
        if (
            not settings.azure_search_endpoint
            or not settings.azure_search_api_key.get_secret_value()
            or not settings.free_tier_confirmed
            or re.fullmatch(r"[a-z0-9][a-z0-9-]{0,127}", settings.azure_search_index) is None
        ):
            raise RetrievalError(DegradedReason.AZURE_CONFIGURATION)
        self._settings = settings
        self._local = local
        self._transport = transport
        self._runner = BlockingRunner()
        self._last_error: DegradedReason | None = None

    def _request(self, operation: str, payload: dict[str, object]) -> str:
        endpoint = self._settings.azure_search_endpoint.rstrip("/")
        body = json.dumps(payload, allow_nan=False)
        if len(body.encode()) > _MAX_PAYLOAD:
            raise ValueError("Azure free index payload limit exceeded.")
        options: dict[str, object] = {
            "retry_total": 0,
            "retry_connect": 0,
            "retry_read": 0,
            "retry_status": 0,
            "connection_timeout": 3,
            "read_timeout": 5,
            "logging_enable": False,
            "redirect_max": 0,
        }
        if self._transport is not None:
            options["transport"] = self._transport
        with SearchClient(
            endpoint,
            self._settings.azure_search_index,
            AzureKeyCredential(self._settings.azure_search_api_key.get_secret_value()),
            api_version=API_VERSION,
            **options,
        ) as client:
            request = HttpRequest(
                "POST",
                f"{endpoint}/indexes/{self._settings.azure_search_index}/docs/{operation}?api-version={API_VERSION}",
                headers={"Content-Type": "application/json"},
                content=body,
            )
            response = client.send_request(request)
            if response.status_code >= 400:
                raise HttpResponseError(response=response)
            return response.text()

    async def search(self, query: str, scope: Scope, limit: int = 8) -> SearchResult:
        query, scope = check_query(query, scope, limit)
        state = await self._runner.run(self._local.state)
        generation, fingerprint, dimension, azure_generation = state
        reason: DegradedReason | None = None
        if azure_generation != generation or fingerprint is None:
            return await self._fallback(query, scope, limit, DegradedReason.AZURE_STALE)
        try:
            vector = validate_vector(await self._local.embeddings.embed_query(query), dimension)
            if self._local.embeddings.fingerprint != fingerprint:
                return await self._fallback(query, scope, limit, DegradedReason.EMBEDDING_MISMATCH)
            payload: dict[str, object] = {
                "search": query,
                "queryType": "simple",
                "searchFields": "text",
                "filter": scope_filter(scope, generation, fingerprint),
                "top": RETRIEVAL_CANDIDATES,
                "select": "chunk_id,document_version,generation,embedding_fingerprint",
                "vectorFilterMode": "preFilter",
                "vectorQueries": [
                    {
                        "kind": "vector",
                        "vector": list(vector),
                        "fields": "vector",
                        "k": RETRIEVAL_CANDIDATES,
                    }
                ],
            }
            semantic = self._settings.azure_search_semantic == "free"
            if semantic:
                payload.update(queryType="semantic", semanticConfiguration="unipulse-semantic")
            try:
                raw = await self._runner.run(partial(self._request, "search", payload))
            except HttpResponseError as error:
                if not semantic or not self._semantic_error(error):
                    raise
                payload.pop("semanticConfiguration")
                payload["queryType"] = "simple"
                reason = DegradedReason.SEMANTIC_UNAVAILABLE
                raw = await self._runner.run(partial(self._request, "search", payload))
            response = _Response.model_validate_json(raw)
            current_generation, canonical = await self._local.authorized_chunks(scope)
            current_state = await self._runner.run(self._local.state)
            if current_generation != generation or current_state != state:
                return await self._fallback(query, scope, limit, DegradedReason.AZURE_STALE)
            hits: dict[str, SearchHit] = {}
            for remote in response.value:
                chunk = canonical.get(remote.chunk_id)
                if (
                    chunk is None
                    or remote.document_version != chunk.document_version
                    or remote.generation != generation
                    or remote.embedding_fingerprint != fingerprint
                ):
                    return await self._fallback(query, scope, limit, DegradedReason.AZURE_STALE)
                hit = SearchHit(chunk=chunk, score=remote.score)
                if remote.chunk_id not in hits or hits[remote.chunk_id].score < hit.score:
                    hits[remote.chunk_id] = hit
            ordered = tuple(
                sorted(hits.values(), key=lambda h: (-h.score, h.chunk.chunk_id))[:limit]
            )
            self._last_error = None
            return SearchResult(
                hits=ordered, backend="azure_hybrid", degraded_reason=reason, generation=generation
            )
        except HttpResponseError as error:
            code = (
                DegradedReason.AZURE_CONFIGURATION
                if error.status_code in (400, 401, 403, 404, 422)
                else DegradedReason.AZURE_UNAVAILABLE
            )
            return await self._fallback(query, scope, limit, code)
        except (AzureError, TimeoutError):
            return await self._fallback(query, scope, limit, DegradedReason.AZURE_UNAVAILABLE)
        except RetrievalError as error:
            return await self._fallback(query, scope, limit, error.code)
        except ValueError:
            return await self._fallback(query, scope, limit, DegradedReason.AZURE_CONFIGURATION)

    @staticmethod
    def _semantic_error(error: HttpResponseError) -> bool:
        if error.status_code not in (400, 403, 429):
            return False
        if error.error is None:
            return False
        code: object = error.error.code
        return code in {
            "SemanticQueriesNotAvailable",
            "SemanticSearchNotEnabled",
            "SemanticQuotaExceeded",
            "SemanticSearchQuotaExceeded",
        }

    async def _fallback(
        self, query: str, scope: Scope, limit: int, reason: DegradedReason
    ) -> SearchResult:
        self._last_error = reason
        result = await self._local.search(query, scope, limit)
        return SearchResult(
            hits=result.hits,
            backend=result.backend,
            degraded_reason=reason,
            generation=result.generation,
        )

    async def health(self) -> ProviderHealth:
        generation, _, _, azure_generation = await self._runner.run(self._local.state)
        return ProviderHealth(
            available=azure_generation == generation and self._last_error is None,
            degraded_reason=(
                self._last_error if azure_generation == generation else DegradedReason.AZURE_STALE
            ),
            generation=generation,
        )

    async def upsert(self, chunks: Sequence[Chunk]) -> None:
        checked = tuple(Chunk.model_validate(c.model_dump()) for c in chunks)
        if not checked or len(checked) > PDF_MAX_CHUNKS:
            raise ValueError("Invalid cloud batch.")
        await self._runner.run(partial(self._sync, checked, None))

    async def delete_doc(self, doc_id: str) -> None:
        checked = TypeAdapter(SafeId).validate_python(doc_id)
        await self._runner.run(partial(self._sync, (), checked))

    def _sync(self, requested: tuple[Chunk, ...], deleted: str | None) -> None:
        with _SYNC_LOCK:
            try:
                self._sync_locked(requested, deleted)
            except Exception as error:
                with self._local.database.connect() as connection, transaction(connection):
                    connection.execute("UPDATE corpus_state SET azure_generation=-1")
                if isinstance(error, HttpResponseError):
                    reason = (
                        DegradedReason.AZURE_CONFIGURATION
                        if error.status_code in (400, 401, 403, 404, 422)
                        else DegradedReason.AZURE_UNAVAILABLE
                    )
                    raise RetrievalError(reason) from None
                if isinstance(error, AzureError):
                    raise RetrievalError(DegradedReason.AZURE_UNAVAILABLE) from None
                raise

    def _sync_locked(self, requested: tuple[Chunk, ...], deleted: str | None) -> None:
        database = self._local.database
        with database.connect() as connection, transaction(connection):
            rows: list[sqlite3.Row] = connection.execute(
                "SELECT c.payload FROM chunks c JOIN documents d ON c.doc_id=d.doc_id "
                "WHERE d.active=1 AND c.document_version=d.version ORDER BY c.chunk_id LIMIT ?",
                (PDF_MAX_CHUNKS + 1,),
            ).fetchall()
            all_chunks = tuple(Chunk.model_validate_json(str(row[0])) for row in rows)
            canonical = {c.chunk_id: c for c in all_chunks}
            if (
                any(canonical.get(c.chunk_id) != c for c in requested)
                or len(all_chunks) > PDF_MAX_CHUNKS
            ):
                raise ValueError(
                    "Cloud writes require current canonical chunks within free bounds."
                )
            if deleted is not None and any(c.doc_id == deleted for c in all_chunks):
                raise ValueError("Delete canonical document first.")
            generation: int = connection.execute(
                "SELECT generation FROM corpus_state WHERE singleton=1"
            ).fetchone()[0]
            connection.execute("UPDATE corpus_state SET azure_generation=-1")
        # No DB transaction is held across remote calls; partial failure stays disabled.
        actions: list[dict[str, object]] = []
        for chunk in all_chunks:
            action: dict[str, object] = chunk.model_dump(mode="json")
            action.update({"@search.action": "upload", "active": True, "generation": generation})
            actions.append(action)
        if len(json.dumps(actions).encode()) > _MAX_CORPUS_BYTES:
            raise ValueError("Cloud corpus exceeds conservative Free storage bound.")
        for start in range(0, len(actions), 32):
            if len(json.dumps({"value": actions[start : start + 32]}).encode()) > _MAX_PAYLOAD:
                raise ValueError("Azure free index payload limit exceeded.")
        for doc_id in sorted({c.doc_id for c in requested} | ({deleted} if deleted else set())):
            old: list[_RemoteHit] = []
            for offset in range(0, PDF_MAX_CHUNKS + 1, 1000):
                raw = self._request(
                    "search",
                    {
                        "search": "*",
                        "filter": f"doc_id eq '{doc_id}'",
                        "select": "chunk_id,document_version,generation,embedding_fingerprint",
                        "top": 1000,
                        "skip": offset,
                        "orderby": "chunk_id asc",
                    },
                )
                page = _Response.model_validate_json(raw).value
                old.extend(page)
                if len(old) > PDF_MAX_CHUNKS:
                    raise ValueError("Cloud document exceeds chunk bound.")
                if len(page) < 1000:
                    break
            if old:
                self._write_actions(
                    [{"@search.action": "delete", "chunk_id": h.chunk_id} for h in old]
                )
        if actions:
            self._write_actions(actions)
        with database.connect() as connection, transaction(connection):
            current: int = connection.execute(
                "SELECT generation FROM corpus_state WHERE singleton=1"
            ).fetchone()[0]
            if current != generation:
                raise RetrievalError(DegradedReason.AZURE_STALE)
            connection.execute("UPDATE corpus_state SET azure_generation=?", (generation,))
            connection.execute("UPDATE documents SET index_state='synced' WHERE active=1")
        self._last_error = None

    def _write_actions(self, actions: list[dict[str, object]]) -> None:
        for start in range(0, len(actions), 32):
            batch = actions[start : start + 32]
            raw = self._request("index", {"value": batch})
            result = _Acknowledgements.model_validate_json(raw).value
            expected = {str(a["chunk_id"]) for a in batch}
            if (
                len(result) != len(batch)
                or {a.key for a in result} != expected
                or not all(a.status for a in result)
            ):
                raise RetrievalError(DegradedReason.AZURE_UNAVAILABLE)
