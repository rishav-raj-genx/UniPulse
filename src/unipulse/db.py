import os
import sqlite3
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from unipulse.errors import DomainError, ErrorCode

SCHEMA_VERSION = 6
BUSY_TIMEOUT_MS = 5000
WRITE_ATTEMPTS = 3

_SCHEMA = (
    """CREATE TABLE auth_sessions (
        jti TEXT PRIMARY KEY NOT NULL CHECK(length(jti)=36 AND
            substr(jti,9,1)='-' AND substr(jti,14,1)='-'
            AND substr(jti,19,1)='-' AND substr(jti,24,1)='-' AND
            length(replace(jti,'-',''))=32 AND replace(jti,'-','') NOT GLOB '*[^0-9a-f]*'),
        subject TEXT NOT NULL CHECK(length(subject)=36 AND
            substr(subject,9,1)='-' AND substr(subject,14,1)='-'
            AND substr(subject,19,1)='-' AND substr(subject,24,1)='-' AND
            length(replace(subject,'-',''))=32 AND replace(subject,'-','') NOT GLOB '*[^0-9a-f]*'),
        role TEXT NOT NULL CHECK(role IN ('student','cr','faculty')),
        branch TEXT NOT NULL CHECK(branch='CSE_AIML'),
        semester INTEGER NOT NULL CHECK(semester BETWEEN 1 AND 8),
        issued_at TEXT NOT NULL CHECK(length(issued_at)=27 AND substr(issued_at,-1)='Z'
            AND julianday(issued_at) IS NOT NULL),
        expires_at TEXT NOT NULL CHECK(length(expires_at)=27 AND substr(expires_at,-1)='Z'
            AND julianday(expires_at) IS NOT NULL AND expires_at>issued_at),
        revoked_at TEXT CHECK(revoked_at IS NULL OR (length(revoked_at)=27
            AND substr(revoked_at,-1)='Z' AND julianday(revoked_at) IS NOT NULL
            AND revoked_at>=issued_at))
    ) STRICT""",
    "CREATE INDEX auth_sessions_subject_expiry ON auth_sessions(subject,expires_at)",
    "CREATE INDEX auth_sessions_expiry ON auth_sessions(expires_at)",
    """CREATE TABLE attendance (
        subject TEXT NOT NULL CHECK(length(subject)=36 AND
            substr(subject,9,1)='-' AND substr(subject,14,1)='-'
            AND substr(subject,19,1)='-' AND substr(subject,24,1)='-' AND
            length(replace(subject,'-',''))=32 AND replace(subject,'-','') NOT GLOB '*[^0-9a-f]*'),
        course_id TEXT NOT NULL CHECK(length(course_id) BETWEEN 1 AND 32
            AND course_id NOT GLOB '*[^A-Z0-9_-]*'),
        held INTEGER NOT NULL CHECK(held BETWEEN 0 AND 100000),
        attended INTEGER NOT NULL CHECK(attended BETWEEN 0 AND held),
        target TEXT NOT NULL CHECK(length(target) BETWEEN 1 AND 6
            AND target NOT GLOB '*[^0-9.]*' AND target NOT LIKE '%.%.%'
            AND CAST(target AS REAL) BETWEEN 1.0 AND 99.9
            AND (instr(target,'.')=0 OR
            length(substr(target,instr(target,'.')+1)) BETWEEN 1 AND 3)),
        version INTEGER NOT NULL CHECK(version>=1),
        PRIMARY KEY(subject,course_id)
    ) STRICT""",
    """CREATE TABLE events (
        event_id TEXT PRIMARY KEY NOT NULL CHECK(length(event_id)=36 AND
            substr(event_id,9,1)='-' AND substr(event_id,14,1)='-'
            AND substr(event_id,19,1)='-' AND substr(event_id,24,1)='-' AND
            length(replace(event_id,'-',''))=32
            AND replace(event_id,'-','') NOT GLOB '*[^0-9a-f]*'),
        branch TEXT NOT NULL CHECK(branch='CSE_AIML'),
        semester INTEGER NOT NULL CHECK(semester BETWEEN 1 AND 8),
        kind TEXT NOT NULL CHECK(kind IN ('exam','lab','class','holiday')),
        title TEXT NOT NULL CHECK(length(title) BETWEEN 1 AND 120),
        description TEXT NOT NULL CHECK(length(description)<=500),
        starts_at TEXT, ends_at TEXT, start_date TEXT, end_date TEXT,
        recurrence TEXT CHECK(recurrence IS NULL OR
            (json_valid(recurrence) AND json_type(recurrence)='object')),
        allowed_roles TEXT NOT NULL CHECK(allowed_roles IN (
            '["student"]','["cr"]','["faculty"]','["cr","student"]',
            '["faculty","student"]','["cr","faculty"]','["cr","faculty","student"]')),
        provenance TEXT NOT NULL CHECK(provenance IN ('synthetic','manual','official')),
        source_doc_id TEXT, source_page INTEGER,
        version INTEGER NOT NULL CHECK(version>=1),
        CHECK((source_doc_id IS NULL AND source_page IS NULL) OR
            (source_doc_id IS NOT NULL AND length(source_doc_id) BETWEEN 1 AND 128
            AND source_doc_id NOT GLOB '*[^A-Za-z0-9_-]*'
            AND source_page IS NOT NULL AND source_page BETWEEN 1 AND 300)),
        CHECK(provenance!='official' OR source_doc_id IS NOT NULL),
        CHECK((starts_at IS NOT NULL AND ends_at IS NOT NULL
            AND length(starts_at)=27 AND length(ends_at)=27
            AND substr(starts_at,-1)='Z' AND substr(ends_at,-1)='Z'
            AND julianday(starts_at) IS NOT NULL AND julianday(ends_at) IS NOT NULL
            AND ends_at>starts_at AND start_date IS NULL AND end_date IS NULL) OR
            (starts_at IS NULL AND ends_at IS NULL AND recurrence IS NULL
            AND start_date IS NOT NULL AND end_date IS NOT NULL
            AND length(start_date)=10 AND length(end_date)=10
            AND julianday(start_date) IS NOT NULL AND julianday(end_date) IS NOT NULL
            AND date(start_date)=start_date AND date(end_date)=end_date AND end_date>start_date))
    ) STRICT""",
    "CREATE INDEX events_cohort_time ON events(branch,semester,starts_at,start_date,event_id)",
    """CREATE TABLE spans (
        trace_id TEXT NOT NULL CHECK(length(trace_id)=32 AND
            trace_id NOT GLOB '*[^0-9a-f]*' AND trace_id!='00000000000000000000000000000000'),
        span_id TEXT NOT NULL CHECK(length(span_id)=16 AND
            span_id NOT GLOB '*[^0-9a-f]*' AND span_id!='0000000000000000'),
        parent_span_id TEXT CHECK(parent_span_id IS NULL OR (length(parent_span_id)=16
            AND parent_span_id NOT GLOB '*[^0-9a-f]*' AND parent_span_id!='0000000000000000'
            AND parent_span_id!=span_id)),
        local_parent_span_id TEXT CHECK(local_parent_span_id IS NULL OR
            (parent_span_id IS NOT NULL AND local_parent_span_id=parent_span_id)),
        name TEXT NOT NULL CHECK(length(name) BETWEEN 1 AND 120
            AND name NOT GLOB '*[^A-Za-z0-9_.:-]*'),
        kind TEXT NOT NULL CHECK(kind IN ('internal','server','client')),
        started_at TEXT NOT NULL CHECK(length(started_at)=27 AND substr(started_at,-1)='Z'
            AND julianday(started_at) IS NOT NULL),
        ended_at TEXT NOT NULL CHECK(length(ended_at)=27 AND substr(ended_at,-1)='Z'
            AND julianday(ended_at) IS NOT NULL AND ended_at>=started_at),
        duration_ms REAL NOT NULL CHECK(duration_ms>=0 AND duration_ms<1.0e308),
        status TEXT NOT NULL CHECK(status IN ('ok','error')),
        attributes TEXT NOT NULL CHECK(length(attributes)<=4096
            AND json_valid(attributes) AND json_type(attributes)='object'),
        PRIMARY KEY(trace_id,span_id),
        FOREIGN KEY(trace_id,local_parent_span_id) REFERENCES spans(trace_id,span_id)
            DEFERRABLE INITIALLY DEFERRED
    ) STRICT""",
    "CREATE INDEX spans_started_at ON spans(started_at)",
)


def utc_now() -> datetime:
    return datetime.now(UTC)


def utc_text(value: datetime) -> str:
    if value.tzinfo is None or value.utcoffset() is None:
        raise DomainError(ErrorCode.VALIDATION)
    return value.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


_RAG_SCHEMA = (
    """CREATE TABLE documents (
        doc_id TEXT PRIMARY KEY NOT NULL,
        version INTEGER NOT NULL CHECK(version>0),
        content_hash TEXT NOT NULL CHECK(length(content_hash)=64),
        title TEXT NOT NULL CHECK(length(title) BETWEEN 1 AND 120),
        source_url TEXT, provenance TEXT NOT NULL
            CHECK(provenance IN ('synthetic','manual','official')),
        branch TEXT NOT NULL CHECK(branch='CSE_AIML'),
        semester INTEGER NOT NULL CHECK(semester BETWEEN 1 AND 8),
        allowed_roles TEXT NOT NULL CHECK(allowed_roles IN (
            '["student"]','["cr"]','["faculty"]','["cr","student"]',
            '["faculty","student"]','["cr","faculty"]','["cr","faculty","student"]')),
        page_count INTEGER NOT NULL CHECK(page_count BETWEEN 1 AND 300),
        active INTEGER NOT NULL CHECK(active IN (0,1)),
        index_state TEXT NOT NULL CHECK(index_state IN ('local','synced','disabled')),
        content_path TEXT,
        UNIQUE(doc_id,version)
    ) STRICT""",
    "CREATE INDEX documents_scope ON documents(branch,semester,active,doc_id)",
    """CREATE TABLE chunks (
        chunk_id TEXT PRIMARY KEY NOT NULL,
        doc_id TEXT NOT NULL,
        document_version INTEGER NOT NULL CHECK(document_version>0),
        page INTEGER NOT NULL CHECK(page BETWEEN 1 AND 300),
        ordinal INTEGER NOT NULL CHECK(ordinal>=0 AND ordinal<5000),
        text TEXT NOT NULL CHECK(length(text) BETWEEN 1 AND 1200),
        payload TEXT NOT NULL CHECK(json_valid(payload)),
        FOREIGN KEY(doc_id,document_version) REFERENCES documents(doc_id,version)
            ON DELETE CASCADE,
        UNIQUE(doc_id,document_version,page,ordinal)
    ) STRICT""",
    "CREATE INDEX chunks_document ON chunks(doc_id,document_version,page)",
    "CREATE VIRTUAL TABLE chunks_fts USING fts5(text, chunk_id UNINDEXED)",
    """CREATE TRIGGER chunks_insert AFTER INSERT ON chunks BEGIN
        INSERT INTO chunks_fts(rowid,text,chunk_id) VALUES(new.rowid,new.text,new.chunk_id);
    END""",
    """CREATE TRIGGER chunks_delete AFTER DELETE ON chunks BEGIN
        DELETE FROM chunks_fts WHERE rowid=old.rowid;
    END""",
    """CREATE TRIGGER chunks_update AFTER UPDATE ON chunks BEGIN
        DELETE FROM chunks_fts WHERE rowid=old.rowid;
        INSERT INTO chunks_fts(rowid,text,chunk_id) VALUES(new.rowid,new.text,new.chunk_id);
    END""",
    """CREATE TABLE corpus_state (
        singleton INTEGER PRIMARY KEY CHECK(singleton=1),
        generation INTEGER NOT NULL CHECK(generation>=0),
        embedding_fingerprint TEXT,
        dimension INTEGER CHECK(dimension BETWEEN 1 AND 4096),
        azure_generation INTEGER NOT NULL CHECK(azure_generation>=-1),
        CHECK((embedding_fingerprint IS NULL AND dimension IS NULL) OR
            (length(embedding_fingerprint)=64 AND dimension IS NOT NULL))
    ) STRICT""",
    "INSERT INTO corpus_state VALUES(1,0,NULL,NULL,-1)",
)


_CACHE_SCHEMA = (
    """CREATE TABLE response_cache (
        key_hash TEXT PRIMARY KEY NOT NULL CHECK(length(key_hash)=64),
        subject TEXT NOT NULL,
        role TEXT NOT NULL CHECK(role IN ('student','cr','faculty')),
        branch TEXT NOT NULL CHECK(branch='CSE_AIML'),
        semester INTEGER NOT NULL CHECK(semester BETWEEN 1 AND 8),
        generation INTEGER NOT NULL CHECK(generation>=0),
        embedding_fingerprint TEXT NOT NULL CHECK(length(embedding_fingerprint)=64),
        provider_fingerprint TEXT NOT NULL CHECK(length(provider_fingerprint)=64),
        prompt_version INTEGER NOT NULL CHECK(prompt_version>=1),
        citation_version INTEGER NOT NULL CHECK(citation_version>=1),
        answer_json TEXT NOT NULL CHECK(json_valid(answer_json)),
        created_at TEXT NOT NULL CHECK(length(created_at)=27),
        expires_at TEXT NOT NULL CHECK(length(expires_at)=27 AND expires_at>created_at)
    ) STRICT""",
    "CREATE INDEX response_cache_expiry ON response_cache(expires_at,key_hash)",
)


_RATE_SCHEMA = (
    """CREATE TABLE rate_events (
        id INTEGER PRIMARY KEY,
        key_hash TEXT NOT NULL CHECK(length(key_hash)=64 AND key_hash NOT GLOB '*[^0-9a-f]*'),
        timestamp_us INTEGER NOT NULL CHECK(timestamp_us>=0)
    ) STRICT""",
    "CREATE INDEX rate_events_key_time ON rate_events(key_hash,timestamp_us)",
    "CREATE INDEX rate_events_time ON rate_events(timestamp_us)",
    """CREATE TABLE rate_clock (
        singleton INTEGER PRIMARY KEY CHECK(singleton=1),
        last_tick_us INTEGER NOT NULL CHECK(last_tick_us>=0)
    ) STRICT""",
    "INSERT INTO rate_clock VALUES(1,0)",
)


_TELEGRAM_SCHEMA = (
    """CREATE TABLE telegram_updates (
        update_id INTEGER PRIMARY KEY CHECK(update_id>=0),
        chat_id INTEGER CHECK(chat_id>0), sender_id INTEGER CHECK(sender_id>0),
        subject TEXT CHECK(length(subject)=36),
        question TEXT CHECK(length(question)<=500),
        state TEXT NOT NULL CHECK(state IN ('pending','leased','delivered','ignored','dead')),
        created_at TEXT NOT NULL, terminal_at TEXT,
        lease_owner TEXT, lease_until TEXT,
        generation_attempts INTEGER NOT NULL DEFAULT 0 CHECK(generation_attempts BETWEEN 0 AND 3),
        traceparent TEXT CHECK(length(traceparent)=55),
        payload_purged INTEGER NOT NULL DEFAULT 0 CHECK(payload_purged IN (0,1)),
        CHECK((state IN ('delivered','ignored','dead')) = (terminal_at IS NOT NULL)),
        CHECK((lease_owner IS NULL) = (lease_until IS NULL))
    ) STRICT""",
    "CREATE INDEX telegram_updates_pending ON telegram_updates(state,lease_until,update_id)",
    "CREATE INDEX telegram_updates_retention ON telegram_updates(terminal_at,payload_purged)",
    """CREATE TABLE telegram_outbox (
        update_id INTEGER PRIMARY KEY REFERENCES telegram_updates(update_id) ON DELETE CASCADE,
        parts_json TEXT CHECK(parts_json IS NULL OR (json_valid(parts_json)
            AND json_type(parts_json)='array' AND length(parts_json)<=65536)),
        next_part INTEGER NOT NULL DEFAULT 0 CHECK(next_part BETWEEN 0 AND 8),
        attempts INTEGER NOT NULL DEFAULT 0 CHECK(attempts BETWEEN 0 AND 3),
        total_attempts INTEGER NOT NULL DEFAULT 0 CHECK(total_attempts BETWEEN 0 AND 24),
        next_attempt_at TEXT NOT NULL, deadline TEXT NOT NULL,
        state TEXT NOT NULL CHECK(state IN ('pending','delivered','dead')),
        outcome TEXT CHECK(outcome IN ('sent','send_failed','deadline','generation_failed'))
    ) STRICT""",
    "CREATE INDEX telegram_outbox_due ON telegram_outbox(state,next_attempt_at,update_id)",
)


class SchemaVersionError(DomainError):
    def __init__(self) -> None:
        super().__init__(ErrorCode.CONFIGURATION)


class DatabaseBusyError(DomainError):
    status_code = 503

    def __init__(self) -> None:
        super().__init__(ErrorCode.CONFLICT)


def _busy(error: sqlite3.OperationalError) -> bool:
    return error.sqlite_errorcode & 0xFF in {sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED}


def _retry(operation: Callable[[], object]) -> None:
    for attempt in range(WRITE_ATTEMPTS):
        try:
            operation()
            return
        except sqlite3.OperationalError as error:
            if not _busy(error):
                raise
            if attempt == WRITE_ATTEMPTS - 1:
                raise DatabaseBusyError() from None
            time.sleep(0.025 * (2**attempt))


@contextmanager
def transaction(connection: sqlite3.Connection) -> Iterator[None]:
    if connection.in_transaction:
        raise DomainError(ErrorCode.CONFLICT)
    _retry(lambda: connection.execute("BEGIN IMMEDIATE"))
    try:
        yield
        connection.commit()
    except BaseException:
        connection.rollback()
        raise


class Database:
    def __init__(self, path: Path, *, clock: Callable[[], datetime] = utc_now) -> None:
        if str(path) == ":memory:" or str(path).startswith(("file:", "//")):
            raise DomainError(ErrorCode.CONFIGURATION)
        self.path = path.resolve()
        self.clock = clock

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        try:
            descriptor = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            pass
        else:
            os.close(descriptor)
        connection = sqlite3.connect(self.path, isolation_level=None, timeout=5.0)
        connection.row_factory = sqlite3.Row
        try:
            version: int = connection.execute("PRAGMA user_version").fetchone()[0]
            if version not in (0, 1, 2, 3, 4, 5, SCHEMA_VERSION):
                raise SchemaVersionError()
            connection.execute("PRAGMA busy_timeout=5000")
            _retry(lambda: connection.execute("PRAGMA journal_mode=WAL").fetchone())
            mode: str = connection.execute("PRAGMA journal_mode").fetchone()[0]
            if mode != "wal":
                raise DomainError(ErrorCode.CONFIGURATION)
            connection.execute("PRAGMA foreign_keys=ON")
            connection.execute("PRAGMA synchronous=NORMAL")
            yield connection
        except sqlite3.OperationalError as error:
            if _busy(error):
                raise DatabaseBusyError() from None
            raise
        finally:
            if connection.in_transaction:
                connection.rollback()
            connection.close()

    def initialize(self) -> None:
        with self.connect() as connection, transaction(connection):
            version: int = connection.execute("PRAGMA user_version").fetchone()[0]
            if version not in (0, 1, 2, 3, 4, 5, SCHEMA_VERSION):
                raise SchemaVersionError()
            if version == 0:
                for statement in _SCHEMA:
                    connection.execute(statement)
                connection.execute("PRAGMA user_version=1")
            if version < 2:
                for statement in _RAG_SCHEMA:
                    connection.execute(statement)
                connection.execute("PRAGMA user_version=2")
            if version < 3:
                for statement in _CACHE_SCHEMA:
                    connection.execute(statement)
                connection.execute("PRAGMA user_version=3")
            if version < 4:
                for statement in _RATE_SCHEMA:
                    connection.execute(statement)
                connection.execute("PRAGMA user_version=4")
            if version < 5:
                for statement in _TELEGRAM_SCHEMA:
                    connection.execute(statement)
                connection.execute("PRAGMA user_version=5")
            if version < 6:
                connection.execute(
                    "ALTER TABLE telegram_outbox ADD COLUMN corpus_generation INTEGER "
                    "CHECK(corpus_generation IS NULL OR corpus_generation>=0)"
                )
                # Legacy persisted RAG replies lack a provable authorization generation.
                connection.execute(
                    "UPDATE telegram_updates SET state='dead',terminal_at=?,"
                    "lease_owner=NULL,lease_until=NULL WHERE state IN ('pending','leased') "
                    "AND question<>'' AND EXISTS(SELECT 1 FROM telegram_outbox o "
                    "WHERE o.update_id=telegram_updates.update_id AND o.parts_json IS NOT NULL)",
                    (utc_text(self.clock()),),
                )
                connection.execute(
                    "UPDATE telegram_outbox SET state='dead',outcome='generation_failed' "
                    "WHERE state='pending' AND EXISTS(SELECT 1 FROM telegram_updates u "
                    "WHERE u.update_id=telegram_outbox.update_id AND u.state='dead')"
                )
                connection.execute("PRAGMA user_version=6")
