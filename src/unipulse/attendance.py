from fractions import Fraction
from math import ceil, floor
from typing import Final

from pydantic import ValidationError

from unipulse.errors import DomainError, ErrorCode
from unipulse.models import AttendanceInput, AttendanceResult, AttendanceScenarioInput

CALCULATION_VERSION: Final = 1


def calculate_attendance(values: AttendanceInput) -> AttendanceResult:
    try:
        checked = AttendanceInput.model_validate(values.model_dump())
    except ValidationError:
        raise DomainError(ErrorCode.VALIDATION) from None
    held = checked.classes_held
    attended = checked.classes_attended
    target = Fraction(checked.min_required_pct) / 100
    if held == 0:
        return AttendanceResult(
            current_pct=None,
            target_pct=float(checked.min_required_pct),
            status="no_classes",
            recovery_classes=0,
            safe_absences=0,
            margin_classes=0,
            calculation_version=CALCULATION_VERSION,
        )
    return AttendanceResult(
        current_pct=floor(Fraction(attended * 10000, held) + Fraction(1, 2)) / 100,
        target_pct=float(checked.min_required_pct),
        status="met" if attended >= target * held else "below",
        recovery_classes=max(0, ceil((target * held - attended) / (1 - target))),
        safe_absences=max(0, floor(Fraction(attended) / target - held)),
        margin_classes=attended - ceil(target * held),
        calculation_version=CALCULATION_VERSION,
    )


def calculate_attendance_scenario(values: AttendanceScenarioInput) -> AttendanceResult:
    try:
        checked = AttendanceScenarioInput.model_validate(values.model_dump())
    except ValidationError:
        raise DomainError(ErrorCode.VALIDATION) from None
    return calculate_attendance(
        AttendanceInput(
            classes_held=checked.classes_held + checked.future_attended + checked.future_missed,
            classes_attended=checked.classes_attended + checked.future_attended,
            min_required_pct=checked.min_required_pct,
        )
    )
