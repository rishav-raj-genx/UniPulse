from collections.abc import Iterator, Sequence
from datetime import UTC, date, datetime, time, timedelta
from uuid import NAMESPACE_URL, UUID, uuid5

from pydantic import ValidationError

from unipulse.config import EVENT_QUERY_MAX_OCCURRENCES
from unipulse.errors import DomainError, ErrorCode
from unipulse.models import (
    IST,
    Conflict,
    ConflictType,
    Event,
    Occurrence,
    Principal,
    ScheduleBoundError,
    ScheduleWindow,
    SourceReference,
    campus_datetime,
)


def _intervals(event: Event, window: ScheduleWindow) -> Iterator[tuple[datetime, datetime]]:
    if event.start_date is not None and event.end_date is not None:
        yield (
            campus_datetime(datetime.combine(event.start_date, time.min, IST)),
            campus_datetime(datetime.combine(event.end_date, time.min, IST)),
        )
    elif event.starts_at is not None and event.ends_at is not None:
        recurrence = event.recurrence
        if recurrence is None:
            yield event.starts_at.astimezone(IST), event.ends_at.astimezone(IST)
            return
        first = event.starts_at.astimezone(IST).date()
        overnight = recurrence.local_end < recurrence.local_start
        lower = max(first.toordinal(), window.starts_at.date().toordinal() - int(overnight))
        upper = min(recurrence.until.toordinal(), window.ends_at.date().toordinal())
        excluded = set(recurrence.exclusions)
        for ordinal in range(lower, upper + 1):
            day = date.fromordinal(ordinal)
            if day.weekday() in recurrence.weekdays and day not in excluded:
                end_day = day + timedelta(days=int(overnight))
                yield (
                    campus_datetime(datetime.combine(day, recurrence.local_start, IST)),
                    campus_datetime(datetime.combine(end_day, recurrence.local_end, IST)),
                )


def expand_events(
    events: Sequence[Event], window: ScheduleWindow, *, principal: Principal
) -> list[Occurrence]:
    try:
        checked_window = ScheduleWindow.model_validate(window.model_dump())
        window_start = checked_window.starts_at.astimezone(UTC)
        window_end = checked_window.ends_at.astimezone(UTC)
        checked_principal = Principal.model_validate(principal.model_dump())
        if len(events) > EVENT_QUERY_MAX_OCCURRENCES:
            raise ScheduleBoundError("events")
        if window_start == window_end:
            return []
        unique: dict[UUID, Event] = {}
        for event in events:
            if (
                event.branch != checked_principal.branch
                or event.semester != checked_principal.semester
                or checked_principal.role not in event.allowed_roles
            ):
                continue
            checked = Event.model_validate(event.model_dump())
            prior = unique.get(checked.event_id)
            if prior is not None and prior != checked:
                raise DomainError(ErrorCode.CONFLICT)
            unique[checked.event_id] = checked
        result: list[Occurrence] = []
        for event in unique.values():
            for start, end in _intervals(event, checked_window):
                if start.astimezone(UTC) >= window_end or end.astimezone(UTC) <= window_start:
                    continue
                if len(result) >= EVENT_QUERY_MAX_OCCURRENCES:
                    raise ScheduleBoundError("occurrences")
                metadata = event.model_dump(
                    exclude={
                        "starts_at",
                        "ends_at",
                        "start_date",
                        "end_date",
                        "recurrence",
                    }
                )
                result.append(
                    Occurrence.model_validate(
                        metadata
                        | {
                            "occurrence_id": Occurrence.id_for(event.event_id, start),
                            "starts_at": start,
                            "ends_at": end,
                            "all_day": event.start_date is not None,
                            "start_date": event.start_date,
                            "end_date": event.end_date,
                        }
                    )
                )
        return sorted(
            result, key=lambda item: (item.starts_at.astimezone(UTC), str(item.occurrence_id))
        )
    except (ValidationError, ValueError, OverflowError):
        raise DomainError(ErrorCode.VALIDATION) from None


def _conflict_type(left: Occurrence, right: Occurrence) -> ConflictType | None:
    kinds = {left.kind, right.kind}
    if kinds == {"holiday"}:
        return None
    if "holiday" in kinds:
        return "holiday_overlap"
    if "class" in kinds:
        return "class_overlap"
    if kinds == {"exam", "lab"}:
        return "exam_lab"
    return "exam_exam" if "exam" in kinds else "lab_lab"


def _source(occurrence: Occurrence) -> SourceReference | None:
    if occurrence.source_doc_id is None or occurrence.source_page is None:
        return None
    return SourceReference(doc_id=occurrence.source_doc_id, page=occurrence.source_page)


def detect_conflicts(occurrences: Sequence[Occurrence]) -> list[Conflict]:
    if len(occurrences) > EVENT_QUERY_MAX_OCCURRENCES:
        raise ScheduleBoundError("occurrences")
    unique: dict[UUID, Occurrence] = {}
    try:
        for occurrence in occurrences:
            checked = Occurrence.model_validate(occurrence.model_dump())
            prior = unique.get(checked.occurrence_id)
            if prior is not None and prior != checked:
                raise DomainError(ErrorCode.CONFLICT)
            unique[checked.occurrence_id] = checked
    except ValidationError:
        raise DomainError(ErrorCode.VALIDATION) from None
    ordered = sorted(
        unique.values(), key=lambda item: (item.starts_at.astimezone(UTC), str(item.occurrence_id))
    )
    result: list[Conflict] = []
    for index, left in enumerate(ordered):
        left_start, left_end = left.starts_at.astimezone(UTC), left.ends_at.astimezone(UTC)
        for right in ordered[index + 1 :]:
            right_start, right_end = right.starts_at.astimezone(UTC), right.ends_at.astimezone(UTC)
            if right_start >= left_end:
                break
            if left.event_id == right.event_id or (left.branch, left.semester) != (
                right.branch,
                right.semester,
            ):
                continue
            kind = _conflict_type(left, right)
            if kind is None:
                continue
            first, second = sorted((left, right), key=lambda item: str(item.occurrence_id))
            result.append(
                Conflict(
                    conflict_id=uuid5(
                        NAMESPACE_URL,
                        f"unipulse:conflict:v1:{first.occurrence_id}:{second.occurrence_id}",
                    ),
                    pair_ids=(first.occurrence_id, second.occurrence_id),
                    event_ids=(first.event_id, second.event_id),
                    branch=left.branch,
                    semester=left.semester,
                    starts_at=max(left_start, right_start),
                    ends_at=min(left_end, right_end),
                    type=kind,
                    severity="blocking" if "exam" in (left.kind, right.kind) else "warning",
                    provenance=(first.provenance, second.provenance),
                    source_references=(_source(first), _source(second)),
                )
            )
    return sorted(
        result,
        key=lambda item: (
            item.starts_at.astimezone(UTC),
            str(item.pair_ids[0]),
            str(item.pair_ids[1]),
        ),
    )
