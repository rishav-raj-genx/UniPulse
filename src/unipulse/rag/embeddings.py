import asyncio
import hashlib
import json
import random
import time
from collections.abc import Awaitable, Callable, Iterable, Sequence
from functools import partial
from importlib.metadata import version
from pathlib import Path
from threading import Lock
from typing import TYPE_CHECKING, Annotated, Protocol, cast

from pydantic import Field

from unipulse.config import CHUNK_CHARS, EMBEDDING_BATCH_SIZE, LOCAL_EMBEDDING_DIMENSIONS
from unipulse.models import StrictInteger
from unipulse.rag.contracts import (
    BlockingRunner,
    DegradedReason,
    EmbeddingProvider,
    Fingerprint,
    FrozenModel,
    RetrievalError,
    Vector,
    validate_vector,
)

if TYPE_CHECKING:
    from unipulse.rag.providers import GeminiAdapter


class ModelManifest(FrozenModel):
    version: Annotated[StrictInteger, Field(ge=1, le=1)]
    model: str
    revision: Annotated[str, Field(pattern=r"^[a-f0-9]{40}$")]
    dimension: Annotated[StrictInteger, Field(ge=384, le=384)]
    files: dict[str, Fingerprint]


class Encoder(Protocol):
    def documents(self, texts: Sequence[str]) -> tuple[Vector, ...]: ...
    def query(self, text: str) -> Vector: ...


class TransientEmbeddingError(Exception):
    def __init__(self) -> None:
        super().__init__("Transient embedding failure.")


async def embed_batches(
    provider: "EmbeddingProvider",
    texts: Sequence[str],
    *,
    deadline: float,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    jitter: Callable[[], float] = random.random,
) -> tuple[Vector, ...]:
    result: list[Vector] = []
    fingerprint: str | None = None
    for start in range(0, len(texts), EMBEDDING_BATCH_SIZE):
        batch = tuple(texts[start : start + EMBEDDING_BATCH_SIZE])
        for attempt in range(3):
            remaining = deadline - clock()
            if remaining <= 0:
                raise TimeoutError("Document deadline exceeded.")
            try:
                async with asyncio.timeout(remaining):
                    vectors = await provider.embed_documents(batch)
                if clock() >= deadline:
                    raise TimeoutError("Document deadline exceeded.")
                if len(vectors) != len(batch):
                    raise ValueError("Embedding count mismatch.")
                current = provider.fingerprint
                if fingerprint is not None and current != fingerprint:
                    raise RetrievalError(DegradedReason.EMBEDDING_MISMATCH)
                fingerprint = current
                result.extend(validate_vector(v, provider.dimension) for v in vectors)
                break
            except (TransientEmbeddingError, TimeoutError):
                if attempt == 2:
                    raise
                noise = jitter()
                if not 0 <= noise <= 1:
                    raise ValueError("Invalid retry jitter.") from None
                delay = (0.5 if attempt == 0 else 1.0) + noise * 0.1
                if clock() + delay >= deadline:
                    raise TimeoutError("Document deadline exceeded.") from None
                await sleep(delay)
    return tuple(result)


class _FastEmbedEncoder:
    def __init__(self, directory: Path) -> None:
        from fastembed import TextEmbedding

        self._model = TextEmbedding(
            model_name="BAAI/bge-small-en-v1.5",
            cache_dir=str(directory),
            specific_model_path=str(directory),
            local_files_only=True,
            providers=["CPUExecutionProvider"],
            threads=2,
        )

    def _convert(self, values: object) -> tuple[Vector, ...]:
        import numpy as np
        from numpy.typing import NDArray

        arrays = cast(Iterable[NDArray[np.float32]], values)
        return tuple(validate_vector(tuple(float(v) for v in row), 384) for row in arrays)

    def documents(self, texts: Sequence[str]) -> tuple[Vector, ...]:
        return self._convert(
            self._model.passage_embed(list(texts), batch_size=EMBEDDING_BATCH_SIZE)
        )

    def query(self, text: str) -> Vector:
        return self._convert(self._model.query_embed(text, batch_size=1))[0]


class LocalEmbeddings:
    """Lazy, checksum-verified local CPU weights. loader is a test injection boundary."""

    def __init__(
        self,
        cache_dir: Path,
        *,
        model_name: str = "BAAI/bge-small-en-v1.5",
        loader: Callable[[Path], Encoder] = _FastEmbedEncoder,
    ) -> None:
        if model_name != "BAAI/bge-small-en-v1.5":
            raise ValueError("Unsupported local model.")
        self._directory = cache_dir.resolve()
        self._loader = loader
        self._encoder: Encoder | None = None
        self._fingerprint: str | None = None
        self._lock = Lock()
        self._runner = BlockingRunner()

    @property
    def dimension(self) -> int:
        return LOCAL_EMBEDDING_DIMENSIONS

    @property
    def fingerprint(self) -> str:
        if self._fingerprint is None:
            raise RetrievalError(DegradedReason.LOCAL_MODEL_UNAVAILABLE)
        return self._fingerprint

    def _load(self) -> Encoder:
        if self._encoder is not None:
            return self._encoder
        try:
            path = self._directory / "manifest.json"
            if path.is_symlink() or path.stat().st_size > 65536:
                raise ValueError("Invalid manifest.")
            manifest = ModelManifest.model_validate_json(path.read_bytes())
            if manifest.model != "BAAI/bge-small-en-v1.5" or not {
                "model_optimized.onnx",
                "tokenizer.json",
                "config.json",
                "tokenizer_config.json",
                "special_tokens_map.json",
            }.issubset(manifest.files):
                raise ValueError("Incomplete model snapshot.")
            if len(manifest.files) > 32:
                raise ValueError("Too many model files.")
            for name, expected in manifest.files.items():
                target = (self._directory / name).resolve()
                if (
                    not target.is_relative_to(self._directory)
                    or target == path
                    or not target.is_file()
                ):
                    raise ValueError("Invalid model path.")
                digest = hashlib.sha256()
                with target.open("rb") as source:
                    for block in iter(partial(source.read, 1024 * 1024), b""):
                        digest.update(block)
                if digest.hexdigest() != expected:
                    raise ValueError("Model checksum mismatch.")
            identity = {
                "manifest": manifest.model_dump(),
                "fastembed": version("fastembed"),
                "onnxruntime": version("onnxruntime"),
                "preprocessing": "passage_embed/query_embed:v1",
            }
            fingerprint = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
            encoder = self._loader(self._directory)
            self._encoder, self._fingerprint = encoder, fingerprint
            return encoder
        except Exception:
            raise RetrievalError(DegradedReason.LOCAL_MODEL_UNAVAILABLE) from None

    def _documents(self, texts: tuple[str, ...]) -> tuple[Vector, ...]:
        with self._lock:
            result = self._load().documents(texts)
            if len(result) != len(texts):
                raise ValueError("Embedding count mismatch.")
            return tuple(validate_vector(row, self.dimension) for row in result)

    async def embed_documents(self, texts: Sequence[str]) -> tuple[Vector, ...]:
        checked = tuple(texts)
        if not 1 <= len(checked) <= EMBEDDING_BATCH_SIZE or any(
            type(text) is not str or not text.strip() or len(text) > CHUNK_CHARS for text in checked
        ):
            raise ValueError("Invalid embedding batch.")
        return await self._runner.run(partial(self._documents, checked))

    def _query(self, text: str) -> Vector:
        with self._lock:
            return validate_vector(self._load().query(text), self.dimension)

    async def embed_query(self, text: str) -> Vector:
        if type(text) is not str or not 1 <= len(text.strip()) <= 500:
            raise ValueError("Invalid query.")
        return await self._runner.run(partial(self._query, text.strip()))


class GeminiEmbeddings:
    """Optional remote space; never replaces ingestion's canonical local embeddings."""

    def __init__(self, adapter: "GeminiAdapter", *, dimension: int) -> None:
        if (
            type(dimension) is not int
            or not 1 <= dimension <= 4096
            or adapter.operation != "embedContent"
        ):
            raise ValueError("Invalid remote embedding capability.")
        self.adapter = adapter
        self._dimension = dimension

    @property
    def dimension(self) -> int:
        return self._dimension

    @property
    def fingerprint(self) -> str:
        capability = self.adapter.capability
        if capability is None:
            raise RetrievalError(DegradedReason.EMBEDDING_MISMATCH)
        identity = {
            "provider": "gemini",
            "model": self.adapter.model,
            "version": capability.version,
            "dimension": self.dimension,
            "tasks": "RETRIEVAL_DOCUMENT/RETRIEVAL_QUERY:v1",
        }
        return hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()

    async def _embed(self, texts: tuple[str, ...], *, query: bool) -> tuple[Vector, ...]:
        from unipulse.rag.providers import ProviderError

        try:
            vectors = await self.adapter.embed(texts, dimension=self.dimension, query=query)
        except ProviderError as error:
            if error.transient:
                raise TransientEmbeddingError() from None
            raise
        if len(vectors) != len(texts):
            raise ValueError("Embedding count mismatch.")
        return tuple(validate_vector(vector, self.dimension) for vector in vectors)

    async def embed_documents(self, texts: Sequence[str]) -> tuple[Vector, ...]:
        checked = tuple(texts)
        if not 1 <= len(checked) <= 32 or any(
            type(t) is not str or not t.strip() or len(t) > 1200 for t in checked
        ):
            raise ValueError("Invalid embedding batch.")
        return await self._embed(checked, query=False)

    async def embed_query(self, text: str) -> Vector:
        if type(text) is not str or not 1 <= len(text.strip()) <= 500:
            raise ValueError("Invalid query.")
        return (await self._embed((text.strip(),), query=True))[0]
