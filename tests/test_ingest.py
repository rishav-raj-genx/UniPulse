import asyncio
import hashlib
import json
import os
import sqlite3
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import timedelta
from io import BytesIO
from pathlib import Path
from typing import Protocol
from uuid import UUID

import pytest
from conftest import FixedEmbeddings
from PIL import Image
from pydantic import SecretStr, ValidationError
from pypdf import PdfReader, PdfWriter
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas

from unipulse.config import Settings
from unipulse.db import Database
from unipulse.errors import DomainError
from unipulse.models import Event, Principal
from unipulse.rag.contracts import (
    Chunk,
    DegradedReason,
    ProviderHealth,
    RetrievalError,
    Scope,
    SearchResult,
    Vector,
)
from unipulse.rag.ingest import (
    ExtractedPage,
    Extraction,
    IngestCode,
    IngestError,
    IngestService,
    ManifestEntry,
    extract_subprocess,
    load_manifest,
    page_chunks,
)
from unipulse.rag.local_search import LocalSearch
from unipulse.repositories import EventRepository


class PDFMaker(Protocol):
    def __call__(
        self, pages: Sequence[str | None], *, name: str = "synthetic.pdf", encrypted: bool = False
    ) -> Path: ...


@pytest.fixture
def input_root(tmp_path: Path) -> Path:
    directory = tmp_path / "inputs"
    directory.mkdir()
    return directory


@pytest.fixture
def pdf(input_root: Path) -> PDFMaker:
    def create(
        pages: Sequence[str | None], *, name: str = "synthetic.pdf", encrypted: bool = False
    ) -> Path:
        destination = input_root / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        stream = BytesIO()
        canvas = Canvas(stream, invariant=1)
        canvas.setTitle("Synthetic: UniPulse test document")
        for page in pages:
            if page is None:
                image = Image.new("RGB", (16, 16), "white")
                image_data = BytesIO()
                image.save(image_data, format="PNG")
                canvas.drawImage(ImageReader(image_data), 30, 300, width=100, height=100)
            elif page:
                text = canvas.beginText(30, 750)
                for offset in range(0, len(page), 80):
                    text.textLine(page[offset : offset + 80])
                canvas.drawText(text)
            canvas.showPage()
        canvas.save()
        data = stream.getvalue()
        if encrypted:
            writer = PdfWriter(clone_from=PdfReader(BytesIO(data)))
            writer.encrypt("synthetic-password", algorithm="RC4-128")
            encrypted_data = BytesIO()
            writer.write(encrypted_data)
            data = encrypted_data.getvalue()
        destination.write_bytes(data)
        return destination

    return create


@pytest.fixture
def entry() -> ManifestEntry:
    path = Path(__file__).parent / "fixtures/pdf_manifest.json"
    return ManifestEntry.model_validate(json.loads(path.read_text())[0])


@pytest.fixture
def service(
    tmp_path: Path, jwt_secret: SecretStr, local_search: LocalSearch, embeddings: FixedEmbeddings
) -> IngestService:
    settings = Settings(app_env="test", jwt_secret=jwt_secret, document_root=tmp_path / "managed")
    return IngestService(settings, local_search, local_embeddings=embeddings)


def record(service: IngestService, doc_id: str = "SYNTHETIC_NOTICE") -> tuple[int, str, int]:
    document = service.documents.for_operator(doc_id)
    assert document is not None
    return document.version, document.content_hash, document.chunk_count


@pytest.mark.asyncio
async def test_real_subprocess_physical_pages_and_shorter_replacement(
    service: IngestService,
    entry: ManifestEntry,
    input_root: Path,
    pdf: PDFMaker,
    database: Database,
) -> None:
    pdf(
        [
            "Synthetic: cover for tests only.",
            "Synthetic: retired page two text for tests.",
            "Synthetic: retired page three text for tests.",
        ]
    )
    first = await service.ingest(entry, input_root=input_root)
    assert first.page_count == 3 and first.document_version == 1
    generation, initial = await service.local.authorized_chunks(
        Scope(role="student", branch="CSE_AIML", semester=3)
    )
    assert {c.page for c in initial.values()} == {1, 2, 3}
    assert all("cover" in c.text for c in initial.values() if c.page == 1)
    old_file = service.root / (record(service)[1] + ".pdf")
    pdf(["Synthetic: replacement has one physical page."])
    second = await service.ingest(entry, input_root=input_root)
    assert (
        second.document_version == 2
        and second.page_count == 1
        and second.generation == generation + 1
    )
    _, current = await service.local.authorized_chunks(
        Scope(role="student", branch="CSE_AIML", semester=3)
    )
    assert len(current) == 1 and {c.page for c in current.values()} == {1}
    assert not old_file.exists() and len(list(service.root.glob("*.pdf"))) == 1
    with database.connect() as connection:
        assert (
            connection.execute(
                "SELECT count(*) FROM chunks_fts WHERE chunks_fts MATCH 'retired'"
            ).fetchone()[0]
            == 0
        )
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []


@pytest.mark.asyncio
async def test_idempotency_and_filename_not_cache_identity(
    service: IngestService, entry: ManifestEntry, input_root: Path, pdf: PDFMaker
) -> None:
    path = pdf(["Synthetic: identical content for idempotency."])
    first = await service.ingest(entry, input_root=input_root)
    duplicate = await service.ingest(entry, input_root=input_root)
    assert first == duplicate
    alias = input_root / "alias.pdf"
    alias.write_bytes(path.read_bytes())
    alias_entry = ManifestEntry.model_validate(entry.model_dump() | {"path": "alias.pdf"})
    assert await service.ingest(alias_entry, input_root=input_root) == first
    pdf(["Synthetic: same filename but different content."])
    assert (await service.ingest(entry, input_root=input_root)).document_version == 2


@pytest.mark.asyncio
async def test_acl_narrowing_invalidates_cache_and_pdf_access(
    service: IngestService,
    entry: ManifestEntry,
    input_root: Path,
    pdf: PDFMaker,
    principal: Principal,
    database: Database,
) -> None:
    data = pdf(["Synthetic: policy test text; no official claims."]).read_bytes()
    first = await service.ingest(entry, input_root=input_root)
    assert await service.read_pdf(principal, entry.doc_id) == data
    with database.connect() as connection:
        connection.execute(
            "INSERT INTO response_cache VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                "a" * 64,
                str(principal.subject),
                "student",
                "CSE_AIML",
                3,
                first.generation,
                "a" * 64,
                "b" * 64,
                1,
                1,
                "{}",
                "2026-12-06T00:00:00.000000Z",
                "2026-12-07T00:00:00.000000Z",
            ),
        )
    narrowed = ManifestEntry.model_validate(entry.model_dump() | {"allowed_roles": ["faculty"]})
    second = await service.ingest(narrowed, input_root=input_root)
    assert second.generation == first.generation + 1 and second.document_version == 2
    with database.connect() as connection:
        assert connection.execute("SELECT count(*) FROM response_cache").fetchone()[0] == 0
    assert (
        await service.local.search(
            "Synthetic", Scope(role="student", branch="CSE_AIML", semester=3)
        )
    ).hits == ()
    with pytest.raises(DomainError):
        await service.read_pdf(principal, entry.doc_id)
    faculty = Principal.model_validate(principal.model_dump() | {"role": "faculty"})
    assert await service.read_pdf(faculty, entry.doc_id) == data
    foreign = Principal.model_validate(principal.model_dump() | {"semester": 4})
    with pytest.raises(DomainError):
        await service.read_pdf(foreign, entry.doc_id)


@pytest.mark.asyncio
async def test_live_source_resolver_fails_closed_after_acl_and_delete(
    service: IngestService,
    entry: ManifestEntry,
    input_root: Path,
    pdf: PDFMaker,
    principal: Principal,
    database: Database,
) -> None:
    pdf(["Synthetic: document with a schedule source."])
    await service.ingest(entry, input_root=input_root)
    faculty = Principal.model_validate(principal.model_dump() | {"role": "faculty"})
    repository = EventRepository(database)
    event = Event(
        event_id=UUID(int=789),
        branch="CSE_AIML",
        semester=3,
        kind="lab",
        title="Synthetic: source event",
        provenance="synthetic",
        allowed_roles=["student", "faculty"],
        source_doc_id=entry.doc_id,
        source_page=1,
        starts_at=database.clock() + timedelta(days=1),
        ends_at=database.clock() + timedelta(days=1, hours=1),
    )
    repository.create(faculty, event)
    assert repository.get(principal, event.event_id).source_page == 1
    narrowed = ManifestEntry.model_validate(entry.model_dump() | {"allowed_roles": ["faculty"]})
    await service.ingest(narrowed, input_root=input_root)
    with pytest.raises(DomainError):
        repository.get(principal, event.event_id)
    assert repository.get(faculty, event.event_id).event_id == event.event_id
    await service.delete_doc(entry.doc_id)
    with pytest.raises(DomainError):
        repository.get(faculty, event.event_id)


@pytest.mark.asyncio
async def test_mixed_scan_warnings_retain_physical_page_numbers(
    service: IngestService, entry: ManifestEntry, input_root: Path, pdf: PDFMaker
) -> None:
    pdf(
        [
            "Synthetic: searchable cover page for testing.",
            None,
            "Synthetic: searchable last physical page.",
        ]
    )
    report = await service.ingest(entry, input_root=input_root)
    assert report.page_count == 3 and report.warnings == ("SCANNED_PAGE:p.2",)
    _, chunks = await service.local.authorized_chunks(
        Scope(role="student", branch="CSE_AIML", semester=3)
    )
    assert {chunk.page for chunk in chunks.values()} == {1, 3}


@pytest.mark.asyncio
async def test_short_text_cover_is_not_discarded_as_entirely_scanned(
    service: IngestService, entry: ManifestEntry, input_root: Path, pdf: PDFMaker
) -> None:
    pdf(["Synthetic cover", None])
    report = await service.ingest(entry, input_root=input_root)
    assert report.warnings == ("SCANNED_PAGE:p.2",) and report.chunk_count == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "kind,code",
    [
        ("scan", IngestCode.OCR_REQUIRED),
        ("encrypted", IngestCode.ENCRYPTED_PDF),
        ("invalid", IngestCode.INVALID_PDF),
        ("signature", IngestCode.INVALID_PDF),
        ("empty", IngestCode.EMPTY_DOCUMENT),
        ("pages", IngestCode.PDF_LIMIT_EXCEEDED),
        ("oversized", IngestCode.PDF_TOO_LARGE),
    ],
)
async def test_rejected_documents_preserve_active_version(
    service: IngestService,
    entry: ManifestEntry,
    input_root: Path,
    pdf: PDFMaker,
    kind: str,
    code: IngestCode,
) -> None:
    pdf(["Synthetic: preserved original document text."])
    await service.ingest(entry, input_root=input_root)
    before = record(service)
    state = service.local.state()
    if kind == "scan":
        pdf([None, None])
    elif kind == "encrypted":
        pdf(["Synthetic: encrypted fixture."], encrypted=True)
    elif kind == "invalid":
        (input_root / entry.path).write_bytes(b"%PDF-invalid bytes")
    elif kind == "signature":
        (input_root / entry.path).write_bytes(b"not a PDF")
    elif kind == "empty":
        pdf([""])
    elif kind == "pages":
        pdf([""] * 301)
    elif kind == "oversized":
        with (input_root / entry.path).open("wb") as target:
            target.truncate(20 * 1024 * 1024 + 1)
    with pytest.raises(IngestError) as caught:
        await service.ingest(entry, input_root=input_root)
    assert (
        caught.value.code == code and record(service) == before and service.local.state() == state
    )
    assert len(list(service.root.glob("*.pdf"))) == 1


@pytest.mark.asyncio
async def test_embedding_failure_and_incompatible_fingerprint_roll_back(
    service: IngestService,
    entry: ManifestEntry,
    input_root: Path,
    pdf: PDFMaker,
    embeddings: FixedEmbeddings,
) -> None:
    pdf(["Synthetic: original good document contents."])
    await service.ingest(entry, input_root=input_root)
    before = record(service)
    state = service.local.state()
    pdf(["Synthetic: staged replacement must not be active."])
    embeddings.unavailable = True
    with pytest.raises(RetrievalError):
        await service.ingest(entry, input_root=input_root)
    assert record(service) == before and service.local.state() == state
    embeddings.unavailable = False
    embeddings.fingerprint = "c" * 64
    with pytest.raises(RetrievalError) as caught:
        await service.ingest(entry, input_root=input_root)
    assert caught.value.code == DegradedReason.EMBEDDING_MISMATCH
    assert record(service) == before and len(list(service.root.glob("*.pdf"))) == 1


@pytest.mark.parametrize(
    "path",
    [
        "../escape.pdf",
        "/etc/passwd",
        "https://example.com/a.pdf",
        "a/../../b.pdf",
        "a\\b.pdf",
        "a/./b.pdf",
        "a//b.pdf",
        "C:/fake.pdf",
    ],
)
def test_manifest_path_rejection(entry: ManifestEntry, path: str) -> None:
    with pytest.raises(ValidationError):
        ManifestEntry.model_validate(entry.model_dump() | {"path": path})


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["file_symlink", "directory_symlink", "hardlink", "fifo"])
async def test_filesystem_escape_rejected(
    service: IngestService,
    entry: ManifestEntry,
    input_root: Path,
    pdf: PDFMaker,
    tmp_path: Path,
    kind: str,
) -> None:
    original = pdf(["Synthetic: safe bytes for path tests."])
    outside = tmp_path / "outside.pdf"
    outside.write_bytes(original.read_bytes())
    original.unlink()
    if kind == "file_symlink":
        original.symlink_to(outside)
    elif kind == "directory_symlink":
        (input_root / "linked").symlink_to(tmp_path, target_is_directory=True)
        entry = ManifestEntry.model_validate(entry.model_dump() | {"path": "linked/outside.pdf"})
    elif kind == "hardlink":
        os.link(outside, original)
    else:
        os.mkfifo(original)
    with pytest.raises(IngestError) as caught:
        await service.ingest(entry, input_root=input_root)
    assert caught.value.code == IngestCode.UNSAFE_PATH
    assert service.documents.for_operator(entry.doc_id) is None


def test_manifest_deduplication_and_explicit_acl(entry: ManifestEntry, input_root: Path) -> None:
    path = input_root / "manifest.json"
    path.write_text(json.dumps([entry.model_dump(mode="json")] * 2))
    assert load_manifest("manifest.json", input_root=input_root) == (entry,)
    path.write_text(
        json.dumps(
            [
                entry.model_dump(mode="json"),
                entry.model_dump(mode="json") | {"allowed_roles": ["faculty"]},
            ]
        )
    )
    with pytest.raises(IngestError):
        load_manifest("manifest.json", input_root=input_root)
    for changes in (
        {"allowed_roles": []},
        {"allowed_roles": ["student", "student"]},
        {"semester": True},
        {"provenance": "official"},
        {"source_url": "http://untrusted.test"},
        {"role": "faculty"},
    ):
        with pytest.raises(ValidationError):
            ManifestEntry.model_validate(entry.model_dump() | changes)


def test_overlap_is_within_one_page_and_chunk_bound() -> None:
    first = "A" * 1300
    second = "B" * 1300
    chunks = page_chunks(
        (
            ExtractedPage(number=1, text=first, has_image=False),
            ExtractedPage(number=2, text=second, has_image=False),
        )
    )
    assert [(p, o, len(text)) for p, o, text in chunks] == [
        (1, 0, 1200),
        (1, 1, 250),
        (2, 0, 1200),
        (2, 1, 250),
    ]
    assert chunks[0][2][-150:] == chunks[1][2][:150] and set(chunks[2][2]) == {"B"}
    with pytest.raises(IngestError):
        page_chunks((ExtractedPage(number=1, text="x" * 6_000_000, has_image=False),))


@pytest.mark.asyncio
async def test_atomic_storage_failure_removes_staged_copy(
    service: IngestService,
    entry: ManifestEntry,
    input_root: Path,
    pdf: PDFMaker,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pdf(["Synthetic: first valid document."])
    await service.ingest(entry, input_root=input_root)
    before = record(service)
    state = service.local.state()
    pdf(["Synthetic: replacement pending database failure."])

    def fail(chunks: tuple[Chunk, ...], **kwargs: object) -> None:
        raise sqlite3.IntegrityError("synthetic failure")

    monkeypatch.setattr(service.local, "_upsert", fail)
    with pytest.raises(IngestError) as caught:
        await service.ingest(entry, input_root=input_root)
    assert caught.value.code == IngestCode.STORAGE_FAILED
    assert record(service) == before and service.local.state() == state
    assert len(list(service.root.glob("*.pdf"))) == 1


@pytest.mark.asyncio
async def test_shared_content_delete_and_scoped_read(
    service: IngestService,
    entry: ManifestEntry,
    input_root: Path,
    pdf: PDFMaker,
    principal: Principal,
) -> None:
    pdf(["Synthetic: shared immutable PDF contents."])
    await service.ingest(entry, input_root=input_root)
    second = ManifestEntry.model_validate(entry.model_dump() | {"doc_id": "SECOND_NOTICE"})
    await service.ingest(second, input_root=input_root)
    assert len(list(service.root.glob("*.pdf"))) == 1
    await service.delete_doc(entry.doc_id)
    assert (await service.read_pdf(principal, second.doc_id)).startswith(b"%PDF-")
    await service.delete_doc(second.doc_id)
    await service.delete_doc(second.doc_id)
    assert list(service.root.glob("*.pdf")) == []
    with pytest.raises(DomainError):
        await service.read_pdf(principal, second.doc_id)


@dataclass
class VirtualTime:
    now: float = 0.0

    def clock(self) -> float:
        return self.now

    async def sleep(self, delay: float) -> None:
        self.now += delay


@pytest.mark.asyncio
async def test_document_deadline_before_publication(
    service: IngestService, entry: ManifestEntry, input_root: Path, pdf: PDFMaker
) -> None:
    pdf(["Synthetic: timeout fixture."])
    clock = VirtualTime()
    service.clock = clock.clock

    def expired(path: Path, timeout: float) -> Extraction:
        clock.now = 61
        return Extraction(
            pages=(
                ExtractedPage(
                    number=1, text="Synthetic: extracted timeout contents.", has_image=False
                ),
            )
        )

    service.extractor = expired
    with pytest.raises(IngestError) as caught:
        await service.ingest(entry, input_root=input_root)
    assert caught.value.code == IngestCode.DOCUMENT_TIMEOUT
    assert (
        service.documents.for_operator(entry.doc_id) is None
        and list(service.root.glob("*.pdf")) == []
    )


@pytest.mark.asyncio
async def test_cloud_partial_failure_keeps_new_local_version(
    service: IngestService,
    entry: ManifestEntry,
    input_root: Path,
    pdf: PDFMaker,
    jwt_secret: SecretStr,
) -> None:
    from test_search import FakeSession, azure, remote

    pdf(["Synthetic: old physical page one.", "Synthetic: stale physical page two."])
    await service.ingest(entry, input_root=input_root)
    _, old_chunks = await service.local.authorized_chunks(
        Scope(role="student", branch="CSE_AIML", semester=3)
    )
    session = FakeSession()
    service.cloud = azure(service.local, jwt_secret, session)
    old = [remote(name=chunk.chunk_id) for chunk in old_chunks.values()]
    new_id = hashlib.sha256(f"{entry.doc_id}:2:1:0".encode()).hexdigest().upper()
    session.replies = [
        (200, {"value": old}),
        (
            200,
            {
                "value": [
                    {"key": c.chunk_id, "status": True, "statusCode": 200, "errorMessage": None}
                    for c in old_chunks.values()
                ]
            },
        ),
        (
            200,
            {
                "value": [
                    {
                        "key": new_id,
                        "status": False,
                        "statusCode": 500,
                        "errorMessage": "private provider detail",
                    }
                ]
            },
        ),
    ]
    pdf(["Synthetic: new local document is shorter."])
    report = await service.ingest(entry, input_root=input_root)
    assert report.document_version == 2 and report.warnings == (
        "CLOUD_SYNC_FAILED:AZURE_UNAVAILABLE",
    )
    assert service.local.state()[3] == -1 and record(service)[2] == 1
    deletes = session.payloads[1]["value"]
    assert isinstance(deletes, list) and len(deletes) == 2
    assert "private provider detail" not in report.model_dump_json()


class BlockingCloud:
    def __init__(self) -> None:
        self.calls: list[tuple[Chunk, ...]] = []
        self.entered = asyncio.Event()
        self.release = asyncio.Event()

    async def upsert(self, chunks: Sequence[Chunk]) -> None:
        self.calls.append(tuple(chunks))
        self.entered.set()
        await self.release.wait()

    async def delete_doc(self, doc_id: str) -> None:
        return None

    async def health(self) -> ProviderHealth:
        return ProviderHealth(available=False, generation=0)

    async def search(self, query: str, scope: Scope, limit: int = 8) -> SearchResult:
        raise NotImplementedError


@pytest.mark.asyncio
async def test_concurrent_reingest_serializes_same_document(
    service: IngestService, entry: ManifestEntry, input_root: Path, pdf: PDFMaker
) -> None:
    pdf(["Synthetic: first concurrent document."])
    cloud = BlockingCloud()
    service.cloud = cloud
    waiting = asyncio.Event()

    async def wait(delay: float) -> None:
        waiting.set()
        await cloud.release.wait()
        await asyncio.sleep(0)

    service.sleep = wait
    first = asyncio.create_task(service.ingest(entry, input_root=input_root))
    await asyncio.wait_for(cloud.entered.wait(), 5)
    pdf(["Synthetic: second concurrent document."])
    second = asyncio.create_task(service.ingest(entry, input_root=input_root))
    await asyncio.wait_for(waiting.wait(), 5)
    assert len(cloud.calls) == 1 and record(service)[0] == 1
    cloud.release.set()
    results = await asyncio.wait_for(asyncio.gather(first, second), 5)
    assert [r.document_version for r in results] == [1, 2] and record(service)[0] == 2
    assert len(cloud.calls) == 2


@pytest.mark.asyncio
async def test_concurrent_distinct_documents_share_safe_content_store(
    service: IngestService, entry: ManifestEntry, input_root: Path, pdf: PDFMaker
) -> None:
    pdf(["Synthetic: content shared by concurrent documents."])
    other = ManifestEntry.model_validate(entry.model_dump() | {"doc_id": "OTHER_NOTICE"})
    reports = await asyncio.gather(
        service.ingest(entry, input_root=input_root), service.ingest(other, input_root=input_root)
    )
    assert all(r.document_version == 1 for r in reports)
    assert len(list(service.root.glob("*.pdf"))) == 1 and service.local.state()[0] == 2


@pytest.mark.asyncio
async def test_read_delete_race_holds_managed_copy_until_read_finishes(
    service: IngestService,
    entry: ManifestEntry,
    input_root: Path,
    pdf: PDFMaker,
    principal: Principal,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import threading

    import unipulse.rag.ingest as module

    data = pdf(["Synthetic: file reader and delete race."]).read_bytes()
    await service.ingest(entry, input_root=input_root)
    reading = threading.Event()
    deleting = threading.Event()
    release = threading.Event()
    original_read = module._read_relative
    original_delete = service._delete

    def read(root: Path, path: str, maximum: int) -> bytes:
        if root == service.root:
            reading.set()
            assert release.wait(5)
        return original_read(root, path, maximum)

    def delete(doc_id: str) -> None:
        deleting.set()
        original_delete(doc_id)

    monkeypatch.setattr(module, "_read_relative", read)
    monkeypatch.setattr(service, "_delete", delete)
    reader = asyncio.create_task(service.read_pdf(principal, entry.doc_id))
    assert await asyncio.to_thread(reading.wait, 5)
    removal = asyncio.create_task(service.delete_doc(entry.doc_id))
    assert await asyncio.to_thread(deleting.wait, 5)
    assert len(list(service.root.glob("*.pdf"))) == 1
    release.set()
    assert await reader == data
    await removal
    assert list(service.root.glob("*.pdf")) == []


@pytest.mark.asyncio
async def test_deadline_during_transaction_rolls_back_generation_and_copy(
    service: IngestService,
    entry: ManifestEntry,
    input_root: Path,
    pdf: PDFMaker,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pdf(["Synthetic: original before transaction deadline."])
    await service.ingest(entry, input_root=input_root)
    old = record(service)
    state = service.local.state()
    clock = VirtualTime()
    service.clock = clock.clock
    pdf(["Synthetic: replacement that expires during transaction."])
    original = service.local._upsert

    def upsert(
        chunks: tuple[Chunk, ...], *, before_commit: Callable[[], None] | None = None
    ) -> None:
        clock.now = 61
        original(chunks, before_commit=before_commit)

    monkeypatch.setattr(service.local, "_upsert", upsert)
    with pytest.raises(IngestError) as caught:
        await service.ingest(entry, input_root=input_root)
    assert caught.value.code == IngestCode.DOCUMENT_TIMEOUT
    assert (
        record(service) == old
        and service.local.state() == state
        and len(list(service.root.glob("*.pdf"))) == 1
    )


@pytest.mark.asyncio
async def test_cloud_delete_upload_acknowledgements_precede_queryable_generation(
    service: IngestService,
    entry: ManifestEntry,
    input_root: Path,
    pdf: PDFMaker,
    jwt_secret: SecretStr,
) -> None:
    from test_search import FakeSession, azure, remote

    pdf(["Synthetic: first page old contents.", "Synthetic: stale old second page."])
    await service.ingest(entry, input_root=input_root)
    _, old_chunks = await service.local.authorized_chunks(
        Scope(role="student", branch="CSE_AIML", semester=3)
    )
    new_id = hashlib.sha256(f"{entry.doc_id}:2:1:0".encode()).hexdigest().upper()
    session = FakeSession()
    provider = azure(service.local, jwt_secret, session)
    service.cloud = provider
    seen: list[int] = []
    session.hook = lambda: seen.append(service.local.state()[3])
    session.replies = [
        (200, {"value": [remote(name=c.chunk_id) for c in old_chunks.values()]}),
        (
            200,
            {
                "value": [
                    {"key": c.chunk_id, "status": True, "statusCode": 200, "errorMessage": None}
                    for c in old_chunks.values()
                ]
            },
        ),
        (
            200,
            {"value": [{"key": new_id, "status": True, "statusCode": 201, "errorMessage": None}]},
        ),
    ]
    pdf(["Synthetic: short new active PDF contents."])
    result = await service.ingest(entry, input_root=input_root)
    assert result.warnings == () and seen == [-1, -1, -1]
    assert service.local.state()[3] == result.generation and (await provider.health()).available
    session.replies = [(200, {"value": [remote(name=next(iter(old_chunks)))]})]
    response = await provider.search(
        "Synthetic", Scope(role="student", branch="CSE_AIML", semester=3)
    )
    assert response.degraded_reason == DegradedReason.AZURE_STALE
    assert all(h.chunk.document_version == 2 and h.chunk.page == 1 for h in response.hits)


@pytest.mark.asyncio
async def test_cloud_delete_failure_leaves_local_deleted(
    service: IngestService,
    entry: ManifestEntry,
    input_root: Path,
    pdf: PDFMaker,
    jwt_secret: SecretStr,
) -> None:
    from test_search import FakeSession, azure, remote

    pdf(["Synthetic: delete failure isolation."])
    await service.ingest(entry, input_root=input_root)
    _, chunks = await service.local.authorized_chunks(
        Scope(role="student", branch="CSE_AIML", semester=3)
    )
    key = next(iter(chunks))
    session = FakeSession()
    service.cloud = azure(service.local, jwt_secret, session)
    session.replies = [
        (200, {"value": [remote(name=key)]}),
        (
            200,
            {
                "value": [
                    {"key": key, "status": False, "statusCode": 500, "errorMessage": "private"}
                ]
            },
        ),
    ]
    with pytest.raises(RetrievalError):
        await service.delete_doc(entry.doc_id)
    assert service.documents.for_operator(entry.doc_id) is None
    assert service.local.state()[3] == -1 and list(service.root.glob("*.pdf")) == []


@pytest.mark.asyncio
async def test_opaque_cover_keeps_first_text_on_physical_page_two(
    service: IngestService, entry: ManifestEntry, input_root: Path, pdf: PDFMaker
) -> None:
    pdf(["", "Synthetic: first actual text is on physical page two."])
    report = await service.ingest(entry, input_root=input_root)
    _, chunks = await service.local.authorized_chunks(
        Scope(role="student", branch="CSE_AIML", semester=3)
    )
    assert report.page_count == 2 and {c.page for c in chunks.values()} == {2}


@pytest.mark.asyncio
async def test_manifest_entrypoint_deduplicates_fixture(
    service: IngestService, entry: ManifestEntry, input_root: Path, pdf: PDFMaker
) -> None:
    pdf(["Synthetic: manifest execution fixture."])
    (input_root / "manifest.json").write_text(json.dumps([entry.model_dump(mode="json")] * 2))
    reports = await service.ingest_manifest("manifest.json", input_root=input_root)
    assert len(reports) == 1 and reports[0].doc_id == entry.doc_id


def test_extraction_subprocess_timeout_is_sanitized(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import subprocess

    import unipulse.rag.ingest as module

    def timeout(*args: object, **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        raise subprocess.TimeoutExpired("private internal path", 0.01)

    monkeypatch.setattr(module.subprocess, "run", timeout)
    with pytest.raises(IngestError) as caught:
        extract_subprocess(tmp_path / "synthetic.pdf", 0.01)
    assert caught.value.code == IngestCode.EXTRACTION_TIMEOUT and "private" not in str(caught.value)


def test_local_embeddings_used_even_with_remote_config(
    tmp_path: Path, jwt_secret: SecretStr, local_search: LocalSearch
) -> None:
    from unipulse.rag.embeddings import LocalEmbeddings

    settings = Settings(
        app_env="test",
        jwt_secret=jwt_secret,
        document_root=tmp_path / "managed",
        embedding_provider="gemini",
        gemini_api_key=SecretStr("synthetic-only-not-real"),
        gemini_embedding_model="test-only-model",
        allow_remote_ai=True,
        free_tier_confirmed=True,
    )
    service = IngestService(settings, local_search)
    assert isinstance(service.embeddings, LocalEmbeddings) and not service.root.exists()


def test_store_lock_bootstrap_concurrent_opens(service: IngestService, tmp_path: Path) -> None:
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    for iteration in range(10):
        service.root = tmp_path / f"store-{iteration}"
        barrier = Barrier(8)

        def acquire(index: int, gate: Barrier = barrier) -> None:
            gate.wait(timeout=5)
            fd = service._lock_fd(".lock_test_" + str(index))
            os.close(fd)

        with ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(acquire, range(16)))
        assert (service.root / ".database").is_file()


@pytest.mark.asyncio
async def test_ingest_uses_full_batches_of_32(
    service: IngestService, entry: ManifestEntry, input_root: Path, pdf: PDFMaker
) -> None:
    class RecordingEmbeddings(FixedEmbeddings):
        def __init__(self) -> None:
            super().__init__()
            self.calls: list[int] = []

        async def embed_documents(self, texts: Sequence[str]) -> tuple[Vector, ...]:
            self.calls.append(len(texts))
            return await super().embed_documents(texts)

    provider = RecordingEmbeddings()
    service.embeddings = provider
    pdf(["Synthetic: batched embedding text. " * 1200])
    report = await service.ingest(entry, input_root=input_root)
    assert 32 < report.chunk_count < 64 and provider.calls == [32, report.chunk_count - 32]


@pytest.mark.asyncio
async def test_compressed_stream_expansion_is_bounded(
    service: IngestService, entry: ManifestEntry, input_root: Path, pdf: PDFMaker
) -> None:
    from pypdf.generic import DecodedStreamObject, NameObject

    pdf(["Synthetic: original before compressed-stream attack."])
    await service.ingest(entry, input_root=input_root)
    before = record(service)
    state = service.local.state()
    writer = PdfWriter()
    page = writer.add_blank_page(width=200, height=200)
    stream = DecodedStreamObject()
    stream.set_data(b" " * (9 * 1024 * 1024))
    page[NameObject("/Contents")] = stream.flate_encode()
    writer.add_metadata({"/Title": "Synthetic: bounded decompression fixture"})
    writer.write(input_root / entry.path)
    with pytest.raises(IngestError) as caught:
        await service.ingest(entry, input_root=input_root)
    assert caught.value.code == IngestCode.PDF_LIMIT_EXCEEDED
    assert record(service) == before and service.local.state() == state
