import re
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import Annotated, Literal, Self, TypedDict
from uuid import NAMESPACE_URL, UUID, uuid5
from zoneinfo import ZoneInfo

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    SecretStr,
    WithJsonSchema,
    field_serializer,
    field_validator,
    model_validator,
)
from pydantic.json_schema import SkipJsonSchema

from unipulse.config import EVENT_QUERY_MAX_DAYS
from unipulse.errors import DomainError, ErrorCode

Role = Literal["student", "cr", "faculty"]
Branch = Literal["CSE_AIML"]
Semester = Literal[1, 2, 3, 4, 5, 6, 7, 8]
StrictInteger = Annotated[int, Field(strict=True)]
FiniteFloat = Annotated[float, Field(strict=True, allow_inf_nan=False)]
FiniteDecimal = Annotated[Decimal, Field(strict=True, allow_inf_nan=False)]
CourseId = Annotated[str, Field(strict=True, pattern=r"^[A-Z0-9_-]{1,32}$")]


def _strict_semester(value: object) -> object:
    if type(value) is not int:
        raise ValueError("Semester must be an integer.")
    return value


StrictSemester = Annotated[Semester, BeforeValidator(_strict_semester)]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True, validate_assignment=True)


class Principal(StrictModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True, frozen=True)

    subject: UUID
    role: Role
    branch: Branch
    semester: StrictSemester
    jti: UUID
    expires_at: datetime

    @field_validator("expires_at")
    @classmethod
    def utc_expiry(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("Expiry must be timezone-aware.")
        return value.astimezone(UTC)


def _attendance_percentage(value: object) -> Decimal:
    if type(value) not in (int, float, Decimal):
        raise ValueError("Percentage must be a finite number.")
    decimal = value if isinstance(value, Decimal) else Decimal(str(value))
    exponent = decimal.as_tuple().exponent
    if not decimal.is_finite() or not isinstance(exponent, int) or exponent < -3:
        raise ValueError("Percentage must be finite with at most three decimal places.")
    return decimal


AttendancePercentage = Annotated[
    Decimal,
    BeforeValidator(_attendance_percentage),
    Field(ge=Decimal("1.0"), le=Decimal("99.9"), allow_inf_nan=False),
    WithJsonSchema(
        {"type": "number", "minimum": 1.0, "maximum": 99.9, "multipleOf": 0.001}, mode="validation"
    ),
]
AttendanceCount = Annotated[StrictInteger, Field(ge=0, le=100000)]


class AttendanceInput(StrictModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True, frozen=True)

    classes_held: AttendanceCount
    classes_attended: AttendanceCount
    min_required_pct: AttendancePercentage = Field(
        default=Decimal("75.0"), json_schema_extra={"default": 75.0}
    )

    @field_serializer("min_required_pct", when_used="json")
    def json_percentage(self, value: Decimal) -> float:
        return float(value)

    @model_validator(mode="after")
    def valid_attendance(self) -> Self:
        if self.classes_attended > self.classes_held:
            raise ValueError("Attended classes cannot exceed held classes.")
        return self


class AttendanceScenarioInput(AttendanceInput):
    future_attended: AttendanceCount = 0
    future_missed: AttendanceCount = 0

    @model_validator(mode="after")
    def bounded_scenario(self) -> Self:
        if self.classes_held + self.future_attended + self.future_missed > 100000:
            raise ValueError("Projected class total exceeds the supported bound.")
        return self


def _strict_calculation_version(value: object) -> object:
    if type(value) is not int:
        raise ValueError("Calculation version must be an integer.")
    return value


class AttendanceResult(StrictModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True, frozen=True)

    current_pct: Annotated[FiniteFloat, Field(ge=0, le=100)] | None
    target_pct: Annotated[FiniteFloat, Field(ge=1, le=99.9)]
    status: Literal["no_classes", "met", "below"]
    recovery_classes: Annotated[StrictInteger, Field(ge=0)]
    safe_absences: Annotated[StrictInteger, Field(ge=0)]
    margin_classes: StrictInteger
    calculation_version: Annotated[Literal[1], BeforeValidator(_strict_calculation_version)] = 1


class AttendanceValues(StrictModel):
    held: Annotated[StrictInteger, Field(ge=0, le=100000)]
    attended: Annotated[StrictInteger, Field(ge=0, le=100000)]
    target: Annotated[FiniteDecimal, Field(ge=Decimal("1.0"), le=Decimal("99.9"))] = Decimal("75.0")

    @model_validator(mode="after")
    def valid_counts(self) -> Self:
        exponent = self.target.as_tuple().exponent
        if self.attended > self.held or not isinstance(exponent, int) or exponent < -3:
            raise ValueError("Invalid attendance counts or precision.")
        return self


class AttendanceRecord(AttendanceValues):
    subject: UUID
    course_id: CourseId
    version: Annotated[StrictInteger, Field(ge=1)]


class SessionRecord(StrictModel):
    principal: Principal
    issued_at: datetime
    revoked_at: datetime | None = None


def _calendar_date(value: object) -> object:
    if isinstance(value, datetime) or not isinstance(value, (date, str)):
        raise ValueError("Calendar date required.")
    if isinstance(value, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value) is None:
        raise ValueError("ISO calendar date required.")
    return value


CampusDate = Annotated[date, BeforeValidator(_calendar_date)]


def _aware_timestamp(value: object) -> datetime:
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value)
        except ValueError:
            raise ValueError("ISO datetime required.") from None
    if not isinstance(value, datetime):
        raise ValueError("Aware datetime required.")
    try:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("Aware datetime required.")
        restored = value.astimezone(UTC).astimezone(value.tzinfo)
        if restored.replace(tzinfo=None) != value.replace(tzinfo=None):
            raise ValueError("Nonexistent local datetime.")
    except (ValueError, OverflowError):
        raise ValueError("Valid aware datetime required.") from None
    return value


AwareTimestamp = Annotated[datetime, BeforeValidator(_aware_timestamp)]


class WeeklyRecurrence(StrictModel):
    weekdays: Annotated[
        list[Annotated[StrictInteger, Field(ge=0, le=6)]], Field(min_length=1, max_length=7)
    ]
    local_start: time
    local_end: time
    until: CampusDate
    exclusions: Annotated[list[CampusDate], Field(max_length=366)] = []
    timezone: Literal["Asia/Kolkata"] = "Asia/Kolkata"

    @model_validator(mode="after")
    def valid_weekly(self) -> Self:
        if len(set(self.weekdays)) != len(self.weekdays):
            raise ValueError("Duplicate weekdays.")
        if self.local_start.tzinfo is not None or self.local_end.tzinfo is not None:
            raise ValueError("Recurrence times must be local.")
        if self.local_start.fold or self.local_end.fold:
            raise ValueError("Recurrence times use the earlier fold.")
        if self.local_end == self.local_start:
            raise ValueError("Invalid recurrence interval.")
        if len(set(self.exclusions)) != len(self.exclusions):
            raise ValueError("Duplicate exclusion dates.")
        if self.until == date.max and self.local_end < self.local_start:
            raise ValueError("Recurrence end exceeds the supported date range.")
        return self


EventKind = Literal["exam", "lab", "class", "holiday"]
EventProvenance = Literal["synthetic", "manual", "official"]
DocumentId = Annotated[str, Field(strict=True, pattern=r"^[A-Za-z0-9_-]{1,128}$")]


class SourceReference(StrictModel):
    doc_id: DocumentId
    page: Annotated[StrictInteger, Field(ge=1, le=300)]


class EventSourceScope(StrictModel):
    doc_id: DocumentId
    branch: Branch
    semester: StrictSemester
    allowed_roles: Annotated[list[Role], Field(min_length=1, max_length=3)]
    page_count: Annotated[StrictInteger, Field(ge=1, le=300)]
    active: Annotated[bool, Field(strict=True)] = True


class EventMetadata(StrictModel):
    event_id: UUID
    branch: Branch
    semester: StrictSemester
    kind: EventKind
    title: Annotated[str, Field(strict=True, min_length=1, max_length=120)]
    description: Annotated[str, Field(strict=True, max_length=500)] = ""
    allowed_roles: Annotated[list[Role], Field(min_length=1, max_length=3)]
    provenance: EventProvenance
    source_doc_id: DocumentId | None = None
    source_page: Annotated[StrictInteger, Field(ge=1, le=300)] | None = None
    version: Annotated[StrictInteger, Field(ge=1)] = 1

    @field_validator("allowed_roles")
    @classmethod
    def canonical_roles(cls, value: list[Role]) -> list[Role]:
        return sorted(value)

    @model_validator(mode="after")
    def valid_metadata(self) -> Self:
        if len(set(self.allowed_roles)) != len(self.allowed_roles):
            raise ValueError("Duplicate roles.")
        if (self.source_doc_id is None) != (self.source_page is None):
            raise ValueError("Source ID and page must be paired.")
        if self.provenance == "official" and self.source_doc_id is None:
            raise ValueError("Official provenance requires a source.")
        return self


class Event(EventMetadata):
    starts_at: AwareTimestamp | None = None
    ends_at: AwareTimestamp | None = None
    start_date: CampusDate | None = None
    end_date: CampusDate | None = None
    recurrence: WeeklyRecurrence | None = None

    @field_validator("starts_at", "ends_at")
    @classmethod
    def utc_time(cls, value: datetime | None) -> datetime | None:
        if value is not None:
            if value.tzinfo is None or value.utcoffset() is None:
                raise ValueError("Timezone required.")
            try:
                return value.astimezone(UTC)
            except (ValueError, OverflowError):
                raise ValueError("Unsupported datetime boundary.") from None
        return value

    @model_validator(mode="after")
    def valid_interval(self) -> Self:
        timed = self.starts_at is not None and self.ends_at is not None
        all_day = self.start_date is not None and self.end_date is not None
        if timed:
            if self.start_date is not None or self.end_date is not None:
                raise ValueError("Mixed interval types.")
            if self.ends_at is None or self.starts_at is None or self.ends_at <= self.starts_at:
                raise ValueError("Invalid timed interval.")
        elif all_day:
            if (
                self.starts_at is not None
                or self.ends_at is not None
                or self.recurrence is not None
            ):
                raise ValueError("Mixed interval types.")
            if self.end_date is None or self.start_date is None or self.end_date <= self.start_date:
                raise ValueError("Invalid all-day interval.")
        else:
            raise ValueError("Complete interval required.")
        if self.recurrence is not None:
            if self.starts_at is None or self.ends_at is None:
                raise ValueError("Timed recurrence required.")
            local_start = self.starts_at.astimezone(ZoneInfo("Asia/Kolkata"))
            local_end = self.ends_at.astimezone(ZoneInfo("Asia/Kolkata"))
            recurrence = self.recurrence
            if not 0 <= (recurrence.until - local_start.date()).days <= EVENT_QUERY_MAX_DAYS:
                raise ValueError("Recurrence must have a bounded end date.")
            if (
                local_start.weekday() not in recurrence.weekdays
                or local_start.time() != recurrence.local_start
                or local_end.time() != recurrence.local_end
                or (local_end.date() - local_start.date()).days
                != int(recurrence.local_end < recurrence.local_start)
                or any(
                    day < local_start.date() or day > recurrence.until
                    for day in recurrence.exclusions
                )
            ):
                raise ValueError("Recurrence does not match initial interval.")
        return self


IST = ZoneInfo("Asia/Kolkata")


def campus_datetime(value: datetime) -> datetime:
    try:
        return _aware_timestamp(value).astimezone(UTC).astimezone(IST)
    except (ValueError, OverflowError):
        raise ValueError("Unsupported datetime boundary.") from None


class ScheduleBoundError(DomainError):
    status_code = 422

    def __init__(self, limit: Literal["window_days", "events", "occurrences"]) -> None:
        self.limit = limit
        super().__init__(ErrorCode.VALIDATION)


class ScheduleWindow(StrictModel):
    starts_at: AwareTimestamp
    ends_at: AwareTimestamp

    @field_validator("starts_at", "ends_at")
    @classmethod
    def aware_window(cls, value: datetime) -> datetime:
        return campus_datetime(value)

    @model_validator(mode="after")
    def bounded_window(self) -> Self:
        start, end = self.starts_at.astimezone(UTC), self.ends_at.astimezone(UTC)
        if end < start:
            raise ValueError("Window end precedes start.")
        if end - start > timedelta(days=EVENT_QUERY_MAX_DAYS):
            raise ScheduleBoundError("window_days")
        return self

    @classmethod
    def from_dates(cls, start: date, end: date) -> Self:
        if isinstance(start, datetime) or isinstance(end, datetime):
            raise ValueError("Campus dates required.")
        return cls(
            starts_at=datetime.combine(start, time.min, IST),
            ends_at=datetime.combine(end, time.min, IST),
        )


class Occurrence(EventMetadata):
    occurrence_id: UUID
    starts_at: AwareTimestamp
    ends_at: AwareTimestamp
    all_day: Annotated[bool, Field(strict=True)] = False
    start_date: CampusDate | None = None
    end_date: CampusDate | None = None

    @field_validator("starts_at", "ends_at")
    @classmethod
    def aware_occurrence(cls, value: datetime) -> datetime:
        return campus_datetime(value)

    @staticmethod
    def id_for(event_id: UUID, starts_at: datetime) -> UUID:
        try:
            start = campus_datetime(starts_at).astimezone(UTC).isoformat()
        except (ValueError, OverflowError):
            raise ValueError("Unsupported datetime boundary.") from None
        return uuid5(NAMESPACE_URL, f"unipulse:occurrence:v1:{event_id}:{start}")

    @model_validator(mode="after")
    def valid_occurrence(self) -> Self:
        if self.ends_at.astimezone(UTC) <= self.starts_at.astimezone(UTC):
            raise ValueError("Invalid occurrence interval.")
        if self.occurrence_id != self.id_for(self.event_id, self.starts_at):
            raise ValueError("Invalid occurrence identifier.")
        if self.all_day:
            if (
                self.start_date is None
                or self.end_date is None
                or self.end_date <= self.start_date
                or self.starts_at != datetime.combine(self.start_date, time.min, IST)
                or self.ends_at != datetime.combine(self.end_date, time.min, IST)
            ):
                raise ValueError("Invalid all-day occurrence.")
        elif self.start_date is not None or self.end_date is not None:
            raise ValueError("Mixed occurrence interval types.")
        return self


ConflictType = Literal["exam_exam", "exam_lab", "lab_lab", "class_overlap", "holiday_overlap"]


class Conflict(StrictModel):
    conflict_id: UUID
    pair_ids: tuple[UUID, UUID]
    event_ids: tuple[UUID, UUID]
    branch: Branch
    semester: StrictSemester
    starts_at: AwareTimestamp
    ends_at: AwareTimestamp
    type: ConflictType
    severity: Literal["blocking", "warning"]
    provenance: tuple[EventProvenance, EventProvenance]
    source_references: tuple[SourceReference | None, SourceReference | None]

    @field_validator("starts_at", "ends_at")
    @classmethod
    def aware_overlap(cls, value: datetime) -> datetime:
        return campus_datetime(value)

    @model_validator(mode="after")
    def valid_overlap(self) -> Self:
        if (
            self.ends_at.astimezone(UTC) <= self.starts_at.astimezone(UTC)
            or self.pair_ids[0] >= self.pair_ids[1]
        ):
            raise ValueError("Invalid conflict interval or pair.")
        if self.event_ids[0] == self.event_ids[1]:
            raise ValueError("Self-conflict is invalid.")
        return self


SpanKind = Literal["internal", "server", "client"]
SpanAttributeKey = Literal[
    "component",
    "outcome",
    "count",
    "safe_hash",
    "trace_flags",
    "input_tokens",
    "output_tokens",
    "bridge_trace_id",
    "bridge_span_id",
]
SpanAttributes = dict[SpanAttributeKey, str | StrictInteger]
BRIDGE_ID_PATTERN = (
    r"(?:[0-9a-f]{16}|[0-9a-f]{32}|[0-9a-f]{64}|[0-9]{1,20}|"
    r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})"
)


class BridgeCorrelation(StrictModel):
    trace_id: Annotated[str, Field(pattern="^" + BRIDGE_ID_PATTERN + "$")]
    span_id: Annotated[str, Field(pattern="^" + BRIDGE_ID_PATTERN + "$")]


class SpanRecord(StrictModel):
    trace_id: Annotated[str, Field(pattern=r"^[0-9a-f]{32}$")]
    span_id: Annotated[str, Field(pattern=r"^[0-9a-f]{16}$")]
    parent_span_id: Annotated[str, Field(pattern=r"^[0-9a-f]{16}$")] | None = None
    name: Annotated[str, Field(pattern=r"^[A-Za-z0-9_.:-]{1,120}$")]
    kind: SpanKind
    started_at: datetime
    ended_at: datetime
    duration_ms: Annotated[FiniteFloat, Field(ge=0)]
    status: Literal["ok", "error"]
    attributes: SpanAttributes = {}

    @model_validator(mode="after")
    def valid_span(self) -> Self:
        for timestamp in (self.started_at, self.ended_at):
            if timestamp.tzinfo is None or timestamp.utcoffset() is None:
                raise ValueError("Timezone required.")
        if self.ended_at < self.started_at:
            raise ValueError("Invalid span interval.")
        if int(self.trace_id, 16) == 0 or int(self.span_id, 16) == 0:
            raise ValueError("Nonzero trace identifiers required.")
        if self.parent_span_id is not None and (
            int(self.parent_span_id, 16) == 0 or self.parent_span_id == self.span_id
        ):
            raise ValueError("Invalid parent span.")
        for key, value in self.attributes.items():
            if key in {"count", "input_tokens", "output_tokens"}:
                if type(value) is not int or not 0 <= value <= 9223372036854775807:
                    raise ValueError("Count must be a nonnegative integer.")
            elif key == "trace_flags":
                if not isinstance(value, str) or not re.fullmatch(r"0[01]", value):
                    raise ValueError("Invalid trace flags.")
            elif key in {"bridge_trace_id", "bridge_span_id"}:
                if not isinstance(value, str) or not re.fullmatch(BRIDGE_ID_PATTERN, value):
                    raise ValueError("Invalid bridge identifier.")
            elif not isinstance(value, str) or not re.fullmatch(
                r"[0-9a-f]{64}" if key == "safe_hash" else r"[A-Za-z0-9_.:-]{1,120}", value
            ):
                raise ValueError("Unsafe span attribute.")
        return self


StaffRole = Literal["cr", "faculty"]


class StudentTokenRequest(StrictModel):
    branch: Branch
    semester: StrictSemester


class StaffTokenRequest(StudentTokenRequest):
    passcode: SecretStr = Field(min_length=12, max_length=128, repr=False, exclude=True)

    @field_validator("passcode")
    @classmethod
    def utf8_passcode(cls, value: SecretStr) -> SecretStr:
        try:
            value.get_secret_value().encode("utf-8")
        except UnicodeError:
            raise ValueError("Passcode must be valid UTF-8.") from None
        return value


class PublicPrincipal(StrictModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True, frozen=True)

    subject: UUID
    role: Role
    branch: Branch
    semester: StrictSemester
    expires_at: datetime

    @field_validator("expires_at")
    @classmethod
    def utc_expiry(cls, value: datetime) -> datetime:
        return Principal.utc_expiry(value)

    @classmethod
    def from_principal(cls, principal: Principal) -> Self:
        return cls.model_validate(principal.model_dump(exclude={"jti"}))


class PublicPrincipalPayload(TypedDict):
    subject: str
    role: Role
    branch: Branch
    semester: Semester
    expires_at: str


class TokenPayload(TypedDict):
    access_token: str
    token_type: Literal["bearer"]
    expires_in: int
    principal: PublicPrincipalPayload


class TokenResponse(StrictModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True, frozen=True)

    access_token: SecretStr = Field(repr=False, exclude=True)
    token_type: Literal["bearer"] = "bearer"
    expires_in: Annotated[StrictInteger, Field(gt=0)]
    principal: PublicPrincipal

    def to_payload(self) -> TokenPayload:
        return {
            "access_token": self.access_token.get_secret_value(),
            "token_type": self.token_type,
            "expires_in": self.expires_in,
            "principal": {
                "subject": str(self.principal.subject),
                "role": self.principal.role,
                "branch": self.principal.branch,
                "semester": self.principal.semester,
                "expires_at": self.principal.expires_at.isoformat(),
            },
        }


class ApiTokenResponse(StrictModel):
    access_token: Annotated[str, Field(min_length=1, repr=False)]
    token_type: Literal["bearer"] = "bearer"
    expires_in: Annotated[StrictInteger, Field(gt=0)]
    principal: PublicPrincipal


class ApiError(StrictModel):
    code: str
    message: str
    trace_id: Annotated[str, Field(pattern=r"^[0-9a-f]{32}$")]


class ApiErrorResponse(StrictModel):
    error: ApiError


class Liveness(StrictModel):
    status: Literal["ok"] = "ok"


class Readiness(StrictModel):
    status: Literal["ready", "unavailable"]
    database_ready: bool
    local_model_ready: bool


class Capabilities(StrictModel):
    protocols: tuple[Literal["rest-v1"], ...] = ("rest-v1",)
    calculation_version: Literal[1] = 1
    citation_rule_version: Literal[2] = 2
    rag_mode: Literal["extractive", "live"]
    search_backend: Literal["local", "azure"]
    local_model_ready: bool
    remote_ai_enabled: bool
    remote_capability_verified: Literal[False] = False
    cr_login_enabled: bool
    faculty_login_enabled: bool
    degraded_reasons: tuple[str, ...] = ()


class AttendanceUpdate(AttendanceInput):
    expected_version: Annotated[StrictInteger, Field(ge=0, le=9223372036854775806)]


class AttendanceView(AttendanceInput):
    course_id: CourseId
    version: Annotated[StrictInteger, Field(ge=1)]
    calculation: AttendanceResult


class EventCreate(StrictModel):
    kind: EventKind
    title: Annotated[str, Field(strict=True, min_length=1, max_length=120)]
    description: Annotated[str, Field(strict=True, max_length=500)] = ""
    provenance: EventProvenance = "manual"
    source_doc_id: DocumentId | None = None
    source_page: Annotated[StrictInteger, Field(ge=1, le=300)] | None = None
    allowed_roles: Annotated[list[Role], Field(min_length=1, max_length=3)] | None = None
    starts_at: AwareTimestamp | None = None
    ends_at: AwareTimestamp | None = None
    start_date: CampusDate | None = None
    end_date: CampusDate | None = None
    recurrence: WeeklyRecurrence | None = None

    def to_event(self, principal: Principal, event_id: UUID) -> Event:
        values = self.model_dump(exclude={"allowed_roles"})
        return Event.model_validate(
            values
            | {
                "event_id": event_id,
                "branch": principal.branch,
                "semester": principal.semester,
                "allowed_roles": self.allowed_roles
                if self.allowed_roles is not None
                else ["student", "cr", "faculty"],
            }
        )


class EventUpdate(StrictModel):
    expected_version: Annotated[StrictInteger, Field(ge=1, le=9223372036854775806)]
    kind: EventKind | SkipJsonSchema[None] = None
    title: (
        Annotated[str, Field(strict=True, min_length=1, max_length=120)] | SkipJsonSchema[None]
    ) = None
    description: Annotated[str, Field(strict=True, max_length=500)] | SkipJsonSchema[None] = None
    provenance: EventProvenance | SkipJsonSchema[None] = None
    source_doc_id: DocumentId | None = None
    source_page: Annotated[StrictInteger, Field(ge=1, le=300)] | None = None
    allowed_roles: (
        Annotated[list[Role], Field(min_length=1, max_length=3)] | SkipJsonSchema[None]
    ) = None
    starts_at: AwareTimestamp | None = None
    ends_at: AwareTimestamp | None = None
    start_date: CampusDate | None = None
    end_date: CampusDate | None = None
    recurrence: WeeklyRecurrence | None = None

    @model_validator(mode="after")
    def meaningful_patch(self) -> Self:
        if not self.model_fields_set - {"expected_version"}:
            raise ValueError("At least one edit required.")
        for field in ("kind", "title", "description", "provenance", "allowed_roles"):
            if field in self.model_fields_set and getattr(self, field) is None:
                raise ValueError("Field cannot be null.")
        return self


class ChatQuestion(StrictModel):
    question: Annotated[str, Field(strict=True, min_length=1, max_length=500)]

    @field_validator("question", mode="before")
    @classmethod
    def trim_question(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value


class ScheduleQuery(StrictModel):
    from_date: CampusDate = Field(alias="from")
    to_date: CampusDate = Field(alias="to")
    kind: EventKind | None = None

    @model_validator(mode="after")
    def bounded_dates(self) -> Self:
        ScheduleWindow.from_dates(self.from_date, self.to_date)
        return self


def _query_integer(value: object) -> int:
    if type(value) is int:
        return value
    if isinstance(value, str) and re.fullmatch(r"[0-9]{1,19}", value):
        return int(value)
    raise ValueError("Integer required.")


QueryInteger = Annotated[int, BeforeValidator(_query_integer)]


class DeleteEventQuery(StrictModel):
    expected_version: Annotated[QueryInteger, Field(ge=1, le=9223372036854775806)]


class DocumentPage(StrictModel):
    doc_id: str
    page: Annotated[StrictInteger, Field(ge=1, le=300)]
    document_version: Annotated[StrictInteger, Field(ge=1)]
    title: str
    text: str
    provenance: EventProvenance
    source_url: str | None
    pdf_endpoint: str
