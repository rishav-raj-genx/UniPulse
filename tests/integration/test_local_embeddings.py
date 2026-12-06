import asyncio
import json
import math
import os
import secrets
from pathlib import Path

import pytest
from reportlab.pdfgen.canvas import Canvas
from typer.testing import CliRunner

from unipulse.cli import app
from unipulse.db import Database
from unipulse.rag.citations import noUncitedPolicyClaim
from unipulse.rag.contracts import Answer, Scope
from unipulse.rag.embeddings import LocalEmbeddings
from unipulse.rag.local_search import LocalSearch

MODEL_DIRECTORY = Path(
    os.environ.get(
        "UNIPULSE_TEST_MODEL_CACHE", str(Path(__file__).resolve().parents[2] / "var" / "models")
    )
)


@pytest.fixture
def real_model_directory() -> Path:
    assert (MODEL_DIRECTORY / "manifest.json").is_file(), (
        "LOCAL-EMBED FAIL: explicitly run unipulse models prepare-local before this gate."
    )
    return MODEL_DIRECTORY


@pytest.mark.asyncio
async def test_real_cache_only_vectors_and_repeatable_fingerprint(
    real_model_directory: Path,
) -> None:
    first, second = LocalEmbeddings(real_model_directory), LocalEmbeddings(real_model_directory)
    passages = await first.embed_documents(
        [
            "Synthetic: attendance target is 75 percent for laboratory sessions.",
            "Synthetic: the campus cafeteria serves vegetable soup and sandwiches.",
        ]
    )
    query = await first.embed_query("What is the attendance target for laboratory sessions?")
    repeated = await second.embed_query("What is the attendance target for laboratory sessions?")
    assert len(query) == 384 and all(math.isfinite(value) for value in query)
    assert query == repeated and first.fingerprint == second.fingerprint
    assert passages[0] != passages[1] and query != passages[0]

    def cosine(vector: tuple[float, ...]) -> float:
        return sum(a * b for a, b in zip(query, vector, strict=True)) / (
            math.hypot(*query) * math.hypot(*vector)
        )

    assert cosine(passages[0]) > cosine(passages[1])


def test_real_cli_init_seed_ingest_auth_ask_cache_replace(
    real_model_directory: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # CliRunner executes the installed entrypoint callbacks in-process, so pytest-socket
    # denies network for the entire CLI sequence, including actual ONNX inference.
    runner = CliRunner()
    monkeypatch.setenv("JWT_SECRET", secrets.token_urlsafe(48))
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "integration.sqlite3"))
    monkeypatch.setenv("DOCUMENT_ROOT", str(tmp_path / "documents"))
    monkeypatch.setenv("MODEL_CACHE_DIR", str(real_model_directory))
    monkeypatch.setenv("TELEMETRY_BACKEND", "local")
    monkeypatch.setenv("HF_HUB_OFFLINE", "1")
    monkeypatch.setenv("TRANSFORMERS_OFFLINE", "1")

    def command(arguments: list[str]) -> str:
        result = runner.invoke(app, arguments)
        assert result.exit_code == 0, result.output + repr(result.exception)
        return result.output

    def pdf(text: str, *, cover: bool) -> None:
        canvas = Canvas(str(tmp_path / "synthetic.pdf"))
        if cover:
            canvas.drawString(40, 700, "Synthetic example cover")
            canvas.showPage()
        canvas.drawString(40, 700, text)
        canvas.save()

    command(["db", "init"])
    assert "5" in command(["seed", "--demo"])
    store = Database(tmp_path / "integration.sqlite3")

    def snapshot() -> tuple[int, int, int, int, int]:
        with store.connect() as connection:
            return (
                connection.execute("SELECT generation FROM corpus_state").fetchone()[0],
                connection.execute("SELECT count(*) FROM documents").fetchone()[0],
                connection.execute("SELECT count(*) FROM chunks").fetchone()[0],
                connection.execute("SELECT count(*) FROM chunks_fts").fetchone()[0],
                connection.execute("SELECT count(*) FROM response_cache").fetchone()[0],
            )

    assert snapshot() == (0, 0, 0, 0, 0)
    pdf("Synthetic: the laboratory attendance target is 75%.", cover=True)
    manifest = tmp_path / "manifest.json"
    manifest.write_text(
        json.dumps(
            [
                dict(
                    doc_id="SYNTHETIC_LOCAL",
                    path="synthetic.pdf",
                    title="Synthetic: real local model integration",
                    branch="CSE_AIML",
                    semester=3,
                    allowed_roles=["student"],
                    provenance="synthetic",
                )
            ]
        )
    )
    first_ingest = json.loads(command(["ingest", "--manifest", str(manifest)]))
    assert first_ingest["page_count"] == 2 and first_ingest["chunk_count"] == 2
    assert snapshot() == (1, 1, 2, 2, 0)
    token_path = tmp_path / "token"
    auth_output = command(["auth", "student", "--token-file", str(token_path)])
    assert token_path.read_text() not in auth_output and token_path.stat().st_mode & 0o777 == 0o600
    arguments = [
        "ask",
        "--question",
        "What is the laboratory attendance target?",
        "--token-file",
        str(token_path),
    ]
    first = Answer.model_validate_json(command(arguments))
    assert snapshot() == (1, 1, 2, 2, 1)
    with store.connect() as connection:
        first_ttl = tuple(
            connection.execute("SELECT created_at,expires_at FROM response_cache").fetchone()
        )
    cached = Answer.model_validate_json(command(arguments))
    with store.connect() as connection:
        assert (
            tuple(connection.execute("SELECT created_at,expires_at FROM response_cache").fetchone())
            == first_ttl
        )
    assert first.mode == "extractive" and first.degraded_reason is None and "75%" in first.text
    assert not first.cache_hit and cached.cache_hit and first.text == cached.text
    assert first.citations and {citation.page for citation in first.citations} == {2}
    pdf("Synthetic: the laboratory attendance target is 80%.", cover=False)
    replaced = json.loads(command(["ingest", "--manifest", str(manifest)]))
    assert (
        replaced["document_version"] == 2
        and replaced["page_count"] == 1
        and replaced["chunk_count"] == 1
    )
    assert snapshot() == (2, 1, 1, 1, 0)
    changed = Answer.model_validate_json(command(arguments))
    assert "80%" in changed.text and "75%" not in changed.text and not changed.cache_hit
    assert changed.corpus_generation > first.corpus_generation
    assert {citation.page for citation in changed.citations} == {1}
    assert snapshot() == (2, 1, 1, 1, 1)
    embedding = LocalEmbeddings(real_model_directory)
    asyncio.run(embedding.embed_query("Local integration fingerprint check."))
    local = LocalSearch(store, embedding)
    _, authorized = asyncio.run(
        local.authorized_chunks(Scope(role="student", branch="CSE_AIML", semester=3))
    )
    assert noUncitedPolicyClaim(changed.text, tuple(authorized.values())).valid
    assert all(
        len(chunk.vector) == 384
        and chunk.document_version == 2
        and chunk.embedding_fingerprint == embedding.fingerprint
        for chunk in authorized.values()
    )
    with store.connect() as connection:
        assert connection.execute("SELECT count(*) FROM chunks").fetchone()[0] == 1
        assert (
            connection.execute("SELECT count(*) FROM chunks_fts WHERE text LIKE '%75%'").fetchone()[
                0
            ]
            == 0
        )
        assert connection.execute("SELECT count(*) FROM response_cache").fetchone()[0] == 1
        assert connection.execute("SELECT citation_version FROM response_cache").fetchone()[0] == 2
        managed = str(connection.execute("SELECT content_path FROM documents").fetchone()[0])
    command(["delete-doc", "--doc-id", "SYNTHETIC_LOCAL"])
    assert snapshot() == (3, 0, 0, 0, 0)
    assert not (tmp_path / "documents" / managed).exists()
    deleted = Answer.model_validate_json(command(arguments))
    assert deleted.mode == "abstained" and not deleted.cache_hit and not deleted.citations
    assert snapshot() == (3, 0, 0, 0, 0)
    # Repeat preparation must validate and use existing artifacts with all sockets denied.
    assert "Local model prepared:" in command(["models", "prepare-local"])
    command(["doctor"])
