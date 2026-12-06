import json
import subprocess
import sys
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from pydantic import ValidationError

from unipulse.db import Database
from unipulse.errors import DomainError
from unipulse.models import AttendanceValues, Event, Principal, ScheduleWindow
from unipulse.repositories import AttendanceRepository, EventRepository, SqlValue
from unipulse.schedule import detect_conflicts, expand_events
from unipulse.seed import load_seed, seed_database, seed_guest_attendance


def test_seed_twice_no_identity_or_attendance(
    database: Database, seed_path: Path, principal: Principal
) -> None:
    assert seed_database(database, seed_path) == 5
    initial = EventRepository(database).list(principal)
    assert seed_database(database, seed_path) == 0
    assert EventRepository(database).list(principal) == initial
    with database.connect() as connection:
        assert connection.execute("SELECT count(*) FROM auth_sessions").fetchone()[0] == 0
        assert connection.execute("SELECT count(*) FROM attendance").fetchone()[0] == 0
        assert connection.execute("SELECT count(*) FROM spans").fetchone()[0] == 0
    manifest = seed_path.parent / "official" / "manifest.json"
    assert json.loads(manifest.read_text()) == []


def test_synthetic_labels_metadata_and_real_clash_intervals(seed_path: Path) -> None:
    data = load_seed(seed_path)
    assert len(data.courses) == 3
    assert all(course.display_name.startswith("Synthetic: ") for course in data.courses)
    assert all(event.title.startswith("Synthetic: ") for event in data.events)
    assert all(
        event.provenance == "synthetic" and event.source_doc_id is None for event in data.events
    )
    exam = data.events[1]
    lab = data.events[2]
    assert exam.kind == "exam" and lab.kind == "lab"
    assert exam.starts_at is not None and exam.ends_at is not None
    assert lab.starts_at is not None and lab.ends_at is not None
    assert max(exam.starts_at, lab.starts_at) < min(exam.ends_at, lab.ends_at)
    holiday = data.events[3]
    holiday_lab = data.events[4]
    assert holiday.start_date is not None and holiday.end_date is not None
    assert holiday_lab.starts_at is not None
    assert (
        holiday.start_date
        <= holiday_lab.starts_at.astimezone(ZoneInfo("Asia/Kolkata")).date()
        < holiday.end_date
    )
    weekly = data.events[0]
    assert weekly.recurrence is not None and weekly.recurrence.weekdays == [0, 2]


def test_seed_preserves_user_event_edits(
    database: Database, seed_path: Path, principal: Principal
) -> None:
    seed_database(database, seed_path)
    cr = Principal.model_validate(principal.model_dump() | {"role": "cr"})
    repository = EventRepository(database)
    saved = repository.list(cr)[0]
    changed = Event.model_validate(
        saved.model_dump() | {"title": "Manual edit to demo", "provenance": "manual"}
    )
    updated = repository.update(cr, changed, expected_version=1)
    assert seed_database(database, seed_path) == 0
    assert repository.get(cr, saved.event_id) == updated


def test_guest_attendance_only_for_principal_and_no_overwrite(
    database: Database, seed_path: Path, principal: Principal
) -> None:
    seed_database(database, seed_path)
    assert seed_guest_attendance(database, principal, seed_path) == 3
    repository = AttendanceRepository(database)
    saved = repository.save(
        principal, "SYNTH_MATH", AttendanceValues(held=40, attended=29), expected_version=1
    )
    assert seed_guest_attendance(database, principal, seed_path) == 0
    assert repository.get(principal, "SYNTH_MATH") == saved
    assert {row.subject for row in repository.list(principal)} == {principal.subject}
    assert [row.course_id for row in repository.list(principal)] == [
        "SYNTH_AI",
        "SYNTH_LAB",
        "SYNTH_MATH",
    ]
    for changes in ({"semester": 4}, {"role": "cr"}):
        wrong = Principal.model_validate(principal.model_dump() | changes)
        with pytest.raises(DomainError):
            seed_guest_attendance(database, wrong, seed_path)


def test_restart_durability_in_another_process(
    database: Database, seed_path: Path, principal: Principal, now: datetime
) -> None:
    seed_database(database, seed_path)
    seed_guest_attendance(database, principal, seed_path)
    AttendanceRepository(database).save(
        principal, "SYNTH_MATH", AttendanceValues(held=8, attended=7), expected_version=1
    )
    program = """
import sys
from datetime import datetime
from pathlib import Path
from unipulse.db import Database
from unipulse.models import Principal
from unipulse.repositories import AttendanceRepository, EventRepository
from unipulse.seed import seed_database, seed_guest_attendance
now = datetime.fromisoformat(sys.argv[4])
database = Database(Path(sys.argv[1]), clock=lambda: now)
database.initialize()
principal = Principal.model_validate_json(sys.argv[3])
assert seed_database(database, Path(sys.argv[2])) == 0
assert seed_guest_attendance(database, principal, Path(sys.argv[2])) == 0
attendance = AttendanceRepository(database).get(principal, 'SYNTH_MATH')
assert attendance is not None and attendance.attended == 7 and attendance.version == 2
assert len(EventRepository(database).list(principal)) == 5
print('restart durability verified')
"""
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            program,
            str(database.path),
            str(seed_path),
            principal.model_dump_json(),
            now.isoformat(),
        ],
        capture_output=True,
        text=True,
        check=False,
        timeout=10,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "restart durability verified"


@pytest.mark.parametrize(
    "field,value", [("semester", 4), ("provenance", "official"), ("attendance", [])]
)
def test_invalid_seed_rejected_without_mutation(
    database: Database, seed_path: Path, tmp_path: Path, field: str, value: object
) -> None:
    seed = load_seed(seed_path)
    altered = seed.model_dump(mode="json") | {field: value}
    invalid = tmp_path / "invalid-seed.json"
    invalid.write_text(json.dumps(altered))
    with pytest.raises(ValidationError):
        seed_database(database, invalid)
    with database.connect() as connection:
        assert connection.execute("SELECT count(*) FROM events").fetchone()[0] == 0


def test_seed_inserts_are_atomic(
    database: Database, seed_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import unipulse.seed as module

    calls = 0
    original = module.event_parameters

    def fail_second(event: Event) -> tuple[SqlValue, ...]:
        nonlocal calls
        calls += 1
        if calls == 2:
            raise RuntimeError("intentional failure")
        return original(event)

    monkeypatch.setattr(module, "event_parameters", fail_second)
    with pytest.raises(RuntimeError):
        seed_database(database, seed_path)
    with database.connect() as connection:
        assert connection.execute("SELECT count(*) FROM events").fetchone()[0] == 0


def test_seed_real_expansion_and_conflicts_preserve_attendance(
    database: Database, seed_path: Path, principal: Principal
) -> None:
    assert seed_database(database, seed_path) == 5
    seed_guest_attendance(database, principal, seed_path)
    attendance = AttendanceRepository(database).list(principal)
    events = EventRepository(database).list(principal)
    query = ScheduleWindow.from_dates(date(2030, 1, 7), date(2030, 1, 12))
    occurrences = expand_events(events, query, principal=principal)
    assert len(occurrences) == 6
    conflicts = detect_conflicts(occurrences)
    assert sorted(conflict.type for conflict in conflicts) == [
        "class_overlap",
        "exam_lab",
        "holiday_overlap",
    ]
    assert expand_events(events, query, principal=principal) == occurrences
    assert AttendanceRepository(database).list(principal) == attendance
    assert seed_database(database, seed_path) == 0
    assert EventRepository(database).list(principal) == events
