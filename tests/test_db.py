import hashlib
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
from threading import Barrier
from uuid import uuid4

import pytest
from pydantic import ValidationError

from unipulse import DomainError, ErrorCode
from unipulse.db import (
    SCHEMA_VERSION,
    Database,
    DatabaseBusyError,
    SchemaVersionError,
    transaction,
    utc_text,
)
from unipulse.models import AttendanceValues, Event, Principal, SpanRecord
from unipulse.repositories import (
    AttendanceRepository,
    EventRepository,
    SessionRepository,
    SpanRepository,
    VersionConflict,
)


def count(database: Database, query: str) -> int:
    with database.connect() as connection:
        value: int = connection.execute(query).fetchone()[0]
        return value


def editor(principal: Principal) -> Principal:
    return Principal.model_validate(principal.model_dump() | {"role": "cr"})


def event(now: datetime, **changes: object) -> Event:
    values: dict[str, object] = {
        "event_id": uuid4(),
        "branch": "CSE_AIML",
        "semester": 3,
        "kind": "lab",
        "title": "Synthetic: temporary test lab",
        "provenance": "synthetic",
        "starts_at": now,
        "ends_at": now + timedelta(hours=1),
        "allowed_roles": ["student", "cr"],
    }
    return Event.model_validate(values | changes)


def test_pragmas_and_explicit_lifetime(database: Database) -> None:
    with database.connect() as first, database.connect() as second:
        assert first is not second
        for connection in (first, second):
            assert connection.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
            assert connection.execute("PRAGMA foreign_keys").fetchone()[0] == 1
            assert connection.execute("PRAGMA busy_timeout").fetchone()[0] == 5000
            assert connection.execute("PRAGMA synchronous").fetchone()[0] == 1
            assert connection.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
        assert database.path.is_file()
        assert database.path.stat().st_mode & 0o777 == 0o600
    with pytest.raises(sqlite3.ProgrammingError):
        first.execute("SELECT 1")


@pytest.mark.parametrize("path", [":memory:", "file:test?mode=memory", "//host/share/test.db"])
def test_reject_nonlocal_or_memory(path: str) -> None:
    with pytest.raises(DomainError):
        Database(Path(path))


def test_no_creation_at_construction(tmp_path: Path) -> None:
    path = tmp_path / "unused" / "database.sqlite3"
    Database(path)
    assert not path.parent.exists()


def test_migration_rerun(database: Database, principal: Principal) -> None:
    repository = AttendanceRepository(database)
    saved = repository.save(principal, "TEST", AttendanceValues(held=3, attended=2))
    database.initialize()
    assert repository.get(principal, "TEST") == saved
    assert count(database, "SELECT count(*) FROM sqlite_master WHERE type='table'") == 18


def test_future_schema_untouched(tmp_path: Path) -> None:
    path = tmp_path / "future.sqlite3"
    with sqlite3.connect(path) as connection:
        connection.execute(f"PRAGMA user_version={SCHEMA_VERSION + 1}")
        connection.execute("CREATE TABLE future(payload TEXT)")
        connection.execute("INSERT INTO future VALUES (?)", ("preserve",))
    before = hashlib.sha256(path.read_bytes()).digest()
    database = Database(path)
    with pytest.raises(SchemaVersionError):
        database.initialize()
    assert hashlib.sha256(path.read_bytes()).digest() == before
    assert not Path(str(path) + "-wal").exists()


def test_version_one_upgrade_preserves_foundation(
    tmp_path: Path, principal: Principal, now: datetime
) -> None:
    from unipulse.db import _SCHEMA

    path = tmp_path / "legacy.sqlite3"
    with sqlite3.connect(path) as connection:
        for statement in _SCHEMA:
            connection.execute(statement)
        connection.execute("PRAGMA user_version=1")
    database = Database(path, clock=lambda: now)
    repository = AttendanceRepository(database)
    saved = repository.save(principal, "PRESERVED", AttendanceValues(held=40, attended=29))
    database.initialize()
    database.initialize()
    assert repository.get(principal, "PRESERVED") == saved
    with database.connect() as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
        assert tuple(connection.execute("SELECT * FROM corpus_state").fetchone()) == (
            1,
            0,
            None,
            None,
            -1,
        )
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []


def test_failed_version_two_upgrade_rolls_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import unipulse.db as module

    path = tmp_path / "legacy.sqlite3"
    with sqlite3.connect(path) as connection:
        for statement in module._SCHEMA:
            connection.execute(statement)
        connection.execute("PRAGMA user_version=1")
    monkeypatch.setattr(module, "_RAG_SCHEMA", module._RAG_SCHEMA + ("INVALID SQL",))
    database = Database(path)
    with pytest.raises(sqlite3.OperationalError):
        database.initialize()
    with database.connect() as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 1
        assert (
            connection.execute("SELECT name FROM sqlite_master WHERE name='documents'").fetchone()
            is None
        )
        assert (
            connection.execute("SELECT count(*) FROM sqlite_master WHERE type='table'").fetchone()[
                0
            ]
            == 4
        )


def test_failed_migration_is_atomic(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import unipulse.db as module

    database = Database(tmp_path / "broken.sqlite3")
    monkeypatch.setattr(module, "_SCHEMA", module._SCHEMA + ("INVALID SQL",))
    with pytest.raises(sqlite3.OperationalError):
        database.initialize()
    with database.connect() as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 0
        assert (
            connection.execute("SELECT count(*) FROM sqlite_master WHERE type='table'").fetchone()[
                0
            ]
            == 0
        )


def test_transaction_rollback_and_nested_rejection(
    database: Database, principal: Principal
) -> None:
    with database.connect() as connection:
        with pytest.raises(RuntimeError), transaction(connection):
            connection.execute(
                "INSERT INTO attendance VALUES (?,?,?,?,?,?)",
                (str(principal.subject), "TEST", 1, 1, "75.0", 1),
            )
            raise RuntimeError("intentional rollback")
        assert connection.execute("SELECT count(*) FROM attendance").fetchone()[0] == 0
        with transaction(connection), pytest.raises(DomainError):
            with transaction(connection):
                pytest.fail("Nested write must be rejected")
        connection.execute("BEGIN IMMEDIATE")
        connection.execute(
            "INSERT INTO attendance VALUES (?,?,?,?,?,?)",
            (str(principal.subject), "TEST", 1, 1, "75.0", 1),
        )
    assert count(database, "SELECT count(*) FROM attendance") == 0


def test_readers_do_not_block_writer(database: Database, principal: Principal) -> None:
    with database.connect() as first, database.connect() as second:
        for reader in (first, second):
            reader.execute("BEGIN")
            assert reader.execute("SELECT count(*) FROM attendance").fetchone()[0] == 0
        with ThreadPoolExecutor(max_workers=1) as pool:
            saved = pool.submit(
                AttendanceRepository(database).save,
                principal,
                "TEST",
                AttendanceValues(held=4, attended=3),
            ).result(timeout=3)
        assert saved.version == 1
        for reader in (first, second):
            assert reader.execute("SELECT count(*) FROM attendance").fetchone()[0] == 0
            reader.commit()
            assert reader.execute("SELECT count(*) FROM attendance").fetchone()[0] == 1


def test_two_writers_compare_and_swap(database: Database, principal: Principal) -> None:
    repository = AttendanceRepository(database)
    repository.save(principal, "TEST", AttendanceValues(held=4, attended=3))
    barrier = Barrier(2)

    def update(attended: int) -> str:
        barrier.wait(timeout=3)
        try:
            repository.save(
                principal, "TEST", AttendanceValues(held=5, attended=attended), expected_version=1
            )
        except VersionConflict:
            return "conflict"
        return "saved"

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(update, attended) for attended in (3, 4)]
        assert sorted(future.result(timeout=4) for future in futures) == ["conflict", "saved"]
    saved = repository.get(principal, "TEST")
    assert saved is not None and saved.version == 2


def test_busy_retries_bounded(database: Database, monkeypatch: pytest.MonkeyPatch) -> None:
    import unipulse.db as module

    waits: list[float] = []
    monkeypatch.setattr(module.time, "sleep", waits.append)
    with database.connect() as writer, database.connect() as contender:
        writer.execute("BEGIN IMMEDIATE")
        contender.execute("PRAGMA busy_timeout=1")
        with pytest.raises(DatabaseBusyError) as caught:
            with transaction(contender):
                pytest.fail("Writer lock must not be bypassed")
        assert caught.value.status_code == 503
        assert waits == [0.025, 0.05]
        assert not contender.in_transaction
        writer.rollback()
        with transaction(contender):
            contender.execute("SELECT 1")


@pytest.mark.parametrize(
    "held,attended,target,version",
    [
        (-1, 0, "75.0", 1),
        (1, 2, "75.0", 1),
        (100001, 1, "75.0", 1),
        (1.5, 1, "75.0", 1),
        (1, 1, "NaN", 1),
        (1, 1, "100.0", 1),
        (1, 1, "75.0001", 1),
        (1, 1, "75.0", 0),
    ],
)
def test_sql_attendance_constraints(
    database: Database,
    principal: Principal,
    held: int | float,
    attended: int,
    target: str,
    version: int,
) -> None:
    with database.connect() as connection, pytest.raises(sqlite3.IntegrityError):
        connection.execute(
            "INSERT INTO attendance VALUES (?,?,?,?,?,?)",
            (str(principal.subject), "TEST", held, attended, target, version),
        )


def test_attendance_ownership_versions_and_injection(
    database: Database, principal: Principal
) -> None:
    repository = AttendanceRepository(database)
    other = Principal.model_validate(principal.model_dump() | {"subject": uuid4(), "jti": uuid4()})
    original = repository.save(principal, "TEST", AttendanceValues(held=4, attended=3))
    assert repository.get(other, "TEST") is None
    assert repository.list(other) == []
    repository.save(other, "TEST", AttendanceValues(held=1, attended=0))
    assert repository.get(principal, "TEST") == original
    updated = repository.save(
        principal, "TEST", AttendanceValues(held=5, attended=4), expected_version=1
    )
    assert updated.version == 2
    for version in (None, 1):
        with pytest.raises(VersionConflict) as caught:
            repository.save(
                principal, "TEST", AttendanceValues(held=9, attended=0), expected_version=version
            )
        assert caught.value.code is ErrorCode.CONFLICT and caught.value.status_code == 409
    assert repository.get(principal, "TEST") == updated
    with pytest.raises(ValidationError):
        repository.get(principal, "TEST' OR 1=1--")


def test_session_scope_revocation_and_expiry(
    database: Database, principal: Principal, now: datetime
) -> None:
    sessions = SessionRepository(database)
    sessions.create(principal, issued_at=now)
    assert sessions.is_active(principal)
    wrong = Principal.model_validate(principal.model_dump() | {"role": "faculty"})
    assert sessions.get(wrong) is None
    sessions.revoke(wrong)
    assert sessions.is_active(principal)
    sessions.revoke(principal)
    assert not sessions.is_active(principal)
    session = sessions.get(principal)
    assert session is not None and session.revoked_at == now
    database.clock = lambda: principal.expires_at
    assert not sessions.is_active(principal)
    with pytest.raises(DomainError) as caught:
        AttendanceRepository(database).list(principal)
    assert caught.value.code is ErrorCode.UNAUTHENTICATED


def test_session_sql_checks(database: Database, principal: Principal, now: datetime) -> None:
    with database.connect() as connection:
        for role, expires in [
            ("admin", utc_text(principal.expires_at)),
            ("student", utc_text(now)),
        ]:
            with pytest.raises(sqlite3.IntegrityError):
                connection.execute(
                    "INSERT INTO auth_sessions VALUES (?,?,?,?,?,?,?,?)",
                    (
                        str(principal.jti),
                        str(principal.subject),
                        role,
                        "CSE_AIML",
                        3,
                        utc_text(now),
                        expires,
                        None,
                    ),
                )


def test_events_scoped_and_versioned(
    database: Database, principal: Principal, now: datetime
) -> None:
    repository = EventRepository(database)
    cr = editor(principal)
    saved = repository.create(cr, event(now))
    assert repository.get(principal, saved.event_id) == saved
    faculty = Principal.model_validate(principal.model_dump() | {"role": "faculty"})
    other_cohort = Principal.model_validate(principal.model_dump() | {"semester": 4})
    for denied in (faculty, other_cohort):
        assert repository.list(denied) == []
        with pytest.raises(DomainError) as caught:
            repository.get(denied, saved.event_id)
        assert caught.value.code is ErrorCode.NOT_FOUND
    with pytest.raises(DomainError) as caught:
        repository.create(principal, event(now))
    assert caught.value.code is ErrorCode.FORBIDDEN
    changed = Event.model_validate(saved.model_dump() | {"title": "Synthetic: updated"})
    updated = repository.update(cr, changed, expected_version=1)
    assert updated.version == 2
    with pytest.raises(VersionConflict) as caught:
        repository.update(cr, changed, expected_version=1)
    assert caught.value.status_code == 409
    assert repository.get(principal, saved.event_id) == updated
    with pytest.raises(DomainError):
        repository.update(
            faculty,
            event(now, event_id=saved.event_id, allowed_roles=["faculty"]),
            expected_version=2,
        )
    with pytest.raises(DomainError):
        repository.create(cr, event(now, semester=4))


@pytest.mark.parametrize(
    "changes",
    [
        {"ends_at": None},
        {"ends_at": datetime(2026, 1, 1)},
        {"allowed_roles": ["student", "student"]},
        {"source_page": 1},
        {"provenance": "official"},
        {"version": 0},
        {"start_date": "2030-01-01", "end_date": "2030-01-02"},
    ],
)
def test_event_model_constraints(now: datetime, changes: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        event(now, **changes)


def test_event_sql_constraints(database: Database, principal: Principal, now: datetime) -> None:
    repository = EventRepository(database)
    saved = repository.create(editor(principal), event(now))
    with database.connect() as connection:
        for sql, value in [
            ("UPDATE events SET allowed_roles=?", '["admin"]'),
            ("UPDATE events SET ends_at=?", utc_text(now)),
            ("UPDATE events SET source_doc_id=?", "unpaired"),
            ("UPDATE events SET version=?", 0),
            ("UPDATE events SET recurrence=?", "not-json"),
        ]:
            with pytest.raises(sqlite3.IntegrityError):
                connection.execute(sql, (value,))
    assert repository.get(principal, saved.event_id) == saved


def span(now: datetime, **changes: object) -> SpanRecord:
    return SpanRecord.model_validate(
        {
            "trace_id": "1" * 32,
            "span_id": "2" * 16,
            "name": "storage.test",
            "kind": "internal",
            "started_at": now,
            "ended_at": now + timedelta(milliseconds=1),
            "duration_ms": 1.0,
            "status": "ok",
            "attributes": {"component": "storage", "count": 1},
            **changes,
        }
    )


def test_span_storage_parent_foreign_key(database: Database, now: datetime) -> None:
    repository = SpanRepository(database, context="local-telemetry")
    repository.insert(span(now, trace_id="4" * 32, parent_span_id="3" * 16))
    assert len(repository.trace("4" * 32)) == 1
    repository.insert(span(now))
    repository.insert(span(now, span_id="3" * 16, parent_span_id="2" * 16))
    assert len(repository.trace("1" * 32)) == 2
    with database.connect() as connection:
        assert (
            connection.execute(
                "SELECT local_parent_span_id FROM spans WHERE span_id=? AND trace_id=?",
                ("3" * 16, "1" * 32),
            ).fetchone()[0]
            == "2" * 16
        )
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                "UPDATE spans SET parent_span_id=?,local_parent_span_id=? WHERE trace_id=?",
                ("5" * 16, "5" * 16, "4" * 32),
            )
        assert len(connection.execute("PRAGMA foreign_key_list(spans)").fetchall()) == 2
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []


@pytest.mark.parametrize(
    "changes",
    [
        {"attributes": {"prompt": "forbidden payload"}},
        {"attributes": {"count": True}},
        {"attributes": {"safe_hash": "not-a-hash"}},
        {"duration_ms": float("inf")},
        {"trace_id": "0" * 32},
        {"parent_span_id": "2" * 16},
    ],
)
def test_span_rejects_payloads_and_invalid_numbers(
    now: datetime, changes: dict[str, object]
) -> None:
    with pytest.raises(ValidationError):
        span(now, **changes)


def test_attendance_values_strict() -> None:
    with pytest.raises(ValidationError):
        AttendanceValues(held=True, attended=0)
    with pytest.raises(ValidationError):
        AttendanceValues(held=1, attended=0, target=Decimal("75.0001"))


@pytest.mark.parametrize("target", [Decimal("1E+1"), Decimal("1.001"), Decimal("99.9")])
def test_decimal_target_roundtrip(
    database: Database, principal: Principal, target: Decimal
) -> None:
    repository = AttendanceRepository(database)
    saved = repository.save(
        principal, "DECIMAL_TEST", AttendanceValues(held=1, attended=0, target=target)
    )
    assert saved.target == target
    assert repository.get(principal, "DECIMAL_TEST") == saved


def test_excess_trailing_decimal_places_rejected() -> None:
    with pytest.raises(ValidationError):
        AttendanceValues(held=1, attended=0, target=Decimal("75.0000"))


@pytest.mark.parametrize("role", ["student", "cr", "faculty"])
def test_no_role_has_cross_owner_attendance_access(
    database: Database, principal: Principal, role: str
) -> None:
    repository = AttendanceRepository(database)
    repository.save(principal, "OWNER", AttendanceValues(held=4, attended=3))
    other = Principal.model_validate(principal.model_dump() | {"subject": uuid4(), "role": role})
    assert repository.get(other, "OWNER") is None
    assert repository.list(other) == []
    with pytest.raises(VersionConflict):
        repository.save(other, "OWNER", AttendanceValues(held=99, attended=0), expected_version=1)
    saved = repository.get(principal, "OWNER")
    assert saved is not None and saved.held == 4 and saved.version == 1


def test_active_session_expires_at_boundary(
    database: Database, principal: Principal, now: datetime
) -> None:
    repository = SessionRepository(database)
    repository.create(principal, issued_at=now)
    database.clock = lambda: principal.expires_at - timedelta(microseconds=1)
    assert repository.is_active(principal)
    database.clock = lambda: principal.expires_at
    assert not repository.is_active(principal)


def test_negative_schema_is_rejected_without_modification(tmp_path: Path) -> None:
    path = tmp_path / "unsupported.sqlite3"
    with sqlite3.connect(path) as connection:
        connection.execute("PRAGMA user_version=-1")
    before = hashlib.sha256(path.read_bytes()).digest()
    with pytest.raises(SchemaVersionError):
        Database(path).initialize()
    assert hashlib.sha256(path.read_bytes()).digest() == before
    assert not Path(str(path) + "-wal").exists()


def test_fts5_on_file_backed_wal_connection(database: Database) -> None:
    with database.connect() as connection:
        assert connection.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        connection.execute("CREATE VIRTUAL TABLE audit_fts USING fts5(body)")
        connection.execute("INSERT INTO audit_fts(body) VALUES (?)", ("campus foundation",))
        assert (
            connection.execute(
                "SELECT count(*) FROM audit_fts WHERE audit_fts MATCH ?", ("campus",)
            ).fetchone()[0]
            == 1
        )


def test_version_two_upgrade_preserves_corpus(tmp_path: Path) -> None:
    from unipulse.db import _RAG_SCHEMA, _SCHEMA

    path = tmp_path / "legacy-v2.sqlite3"
    with sqlite3.connect(path) as connection:
        for statement in _SCHEMA + _RAG_SCHEMA:
            connection.execute(statement)
        connection.execute("UPDATE corpus_state SET generation=17")
        connection.execute("PRAGMA user_version=2")
    database = Database(path)
    database.initialize()
    database.initialize()
    with database.connect() as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
        assert connection.execute("SELECT generation FROM corpus_state").fetchone()[0] == 17
        assert connection.execute("SELECT count(*) FROM response_cache").fetchone()[0] == 0


def test_failed_version_three_upgrade_rolls_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import unipulse.db as module

    path = tmp_path / "legacy-v2.sqlite3"
    with sqlite3.connect(path) as connection:
        for statement in module._SCHEMA + module._RAG_SCHEMA:
            connection.execute(statement)
        connection.execute("PRAGMA user_version=2")
    monkeypatch.setattr(module, "_CACHE_SCHEMA", module._CACHE_SCHEMA + ("INVALID SQL",))
    database = Database(path)
    with pytest.raises(sqlite3.OperationalError):
        database.initialize()
    with database.connect() as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 2
        assert (
            connection.execute(
                "SELECT name FROM sqlite_master WHERE name='response_cache'"
            ).fetchone()
            is None
        )
        assert connection.execute("SELECT generation FROM corpus_state").fetchone()[0] == 0
