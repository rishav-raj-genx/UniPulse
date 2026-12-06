import asyncio
import fcntl
import hashlib
import os
import random
import re
import sqlite3
import stat
import subprocess
import sys
import tempfile
import time
from collections.abc import Awaitable, Callable, Iterator, Sequence
from contextlib import contextmanager
from enum import StrEnum
from functools import partial
from pathlib import Path, PurePosixPath
from threading import RLock
from typing import Annotated, Literal, Protocol
from urllib.parse import urlsplit

from pydantic import Field, TypeAdapter, ValidationError, field_validator, model_validator

from unipulse.config import (
    CHUNK_CHARS,
    CHUNK_OVERLAP_CHARS,
    PDF_MAX_BYTES,
    PDF_MAX_CHUNKS,
    PDF_MAX_PAGES,
    Settings,
)
from unipulse.db import transaction
from unipulse.models import Branch, Principal, Role, StrictInteger, StrictSemester
from unipulse.rag.contracts import (
    BlockingRunner,
    Chunk,
    DegradedReason,
    EmbeddingProvider,
    FrozenModel,
    IngestReport,
    RetrievalError,
    SafeId,
    SearchProvider,
)
from unipulse.rag.embeddings import LocalEmbeddings, embed_batches
from unipulse.rag.local_search import LocalSearch
from unipulse.repositories import DocumentRecord, DocumentRepository

DOCUMENT_SECONDS = 60.0
EXTRACTION_SECONDS = 10.0
MAX_EXTRACTED_CHARS = 6_000_000
MAX_WORKER_BYTES = 32 * 1024 * 1024
_STORE_BOOTSTRAP = RLock()


def _open_lockfile(descriptor: int, name: str) -> int:
    for attempt in range(3):
        try:
            fd = os.open(
                name,
                os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK,
                0o600,
                dir_fd=descriptor,
            )
            if not stat.S_ISREG(os.fstat(fd).st_mode) or os.fstat(fd).st_nlink != 1:
                os.close(fd)
                raise IngestError(IngestCode.STORAGE_FAILED)
            return fd
        except FileNotFoundError:
            if attempt == 2:
                raise IngestError(IngestCode.STORAGE_FAILED) from None
            time.sleep(0.01)
    raise IngestError(IngestCode.STORAGE_FAILED)


class IngestCode(StrEnum):
    INVALID_MANIFEST = "INVALID_MANIFEST"
    UNSAFE_PATH = "UNSAFE_PATH"
    PDF_TOO_LARGE = "PDF_TOO_LARGE"
    INVALID_PDF = "INVALID_PDF"
    ENCRYPTED_PDF = "ENCRYPTED_PDF"
    PDF_LIMIT_EXCEEDED = "PDF_LIMIT_EXCEEDED"
    OCR_REQUIRED = "OCR_REQUIRED"
    EMPTY_DOCUMENT = "EMPTY_DOCUMENT"
    EXTRACTION_TIMEOUT = "EXTRACTION_TIMEOUT"
    DOCUMENT_TIMEOUT = "DOCUMENT_TIMEOUT"
    EMBEDDING_FAILED = "EMBEDDING_FAILED"
    STORAGE_FAILED = "STORAGE_FAILED"


class IngestError(Exception):
    def __init__(self, code: IngestCode) -> None:
        self.code = code
        super().__init__(code.value)


def _relative_path(value: str) -> str:
    path = PurePosixPath(value)
    if (
        not value
        or len(value) > 512
        or path.is_absolute()
        or "\\" in value
        or any(part in ("", ".", "..") or ":" in part for part in value.split("/"))
        or any(ord(character) < 32 for character in value)
    ):
        raise ValueError("Relative local path required.")
    return value


class ManifestEntry(FrozenModel):
    doc_id: SafeId
    path: Annotated[str, Field(strict=True)]
    title: Annotated[str, Field(strict=True, min_length=1, max_length=120)]
    branch: Branch
    semester: StrictSemester
    allowed_roles: tuple[Role, ...]
    provenance: Literal["synthetic", "manual", "official"]
    source_url: Annotated[str, Field(strict=True, max_length=2048)] | None = None

    @field_validator("path")
    @classmethod
    def local_path(cls, value: str) -> str:
        return _relative_path(value)

    @field_validator("allowed_roles")
    @classmethod
    def roles(cls, value: tuple[Role, ...]) -> tuple[Role, ...]:
        if not value or len(value) != len(set(value)):
            raise ValueError("Unique roles required.")
        return tuple(sorted(value))

    @model_validator(mode="after")
    def metadata(self) -> "ManifestEntry":
        if self.provenance == "synthetic" and not self.title.startswith("Synthetic: "):
            raise ValueError("Synthetic label required.")
        if self.provenance == "official" and self.source_url is None:
            raise ValueError("Approved source URL required.")
        if self.source_url is not None:
            url = urlsplit(self.source_url)
            if (
                url.scheme != "https"
                or not url.hostname
                or url.username
                or url.password
                or url.fragment
                or any(c.isspace() for c in self.source_url)
            ):
                raise ValueError("Approved HTTPS source required.")
        return self


class ExtractedPage(FrozenModel):
    number: Annotated[StrictInteger, Field(ge=1, le=PDF_MAX_PAGES)]
    text: Annotated[str, Field(strict=True, max_length=MAX_EXTRACTED_CHARS)]
    has_image: bool


class Extraction(FrozenModel):
    pages: Annotated[tuple[ExtractedPage, ...], Field(max_length=PDF_MAX_PAGES)] = ()
    error: IngestCode | None = None


class Extractor(Protocol):
    def __call__(self, snapshot: Path, timeout: float) -> Extraction: ...


def _read_relative(root: Path, path: str, maximum: int) -> bytes:
    try:
        _relative_path(path)
        descriptor = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        try:
            for part in PurePosixPath(path).parts[:-1]:
                child = os.open(
                    part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=descriptor
                )
                os.close(descriptor)
                descriptor = child
            fd = os.open(
                PurePosixPath(path).name,
                os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                dir_fd=descriptor,
            )
            with os.fdopen(fd, "rb") as source:
                before = os.fstat(source.fileno())
                if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1:
                    raise IngestError(IngestCode.UNSAFE_PATH)
                if before.st_size > maximum:
                    raise IngestError(IngestCode.PDF_TOO_LARGE)
                data = source.read(maximum + 1)
                after = os.fstat(source.fileno())
                if (before.st_size, before.st_mtime_ns, before.st_ctime_ns) != (
                    after.st_size,
                    after.st_mtime_ns,
                    after.st_ctime_ns,
                ):
                    raise IngestError(IngestCode.UNSAFE_PATH)
                if len(data) > maximum:
                    raise IngestError(IngestCode.PDF_TOO_LARGE)
                return data
        finally:
            os.close(descriptor)
    except (OSError, ValueError):
        raise IngestError(IngestCode.UNSAFE_PATH) from None


def load_manifest(path: str, *, input_root: Path) -> tuple[ManifestEntry, ...]:
    try:
        data = _read_relative(input_root, path, 1024 * 1024)
        entries = TypeAdapter(list[ManifestEntry]).validate_json(data)
        if len(entries) > 100:
            raise ValueError("Manifest too large.")
        unique: dict[str, ManifestEntry] = {}
        for entry in entries:
            if entry.doc_id in unique and unique[entry.doc_id] != entry:
                raise ValueError("Conflicting document ID.")
            unique[entry.doc_id] = entry
        return tuple(unique.values())
    except (ValidationError, ValueError):
        raise IngestError(IngestCode.INVALID_MANIFEST) from None


def _extract_pdf(snapshot: Path) -> Extraction:
    from pypdf import Configuration, apply_configuration

    limits = Configuration(
        maximum_declared_stream_length=8 * 1024 * 1024,
        array_based_stream_maximum_output_length=8 * 1024 * 1024,
        zlib_maximum_output_length=8 * 1024 * 1024,
        lzw_maximum_output_length=8 * 1024 * 1024,
        run_length_maximum_output_length=8 * 1024 * 1024,
        image_maximum_buffer_size=8 * 1024 * 1024,
        stream_decoding_work_maximum_length=32 * 1024 * 1024,
    )
    with apply_configuration(limits):
        return _extract_configured(snapshot)


def _extract_configured(snapshot: Path) -> Extraction:
    from pypdf import PdfReader
    from pypdf.errors import LimitReachedError

    try:
        reader = PdfReader(snapshot, strict=True)
        if reader.is_encrypted:
            return Extraction(error=IngestCode.ENCRYPTED_PDF)
        if not 1 <= len(reader.pages) <= PDF_MAX_PAGES:
            return Extraction(error=IngestCode.PDF_LIMIT_EXCEEDED)
        pages: list[ExtractedPage] = []
        total = 0
        for number, page in enumerate(reader.pages, 1):
            contents = page.get_contents()
            if contents is not None and len(contents.get_data()) > 8 * 1024 * 1024:
                return Extraction(error=IngestCode.PDF_LIMIT_EXCEEDED)
            text = page.extract_text() or ""
            total += len(text)
            if total > MAX_EXTRACTED_CHARS:
                return Extraction(error=IngestCode.PDF_LIMIT_EXCEEDED)
            pages.append(ExtractedPage(number=number, text=text, has_image=len(page.images) > 0))
        return Extraction(pages=tuple(pages))
    except LimitReachedError:
        return Extraction(error=IngestCode.PDF_LIMIT_EXCEEDED)
    except Exception:
        return Extraction(error=IngestCode.INVALID_PDF)


def extract_subprocess(snapshot: Path, timeout: float) -> Extraction:
    try:
        with tempfile.TemporaryFile() as output:
            result = subprocess.run(
                [sys.executable, "-I", "-m", "unipulse.rag.ingest", "--extract", str(snapshot)],
                stdin=subprocess.DEVNULL,
                stdout=output,
                stderr=subprocess.DEVNULL,
                timeout=timeout,
                check=False,
            )
            if result.returncode != 0 or output.tell() > MAX_WORKER_BYTES:
                raise IngestError(IngestCode.INVALID_PDF)
            output.seek(0)
            return Extraction.model_validate_json(output.read(MAX_WORKER_BYTES + 1))
    except subprocess.TimeoutExpired:
        raise IngestError(IngestCode.EXTRACTION_TIMEOUT) from None
    except (OSError, ValidationError):
        raise IngestError(IngestCode.INVALID_PDF) from None


def _worker(arguments: list[str]) -> int:
    if len(arguments) != 2 or arguments[0] != "--extract":
        return 2
    import resource

    resource.setrlimit(resource.RLIMIT_CPU, (10, 11))
    resource.setrlimit(resource.RLIMIT_FSIZE, (MAX_WORKER_BYTES, MAX_WORKER_BYTES))
    if sys.platform == "linux":
        resource.setrlimit(resource.RLIMIT_AS, (1024 * 1024 * 1024, 1024 * 1024 * 1024))

    def deny_network(event: str, arguments: tuple[object, ...]) -> None:
        if event.startswith("socket."):
            raise PermissionError("PDF worker networking is disabled.")

    sys.addaudithook(deny_network)
    sys.stdout.write(_extract_pdf(Path(arguments[1])).model_dump_json())
    return 0


def page_chunks(pages: Sequence[ExtractedPage]) -> tuple[tuple[int, int, str], ...]:
    result: list[tuple[int, int, str]] = []
    for page in pages:
        text = page.text.replace("\r\n", "\n").replace("\r", "\n")
        for ordinal, start in enumerate(range(0, len(text), CHUNK_CHARS - CHUNK_OVERLAP_CHARS)):
            excerpt = text[start : start + CHUNK_CHARS]
            if excerpt.strip():
                result.append((page.number, ordinal, excerpt))
            if len(result) > PDF_MAX_CHUNKS:
                raise IngestError(IngestCode.PDF_LIMIT_EXCEEDED)
            if start + CHUNK_CHARS >= len(text):
                break
    return tuple(result)


class IngestService:
    """Trusted local operator boundary; no HTTP fetch or public ingestion endpoint."""

    def __init__(
        self,
        settings: Settings,
        local: LocalSearch,
        *,
        local_embeddings: EmbeddingProvider | None = None,
        cloud: SearchProvider | None = None,
        extractor: Extractor = extract_subprocess,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        jitter: Callable[[], float] = random.random,
    ) -> None:
        if settings.document_root.is_symlink():
            raise IngestError(IngestCode.UNSAFE_PATH)
        self.root = settings.document_root.resolve()
        self.local = local
        self.embeddings = (
            local_embeddings
            if local_embeddings is not None
            else LocalEmbeddings(
                settings.model_cache_dir, model_name=settings.local_embedding_model
            )
        )
        self.cloud = cloud
        self.extractor = extractor
        self.clock, self.sleep, self.jitter = clock, sleep, jitter
        self.documents = DocumentRepository(local.database, context="local-ingest")
        self._runner = BlockingRunner()

    def _root_fd(self) -> int:
        with _STORE_BOOTSTRAP:
            return self._open_root_fd()

    def _open_root_fd(self) -> int:
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        descriptor = os.open(self.root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        expected = hashlib.sha256(str(self.local.database.path).encode()).hexdigest().encode()
        try:
            fd = _open_lockfile(descriptor, ".database")
            with os.fdopen(fd, "r+b") as owner:
                self._take_lock(owner.fileno())
                stored = owner.read(65)
                if stored and stored != expected:
                    raise IngestError(IngestCode.STORAGE_FAILED)
                if not stored:
                    owner.write(expected)
                    owner.flush()
                    os.fsync(owner.fileno())
            return descriptor
        except BaseException:
            os.close(descriptor)
            raise

    def _lock_fd(self, name: str) -> int:
        with _STORE_BOOTSTRAP:
            descriptor = self._root_fd()
            try:
                return _open_lockfile(descriptor, name)
            finally:
                os.close(descriptor)

    @contextmanager
    def _catalog(self) -> Iterator[int]:
        fd = self._lock_fd(".catalog.lock")
        try:
            self._take_lock(fd)
            descriptor = self._root_fd()
            try:
                yield descriptor
            finally:
                os.close(descriptor)
        finally:
            os.close(fd)

    @staticmethod
    def _take_lock(fd: int) -> None:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise IngestError(IngestCode.STORAGE_FAILED)
        deadline = time.monotonic() + 2
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise IngestError(IngestCode.STORAGE_FAILED) from None
                time.sleep(0.01)

    async def _acquire(self, doc_id: str, deadline: float) -> int:
        name = ".lock_" + hashlib.sha256(doc_id.encode()).hexdigest()
        fd = await self._runner.run(partial(self._lock_fd, name))
        try:
            while self.clock() < deadline:
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    return fd
                except BlockingIOError:
                    await self.sleep(0.01)
            raise IngestError(IngestCode.DOCUMENT_TIMEOUT)
        except BaseException:
            os.close(fd)
            raise

    def _check_time(self, deadline: float) -> None:
        if self.clock() >= deadline:
            raise IngestError(IngestCode.DOCUMENT_TIMEOUT)

    async def ingest_manifest(self, path: str, *, input_root: Path) -> tuple[IngestReport, ...]:
        entries = await self._runner.run(partial(load_manifest, path, input_root=input_root))
        return tuple([await self.ingest(entry, input_root=input_root) for entry in entries])

    async def ingest(self, entry: ManifestEntry, *, input_root: Path) -> IngestReport:
        try:
            checked = ManifestEntry.model_validate(entry.model_dump())
        except ValidationError:
            raise IngestError(IngestCode.INVALID_MANIFEST) from None
        deadline = self.clock() + DOCUMENT_SECONDS
        fd = await self._acquire(checked.doc_id, deadline)
        try:
            return await self._ingest(checked, input_root, deadline)
        except (OSError, sqlite3.Error):
            raise IngestError(IngestCode.STORAGE_FAILED) from None
        finally:
            os.close(fd)

    async def _ingest(
        self, entry: ManifestEntry, input_root: Path, deadline: float
    ) -> IngestReport:
        data = await self._runner.run(
            partial(_read_relative, input_root, entry.path, PDF_MAX_BYTES)
        )
        if not data.startswith(b"%PDF-"):
            raise IngestError(IngestCode.INVALID_PDF)
        digest = hashlib.sha256(data).hexdigest()
        with tempfile.TemporaryDirectory(prefix="unipulse-pdf-") as directory:
            snapshot = Path(directory) / "snapshot.pdf"
            await self._runner.run(partial(snapshot.write_bytes, data))
            self._check_time(deadline)
            extraction = await self._runner.run(
                partial(self.extractor, snapshot, min(EXTRACTION_SECONDS, deadline - self.clock()))
            )
        self._check_time(deadline)
        if extraction.error is not None:
            raise IngestError(extraction.error)
        pages = extraction.pages
        if not pages or [p.number for p in pages] != list(range(1, len(pages) + 1)):
            raise IngestError(IngestCode.INVALID_PDF)
        warnings = tuple(
            f"SCANNED_PAGE:p.{page.number}"
            for page in pages
            if page.has_image and len("".join(page.text.split())) < 20
        )
        if warnings and not any(
            p.text.strip() and (not p.has_image or len("".join(p.text.split())) >= 20)
            for p in pages
        ):
            raise IngestError(IngestCode.OCR_REQUIRED)
        pieces = page_chunks(pages)
        if not pieces:
            raise IngestError(IngestCode.EMPTY_DOCUMENT)
        old = await self._runner.run(partial(self.documents.for_operator, entry.doc_id))
        try:
            vectors = await embed_batches(
                self.embeddings,
                [piece[2] for piece in pieces],
                deadline=deadline,
                clock=self.clock,
                sleep=self.sleep,
                jitter=self.jitter,
            )
            fingerprint = self.embeddings.fingerprint
        except TimeoutError:
            raise IngestError(IngestCode.DOCUMENT_TIMEOUT) from None
        except RetrievalError:
            raise
        except Exception:
            raise IngestError(IngestCode.EMBEDDING_FAILED) from None
        unchanged = (
            old is not None
            and old.active
            and (
                old.content_hash,
                old.title,
                old.branch,
                old.semester,
                old.allowed_roles,
                old.provenance,
                old.source_url,
                old.embedding_fingerprint,
            )
            == (
                digest,
                entry.title,
                entry.branch,
                entry.semester,
                entry.allowed_roles,
                entry.provenance,
                entry.source_url,
                fingerprint,
            )
        )
        version = old.version if unchanged and old is not None else (old.version + 1 if old else 1)
        chunks = tuple(
            Chunk(
                chunk_id=hashlib.sha256(f"{entry.doc_id}:{version}:{page}:{ordinal}".encode())
                .hexdigest()
                .upper(),
                doc_id=entry.doc_id,
                document_version=version,
                page=page,
                ordinal=ordinal,
                title=entry.title,
                text=text,
                branch=entry.branch,
                semester=entry.semester,
                allowed_roles=entry.allowed_roles,
                page_count=len(pages),
                content_hash=digest,
                provenance=entry.provenance,
                source_url=entry.source_url,
                content_path=digest + ".pdf",
                vector=vector,
                embedding_fingerprint=fingerprint,
            )
            for (page, ordinal, text), vector in zip(pieces, vectors, strict=True)
        )
        self._check_time(deadline)
        await self._runner.run(partial(self._publish, data, chunks, old, deadline))
        if self.cloud is not None:
            try:
                self._check_time(deadline)
                async with asyncio.timeout(max(0.001, deadline - self.clock())):
                    await self.cloud.upsert(chunks)
            except RetrievalError as error:
                await self._runner.run(self._disable_cloud)
                warnings += ("CLOUD_SYNC_FAILED:" + error.code.value,)
            except ValueError:
                await self._runner.run(self._disable_cloud)
                warnings += ("CLOUD_SYNC_FAILED:AZURE_CONFIGURATION",)
            except Exception:
                await self._runner.run(self._disable_cloud)
                warnings += ("CLOUD_SYNC_FAILED:AZURE_UNAVAILABLE",)
        generation = (await self._runner.run(self.local.state))[0]
        return IngestReport(
            doc_id=entry.doc_id,
            document_version=version,
            page_count=len(pages),
            chunk_count=len(chunks),
            generation=generation,
            warnings=warnings,
        )

    def _cleanup(self, descriptor: int, name: str | None) -> None:
        if name is None or re.fullmatch(r"[a-f0-9]{64}\.pdf", name) is None:
            return
        with self.local.database.connect() as connection:
            referenced = connection.execute(
                "SELECT 1 FROM documents WHERE content_path=? LIMIT 1", (name,)
            ).fetchone()
        if referenced is None:
            try:
                os.unlink(name, dir_fd=descriptor)
            except FileNotFoundError:
                pass

    def _publish(
        self, data: bytes, chunks: tuple[Chunk, ...], old: DocumentRecord | None, deadline: float
    ) -> None:
        name = chunks[0].content_hash + ".pdf"
        with self._catalog() as descriptor:
            try:
                fd = os.open(
                    name,
                    os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                    0o600,
                    dir_fd=descriptor,
                )
            except FileExistsError:
                if _read_relative(self.root, name, PDF_MAX_BYTES) != data:
                    raise IngestError(IngestCode.STORAGE_FAILED) from None
            else:
                try:
                    with os.fdopen(fd, "wb") as output:
                        output.write(data)
                        output.flush()
                        os.fsync(output.fileno())
                except BaseException:
                    self._cleanup(descriptor, name)
                    raise
            try:
                self.local._upsert(chunks, before_commit=partial(self._check_time, deadline))
            except BaseException:
                self._cleanup(descriptor, name)
                raise
            if old is not None:
                self._cleanup(descriptor, old.content_path)

    def _disable_cloud(self) -> None:
        with self.local.database.connect() as connection, transaction(connection):
            connection.execute("UPDATE corpus_state SET azure_generation=-1")

    async def delete_doc(self, doc_id: str) -> None:
        checked = TypeAdapter(SafeId).validate_python(doc_id)
        fd = await self._acquire(checked, self.clock() + DOCUMENT_SECONDS)
        try:
            await self._runner.run(partial(self._delete, checked))
            if self.cloud is not None:
                try:
                    await self.cloud.delete_doc(checked)
                except RetrievalError:
                    await self._runner.run(self._disable_cloud)
                    raise
                except ValueError:
                    await self._runner.run(self._disable_cloud)
                    raise RetrievalError(DegradedReason.AZURE_CONFIGURATION) from None
                except Exception:
                    await self._runner.run(self._disable_cloud)
                    raise RetrievalError(DegradedReason.AZURE_UNAVAILABLE) from None
        finally:
            os.close(fd)

    def _delete(self, doc_id: str) -> None:
        with self._catalog() as descriptor:
            old = self.documents.for_operator(doc_id)
            self.local._delete(doc_id)
            if old is not None:
                self._cleanup(descriptor, old.content_path)

    async def read_pdf(self, principal: Principal, doc_id: str) -> bytes:
        return await self._runner.run(partial(self._read_pdf, principal, doc_id))

    def _read_pdf(self, principal: Principal, doc_id: str) -> bytes:
        with self._catalog():
            record = self.documents.get(principal, doc_id)
            if record.content_path != record.content_hash + ".pdf":
                raise IngestError(IngestCode.STORAGE_FAILED)
            data = _read_relative(self.root, record.content_path, PDF_MAX_BYTES)
            if hashlib.sha256(data).hexdigest() != record.content_hash:
                raise IngestError(IngestCode.STORAGE_FAILED)
            return data


if __name__ == "__main__":
    raise SystemExit(_worker(sys.argv[1:]))
