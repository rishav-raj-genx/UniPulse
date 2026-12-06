from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from uuid import UUID

import pytest
from icalendar import Calendar
from icalendar import Event as ParsedEvent
from icalendar import FreeBusy as ParsedFreeBusy

from unipulse.calendar_export import EMPTY_CALENDAR_UID, export_ics
from unipulse.db import Database
from unipulse.errors import DomainError, ErrorCode
from unipulse.models import IST, Event, Occurrence, Principal, ScheduleBoundError, ScheduleWindow
from unipulse.repositories import EventRepository
from unipulse.schedule import expand_events
from unipulse.seed import seed_database

GENERATED = datetime(2026, 12, 6, 10, 11, 12, tzinfo=UTC)


def occurrence(
    number: int = 1,
    start: datetime | None = None,
    end: datetime | None = None,
    **changes: object,
) -> Occurrence:
    begins = start or datetime(2030, 1, 7, 9, tzinfo=IST)
    finishes = end or datetime(2030, 1, 7, 10, tzinfo=IST)
    event_id = UUID(int=number)
    return Occurrence.model_validate(
        {
            "event_id": event_id,
            "occurrence_id": Occurrence.id_for(event_id, begins),
            "branch": "CSE_AIML",
            "semester": 3,
            "kind": "class",
            "title": "Synthetic: calendar fixture",
            "description": "",
            "allowed_roles": ["student", "cr", "faculty"],
            "provenance": "synthetic",
            "starts_at": begins,
            "ends_at": finishes,
            **changes,
        }
    )


def parse(payload: bytes) -> tuple[Calendar, list[ParsedEvent]]:
    calendar = Calendar.from_ical(payload)
    assert isinstance(calendar, Calendar)
    assert calendar.errors == []
    events: list[ParsedEvent] = []
    for component in calendar.walk():
        if component is calendar:
            continue
        if isinstance(component, ParsedFreeBusy):
            assert len(calendar.subcomponents) == 1 and component is calendar.subcomponents[0]
            assert component.errors == [] and component.subcomponents == []
            assert set(component.keys()) == {"UID", "DTSTAMP"}
            assert calendar.walk("VEVENT") == []
            continue
        assert isinstance(component, ParsedEvent)
        assert component.errors == [] and component.subcomponents == []
        events.append(component)
    return calendar, events


def decoded_datetime(event: ParsedEvent | ParsedFreeBusy, name: str) -> datetime:
    value: object = event.decoded(name)
    assert isinstance(value, datetime)
    assert value.utcoffset() == timedelta(0)
    return value


def decoded_date(event: ParsedEvent, name: str) -> date:
    value: object = event.decoded(name)
    assert isinstance(value, date) and not isinstance(value, datetime)
    return value


def text(event: ParsedEvent | ParsedFreeBusy, name: str) -> str:
    value: object = event[name]
    assert isinstance(value, str)
    return value


def assert_physical_lines(payload: bytes) -> list[bytes]:
    assert payload.endswith(b"\r\n") and not payload.startswith(b"\xef\xbb\xbf")
    assert b"\r" not in payload.replace(b"\r\n", b"")
    assert b"\n" not in payload.replace(b"\r\n", b"")
    lines = payload.split(b"\r\n")[:-1]
    assert all(0 < len(line) <= 75 for line in lines)
    for line in lines:
        line.decode("utf-8", errors="strict")
    return lines


def test_ist_to_utc_exact_times_uid_and_injected_clock() -> None:
    item = occurrence()
    payload = export_ics([item], GENERATED)
    calendar, events = parse(payload)
    assert len(events) == 1 and str(calendar["VERSION"]) == "2.0"
    assert str(calendar["PRODID"]) == "-//UniPulse//Schedule Export 1//EN"
    event = events[0]
    assert text(event, "UID") == f"urn:uuid:{item.occurrence_id}"
    assert decoded_datetime(event, "DTSTAMP") == GENERATED
    assert decoded_datetime(event, "DTSTART") == datetime(2030, 1, 7, 3, 30, tzinfo=UTC)
    assert decoded_datetime(event, "DTEND") == datetime(2030, 1, 7, 4, 30, tzinfo=UTC)
    assert b"DTSTART:20300107T033000Z\r\n" in payload
    assert "TZID" not in event["DTSTART"].params
    assert_physical_lines(payload)


def test_empty_calendar() -> None:
    payload = export_ics([], GENERATED)
    calendar, events = parse(payload)
    assert events == [] and len(calendar.subcomponents) == 1
    empty = calendar.subcomponents[0]
    assert isinstance(empty, ParsedFreeBusy)
    assert set(empty.keys()) == {"UID", "DTSTAMP"}
    assert text(empty, "UID") == EMPTY_CALENDAR_UID
    assert decoded_datetime(empty, "DTSTAMP") == GENERATED
    assert set(calendar.keys()) == {"VERSION", "PRODID"}
    assert_physical_lines(payload)
    assert payload == export_ics([], GENERATED)


@pytest.mark.parametrize("days", [1, 3])
def test_all_day_exclusive_date_end(days: int) -> None:
    start = date(2028, 2, 28)
    end = start + timedelta(days=days)
    item = occurrence(
        start=datetime.combine(start, time.min, IST),
        end=datetime.combine(end, time.min, IST),
        kind="holiday",
        all_day=True,
        start_date=start,
        end_date=end,
    )
    payload = export_ics([item], GENERATED)
    _, events = parse(payload)
    assert len(events) == 1
    assert decoded_date(events[0], "DTSTART") == start
    assert decoded_date(events[0], "DTEND") == end
    assert events[0]["DTSTART"].params == {"VALUE": "DATE"}
    assert events[0]["DTEND"].params == {"VALUE": "DATE"}
    assert decoded_date(events[0], "DTEND") - decoded_date(events[0], "DTSTART") == timedelta(
        days=days
    )
    assert decoded_datetime(events[0], "DTSTAMP") == GENERATED


def test_overnight_event() -> None:
    item = occurrence(
        start=datetime(2030, 1, 7, 23, tzinfo=IST),
        end=datetime(2030, 1, 8, 2, tzinfo=IST),
        kind="exam",
    )
    _, events = parse(export_ics([item], GENERATED))
    start = decoded_datetime(events[0], "DTSTART")
    end = decoded_datetime(events[0], "DTEND")
    assert start == datetime(2030, 1, 7, 17, 30, tzinfo=UTC)
    assert end == datetime(2030, 1, 7, 20, 30, tzinfo=UTC)
    assert (end - start) == timedelta(hours=3)
    assert end.astimezone(IST).date() == date(2030, 1, 8)


@pytest.mark.parametrize(
    "value",
    [
        "Comma, semicolon; and backslash\\",
        "One\nTwo",
        "One\r\nTwo",
        "One\rTwo",
        "Literal \\n and \\N",
        'Colon: and "quotes"',
        "Tab\ttext",
        "परीक्षा 🚀 Café e\u0301",
    ],
)
def test_text_escaping_parseback(value: str) -> None:
    payload = export_ics([occurrence(title=value, description=value)], GENERATED)
    _, events = parse(payload)
    expected = value.replace("\r\n", "\n").replace("\r", "\n")
    assert len(events) == 1
    assert text(events[0], "SUMMARY") == text(events[0], "DESCRIPTION") == expected
    if "," in value:
        assert b"\\," in payload
    if ";" in value:
        assert b"\\;" in payload
    assert_physical_lines(payload)


def test_crlf_component_and_property_injection_is_plain_text() -> None:
    title = "Class\r\nBEGIN:VEVENT\r\nUID:injected\r\nSUMMARY:injected"
    description = (
        "Text\r\nEND:VEVENT\r\nBEGIN:VALARM\r\nATTACH:https://invalid.example/x\r\nACTION:DISPLAY"
    )
    payload = export_ics([occurrence(title=title, description=description)], GENERATED)
    calendar, events = parse(payload)
    assert len(events) == len(calendar.subcomponents) == 1
    assert text(events[0], "SUMMARY") == title.replace("\r\n", "\n")
    assert text(events[0], "DESCRIPTION") == description.replace("\r\n", "\n")
    assert set(events[0].keys()) == {"UID", "DTSTAMP", "DTSTART", "DTEND", "SUMMARY", "DESCRIPTION"}
    assert payload.split(b"\r\n").count(b"BEGIN:VEVENT") == 1
    assert b"\r\nBEGIN:VALARM\r\n" not in payload


@pytest.mark.parametrize("title", ["क" * 120, "🚀" * 120, "a" * 67, "a" * 68, "a" * 66 + "🚀"])
def test_utf8_octet_folding_boundaries(title: str) -> None:
    description = "परीक्षा🚀" * 60
    payload = export_ics([occurrence(title=title, description=description)], GENERATED)
    lines = assert_physical_lines(payload)
    _, events = parse(payload)
    assert text(events[0], "SUMMARY") == title
    assert text(events[0], "DESCRIPTION") == description
    assert any(line.startswith(b" ") for line in lines)
    if title == "a" * 67:
        assert b"SUMMARY:" + b"a" * 67 in lines
    if title == "a" * 66 + "🚀":
        assert b"SUMMARY:" + b"a" * 66 in lines
        assert (" 🚀").encode() in lines


def test_order_and_duplicates_are_deterministic() -> None:
    later = occurrence(
        3, start=datetime(2030, 1, 7, 11, tzinfo=IST), end=datetime(2030, 1, 7, 12, tzinfo=IST)
    )
    first, second = occurrence(1), occurrence(2)
    items = [later, second, first]
    before = [item.model_dump_json() for item in items]
    payload = export_ics(items, GENERATED)
    assert payload == export_ics([first, second, later, first, later], GENERATED)
    _, events = parse(payload)
    expected = sorted((first, second), key=lambda item: str(item.occurrence_id)) + [later]
    assert [text(event, "UID") for event in events] == [
        f"urn:uuid:{item.occurrence_id}" for item in expected
    ]
    assert [item.model_dump_json() for item in items] == before


def test_uid_stable_when_download_clock_or_text_changes() -> None:
    item = occurrence()
    _, first = parse(export_ics([item], GENERATED))
    _, later = parse(export_ics([item], GENERATED + timedelta(days=1)))
    _, edited = parse(
        export_ics([item.model_copy(update={"title": "Edited title", "version": 2})], GENERATED)
    )
    assert text(first[0], "UID") == text(later[0], "UID") == text(edited[0], "UID")
    assert decoded_datetime(later[0], "DTSTAMP") == GENERATED + timedelta(days=1)
    assert text(edited[0], "SUMMARY") == "Edited title"


def test_same_event_recurring_instances_have_distinct_uids(
    principal: Principal, seed_path: Path
) -> None:
    from unipulse.seed import load_seed

    event = load_seed(seed_path).events[0]
    items = expand_events(
        [event], ScheduleWindow.from_dates(date(2030, 1, 7), date(2030, 1, 15)), principal=principal
    )
    _, events = parse(export_ics(items, GENERATED))
    assert len(events) == 3 and len({text(event, "UID") for event in events}) == 3
    assert [decoded_datetime(event, "DTSTART").astimezone(IST).date() for event in events] == [
        date(2030, 1, 7),
        date(2030, 1, 9),
        date(2030, 1, 14),
    ]
    assert all("RRULE" not in event for event in events)


def test_fixed_property_allowlist() -> None:
    item = occurrence(
        description="<b>Literal TEXT</b> https://invalid.example/no-fetch",
        source_doc_id="private_source_canary",
        source_page=1,
    )
    payload = export_ics([item], GENERATED)
    calendar, events = parse(payload)
    assert set(calendar.keys()) == {"VERSION", "PRODID"}
    assert set(events[0].keys()) == {"UID", "DTSTAMP", "DTSTART", "DTEND", "SUMMARY", "DESCRIPTION"}
    assert text(events[0], "DESCRIPTION") == item.description
    assert not events[0]["DESCRIPTION"].params
    assert b"private_source_canary" not in payload
    assert b"faculty" not in payload and b"source_page" not in payload
    assert "URL" not in events[0] and "ATTACH" not in events[0] and "X-ALT-DESC" not in events[0]


@pytest.mark.parametrize("codepoint", [0, 1, 8, 11, 12, 31, 127, 0xD800])
def test_invalid_text_is_rejected_safely(codepoint: int) -> None:
    with pytest.raises(DomainError) as caught:
        export_ics(
            [occurrence().model_copy(update={"title": f"Bad{chr(codepoint)}text"})], GENERATED
        )
    assert caught.value.code is ErrorCode.VALIDATION and str(caught.value) == "Invalid input."


def test_naive_injected_clock_rejected_even_for_empty() -> None:
    with pytest.raises(DomainError) as caught:
        export_ics([], datetime(2026, 12, 6))
    assert caught.value.code is ErrorCode.VALIDATION


def test_clock_offsets_normalize_and_subseconds_have_explicit_policy() -> None:
    item = occurrence()
    assert export_ics([item], GENERATED) == export_ics([item], GENERATED.astimezone(IST))
    _, events = parse(export_ics([item], GENERATED.replace(microsecond=987654)))
    assert decoded_datetime(events[0], "DTSTAMP") == GENERATED
    subsecond = occurrence(
        start=item.starts_at.replace(microsecond=1), end=item.ends_at.replace(microsecond=2)
    )
    with pytest.raises(DomainError) as caught:
        export_ics([subsecond], GENERATED)
    assert caught.value.code is ErrorCode.VALIDATION


def test_unvalidated_occurrence_copy_rechecked() -> None:
    item = occurrence()
    with pytest.raises(DomainError) as caught:
        export_ics([item.model_copy(update={"ends_at": item.starts_at})], GENERATED)
    assert caught.value.code is ErrorCode.VALIDATION and caught.value.__cause__ is None
    with pytest.raises(DomainError) as caught:
        export_ics([item, item.model_copy(update={"title": "Conflicting copy"})], GENERATED)
    assert caught.value.code is ErrorCode.CONFLICT


def test_export_size_bound() -> None:
    item = occurrence()
    assert len(parse(export_ics([item] * 1000, GENERATED))[1]) == 1
    with pytest.raises(ScheduleBoundError) as caught:
        export_ics([item] * 1001, GENERATED)
    assert caught.value.limit == "occurrences"


def test_exactly_1000_distinct_events_parse_back() -> None:
    items = [occurrence(number) for number in range(1, 1001)]
    payload = export_ics(items, GENERATED)
    _, events = parse(payload)
    assert len(events) == len({text(event, "UID") for event in events}) == 1000
    assert_physical_lines(payload)


def test_equivalent_event_offsets_produce_identical_bytes() -> None:
    item = occurrence()
    equivalent = Occurrence.model_validate(
        item.model_dump()
        | {
            "starts_at": item.starts_at.astimezone(UTC),
            "ends_at": item.ends_at.astimezone(UTC),
        }
    )
    assert export_ics([item], GENERATED) == export_ics([equivalent], GENERATED)


def test_authorized_repository_to_export_pipeline(
    database: Database, principal: Principal, seed_path: Path
) -> None:
    assert seed_database(database, seed_path) == 5
    faculty = Principal.model_validate(principal.model_dump() | {"role": "faculty"})
    repository = EventRepository(database)
    repository.create(
        faculty,
        Event.model_validate(
            {
                "event_id": UUID(int=999),
                "branch": "CSE_AIML",
                "semester": 3,
                "kind": "exam",
                "title": "Restricted faculty canary",
                "provenance": "manual",
                "allowed_roles": ["faculty"],
                "starts_at": "2030-01-07T09:00:00+05:30",
                "ends_at": "2030-01-07T10:00:00+05:30",
            }
        ),
    )
    query = ScheduleWindow.from_dates(date(2030, 1, 7), date(2030, 1, 12))
    authorized = expand_events(repository.list(principal), query, principal=principal)
    payload = export_ics(authorized, GENERATED)
    _, events = parse(payload)
    assert len(authorized) == len(events) == 6
    assert len({text(event, "UID") for event in events}) == 6
    assert b"Restricted faculty canary" not in payload
    assert all(text(event, "SUMMARY").startswith("Synthetic: ") for event in events)
    all_day = [event for event in events if type(event.decoded("DTSTART")) is date]
    assert len(all_day) == 1
    assert decoded_date(all_day[0], "DTSTART") == date(2030, 1, 10)
    assert decoded_date(all_day[0], "DTEND") == date(2030, 1, 11)


@pytest.mark.parametrize(
    "value", [0, True, "2026-12-06T00:00:00Z", datetime(1942, 9, 1, 0, 15, tzinfo=IST)]
)
def test_invalid_clock_types_and_imaginary_clock_are_sanitized(value: datetime) -> None:
    with pytest.raises(DomainError) as caught:
        export_ics([], value)
    assert caught.value.code is ErrorCode.VALIDATION and str(caught.value) == "Invalid input."


def test_historical_fold_event_serializes_exact_utc_interval() -> None:
    start = datetime(1945, 10, 14, 17, 15, tzinfo=UTC)
    end = datetime(1945, 10, 14, 18, 0, tzinfo=UTC)
    _, events = parse(export_ics([occurrence(start=start, end=end)], GENERATED))
    assert decoded_datetime(events[0], "DTSTART") == start
    assert decoded_datetime(events[0], "DTEND") == end
