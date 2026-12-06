import sqlite3
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, time, timedelta
from itertools import combinations, combinations_with_replacement
from threading import Barrier
from uuid import UUID

import pytest
from pydantic import ValidationError

from unipulse.db import Database
from unipulse.errors import DomainError, ErrorCode
from unipulse.models import (
    IST,
    Conflict,
    Event,
    EventKind,
    EventSourceScope,
    Occurrence,
    Principal,
    ScheduleBoundError,
    ScheduleWindow,
)
from unipulse.repositories import EventRepository, VersionConflict
from unipulse.schedule import detect_conflicts, expand_events


def stamp(value: str) -> datetime:
    return datetime.fromisoformat(value)


def timed(
    number: int,
    start: str = "2030-01-07T09:00:00+05:30",
    end: str = "2030-01-07T10:00:00+05:30",
    **changes: object,
) -> Event:
    return Event.model_validate(
        {
            "event_id": UUID(int=number),
            "branch": "CSE_AIML",
            "semester": 3,
            "kind": "lab",
            "title": "Synthetic: schedule fixture",
            "provenance": "synthetic",
            "allowed_roles": ["student", "cr", "faculty"],
            "starts_at": start,
            "ends_at": end,
            **changes,
        }
    )


def holiday(number: int, start: str, end: str, **changes: object) -> Event:
    return timed(
        number,
        **(
            {
                "starts_at": None,
                "ends_at": None,
                "kind": "holiday",
                "start_date": start,
                "end_date": end,
            }
            | changes
        ),
    )


def window(start: str = "2030-01-07", end: str = "2030-01-08") -> ScheduleWindow:
    return ScheduleWindow.from_dates(date.fromisoformat(start), date.fromisoformat(end))


def expand(
    items: list[Event], principal: Principal, query: ScheduleWindow | None = None
) -> list[Occurrence]:
    return expand_events(items, query or window(), principal=principal)


def staff(principal: Principal, role: str = "faculty") -> Principal:
    return Principal.model_validate(principal.model_dump() | {"role": role})


@pytest.mark.parametrize("first_end,expected_minutes", [("10:00", 0), ("10:30", 30)])
def test_half_open_adjacent_and_overlap(
    principal: Principal, first_end: str, expected_minutes: int
) -> None:
    items = [
        timed(1, end=f"2030-01-07T{first_end}:00+05:30"),
        timed(2, "2030-01-07T10:00:00+05:30", "2030-01-07T11:00:00+05:30"),
    ]
    clashes = detect_conflicts(expand(items, principal))
    assert len(clashes) == int(expected_minutes > 0)
    if clashes:
        assert clashes[0].starts_at == stamp("2030-01-07T10:00:00+05:30")
        assert clashes[0].ends_at - clashes[0].starts_at == timedelta(minutes=expected_minutes)


KINDS: tuple[EventKind, ...] = ("exam", "lab", "class", "holiday")


@pytest.mark.parametrize("left,right", list(combinations_with_replacement(KINDS, 2)))
def test_every_pair_type(principal: Principal, left: EventKind, right: EventKind) -> None:
    items = [timed(1, kind=left), timed(2, kind=right)]
    results = detect_conflicts(expand(items, principal))
    if left == right == "holiday":
        assert results == []
        return
    assert len(results) == 1
    kinds = {left, right}
    expected = (
        "holiday_overlap"
        if "holiday" in kinds
        else "class_overlap"
        if "class" in kinds
        else "exam_lab"
        if kinds == {"exam", "lab"}
        else "exam_exam"
        if left == right == "exam"
        else "lab_lab"
    )
    assert results[0].type == expected
    assert results[0].severity == ("blocking" if "exam" in kinds else "warning")
    assert results[0].ends_at - results[0].starts_at == timedelta(hours=1)
    assert str(results[0].starts_at.tzinfo) == "Asia/Kolkata"


def test_overnight_exam_and_lab(principal: Principal) -> None:
    items = [
        timed(1, "2030-01-07T23:00:00+05:30", "2030-01-08T02:00:00+05:30", kind="exam"),
        timed(2, "2030-01-08T00:30:00+05:30", "2030-01-08T03:00:00+05:30"),
    ]
    occurrence = expand(items, principal, window("2030-01-08", "2030-01-09"))
    assert len(occurrence) == 2
    clash = detect_conflicts(occurrence)[0]
    assert clash.type == "exam_lab" and clash.severity == "blocking"
    assert clash.starts_at == stamp("2030-01-08T00:30:00+05:30")
    assert clash.ends_at == stamp("2030-01-08T02:00:00+05:30")


def test_holidays_do_not_cancel_exam_or_each_other(principal: Principal) -> None:
    items = [
        holiday(1, "2028-02-28", "2028-03-01"),
        holiday(2, "2028-02-29", "2028-03-02"),
        timed(3, "2028-02-29T10:00:00+05:30", "2028-02-29T12:00:00+05:30", kind="exam"),
        timed(4, "2028-03-02T00:00:00+05:30", "2028-03-02T01:00:00+05:30"),
    ]
    before = [item.model_dump_json() for item in items]
    occurrences = expand(items, principal, window("2028-02-28", "2028-03-03"))
    assert len(occurrences) == 4
    clashes = detect_conflicts(occurrences)
    assert len(clashes) == 2
    assert all(
        clash.type == "holiday_overlap" and clash.severity == "blocking" for clash in clashes
    )
    assert all(UUID(int=3) in clash.event_ids for clash in clashes)
    all_day = next(item for item in occurrences if item.event_id == UUID(int=1))
    assert all_day.all_day and all_day.start_date == date(2028, 2, 28)
    assert all_day.end_date == date(2028, 3, 1)
    assert all_day.ends_at - all_day.starts_at == timedelta(days=2)
    assert [item.model_dump_json() for item in items] == before


def recurring(number: int, **changes: object) -> Event:
    return timed(
        number,
        recurrence={
            "weekdays": [0],
            "local_start": "09:00:00",
            "local_end": "10:00:00",
            "until": "2030-01-21",
            "exclusions": ["2030-01-14"],
        },
        **changes,
    )


def test_weekly_until_inclusive_exclusions_and_window_exclusive(principal: Principal) -> None:
    series = recurring(1)
    result = expand([series], principal, window("2030-01-01", "2030-01-22"))
    assert [item.starts_at.date() for item in result] == [date(2030, 1, 7), date(2030, 1, 21)]
    assert expand([series], principal, window("2030-01-21", "2030-01-22")) == [result[1]]
    assert expand([series], principal, window("2030-01-08", "2030-01-21")) == []
    assert len({item.occurrence_id for item in result}) == 2


def test_utc_date_crossing_ist_leap_day(principal: Principal) -> None:
    series = timed(
        1,
        "2028-02-28T20:30:00Z",
        "2028-02-28T21:30:00Z",
        recurrence={
            "weekdays": [1],
            "local_start": "02:00:00",
            "local_end": "03:00:00",
            "until": "2028-03-07",
            "exclusions": [],
        },
    )
    result = expand([series], principal, window("2028-02-29", "2028-03-08"))
    assert [item.starts_at.date() for item in result] == [date(2028, 2, 29), date(2028, 3, 7)]
    assert result[0].starts_at.hour == 2 and str(result[0].starts_at.tzinfo) == "Asia/Kolkata"


def test_overnight_recurrence_includes_previous_start_day(principal: Principal) -> None:
    series = timed(
        1,
        "2030-01-07T23:00:00+05:30",
        "2030-01-08T01:00:00+05:30",
        recurrence={
            "weekdays": [0],
            "local_start": "23:00:00",
            "local_end": "01:00:00",
            "until": "2030-01-14",
            "exclusions": [],
        },
    )
    query = ScheduleWindow(
        starts_at=stamp("2030-01-08T00:00:00+05:30"), ends_at=stamp("2030-01-08T00:30:00+05:30")
    )
    result = expand([series], principal, query)
    assert len(result) == 1
    assert result[0].starts_at.date() == date(2030, 1, 7)
    assert result[0].ends_at.date() == date(2030, 1, 8)
    assert len(expand([series], principal, window("2030-01-14", "2030-01-16"))) == 1


def test_filter_before_expansion_no_implicit_role_hierarchy(principal: Principal) -> None:
    hidden = [
        timed(
            number,
            "2030-01-01T09:00:00+05:30",
            "2030-01-01T10:00:00+05:30",
            allowed_roles=["faculty"],
            recurrence={
                "weekdays": list(range(7)),
                "local_start": "09:00:00",
                "local_end": "10:00:00",
                "until": "2030-12-31",
                "exclusions": [],
            },
        )
        for number in range(1, 5)
    ]
    other = recurring(5, semester=4)
    visible = recurring(6, allowed_roles=["student"])
    query = window("2030-01-01", "2031-01-01")
    assert len(expand(hidden + [other, visible], principal, query)) == 2
    assert expand([visible], staff(principal), query) == []


def test_cross_cohort_no_conflict(principal: Principal) -> None:
    other = Principal.model_validate(principal.model_dump() | {"semester": 4})
    occurrences = expand([timed(1)], principal) + expand([timed(2, semester=4)], other)
    assert detect_conflicts(occurrences) == []


def test_stable_ids_order_dedup_and_provenance(principal: Principal) -> None:
    items = [
        timed(
            1,
            kind="exam",
            provenance="official",
            source_doc_id="synthetic_fixture_source",
            source_page=2,
        ),
        timed(2),
        timed(3, kind="class"),
    ]
    result = expand(items + items, principal)
    assert result == expand(list(reversed(items)), principal)
    assert len(result) == 3
    clashes = detect_conflicts(result + result)
    assert len(clashes) == 3
    assert clashes == detect_conflicts(list(reversed(result)))
    assert len({clash.pair_ids for clash in clashes}) == 3
    assert clashes == sorted(
        clashes, key=lambda item: (item.starts_at, str(item.pair_ids[0]), str(item.pair_ids[1]))
    )
    for clash in clashes:
        for index, event_id in enumerate(clash.event_ids):
            if event_id == UUID(int=1):
                assert clash.provenance[index] == "official"
                source = clash.source_references[index]
                assert (
                    source is not None
                    and source.doc_id == "synthetic_fixture_source"
                    and source.page == 2
                )
    assert [Occurrence.model_validate_json(item.model_dump_json()) for item in result] == result
    assert [Conflict.model_validate_json(item.model_dump_json()) for item in clashes] == clashes


def test_conflicting_duplicate_inputs_rejected(principal: Principal) -> None:
    original = timed(1)
    with pytest.raises(DomainError) as caught:
        expand([original, original.model_copy(update={"title": "Other title"})], principal)
    assert caught.value.code is ErrorCode.CONFLICT
    occurrence = expand([original], principal)[0]
    with pytest.raises(DomainError) as caught:
        detect_conflicts([occurrence, occurrence.model_copy(update={"version": 2})])
    assert caught.value.code is ErrorCode.CONFLICT


def test_empty_and_exact_window_edges(principal: Principal) -> None:
    assert expand([], principal) == detect_conflicts([]) == []
    assert expand([timed(1)], principal, window("2030-01-07", "2030-01-07")) == []
    query = ScheduleWindow(
        starts_at=stamp("2030-01-07T10:00:00+05:30"), ends_at=stamp("2030-01-07T11:00:00+05:30")
    )
    assert expand([timed(1)], principal, query) == []
    assert (
        expand(
            [timed(1, "2030-01-07T11:00:00+05:30", "2030-01-07T12:00:00+05:30")], principal, query
        )
        == []
    )


@pytest.mark.parametrize("value", ["2030-01-07T09:00:00", datetime(2030, 1, 7, 9)])
def test_naive_datetime_rejected(value: object) -> None:
    with pytest.raises(ValidationError):
        timed(1, starts_at=value)
    with pytest.raises(ValidationError):
        ScheduleWindow.model_validate({"starts_at": value, "ends_at": "2030-01-08T09:00:00Z"})


@pytest.mark.parametrize(
    "changes",
    [
        {"ends_at": "2030-01-07T09:00:00+05:30"},
        {"ends_at": "2030-01-07T08:00:00+05:30"},
        {"start_date": "2030-01-07", "end_date": "2030-01-08"},
        {"starts_at": None},
    ],
)
def test_invalid_intervals(changes: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        timed(1, **changes)


def test_invalid_all_day_and_window() -> None:
    with pytest.raises(ValidationError):
        holiday(1, "2030-01-07", "2030-01-07")
    with pytest.raises(ValidationError):
        window("2030-01-08", "2030-01-07")
    assert (
        window("2028-01-01", "2029-01-01").ends_at - window("2028-01-01", "2029-01-01").starts_at
    ).days == 366
    with pytest.raises(ScheduleBoundError) as caught:
        window("2028-01-01", "2029-01-02")
    assert caught.value.limit == "window_days" and caught.value.code is ErrorCode.VALIDATION
    assert caught.value.status_code == 422


@pytest.mark.parametrize("value", [datetime(2030, 1, 7), "2030-01-07T00:00:00", 0, True])
def test_date_fields_never_drop_datetime_offsets(value: object) -> None:
    with pytest.raises(ValidationError):
        holiday(1, "2030-01-07", "2030-01-08", start_date=value)
    recurrence = recurring(1).recurrence
    assert recurrence is not None
    with pytest.raises(ValidationError):
        timed(1, recurrence=recurrence.model_dump() | {"until": value})


def test_unrepresentable_utc_boundary_is_sanitized(principal: Principal) -> None:
    with pytest.raises(ValidationError):
        window("0001-01-01", "0001-01-03")
    invalid_window = ScheduleWindow.model_construct(
        starts_at=datetime(1, 1, 1, tzinfo=IST), ends_at=datetime(1, 1, 3, tzinfo=IST)
    )
    with pytest.raises(DomainError) as caught:
        expand([holiday(1, "0001-01-01", "0001-01-02")], principal, invalid_window)
    assert caught.value.code is ErrorCode.VALIDATION and caught.value.__cause__ is None


@pytest.mark.parametrize(
    "changes",
    [
        {"timezone": "Europe/London"},
        {"weekdays": []},
        {"weekdays": [0, 0]},
        {"weekdays": [True]},
        {"local_start": "09:00:00+05:30"},
        {"local_end": "09:00:00"},
        {"until": "2030-01-06"},
        {"until": "2031-01-09"},
        {"exclusions": ["2030-01-06"]},
        {"exclusions": ["2030-01-22"]},
        {"exclusions": ["2030-01-14", "2030-01-14"]},
    ],
)
def test_invalid_recurrence(changes: dict[str, object]) -> None:
    recurrence = recurring(1).recurrence
    assert recurrence is not None
    with pytest.raises(ValidationError):
        timed(1, recurrence=recurrence.model_dump() | changes)


def test_occurrence_bounds_no_partial_return(principal: Principal) -> None:
    many = [
        timed(
            number,
            "2030-01-01T09:00:00+05:30",
            "2030-01-01T10:00:00+05:30",
            recurrence={
                "weekdays": list(range(7)),
                "local_start": "09:00:00",
                "local_end": "10:00:00",
                "until": "2030-12-31",
                "exclusions": [],
            },
        )
        for number in (1, 2, 3)
    ]
    with pytest.raises(ScheduleBoundError) as caught:
        expand(many, principal, window("2030-01-01", "2031-01-01"))
    assert caught.value.limit == "occurrences"
    single = timed(1)
    assert len(expand([single] * 1000, principal)) == 1
    with pytest.raises(ScheduleBoundError) as caught:
        expand([single] * 1001, principal)
    assert caught.value.limit == "events"
    occurrence = expand([single], principal)[0]
    assert detect_conflicts([occurrence] * 1000) == []
    with pytest.raises(ScheduleBoundError):
        detect_conflicts([occurrence] * 1001)


def test_exactly_1000_unique_occurrences(principal: Principal) -> None:
    start = stamp("2030-01-07T00:00:00+05:30")
    items = [
        timed(
            number + 1,
            (start + timedelta(minutes=number)).isoformat(),
            (start + timedelta(minutes=number, seconds=10)).isoformat(),
        )
        for number in range(1000)
    ]
    result = expand(items, principal)
    assert len(result) == 1000 and detect_conflicts(result) == []


def test_unvalidated_occurrence_and_window_copies_rejected(principal: Principal) -> None:
    occurrence = expand([timed(1)], principal)[0]
    for update in (
        {"ends_at": occurrence.starts_at},
        {"starts_at": datetime(2030, 1, 7)},
        {"occurrence_id": UUID(int=0)},
    ):
        with pytest.raises(DomainError) as caught:
            detect_conflicts([occurrence.model_copy(update=update)])
        assert caught.value.code is ErrorCode.VALIDATION
    with pytest.raises(ScheduleBoundError):
        expand(
            [timed(1)],
            principal,
            window().model_copy(update={"ends_at": stamp("2032-01-01T00:00:00Z")}),
        )


class SourceDouble:
    def __init__(self) -> None:
        self.scope: EventSourceScope | None = EventSourceScope(
            doc_id="fixture_source",
            branch="CSE_AIML",
            semester=3,
            allowed_roles=["student", "cr", "faculty"],
            page_count=2,
        )
        self.transactions: list[bool] = []

    def resolve(self, connection: sqlite3.Connection, *, doc_id: str) -> EventSourceScope | None:
        assert connection.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        self.transactions.append(connection.in_transaction)
        return self.scope


def source_event(number: int = 1, **changes: object) -> Event:
    return timed(
        number, provenance="official", source_doc_id="fixture_source", source_page=2, **changes
    )


def test_sources_fail_closed_until_resolver_exists(
    database: Database, principal: Principal
) -> None:
    repository = EventRepository(database)
    with pytest.raises(DomainError) as caught:
        repository.create(staff(principal), source_event())
    assert caught.value.code is ErrorCode.NOT_FOUND
    assert repository.list(principal) == []


def test_source_authorization_and_revocation_rechecked(
    database: Database, principal: Principal
) -> None:
    resolver = SourceDouble()
    repository = EventRepository(database, source_resolver=resolver)
    faculty = staff(principal)
    saved = repository.create(faculty, source_event())
    assert resolver.transactions == [True]
    assert repository.get(principal, saved.event_id) == saved
    assert EventRepository(database).list(principal) == []
    resolver.scope = None
    for user in (principal, faculty):
        assert repository.list(user) == []
        with pytest.raises(DomainError) as caught:
            repository.get(user, saved.event_id)
        assert caught.value.code is ErrorCode.NOT_FOUND
    detached = saved.model_copy(
        update={"source_doc_id": None, "source_page": None, "provenance": "manual"}
    )
    with pytest.raises(DomainError) as caught:
        repository.update(faculty, detached, expected_version=1)
    assert caught.value.code is ErrorCode.NOT_FOUND
    with database.connect() as connection:
        assert connection.execute("SELECT version,source_doc_id FROM events").fetchone()[:] == (
            1,
            "fixture_source",
        )


@pytest.mark.parametrize(
    "changes,code",
    [
        ({"active": False}, ErrorCode.NOT_FOUND),
        ({"semester": 4}, ErrorCode.NOT_FOUND),
        ({"doc_id": "other"}, ErrorCode.NOT_FOUND),
        ({"page_count": 1}, ErrorCode.NOT_FOUND),
        ({"allowed_roles": ["student"]}, ErrorCode.NOT_FOUND),
        ({"allowed_roles": ["faculty"]}, ErrorCode.FORBIDDEN),
    ],
)
def test_source_scope_and_audience(
    database: Database, principal: Principal, changes: dict[str, object], code: ErrorCode
) -> None:
    resolver = SourceDouble()
    assert resolver.scope is not None
    resolver.scope = EventSourceScope.model_validate(resolver.scope.model_dump() | changes)
    repository = EventRepository(database, source_resolver=resolver)
    with pytest.raises(DomainError) as caught:
        repository.create(staff(principal), source_event())
    assert caught.value.code is code
    with database.connect() as connection:
        assert connection.execute("SELECT count(*) FROM events").fetchone()[0] == 0


def test_source_changes_block_update_atomically(database: Database, principal: Principal) -> None:
    resolver = SourceDouble()
    repository = EventRepository(database, source_resolver=resolver)
    saved = repository.create(staff(principal), source_event())
    assert resolver.scope is not None
    resolver.scope = resolver.scope.model_copy(update={"allowed_roles": ["faculty"]})
    assert repository.list(principal) == []
    with pytest.raises(DomainError) as caught:
        repository.update(staff(principal), saved, expected_version=1)
    assert caught.value.code is ErrorCode.FORBIDDEN
    assert repository.get(staff(principal), saved.event_id).version == 1
    assert resolver.transactions[-2] is True


def test_sql_acl_before_source_resolution(database: Database, principal: Principal) -> None:
    resolver = SourceDouble()
    repository = EventRepository(database, source_resolver=resolver)
    saved = repository.create(staff(principal), source_event(allowed_roles=["faculty"]))
    resolver.transactions.clear()
    assert repository.list(principal) == []
    with pytest.raises(DomainError) as caught:
        repository.get(principal, saved.event_id)
    assert caught.value.code is ErrorCode.NOT_FOUND and resolver.transactions == []


@pytest.mark.parametrize("expected", [0, -1, True, 1.5])
def test_invalid_optimistic_version(
    database: Database, principal: Principal, expected: int
) -> None:
    repository = EventRepository(database)
    cr = staff(principal, "cr")
    saved = repository.create(cr, timed(1))
    with pytest.raises(DomainError) as caught:
        repository.update(cr, saved, expected_version=expected)
    assert caught.value.code is ErrorCode.VALIDATION
    assert repository.get(cr, saved.event_id).version == 1


def test_payload_versions_and_visibility_rechecked(
    database: Database, principal: Principal
) -> None:
    repository = EventRepository(database)
    cr = staff(principal, "cr")
    saved = repository.create(cr, timed(1))
    with pytest.raises(VersionConflict):
        repository.update(cr, saved.model_copy(update={"version": 2}), expected_version=1)
    with pytest.raises(DomainError) as caught:
        repository.update(
            cr, saved.model_copy(update={"allowed_roles": ["cr"]}), expected_version=1
        )
    assert caught.value.code is ErrorCode.FORBIDDEN
    with pytest.raises(ValidationError):
        repository.update(cr, saved.model_copy(update={"source_page": 1}), expected_version=1)
    assert repository.get(cr, saved.event_id) == saved


def test_event_writers_compare_versions(database: Database, principal: Principal) -> None:
    repository = EventRepository(database)
    cr = staff(principal, "cr")
    saved = repository.create(cr, timed(1))
    barrier = Barrier(2)

    def update(title: str) -> str:
        barrier.wait(timeout=3)
        try:
            repository.update(cr, saved.model_copy(update={"title": title}), expected_version=1)
        except VersionConflict:
            return "conflict"
        return "saved"

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(update, title) for title in ("First edit", "Second edit")]
        assert sorted(future.result(timeout=4) for future in futures) == ["conflict", "saved"]
    assert repository.get(cr, saved.event_id).version == 2


def test_utc_persistence_ist_readback(database: Database, principal: Principal) -> None:
    repository = EventRepository(database)
    saved = repository.create(
        staff(principal), timed(1, "2028-02-29T02:00:00+05:30", "2028-02-29T03:00:00+05:30")
    )
    assert saved.starts_at is not None and saved.starts_at.tzinfo is UTC
    with database.connect() as connection:
        assert (
            connection.execute("SELECT starts_at FROM events").fetchone()[0]
            == "2028-02-28T20:30:00.000000Z"
        )
    result = expand(repository.list(principal), principal, window("2028-02-29", "2028-03-01"))
    assert result[0].starts_at.date() == date(2028, 2, 29) and result[0].starts_at.hour == 2


@pytest.mark.parametrize("value", [0, 1.5, True, False, "0", "3600", date(2030, 1, 7)])
def test_timestamp_fields_require_explicit_aware_datetimes(value: object) -> None:
    with pytest.raises(ValidationError):
        ScheduleWindow.model_validate({"starts_at": value, "ends_at": "2030-01-08T10:00:00Z"})
    with pytest.raises(ValidationError):
        timed(1, starts_at=value)


def test_historical_ist_fold_valid_interval_and_window(principal: Principal) -> None:
    start = stamp("1945-10-14T17:15:00Z")
    end = stamp("1945-10-14T18:00:00Z")
    query = ScheduleWindow(starts_at=start, ends_at=end)
    result = expand([timed(1, start.isoformat(), end.isoformat(), kind="exam")], principal, query)
    assert len(result) == 1
    assert result[0].starts_at.astimezone(UTC) == start
    assert result[0].ends_at.astimezone(UTC) == end
    assert result[0].starts_at.fold == 0 and result[0].ends_at.fold == 1
    assert end - start == timedelta(minutes=45)


def test_historical_ist_fold_disjoint_pairs_never_conflict(principal: Principal) -> None:
    items = [
        timed(1, "1945-10-14T16:30:00Z", "1945-10-14T16:50:00Z"),
        timed(2, "1945-10-14T17:40:00Z", "1945-10-14T18:00:00Z"),
    ]
    result = expand(items, principal, window("1945-10-14", "1945-10-16"))
    assert len(result) == 2 and detect_conflicts(result) == []


def test_historical_ist_fold_overlap_uses_actual_instants(principal: Principal) -> None:
    items = [
        timed(1, "1945-10-14T17:15:00Z", "1945-10-14T18:00:00Z", kind="exam"),
        timed(2, "1945-10-14T17:45:00Z", "1945-10-14T18:15:00Z"),
    ]
    result = expand(items, principal, window("1945-10-14", "1945-10-16"))
    conflicts = detect_conflicts(result)
    assert len(conflicts) == 1 and conflicts[0].severity == "blocking"
    assert conflicts[0].starts_at.astimezone(UTC) == stamp("1945-10-14T17:45:00Z")
    assert conflicts[0].ends_at.astimezone(UTC) == stamp("1945-10-14T18:00:00Z")


def test_historical_nonexistent_recurrence_is_rejected(principal: Principal) -> None:
    series = timed(
        1,
        "1942-08-30T18:45:00Z",
        "1942-08-30T19:15:00Z",
        recurrence={
            "weekdays": list(range(7)),
            "local_start": "00:15:00",
            "local_end": "00:45:00",
            "until": "1942-09-02",
            "exclusions": [],
        },
    )
    with pytest.raises(DomainError) as caught:
        expand([series], principal, window("1942-08-31", "1942-09-03"))
    assert caught.value.code is ErrorCode.VALIDATION


def test_fold_window_bounds_use_elapsed_utc_time() -> None:
    start = stamp("1945-10-14T17:15:00Z")
    with pytest.raises(ScheduleBoundError):
        ScheduleWindow(starts_at=start, ends_at=start + timedelta(days=366, minutes=15))
    with pytest.raises(ValidationError):
        ScheduleWindow(starts_at=stamp("1945-10-14T18:00:00Z"), ends_at=start)


def test_complete_pair_set_matches_independent_utc_oracle(principal: Principal) -> None:
    records: list[Event] = []
    anchor = stamp("2030-01-07T09:00:00+05:30")
    for semester in (3, 4):
        for kind in KINDS:
            for offset in range(3):
                number = len(records) + 1
                start = anchor + timedelta(minutes=15 * offset)
                end = start + timedelta(minutes=30 + 15 * (number % 3))
                records.append(
                    timed(number, start.isoformat(), end.isoformat(), kind=kind, semester=semester)
                )
    other = Principal.model_validate(principal.model_dump() | {"semester": 4})
    items = expand(records, principal) + expand(records, other)
    sample = items[0]
    shifted = sample.starts_at + timedelta(minutes=5)
    items.append(
        Occurrence.model_validate(
            sample.model_dump()
            | {
                "occurrence_id": Occurrence.id_for(sample.event_id, shifted),
                "starts_at": shifted,
                "ends_at": sample.ends_at + timedelta(minutes=5),
            }
        )
    )
    expected: dict[tuple[UUID, UUID], tuple[datetime, datetime]] = {}
    for left, right in combinations(items, 2):
        if left.event_id == right.event_id or (left.branch, left.semester) != (
            right.branch,
            right.semester,
        ):
            continue
        if left.kind == right.kind == "holiday":
            continue
        start = max(left.starts_at.astimezone(UTC), right.starts_at.astimezone(UTC))
        end = min(left.ends_at.astimezone(UTC), right.ends_at.astimezone(UTC))
        if start < end:
            first, second = sorted((left.occurrence_id, right.occurrence_id))
            expected[(first, second)] = (start, end)
    actual = detect_conflicts(items + list(reversed(items)))
    assert len(actual) == len(expected)
    assert {item.pair_ids for item in actual} == set(expected)
    assert all(
        (item.starts_at.astimezone(UTC), item.ends_at.astimezone(UTC)) == expected[item.pair_ids]
        for item in actual
    )
    assert actual == detect_conflicts(list(reversed(items)))


@pytest.mark.parametrize("field", ["local_start", "local_end"])
def test_recurrence_fold_selector_cannot_be_lost_on_storage(field: str) -> None:
    recurrence = recurring(1).recurrence
    assert recurrence is not None
    selected = time(9 if field == "local_start" else 10, fold=1)
    with pytest.raises(ValidationError):
        timed(1, recurrence=recurrence.model_dump() | {field: selected})


def test_ambiguous_recurrence_uses_earlier_instant(principal: Principal) -> None:
    series = timed(
        1,
        "1945-10-07T16:40:00Z",
        "1945-10-07T17:00:00Z",
        recurrence={
            "weekdays": [6],
            "local_start": "23:10:00",
            "local_end": "23:30:00",
            "until": "1945-10-21",
            "exclusions": [],
        },
    )
    result = expand([series], principal, window("1945-10-14", "1945-10-15"))
    assert len(result) == 1 and result[0].starts_at.fold == 0
    assert result[0].starts_at.astimezone(UTC) == stamp("1945-10-14T16:40:00Z")


def test_excluded_nonexistent_date_does_not_invent_occurrence(principal: Principal) -> None:
    series = timed(
        1,
        "1942-08-30T18:45:00Z",
        "1942-08-30T19:15:00Z",
        recurrence={
            "weekdays": list(range(7)),
            "local_start": "00:15:00",
            "local_end": "00:45:00",
            "until": "1942-09-02",
            "exclusions": ["1942-09-01"],
        },
    )
    result = expand([series], principal, window("1942-08-31", "1942-09-03"))
    assert [item.starts_at.date() for item in result] == [date(1942, 8, 31), date(1942, 9, 2)]
