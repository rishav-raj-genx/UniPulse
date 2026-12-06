import asyncio
import hashlib
import json
from collections.abc import Sequence
from pathlib import Path

import pytest
from pydantic import ValidationError

from unipulse.rag.contracts import DegradedReason, RetrievalError, Vector, validate_vector
from unipulse.rag.embeddings import LocalEmbeddings


def prepared(directory: Path) -> None:
    directory.mkdir()
    files = {
        name: hashlib.sha256(b"test-only").hexdigest()
        for name in (
            "model_optimized.onnx",
            "tokenizer.json",
            "config.json",
            "tokenizer_config.json",
            "special_tokens_map.json",
        )
    }
    for name in files:
        (directory / name).write_bytes(b"test-only")
    (directory / "manifest.json").write_text(
        json.dumps(
            {
                "version": 1,
                "model": "BAAI/bge-small-en-v1.5",
                "revision": "c" * 40,
                "dimension": 384,
                "files": files,
            }
        )
    )


class EncoderDouble:
    def __init__(self) -> None:
        self.calls: list[tuple[str, ...]] = []

    def documents(self, texts: Sequence[str]) -> tuple[Vector, ...]:
        self.calls.append(tuple(texts))
        return tuple((1.0,) + (0.0,) * 383 for _ in texts)

    def query(self, text: str) -> Vector:
        self.calls.append((text,))
        return (1.0,) + (0.0,) * 383


@pytest.mark.asyncio
async def test_missing_cache_fails_without_download(tmp_path: Path) -> None:
    directory = tmp_path / "absent"
    provider = LocalEmbeddings(directory)
    assert provider.dimension == 384 and not directory.exists()
    with pytest.raises(RetrievalError) as caught:
        await provider.embed_query("alpha")
    assert caught.value.code == DegradedReason.LOCAL_MODEL_UNAVAILABLE
    assert not directory.exists()
    with pytest.raises(RetrievalError):
        _ = provider.fingerprint


@pytest.mark.asyncio
async def test_laziness_checksum_identity_and_concurrent_single_load(tmp_path: Path) -> None:
    directory = tmp_path / "weights"
    prepared(directory)
    encoder = EncoderDouble()
    loaded: list[Path] = []

    def loader(path: Path) -> EncoderDouble:
        loaded.append(path)
        return encoder

    provider = LocalEmbeddings(directory, loader=loader)
    assert loaded == []
    vectors = await asyncio.gather(*(provider.embed_query("alpha") for _ in range(8)))
    assert len(loaded) == 1 and all(len(v) == 384 for v in vectors)
    assert len(provider.fingerprint) == 64
    other = LocalEmbeddings(directory, loader=loader)
    await other.embed_query("alpha")
    assert other.fingerprint == provider.fingerprint
    assert len(await provider.embed_documents(["first", "second"])) == 2
    manifest = json.loads((directory / "manifest.json").read_text())
    manifest["revision"] = "d" * 40
    (directory / "manifest.json").write_text(json.dumps(manifest))
    changed = LocalEmbeddings(directory, loader=loader)
    await changed.embed_query("alpha")
    assert changed.fingerprint != provider.fingerprint


@pytest.mark.parametrize(
    "fault", ["checksum", "missing", "traversal", "dimension", "model", "manifest", "symlink"]
)
@pytest.mark.asyncio
async def test_corrupt_cache_never_loads(tmp_path: Path, fault: str) -> None:
    directory = tmp_path / "weights"
    prepared(directory)
    path = directory / "manifest.json"
    data = json.loads(path.read_text())
    if fault == "checksum":
        (directory / "config.json").write_bytes(b"corrupt")
    elif fault == "missing":
        (directory / "tokenizer.json").unlink()
    elif fault == "traversal":
        data["files"]["../outside"] = "a" * 64
    elif fault == "dimension":
        data["dimension"] = 2
    elif fault == "model":
        data["model"] = "invented"
    elif fault == "manifest":
        data["unexpected"] = "secret"
    elif fault == "symlink":
        outside = tmp_path / "outside"
        outside.write_bytes(b"test-only")
        (directory / "config.json").unlink()
        (directory / "config.json").symlink_to(outside)
    path.write_text(json.dumps(data))

    loaded: list[Path] = []

    def forbidden_loader(path: Path) -> EncoderDouble:
        loaded.append(path)
        raise AssertionError("Corrupt cache reached model construction")

    provider = LocalEmbeddings(directory, loader=forbidden_loader)
    with pytest.raises(RetrievalError):
        await provider.embed_query("alpha")
    assert loaded == []


@pytest.mark.asyncio
async def test_real_fastembed_constructor_cache_only_flags(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import fastembed
    import numpy as np
    from numpy.typing import NDArray

    directory = tmp_path / "weights"
    prepared(directory)
    captured: list[dict[str, object]] = []

    class ConstructorDouble:
        def __init__(self, **kwargs: object) -> None:
            captured.append(kwargs)

        def query_embed(self, text: str, *, batch_size: int) -> list[NDArray[np.float32]]:
            return [np.array([1.0] + [0.0] * 383, dtype=np.float32)]

        def passage_embed(self, texts: list[str], *, batch_size: int) -> list[NDArray[np.float32]]:
            return [np.array([1.0] + [0.0] * 383, dtype=np.float32) for _ in texts]

    monkeypatch.setattr(fastembed, "TextEmbedding", ConstructorDouble)
    provider = LocalEmbeddings(directory)
    assert len(await provider.embed_query("alpha")) == 384
    assert len(await provider.embed_documents(["one"])) == 1
    assert captured == [
        {
            "model_name": "BAAI/bge-small-en-v1.5",
            "cache_dir": str(directory),
            "specific_model_path": str(directory),
            "local_files_only": True,
            "providers": ["CPUExecutionProvider"],
            "threads": 2,
        }
    ]


@pytest.mark.parametrize(
    "values,dimension",
    [
        ([], None),
        ([0, 0], 2),
        ([float("nan"), 1], 2),
        ([float("inf"), 1], 2),
        ([True, 1], 2),
        (["1", 2], 2),
        ([1, 2], 3),
        ([1.7e308, 1.7e308], 2),
        ([1] * 4097, None),
    ],
)
def test_invalid_vectors(values: list[object], dimension: int | None) -> None:
    with pytest.raises(ValueError):
        validate_vector(values, dimension)


@pytest.mark.parametrize("texts", [[], [""], ["x" * 1201], ["one"] * 33])
@pytest.mark.asyncio
async def test_batch_bounds(tmp_path: Path, texts: list[str]) -> None:
    with pytest.raises(ValueError):
        await LocalEmbeddings(tmp_path).embed_documents(texts)


@pytest.mark.parametrize("query", ["", " " * 3, "x" * 501])
@pytest.mark.asyncio
async def test_query_bounds(tmp_path: Path, query: str) -> None:
    with pytest.raises(ValueError):
        await LocalEmbeddings(tmp_path).embed_query(query)


@pytest.mark.parametrize(
    "change",
    [
        {"page": 0},
        {"page": 2},
        {"allowed_roles": []},
        {"allowed_roles": ["student", "student"]},
        {"vector": [0, 0]},
        {"vector": [True, 0]},
        {"embedding_fingerprint": "wrong"},
        {"document_version": True},
        {"source_url": "http://example.com"},
        {"source_url": "https://user:secret@example.com"},
        {"content_path": "../secret"},
        {"provenance": "official"},
    ],
)
def test_chunk_boundaries(change: dict[str, object]) -> None:
    from test_search import chunk

    with pytest.raises(ValidationError):
        chunk(**change)


class BatchProvider:
    dimension = 2
    fingerprint = "a" * 64

    def __init__(self, failures: int = 0) -> None:
        self.failures = failures
        self.calls: list[int] = []

    async def embed_documents(self, texts: Sequence[str]) -> tuple[Vector, ...]:
        from unipulse.rag.embeddings import TransientEmbeddingError

        self.calls.append(len(texts))
        if self.failures:
            self.failures -= 1
            raise TransientEmbeddingError()
        return tuple((1.0, 0.0) for _ in texts)

    async def embed_query(self, text: str) -> Vector:
        return (1.0, 0.0)


@pytest.mark.parametrize("failures,delays", [(0, []), (1, [0.55]), (2, [0.55, 1.05])])
@pytest.mark.asyncio
async def test_batch_32_retry_counts_and_injected_time(failures: int, delays: list[float]) -> None:
    from unipulse.rag.embeddings import embed_batches

    provider = BatchProvider(failures)
    now: list[float] = [0.0]
    slept: list[float] = []

    async def sleep(delay: float) -> None:
        slept.append(delay)
        now[0] += delay

    result = await embed_batches(
        provider,
        ["synthetic"] * 67,
        deadline=60,
        clock=lambda: now[0],
        sleep=sleep,
        jitter=lambda: 0.5,
    )
    assert len(result) == 67 and provider.calls == [32] * (failures + 1) + [32, 3]
    assert slept == pytest.approx(delays)


@pytest.mark.asyncio
async def test_transient_retry_exhaustion_and_deadline() -> None:
    from unipulse.rag.embeddings import TransientEmbeddingError, embed_batches

    provider = BatchProvider(3)
    now: list[float] = [0.0]

    async def sleep(delay: float) -> None:
        now[0] += delay

    with pytest.raises(TransientEmbeddingError):
        await embed_batches(
            provider,
            ["synthetic"],
            deadline=60,
            clock=lambda: now[0],
            sleep=sleep,
            jitter=lambda: 0,
        )
    assert provider.calls == [1, 1, 1] and now[0] == 1.5
    provider = BatchProvider(3)
    with pytest.raises(TimeoutError):
        await embed_batches(
            provider, ["synthetic"], deadline=0.4, clock=lambda: 0, sleep=sleep, jitter=lambda: 0
        )
    assert provider.calls == [1]


@pytest.mark.asyncio
async def test_permanent_error_has_no_retry() -> None:
    from unipulse.rag.embeddings import embed_batches

    class InvalidProvider(BatchProvider):
        async def embed_documents(self, texts: Sequence[str]) -> tuple[Vector, ...]:
            self.calls.append(len(texts))
            raise ValueError("permanent")

    provider = InvalidProvider()
    with pytest.raises(ValueError):
        await embed_batches(provider, ["synthetic"], deadline=60, clock=lambda: 0)
    assert provider.calls == [1]


@pytest.mark.asyncio
async def test_fingerprint_drift_between_batches_rejected() -> None:
    from unipulse.rag.embeddings import embed_batches

    class DriftingProvider(BatchProvider):
        async def embed_documents(self, texts: Sequence[str]) -> tuple[Vector, ...]:
            result = await super().embed_documents(texts)
            if len(self.calls) > 1:
                self.fingerprint = "b" * 64
            return result

    with pytest.raises(RetrievalError) as caught:
        await embed_batches(DriftingProvider(), ["synthetic"] * 33, deadline=60, clock=lambda: 0)
    assert caught.value.code == DegradedReason.EMBEDDING_MISMATCH
