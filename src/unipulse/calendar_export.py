from collections.abc import Sequence
from datetime import UTC, date, datetime
from typing import Final
from uuid import NAMESPACE_URL, UUID, uuid5

from pydantic import ValidationError

from unipulse.config import EVENT_QUERY_MAX_OCCURRENCES
from unipulse.errors import DomainError, ErrorCode
from unipulse.models import Occurrence, ScheduleBoundError, campus_datetime

EMPTY_CALENDAR_UID: Final = f"urn:uuid:{uuid5(NAMESPACE_URL, 'unipulse:empty-calendar:v1')}"


def _date(value: date) -> str:
    return f"{value.year:04d}{value.month:02d}{value.day:02d}"


def _utc_timestamp(value: datetime, *, clock: bool = False) -> str:
    if not isinstance(value, datetime):
        raise DomainError(ErrorCode.VALIDATION)
    utc = campus_datetime(value).astimezone(UTC)
    if utc.microsecond and not clock:
        raise DomainError(ErrorCode.VALIDATION)
    return f"{_date(utc)}T{utc.hour:02d}{utc.minute:02d}{utc.second:02d}Z"


def _text(value: str) -> str:
    normalized = value.replace("\r\n", "\n").replace("\r", "\n")
    if any((ord(char) < 32 and char not in "\t\n") or ord(char) == 127 for char in normalized):
        raise DomainError(ErrorCode.VALIDATION)
    return (
        normalized.replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\n", "\\n")
    )


def _fold(line: str) -> bytes:
    parts: list[bytes] = []
    current = bytearray()
    for character in line:
        encoded = character.encode("utf-8")
        if len(current) + len(encoded) > 75:
            parts.append(bytes(current))
            current = bytearray(b" ")
        current.extend(encoded)
    parts.append(bytes(current))
    return b"\r\n".join(parts) + b"\r\n"


def export_ics(occurrences: Sequence[Occurrence], generated_at: datetime) -> bytes:
    if len(occurrences) > EVENT_QUERY_MAX_OCCURRENCES:
        raise ScheduleBoundError("occurrences")
    try:
        stamp = _utc_timestamp(generated_at, clock=True)
        unique: dict[UUID, Occurrence] = {}
        for occurrence in occurrences:
            checked = Occurrence.model_validate(occurrence.model_dump())
            prior = unique.get(checked.occurrence_id)
            if prior is not None and prior != checked:
                raise DomainError(ErrorCode.CONFLICT)
            unique[checked.occurrence_id] = checked
        ordered = sorted(
            unique.values(),
            key=lambda item: (item.starts_at.astimezone(UTC), str(item.occurrence_id)),
        )
        lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//UniPulse//Schedule Export 1//EN"]
        if not ordered:
            lines.extend(
                [
                    "BEGIN:VFREEBUSY",
                    f"UID:{EMPTY_CALENDAR_UID}",
                    f"DTSTAMP:{stamp}",
                    "END:VFREEBUSY",
                ]
            )
        for occurrence in ordered:
            lines.extend(
                [
                    "BEGIN:VEVENT",
                    f"UID:urn:uuid:{occurrence.occurrence_id}",
                    f"DTSTAMP:{stamp}",
                ]
            )
            if occurrence.all_day:
                if occurrence.start_date is None or occurrence.end_date is None:
                    raise DomainError(ErrorCode.VALIDATION)
                lines.extend(
                    [
                        f"DTSTART;VALUE=DATE:{_date(occurrence.start_date)}",
                        f"DTEND;VALUE=DATE:{_date(occurrence.end_date)}",
                    ]
                )
            else:
                lines.extend(
                    [
                        f"DTSTART:{_utc_timestamp(occurrence.starts_at)}",
                        f"DTEND:{_utc_timestamp(occurrence.ends_at)}",
                    ]
                )
            lines.append(f"SUMMARY:{_text(occurrence.title)}")
            if occurrence.description:
                lines.append(f"DESCRIPTION:{_text(occurrence.description)}")
            lines.append("END:VEVENT")
        lines.append("END:VCALENDAR")
        return b"".join(_fold(line) for line in lines)
    except (ValidationError, ValueError, OverflowError):
        raise DomainError(ErrorCode.VALIDATION) from None
