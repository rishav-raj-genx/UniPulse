"""Consistent, private snapshots of a quiesced single-writer UniPulse store."""

import argparse
import hashlib
import json
import os
import re
import shutil
import sqlite3
import time
from datetime import UTC, datetime
from pathlib import Path

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from unipulse.cli import ModelLock
from unipulse.db import SCHEMA_VERSION
from unipulse.rag.embeddings import ModelManifest
from unipulse.seed import packaged_data

TABLES = (
    "auth_sessions",
    "attendance",
    "events",
    "documents",
    "chunks",
    "corpus_state",
    "response_cache",
)
PATH_PATTERN = re.compile(
    r"(?:database\.sqlite3|documents/[a-f0-9]{64}\.pdf|models/[A-Za-z0-9_.-]+)"
)


class Snapshot(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    version: int = Field(strict=True, ge=1, le=1)
    created_at: AwareDatetime
    source_sha: str = Field(pattern=r"^[a-f0-9]{40}$")
    image_digest: str = Field(pattern=r"^sha256:[a-f0-9]{64}$")
    schema_version: int = Field(strict=True)
    files: dict[str, str]
    state: dict[str, str]


def digest(path: Path) -> str:
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def regular(root: Path, name: str) -> Path:
    path = root / name
    if not PATH_PATTERN.fullmatch(name) or path.is_symlink():
        raise ValueError("Unsafe snapshot member")
    if any(parent.is_symlink() for parent in path.parents if parent != root.parent):
        raise ValueError("Symlink snapshot path")
    if not path.resolve().is_relative_to(root.resolve()) or not path.is_file():
        raise ValueError("Missing or escaped snapshot member")
    if path.stat().st_size > 512 * 1024 * 1024:
        raise ValueError("Snapshot member exceeds bound")
    return path


def state(connection: sqlite3.Connection) -> dict[str, str]:
    result: dict[str, str] = {}
    for table in TABLES:
        rows = connection.execute(f"SELECT * FROM {table} ORDER BY rowid").fetchall()
        data = json.dumps(rows, default=lambda item: bytes(item).hex(), separators=(",", ":"))
        result[table] = hashlib.sha256(data.encode()).hexdigest()
    return result


def check_database(path: Path) -> dict[str, str]:
    connection = sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)
    try:
        if connection.execute("PRAGMA user_version").fetchone()[0] != SCHEMA_VERSION:
            raise ValueError("Snapshot schema is incompatible with this image")
        if connection.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise ValueError("Snapshot integrity check failed")
        if connection.execute("PRAGMA foreign_key_check").fetchall():
            raise ValueError("Snapshot foreign key check failed")
        return state(connection)
    finally:
        connection.close()


def check_models(root: Path) -> ModelManifest:
    manifest = ModelManifest.model_validate_json(regular(root, "models/manifest.json").read_bytes())
    lock = ModelLock.model_validate_json(packaged_data("models.lock.json").read_bytes())
    if (
        manifest.model != lock.model
        or manifest.revision != lock.revision
        or manifest.dimension != lock.dimension
    ):
        raise ValueError("Model revision or dimension mismatch")
    if manifest.files != {name: item.sha256 for name, item in lock.files.items()}:
        raise ValueError("Model manifest differs from pinned weights")
    for name, expected in manifest.files.items():
        if digest(regular(root, "models/" + name)) != expected:
            raise ValueError("Model checksum mismatch")
    return manifest


def copy_private(source: Path, target: Path) -> None:
    target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with source.open("rb") as incoming, target.open("xb") as outgoing:
        os.chmod(target, 0o600)
        shutil.copyfileobj(incoming, outgoing, length=1024 * 1024)
        outgoing.flush()
        os.fsync(outgoing.fileno())


def create_snapshot(
    data: Path, destination: Path, *, source_sha: str, image_digest: str, quiesced: bool
) -> Snapshot:
    if not quiesced or data.is_symlink() or destination.exists() or destination.is_symlink():
        raise ValueError("Quiesced source and a new snapshot directory required")
    data, destination = data.resolve(strict=True), destination.absolute()
    if destination.resolve().is_relative_to(data):
        raise ValueError("Snapshot must be outside the active data root")
    # Validate identity before opening the source or creating output.
    Snapshot(
        version=1,
        created_at=datetime.now(UTC),
        source_sha=source_sha,
        image_digest=image_digest,
        schema_version=SCHEMA_VERSION,
        files={},
        state={},
    )
    database = data / "unipulse.sqlite3"
    if database.is_symlink() or not database.is_file():
        raise ValueError("Existing regular database required")
    destination.mkdir(mode=0o700)
    guard: sqlite3.Connection | None = None
    try:
        guard = sqlite3.connect(
            database.as_uri() + "?mode=rw", uri=True, isolation_level=None, timeout=2
        )
        guard.execute("BEGIN IMMEDIATE")
        if guard.execute("PRAGMA user_version").fetchone()[0] != SCHEMA_VERSION:
            raise ValueError("Cannot snapshot an incompatible schema")
        deadline = time.monotonic() + 60

        def progress(status: int, remaining: int, total: int) -> None:
            if time.monotonic() >= deadline:
                raise TimeoutError("Snapshot deadline exceeded")

        reader = sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)
        target = sqlite3.connect(destination / "database.sqlite3")
        try:
            reader.backup(target, pages=128, progress=progress, sleep=0.01)
            target.execute("PRAGMA journal_mode=DELETE")
        finally:
            reader.close()
            target.close()
        os.chmod(destination / "database.sqlite3", 0o600)
        references = guard.execute(
            "SELECT content_hash,content_path FROM documents WHERE content_path IS NOT NULL"
        ).fetchall()
        for expected, name in references:
            if name != expected + ".pdf":
                raise ValueError("Invalid document reference")
            source = regular(data, "documents/" + name)
            if digest(source) != expected:
                raise ValueError("Referenced document checksum mismatch")
            output = destination / "documents" / name
            if not output.exists():
                copy_private(source, output)
        model = check_models(data)
        for name in ("manifest.json", *model.files):
            copy_private(regular(data, "models/" + name), destination / "models" / name)
        files = {
            p.relative_to(destination).as_posix(): digest(p)
            for p in destination.rglob("*")
            if p.is_file()
        }
        result = Snapshot(
            version=1,
            created_at=datetime.now(UTC),
            source_sha=source_sha,
            image_digest=image_digest,
            schema_version=SCHEMA_VERSION,
            files=files,
            state=check_database(destination / "database.sqlite3"),
        )
        manifest_path = destination / "snapshot.json"
        manifest_path.write_text(result.model_dump_json(indent=2) + "\n")
        manifest_path.chmod(0o600)
        verify_snapshot(destination)
        return result
    except BaseException:
        shutil.rmtree(destination)
        raise
    finally:
        if guard is not None:
            guard.rollback()
            guard.close()


def verify_snapshot(root: Path) -> Snapshot:
    if root.is_symlink():
        raise ValueError("Symlink snapshot root")
    root = root.resolve(strict=True)
    manifest = root / "snapshot.json"
    if manifest.is_symlink() or manifest.stat().st_size > 1024 * 1024:
        raise ValueError("Invalid snapshot manifest")
    snapshot = Snapshot.model_validate_json(manifest.read_bytes())
    if any(path.is_symlink() for path in root.rglob("*")):
        raise ValueError("Symlink snapshot member")
    actual = {p.relative_to(root).as_posix() for p in root.rglob("*") if not p.is_dir()}
    if actual != set(snapshot.files) | {"snapshot.json"}:
        raise ValueError("Unexpected or missing snapshot members")
    for name, expected in snapshot.files.items():
        if not re.fullmatch("[a-f0-9]{64}", expected) or digest(regular(root, name)) != expected:
            raise ValueError("Snapshot checksum mismatch")
    if (
        snapshot.schema_version != SCHEMA_VERSION
        or check_database(root / "database.sqlite3") != snapshot.state
    ):
        raise ValueError("Snapshot state or schema mismatch")
    model = check_models(root)
    if set(name for name in snapshot.files if name.startswith("models/")) != {
        "models/manifest.json",
        *("models/" + name for name in model.files),
    }:
        raise ValueError("Unexpected model snapshot member")
    connection = sqlite3.connect(
        (root / "database.sqlite3").as_uri() + "?mode=ro&immutable=1", uri=True
    )
    try:
        references = connection.execute(
            "SELECT content_hash,content_path FROM documents WHERE content_path IS NOT NULL"
        ).fetchall()
        for expected, name in references:
            if name != expected + ".pdf" or digest(regular(root, "documents/" + name)) != expected:
                raise ValueError("Snapshot document reference mismatch")
    finally:
        connection.close()
    return snapshot


def restore_snapshot(snapshot_root: Path, destination: Path, *, expected_image: str) -> Snapshot:
    snapshot = verify_snapshot(snapshot_root)
    if snapshot.image_digest != expected_image or destination.exists() or destination.is_symlink():
        raise ValueError("Matching image and a new restore directory required")
    if destination.resolve().is_relative_to(snapshot_root.resolve()):
        raise ValueError("Restore must be distinct from snapshot")
    destination.mkdir(mode=0o700)
    try:
        for name in snapshot.files:
            output = "unipulse.sqlite3" if name == "database.sqlite3" else name
            copy_private(regular(snapshot_root.resolve(), name), destination / output)
        (destination / "documents").mkdir(mode=0o700, exist_ok=True)
        if check_database(destination / "unipulse.sqlite3") != snapshot.state:
            raise ValueError("Restored state differs")
        return snapshot
    except BaseException:
        shutil.rmtree(destination)
        raise


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--source-sha", required=True)
    parser.add_argument("--image-digest", required=True)
    parser.add_argument("--quiesced", action="store_true")
    args = parser.parse_args()
    try:
        result = create_snapshot(
            args.data,
            args.output,
            source_sha=args.source_sha,
            image_digest=args.image_digest,
            quiesced=args.quiesced,
        )
        print(
            json.dumps(
                {
                    "snapshot": "verified",
                    "schema": result.schema_version,
                    "files": len(result.files),
                }
            )
        )
        return 0
    except (OSError, ValueError, sqlite3.Error, TimeoutError):
        print("Snapshot failed; source retained; details withheld")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
