from pathlib import Path
from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from unipulse.db import Database, transaction
from unipulse.errors import DomainError, ErrorCode
from unipulse.models import Branch, CourseId, Event, Principal, StrictModel, StrictSemester
from unipulse.repositories import INSERT_EVENT, AttendanceRepository, event_parameters


def packaged_data(name: Literal["seed.json", "models.lock.json"]) -> Path:
    packaged = Path(__file__).resolve().parent / "_data" / name
    return packaged if packaged.is_file() else Path(__file__).resolve().parents[2] / "data" / name


class CourseMetadata(StrictModel):
    course_id: CourseId
    display_name: Annotated[str, Field(min_length=1, max_length=120)]
    provenance: Literal["synthetic"]


class SeedData(StrictModel):
    institution: Literal["MSOT-HIET"]
    university: Literal["AKTU"]
    branch: Branch
    semester: StrictSemester
    provenance: Literal["synthetic"]
    courses: Annotated[list[CourseMetadata], Field(min_length=1, max_length=20)]
    events: Annotated[list[Event], Field(min_length=1, max_length=40)]

    @model_validator(mode="after")
    def synthetic_only(self) -> Self:
        if self.semester != 3:
            raise ValueError("Initial synthetic cohort must be semester 3.")
        if len({course.course_id for course in self.courses}) != len(self.courses):
            raise ValueError("Duplicate course IDs.")
        if len({event.event_id for event in self.events}) != len(self.events):
            raise ValueError("Duplicate event IDs.")
        for course in self.courses:
            if not course.display_name.startswith("Synthetic: "):
                raise ValueError("Synthetic label required.")
        for event in self.events:
            if (
                event.provenance != "synthetic"
                or event.branch != self.branch
                or event.semester != self.semester
                or event.version != 1
                or event.source_doc_id is not None
                or not event.title.startswith("Synthetic: ")
            ):
                raise ValueError("Synthetic seed events required.")
        return self


def load_seed(path: Path) -> SeedData:
    return SeedData.model_validate_json(path.read_bytes())


def seed_database(database: Database, path: Path) -> int:
    seed = load_seed(path)
    with database.connect() as connection, transaction(connection):
        inserted = 0
        for event in seed.events:
            cursor = connection.execute(
                INSERT_EVENT + " ON CONFLICT(event_id) DO NOTHING", event_parameters(event)
            )
            inserted += cursor.rowcount
        return inserted


def seed_guest_attendance(database: Database, principal: Principal, path: Path) -> int:
    seed = load_seed(path)
    if (
        principal.role != "student"
        or principal.branch != seed.branch
        or principal.semester != seed.semester
    ):
        raise DomainError(ErrorCode.FORBIDDEN)
    return AttendanceRepository(database).ensure_courses(
        principal, [course.course_id for course in seed.courses]
    )
