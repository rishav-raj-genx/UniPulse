import json
import math
import re
import sqlite3
from collections.abc import Callable, Sequence
from functools import partial

from pydantic import TypeAdapter

from unipulse.config import PDF_MAX_CHUNKS, RETRIEVAL_CANDIDATES, RRF_CONSTANT
from unipulse.db import Database, transaction
from unipulse.rag.contracts import (
    BlockingRunner,
    Chunk,
    DegradedReason,
    EmbeddingProvider,
    ProviderHealth,
    RetrievalError,
    SafeId,
    Scope,
    SearchHit,
    SearchResult,
    Vector,
    check_query,
    validate_vector,
)

_ACL = """d.active=1 AND c.document_version=d.version
    AND d.branch=? AND d.semester=?
    AND EXISTS(SELECT 1 FROM json_each(d.allowed_roles) WHERE value=?)"""


def _scope_parameters(scope: Scope) -> tuple[str, int, str]:
    return scope.branch, scope.semester, scope.role


def _chunk(row: sqlite3.Row) -> Chunk:
    payload: str = row["payload"]
    return Chunk.model_validate_json(payload)


def _bump(connection: sqlite3.Connection) -> None:
    connection.execute(
        "UPDATE corpus_state SET generation=generation+1,azure_generation=-1 WHERE singleton=1"
    )
    if (
        connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='response_cache'"
        ).fetchone()
        is not None
    ):
        connection.execute("DELETE FROM response_cache")


def _document_metadata(chunk: Chunk) -> tuple[object, ...]:
    return (
        chunk.document_version,
        chunk.content_hash,
        chunk.title,
        chunk.source_url,
        chunk.provenance,
        chunk.branch,
        chunk.semester,
        chunk.allowed_roles,
        chunk.page_count,
        chunk.content_path,
    )


class LocalSearch:
    """Canonical local index. Mutation methods accept trusted operator input only."""

    def __init__(self, database: Database, embeddings: EmbeddingProvider) -> None:
        self.database = database
        self.embeddings = embeddings
        self._runner = BlockingRunner()

    def state(self) -> tuple[int, str | None, int | None, int]:
        with self.database.connect() as connection:
            row: sqlite3.Row | None = connection.execute(
                "SELECT * FROM corpus_state WHERE singleton=1"
            ).fetchone()
            if row is None:
                raise RetrievalError(DegradedReason.EMBEDDING_MISMATCH)
            return (
                row["generation"],
                row["embedding_fingerprint"],
                row["dimension"],
                row["azure_generation"],
            )

    async def health(self) -> ProviderHealth:
        generation, fingerprint, dimension, _ = await self._runner.run(self.state)
        try:
            loaded = self.embeddings.fingerprint
        except RetrievalError as error:
            return ProviderHealth(available=True, degraded_reason=error.code, generation=generation)
        if fingerprint is not None and (
            loaded != fingerprint or self.embeddings.dimension != dimension
        ):
            return ProviderHealth(
                available=True,
                degraded_reason=DegradedReason.EMBEDDING_MISMATCH,
                generation=generation,
            )
        return ProviderHealth(available=True, generation=generation)

    async def upsert(self, chunks: Sequence[Chunk]) -> None:
        checked = tuple(Chunk.model_validate(chunk.model_dump()) for chunk in chunks)
        if not checked or len(checked) > PDF_MAX_CHUNKS:
            raise ValueError("Invalid chunk batch size.")
        await self._runner.run(partial(self._upsert, checked))

    def _upsert(
        self, chunks: tuple[Chunk, ...], *, before_commit: Callable[[], None] | None = None
    ) -> None:
        if len({c.chunk_id for c in chunks}) != len(chunks):
            raise ValueError("Duplicate chunk IDs.")
        spaces = {(c.embedding_fingerprint, len(c.vector)) for c in chunks}
        if len(spaces) != 1:
            raise RetrievalError(DegradedReason.EMBEDDING_MISMATCH)
        fingerprint, dimension = next(iter(spaces))
        grouped: dict[str, list[Chunk]] = {}
        for chunk in chunks:
            grouped.setdefault(chunk.doc_id, []).append(chunk)
        with self.database.connect() as connection, transaction(connection):
            state: sqlite3.Row = connection.execute(
                "SELECT * FROM corpus_state WHERE singleton=1"
            ).fetchone()
            if state["embedding_fingerprint"] not in (None, fingerprint) or state[
                "dimension"
            ] not in (None, dimension):
                raise RetrievalError(DegradedReason.EMBEDDING_MISMATCH)
            changed = False
            for doc_id, items in grouped.items():
                first = items[0]
                if any(_document_metadata(item) != _document_metadata(first) for item in items):
                    raise ValueError("Inconsistent document metadata.")
                old: sqlite3.Row | None = connection.execute(
                    "SELECT version FROM documents WHERE doc_id=?", (doc_id,)
                ).fetchone()
                if old is not None and first.document_version <= old[0]:
                    prior: list[sqlite3.Row] = connection.execute(
                        "SELECT payload FROM chunks WHERE doc_id=? ORDER BY chunk_id", (doc_id,)
                    ).fetchall()
                    if sorted(c.model_dump_json() for c in items) == sorted(
                        str(row[0]) for row in prior
                    ):
                        continue
                    raise ValueError("Document version must increase.")
                connection.execute("DELETE FROM chunks WHERE doc_id=?", (doc_id,))
                connection.execute("DELETE FROM documents WHERE doc_id=?", (doc_id,))
                connection.execute(
                    "INSERT INTO documents VALUES(?,?,?,?,?,?,?,?,?,?,1,'local',?)",
                    (
                        doc_id,
                        first.document_version,
                        first.content_hash,
                        first.title,
                        first.source_url,
                        first.provenance,
                        first.branch,
                        first.semester,
                        json.dumps(first.allowed_roles, separators=(",", ":")),
                        first.page_count,
                        first.content_path,
                    ),
                )
                for chunk in items:
                    connection.execute(
                        "INSERT INTO chunks VALUES(?,?,?,?,?,?,?)",
                        (
                            chunk.chunk_id,
                            chunk.doc_id,
                            chunk.document_version,
                            chunk.page,
                            chunk.ordinal,
                            chunk.text,
                            chunk.model_dump_json(),
                        ),
                    )
                changed = True
            if changed:
                connection.execute(
                    "UPDATE corpus_state SET embedding_fingerprint=?,dimension=? WHERE singleton=1",
                    (fingerprint, dimension),
                )
                _bump(connection)
            if before_commit is not None:
                before_commit()

    async def delete_doc(self, doc_id: str) -> None:
        checked = TypeAdapter(SafeId).validate_python(doc_id)
        await self._runner.run(partial(self._delete, checked))

    def _delete(self, doc_id: str) -> None:
        with self.database.connect() as connection, transaction(connection):
            count = connection.execute("DELETE FROM documents WHERE doc_id=?", (doc_id,)).rowcount
            if count:
                _bump(connection)
                if connection.execute("SELECT 1 FROM chunks LIMIT 1").fetchone() is None:
                    connection.execute(
                        "UPDATE corpus_state SET embedding_fingerprint=NULL,dimension=NULL "
                        "WHERE singleton=1"
                    )

    async def search(self, query: str, scope: Scope, limit: int = 8) -> SearchResult:
        query, scope = check_query(query, scope, limit)
        reason: DegradedReason | None = None
        vector: Vector | None = None
        fingerprint: str | None = None
        try:
            vector = validate_vector(
                await self.embeddings.embed_query(query), self.embeddings.dimension
            )
            fingerprint = self.embeddings.fingerprint
        except RetrievalError as error:
            reason = error.code
        for _ in range(2):
            result = await self._runner.run(
                partial(self._search, query, scope, limit, vector, fingerprint, reason)
            )
            if await self._runner.run(partial(self._recheck, result, scope)):
                return result
        raise RetrievalError(DegradedReason.CORPUS_CHANGED)

    def _recheck(self, result: SearchResult, scope: Scope) -> bool:
        generation, authorized = self._authorized(scope)
        return generation == result.generation and all(
            authorized.get(hit.chunk.chunk_id) == hit.chunk for hit in result.hits
        )

    def _search(
        self,
        query: str,
        scope: Scope,
        limit: int,
        vector: Vector | None,
        fingerprint: str | None,
        reason: DegradedReason | None,
    ) -> SearchResult:
        with self.database.connect() as connection:
            connection.execute("BEGIN")
            state: sqlite3.Row = connection.execute(
                "SELECT * FROM corpus_state WHERE singleton=1"
            ).fetchone()
            if vector is not None and (
                state["embedding_fingerprint"] != fingerprint or state["dimension"] != len(vector)
            ):
                vector = None
                reason = DegradedReason.EMBEDDING_MISMATCH
            # Scope is bound in SQL before either candidate limit or vector scoring.
            rows: list[sqlite3.Row] = connection.execute(
                "SELECT c.payload FROM chunks c JOIN documents d ON c.doc_id=d.doc_id WHERE "
                + _ACL,
                _scope_parameters(scope),
            ).fetchall()
            authorized = {_chunk(row).chunk_id: _chunk(row) for row in rows}
            tokens = re.findall(r"\w+", query, flags=re.UNICODE)
            lexical: list[str] = []
            if tokens:
                match = " OR ".join('"' + token.replace('"', '""') + '"' for token in tokens)
                lexical_rows: list[sqlite3.Row] = connection.execute(
                    "SELECT c.chunk_id FROM chunks_fts JOIN chunks c ON c.rowid=chunks_fts.rowid "
                    "JOIN documents d ON d.doc_id=c.doc_id WHERE chunks_fts MATCH ? AND "
                    + _ACL
                    + " ORDER BY bm25(chunks_fts),c.chunk_id LIMIT ?",
                    (match, *_scope_parameters(scope), RETRIEVAL_CANDIDATES),
                ).fetchall()
                lexical = [str(row[0]) for row in lexical_rows]
            semantic: list[str] = []
            if vector is not None:
                norm = math.hypot(*vector)
                scores: dict[str, float] = {}
                for key, chunk in authorized.items():
                    if chunk.embedding_fingerprint != fingerprint:
                        raise RetrievalError(DegradedReason.EMBEDDING_MISMATCH)
                    candidate = validate_vector(chunk.vector, len(vector))
                    candidate_norm = math.hypot(*candidate)
                    scores[key] = sum(
                        a / norm * (b / candidate_norm)
                        for a, b in zip(vector, candidate, strict=True)
                    )
                semantic = sorted(scores, key=lambda key: (-scores[key], key))[
                    :RETRIEVAL_CANDIDATES
                ]
            fused: dict[str, float] = {}
            for ranking in (lexical, semantic):
                for rank, key in enumerate(ranking, 1):
                    fused[key] = fused.get(key, 0) + 1 / (RRF_CONSTANT + rank)
            ordered = sorted(fused, key=lambda key: (-fused[key], key))[:limit]
            hits = tuple(SearchHit(chunk=authorized[key], score=fused[key]) for key in ordered)
            return SearchResult(
                hits=hits,
                backend="local_hybrid" if vector is not None else "local_lexical",
                degraded_reason=reason,
                generation=state["generation"],
            )

    async def authorized_chunks(self, scope: Scope) -> tuple[int, dict[str, Chunk]]:
        return await self._runner.run(
            partial(self._authorized, Scope.model_validate(scope.model_dump()))
        )

    def _authorized(self, scope: Scope) -> tuple[int, dict[str, Chunk]]:
        with self.database.connect() as connection:
            connection.execute("BEGIN")
            generation: int = connection.execute(
                "SELECT generation FROM corpus_state WHERE singleton=1"
            ).fetchone()[0]
            rows: list[sqlite3.Row] = connection.execute(
                "SELECT c.payload FROM chunks c JOIN documents d ON c.doc_id=d.doc_id WHERE "
                + _ACL,
                _scope_parameters(scope),
            ).fetchall()
            return generation, {_chunk(row).chunk_id: _chunk(row) for row in rows}
