import json
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Annotated, Literal, Protocol
from uuid import UUID

from pydantic import Field, TypeAdapter, ValidationError

from unipulse.db import Database, transaction, utc_text
from unipulse.errors import DomainError, ErrorCode
from unipulse.models import (
    AttendanceRecord,
    AttendanceValues,
    Branch,
    CourseId,
    Event,
    EventSourceScope,
    Principal,
    Role,
    SessionRecord,
    SpanRecord,
    StrictInteger,
    StrictSemester,
)
from unipulse.rag.contracts import Fingerprint, FrozenModel, SafeId

SqlValue = str | int | float | bytes | None


class VersionConflict(DomainError):
    status_code = 409

    def __init__(self) -> None:
        super().__init__(ErrorCode.CONFLICT)


def _row_data(row: sqlite3.Row) -> dict[str, object]:
    result: dict[str, object] = {}
    keys: list[str] = row.keys()
    for key in keys:
        value: object = row[key]
        result[key] = value
    return result


def _one(
    connection: sqlite3.Connection, query: str, parameters: tuple[SqlValue, ...]
) -> dict[str, object] | None:
    row: sqlite3.Row | None = connection.execute(query, parameters).fetchone()
    return _row_data(row) if row is not None else None


def _all(
    connection: sqlite3.Connection, query: str, parameters: tuple[SqlValue, ...]
) -> list[dict[str, object]]:
    rows: list[sqlite3.Row] = connection.execute(query, parameters).fetchall()
    return [_row_data(row) for row in rows]


def _authorize(database: Database, principal: Principal) -> None:
    if utc_text(principal.expires_at) <= utc_text(database.clock()):
        raise DomainError(ErrorCode.UNAUTHENTICATED)


def _expected_version(version: int) -> None:
    if type(version) is not int or version < 1:
        raise DomainError(ErrorCode.VALIDATION)


def _attendance(row: dict[str, object]) -> AttendanceRecord:
    target = row["target"]
    if not isinstance(target, str):
        raise DomainError(ErrorCode.VALIDATION)
    return AttendanceRecord.model_validate(row | {"target": Decimal(target)})


def _event(row: dict[str, object]) -> Event:
    roles = row["allowed_roles"]
    recurrence = row["recurrence"]
    if not isinstance(roles, str) or (recurrence is not None and not isinstance(recurrence, str)):
        raise DomainError(ErrorCode.VALIDATION)
    roles_value: object = json.loads(roles)
    recurrence_value: object = json.loads(recurrence) if isinstance(recurrence, str) else None
    return Event.model_validate(
        row | {"allowed_roles": roles_value, "recurrence": recurrence_value}
    )


def event_parameters(event: Event) -> tuple[SqlValue, ...]:
    return (
        str(event.event_id),
        event.branch,
        event.semester,
        event.kind,
        event.title,
        event.description,
        utc_text(event.starts_at) if event.starts_at else None,
        utc_text(event.ends_at) if event.ends_at else None,
        event.start_date.isoformat() if event.start_date else None,
        event.end_date.isoformat() if event.end_date else None,
        event.recurrence.model_dump_json() if event.recurrence else None,
        json.dumps(sorted(event.allowed_roles), separators=(",", ":")),
        event.provenance,
        event.source_doc_id,
        event.source_page,
        event.version,
    )


INSERT_EVENT = """INSERT INTO events (
    event_id,branch,semester,kind,title,description,starts_at,ends_at,start_date,end_date,
    recurrence,allowed_roles,provenance,source_doc_id,source_page,version
) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)"""


class SessionRepository:
    def __init__(self, database: Database) -> None:
        self.database = database

    def create(self, principal: Principal, *, issued_at: datetime) -> SessionRecord:
        _authorize(self.database, principal)
        if utc_text(issued_at) > utc_text(self.database.clock()):
            raise DomainError(ErrorCode.VALIDATION)
        with self.database.connect() as connection, transaction(connection):
            connection.execute(
                """INSERT INTO auth_sessions
                (jti,subject,role,branch,semester,issued_at,expires_at,revoked_at)
                VALUES (?,?,?,?,?,?,?,NULL)""",
                (
                    str(principal.jti),
                    str(principal.subject),
                    principal.role,
                    principal.branch,
                    principal.semester,
                    utc_text(issued_at),
                    utc_text(principal.expires_at),
                ),
            )
        return SessionRecord(principal=principal, issued_at=issued_at)

    def get(self, principal: Principal) -> SessionRecord | None:
        with self.database.connect() as connection:
            row = _one(
                connection,
                """SELECT issued_at,revoked_at FROM auth_sessions WHERE jti=?
                AND subject=? AND role=? AND branch=? AND semester=? AND expires_at=?""",
                (
                    str(principal.jti),
                    str(principal.subject),
                    principal.role,
                    principal.branch,
                    principal.semester,
                    utc_text(principal.expires_at),
                ),
            )
        if row is None:
            return None
        return SessionRecord.model_validate({"principal": principal, **row})

    def is_active(self, principal: Principal, *, issued_at: datetime | None = None) -> bool:
        session = self.get(principal)
        return (
            session is not None
            and session.revoked_at is None
            and (issued_at is None or utc_text(session.issued_at) == utc_text(issued_at))
            and utc_text(session.issued_at)
            <= utc_text(self.database.clock())
            < utc_text(principal.expires_at)
        )

    def revoke(self, principal: Principal) -> None:
        with self.database.connect() as connection, transaction(connection):
            connection.execute(
                """UPDATE auth_sessions SET revoked_at=COALESCE(revoked_at,?)
                WHERE jti=? AND subject=? AND role=? AND branch=?
                AND semester=? AND expires_at=?""",
                (
                    utc_text(self.database.clock()),
                    str(principal.jti),
                    str(principal.subject),
                    principal.role,
                    principal.branch,
                    principal.semester,
                    utc_text(principal.expires_at),
                ),
            )


class AttendanceRepository:
    def __init__(self, database: Database) -> None:
        self.database = database

    def get(self, principal: Principal, course_id: str) -> AttendanceRecord | None:
        _authorize(self.database, principal)
        course = TypeAdapter(CourseId).validate_python(course_id)
        with self.database.connect() as connection:
            row = _one(
                connection,
                "SELECT * FROM attendance WHERE subject=? AND course_id=?",
                (str(principal.subject), course),
            )
        return _attendance(row) if row is not None else None

    def list(self, principal: Principal) -> list[AttendanceRecord]:
        _authorize(self.database, principal)
        with self.database.connect() as connection:
            rows = _all(
                connection,
                "SELECT * FROM attendance WHERE subject=? ORDER BY course_id",
                (str(principal.subject),),
            )
        return [_attendance(row) for row in rows]

    def save(
        self,
        principal: Principal,
        course_id: str,
        values: AttendanceValues,
        *,
        expected_version: int | None = None,
    ) -> AttendanceRecord:
        _authorize(self.database, principal)
        course = TypeAdapter(CourseId).validate_python(course_id)
        checked = AttendanceValues.model_validate(values.model_dump())
        if expected_version is not None:
            _expected_version(expected_version)
        with self.database.connect() as connection, transaction(connection):
            if expected_version is None:
                cursor = connection.execute(
                    """INSERT INTO attendance(subject,course_id,held,attended,target,version)
                    VALUES (?,?,?,?,?,1) ON CONFLICT(subject,course_id) DO NOTHING""",
                    (
                        str(principal.subject),
                        course,
                        checked.held,
                        checked.attended,
                        format(checked.target, "f"),
                    ),
                )
            else:
                cursor = connection.execute(
                    """UPDATE attendance SET held=?,attended=?,target=?,version=version+1
                    WHERE subject=? AND course_id=? AND version=?""",
                    (
                        checked.held,
                        checked.attended,
                        format(checked.target, "f"),
                        str(principal.subject),
                        course,
                        expected_version,
                    ),
                )
            if cursor.rowcount != 1:
                raise VersionConflict()
            row = _one(
                connection,
                "SELECT * FROM attendance WHERE subject=? AND course_id=?",
                (str(principal.subject), course),
            )
            if row is None:
                raise DomainError(ErrorCode.NOT_FOUND)
            return _attendance(row)

    def ensure_courses(self, principal: Principal, course_ids: Sequence[str]) -> int:
        _authorize(self.database, principal)
        courses = [TypeAdapter(CourseId).validate_python(course) for course in course_ids]
        with self.database.connect() as connection, transaction(connection):
            inserted = 0
            for course in courses:
                cursor = connection.execute(
                    """INSERT INTO attendance(subject,course_id,held,attended,target,version)
                    VALUES (?,?,0,0,'75.0',1) ON CONFLICT(subject,course_id) DO NOTHING""",
                    (str(principal.subject), course),
                )
                inserted += cursor.rowcount
            return inserted


class EventSourceResolver(Protocol):
    def resolve(
        self, connection: sqlite3.Connection, *, doc_id: str
    ) -> EventSourceScope | None: ...


class DocumentRecord(FrozenModel):
    doc_id: SafeId
    version: Annotated[StrictInteger, Field(ge=1)]
    content_hash: Fingerprint
    title: str
    source_url: str | None
    provenance: Literal["synthetic", "manual", "official"]
    branch: Branch
    semester: StrictSemester
    allowed_roles: tuple[Role, ...]
    page_count: Annotated[StrictInteger, Field(ge=1, le=300)]
    active: bool
    index_state: Literal["local", "synced", "disabled"]
    content_path: str | None
    embedding_fingerprint: Fingerprint
    chunk_count: Annotated[StrictInteger, Field(ge=1, le=5000)]


def _document(row: sqlite3.Row) -> DocumentRecord:
    values = _row_data(row)
    roles = values["allowed_roles"]
    if not isinstance(roles, str):
        raise DomainError(ErrorCode.CONFIGURATION)
    values["allowed_roles"] = TypeAdapter(tuple[Role, ...]).validate_json(roles)
    return DocumentRecord.model_validate(values)


_DOCUMENT_SELECT = """SELECT d.*,
    (SELECT json_extract(c.payload,'$.embedding_fingerprint') FROM chunks c
        WHERE c.doc_id=d.doc_id LIMIT 1) AS embedding_fingerprint,
    (SELECT count(*) FROM chunks c WHERE c.doc_id=d.doc_id) AS chunk_count
    FROM documents d """


class DocumentRepository:
    def __init__(self, database: Database, *, context: Literal["local-ingest"]) -> None:
        if context != "local-ingest":
            raise DomainError(ErrorCode.FORBIDDEN)
        self.database = database

    def for_operator(self, doc_id: str) -> DocumentRecord | None:
        checked = TypeAdapter(SafeId).validate_python(doc_id)
        with self.database.connect() as connection:
            row: sqlite3.Row | None = connection.execute(
                _DOCUMENT_SELECT + "WHERE d.doc_id=?", (checked,)
            ).fetchone()
            return _document(row) if row is not None else None

    def get(self, principal: Principal, doc_id: str) -> DocumentRecord:
        _authorize(self.database, principal)
        checked = TypeAdapter(SafeId).validate_python(doc_id)
        with self.database.connect() as connection:
            row: sqlite3.Row | None = connection.execute(
                _DOCUMENT_SELECT
                + """WHERE d.doc_id=? AND d.active=1
                AND d.branch=? AND d.semester=? AND EXISTS
                (SELECT 1 FROM json_each(d.allowed_roles) WHERE value=?)""",
                (checked, principal.branch, principal.semester, principal.role),
            ).fetchone()
            if row is None:
                raise DomainError(ErrorCode.NOT_FOUND)
            return _document(row)


class CanonicalDocumentResolver:
    def resolve(self, connection: sqlite3.Connection, *, doc_id: str) -> EventSourceScope | None:
        row: sqlite3.Row | None = connection.execute(
            "SELECT doc_id,branch,semester,allowed_roles,page_count,active "
            "FROM documents WHERE doc_id=?",
            (doc_id,),
        ).fetchone()
        if row is None:
            return None
        values = _row_data(row)
        roles = values["allowed_roles"]
        if not isinstance(roles, str):
            return None
        values["allowed_roles"] = TypeAdapter(list[Role]).validate_json(roles)
        values["active"] = bool(values["active"])
        return EventSourceScope.model_validate(values)


class EventRepository:
    def __init__(
        self, database: Database, *, source_resolver: EventSourceResolver | None = None
    ) -> None:
        self.database = database
        self.source_resolver = (
            source_resolver if source_resolver is not None else CanonicalDocumentResolver()
        )

    def _source_scope(
        self, connection: sqlite3.Connection, principal: Principal, event: Event
    ) -> EventSourceScope | None:
        if event.source_doc_id is None or event.source_page is None or self.source_resolver is None:
            return None
        result = self.source_resolver.resolve(connection, doc_id=event.source_doc_id)
        if result is None:
            return None
        try:
            scope = EventSourceScope.model_validate(result.model_dump())
        except ValidationError:
            return None
        if (
            not scope.active
            or scope.doc_id != event.source_doc_id
            or scope.branch != event.branch
            or scope.semester != event.semester
            or principal.role not in scope.allowed_roles
            or event.source_page > scope.page_count
        ):
            return None
        return scope

    def _source_visible(
        self, connection: sqlite3.Connection, principal: Principal, event: Event
    ) -> bool:
        return (
            event.source_doc_id is None
            or self._source_scope(connection, principal, event) is not None
        )

    def _check_source_write(
        self, connection: sqlite3.Connection, principal: Principal, event: Event
    ) -> None:
        if event.source_doc_id is None:
            return
        scope = self._source_scope(connection, principal, event)
        if scope is None:
            raise DomainError(ErrorCode.NOT_FOUND)
        if not set(event.allowed_roles).issubset(scope.allowed_roles):
            raise DomainError(ErrorCode.FORBIDDEN)

    def get(self, principal: Principal, event_id: UUID) -> Event:
        _authorize(self.database, principal)
        with self.database.connect() as connection:
            row = _one(
                connection,
                """SELECT * FROM events WHERE event_id=? AND branch=?
                AND semester=? AND EXISTS
                (SELECT 1 FROM json_each(events.allowed_roles) WHERE value=?)""",
                (str(event_id), principal.branch, principal.semester, principal.role),
            )
            if row is None:
                raise DomainError(ErrorCode.NOT_FOUND)
            event = _event(row)
            if not self._source_visible(connection, principal, event):
                raise DomainError(ErrorCode.NOT_FOUND)
            return event

    def list(self, principal: Principal) -> list[Event]:
        _authorize(self.database, principal)
        with self.database.connect() as connection:
            rows = _all(
                connection,
                """SELECT * FROM events WHERE branch=? AND semester=?
                AND EXISTS (SELECT 1 FROM json_each(events.allowed_roles) WHERE value=?)
                ORDER BY COALESCE(starts_at,start_date),event_id""",
                (principal.branch, principal.semester, principal.role),
            )
            events = [_event(row) for row in rows]
            return [event for event in events if self._source_visible(connection, principal, event)]

    def _write_allowed(self, principal: Principal, event: Event) -> Event:
        _authorize(self.database, principal)
        checked = Event.model_validate(event.model_dump())
        if (
            principal.role not in ("cr", "faculty")
            or checked.branch != principal.branch
            or checked.semester != principal.semester
            or principal.role not in checked.allowed_roles
        ):
            raise DomainError(ErrorCode.FORBIDDEN)
        return checked

    def create(self, principal: Principal, event: Event) -> Event:
        checked = self._write_allowed(principal, event)
        if checked.version != 1:
            raise DomainError(ErrorCode.VALIDATION)
        with self.database.connect() as connection, transaction(connection):
            self._check_source_write(connection, principal, checked)
            cursor = connection.execute(
                INSERT_EVENT + " ON CONFLICT(event_id) DO NOTHING", event_parameters(checked)
            )
            if cursor.rowcount != 1:
                raise VersionConflict()
        return checked

    def update(self, principal: Principal, event: Event, *, expected_version: int) -> Event:
        checked = self._write_allowed(principal, event)
        _expected_version(expected_version)
        with self.database.connect() as connection, transaction(connection):
            visible = _one(
                connection,
                """SELECT * FROM events WHERE event_id=? AND branch=?
                AND semester=? AND EXISTS
                (SELECT 1 FROM json_each(events.allowed_roles) WHERE value=?)""",
                (str(checked.event_id), principal.branch, principal.semester, principal.role),
            )
            if visible is None:
                raise DomainError(ErrorCode.NOT_FOUND)
            stored = _event(visible)
            if not self._source_visible(connection, principal, stored):
                raise DomainError(ErrorCode.NOT_FOUND)
            if checked.version != expected_version or stored.version != expected_version:
                raise VersionConflict()
            if principal.role != "faculty" and checked.allowed_roles != stored.allowed_roles:
                raise DomainError(ErrorCode.FORBIDDEN)
            self._check_source_write(connection, principal, checked)
            parameters = event_parameters(checked)
            cursor = connection.execute(
                """UPDATE events SET branch=?,semester=?,kind=?,title=?,description=?,starts_at=?,
                ends_at=?,start_date=?,end_date=?,recurrence=?,allowed_roles=?,provenance=?,
                source_doc_id=?,source_page=?,version=version+1 WHERE event_id=? AND branch=?
                AND semester=? AND version=?""",
                parameters[1:-1]
                + (str(checked.event_id), principal.branch, principal.semester, expected_version),
            )
            if cursor.rowcount != 1:
                raise VersionConflict()
            row = _one(
                connection, "SELECT * FROM events WHERE event_id=?", (str(checked.event_id),)
            )
            if row is None:
                raise DomainError(ErrorCode.NOT_FOUND)
            return _event(row)


@dataclass(frozen=True)
class SpanCleanupResult:
    removed: int
    detached_links: int


class SpanRepository:
    def __init__(self, database: Database, *, context: Literal["local-telemetry"]) -> None:
        if context != "local-telemetry":
            raise DomainError(ErrorCode.FORBIDDEN)
        self.database = database

    def insert(self, span: SpanRecord) -> None:
        checked = SpanRecord.model_validate(span.model_dump())
        attributes = json.dumps(checked.attributes, separators=(",", ":"))
        if len(attributes) > 4096:
            raise DomainError(ErrorCode.VALIDATION)
        with self.database.connect() as connection, transaction(connection):
            parent = _one(
                connection,
                "SELECT span_id FROM spans WHERE trace_id=? AND span_id=?",
                (checked.trace_id, checked.parent_span_id),
            )
            connection.execute(
                """INSERT INTO spans(trace_id,span_id,parent_span_id,local_parent_span_id,
                name,kind,started_at,ended_at,duration_ms,status,attributes)
                VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    checked.trace_id,
                    checked.span_id,
                    checked.parent_span_id,
                    checked.parent_span_id if parent is not None else None,
                    checked.name,
                    checked.kind,
                    utc_text(checked.started_at),
                    utc_text(checked.ended_at),
                    checked.duration_ms,
                    checked.status,
                    attributes,
                ),
            )

    def trace(self, trace_id: str) -> list[SpanRecord]:
        with self.database.connect() as connection:
            rows = _all(
                connection,
                """SELECT trace_id,span_id,parent_span_id,name,kind,started_at,ended_at,
                duration_ms,status,attributes FROM spans WHERE trace_id=?
                ORDER BY started_at,span_id""",
                (trace_id,),
            )
        result: list[SpanRecord] = []
        for row in rows:
            raw = row["attributes"]
            if not isinstance(raw, str):
                raise DomainError(ErrorCode.VALIDATION)
            attributes: object = json.loads(raw)
            result.append(SpanRecord.model_validate(row | {"attributes": attributes}))
        return result

    def purge_expired(self, *, now: datetime, limit: int = 100) -> SpanCleanupResult:
        if type(limit) is not int or not 1 <= limit <= 1000:
            raise DomainError(ErrorCode.VALIDATION)
        cutoff = utc_text(now - timedelta(days=7))
        with self.database.connect() as connection, transaction(connection):
            detached = connection.execute(
                """UPDATE spans SET local_parent_span_id=NULL WHERE rowid IN (
                SELECT child.rowid FROM spans AS child JOIN spans AS parent
                ON child.trace_id=parent.trace_id AND child.local_parent_span_id=parent.span_id
                WHERE parent.started_at<? ORDER BY parent.started_at,child.rowid LIMIT ?)""",
                (cutoff, limit),
            ).rowcount
            removed = connection.execute(
                """DELETE FROM spans WHERE rowid IN (
                SELECT old.rowid FROM spans AS old WHERE old.started_at<?
                AND NOT EXISTS (SELECT 1 FROM spans AS child
                    WHERE child.trace_id=old.trace_id AND child.local_parent_span_id=old.span_id)
                ORDER BY old.started_at,old.rowid LIMIT ?)""",
                (cutoff, limit),
            ).rowcount
            return SpanCleanupResult(removed=removed, detached_links=detached)
