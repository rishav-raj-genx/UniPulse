from collections.abc import Callable
from decimal import ROUND_HALF_UP, Decimal, localcontext
from math import ceil, floor
from pathlib import Path
from typing import Literal

import pytest
from pydantic import ValidationError

from unipulse.attendance import (
    CALCULATION_VERSION,
    calculate_attendance,
    calculate_attendance_scenario,
)
from unipulse.errors import DomainError, ErrorCode
from unipulse.models import (
    AttendanceInput,
    AttendanceResult,
    AttendanceScenarioInput,
    StrictModel,
)


class GoldenCase(StrictModel):
    id: str
    input: AttendanceInput
    expected: AttendanceResult


class ScenarioCase(StrictModel):
    id: str
    input: AttendanceScenarioInput
    expected: AttendanceResult


class GoldenFixture(StrictModel):
    calculation_version: Literal[1]
    display_decimal_places: Literal[2]
    cases: list[GoldenCase]
    scenario_cases: list[ScenarioCase]


GOLDENS = GoldenFixture.model_validate_json(
    (Path(__file__).parent / "fixtures" / "attendance.json").read_bytes()
)


@pytest.mark.parametrize("case", GOLDENS.cases, ids=[case.id for case in GOLDENS.cases])
def test_golden(case: GoldenCase) -> None:
    assert AttendanceInput.model_validate_json(case.input.model_dump_json()) == case.input
    actual = calculate_attendance(case.input)
    assert actual.model_dump(mode="json") == case.expected.model_dump(mode="json")
    assert actual.calculation_version == GOLDENS.calculation_version == CALCULATION_VERSION


@pytest.mark.parametrize(
    "case", GOLDENS.scenario_cases, ids=[case.id for case in GOLDENS.scenario_cases]
)
def test_scenario_golden(case: ScenarioCase) -> None:
    before = case.input.model_dump_json()
    assert AttendanceScenarioInput.model_validate_json(before) == case.input
    assert calculate_attendance_scenario(case.input) == case.expected
    assert case.input.model_dump_json() == before


def first_true(predicate: Callable[[int], bool]) -> int:
    if predicate(0):
        return 0
    upper = 1
    while not predicate(upper):
        upper *= 2
    lower = 0
    while lower + 1 < upper:
        middle = (lower + upper) // 2
        if predicate(middle):
            upper = middle
        else:
            lower = middle
    return upper


def integer_oracle(held: int, attended: int, target_units: int) -> tuple[int, int, int]:
    if held == 0:
        return (0, 0, 0)
    recovery = first_true(
        lambda added: (attended + added) * 100000 >= target_units * (held + added)
    )
    absences = (
        first_true(lambda missed: attended * 100000 < target_units * (held + missed)) - 1
        if attended * 100000 >= target_units * held
        else 0
    )
    required = next(count for count in range(held + 1) if count * 100000 >= target_units * held)
    return recovery, absences, attended - required


def assert_threshold_bounds(
    result: AttendanceResult, held: int, attended: int, target_units: int
) -> None:
    recovery = result.recovery_classes
    assert (attended + recovery) * 100000 >= target_units * (held + recovery)
    if recovery > 0:
        assert (attended + recovery - 1) * 100000 < target_units * (held + recovery - 1)
    if attended * 100000 >= target_units * held:
        absences = result.safe_absences
        assert attended * 100000 >= target_units * (held + absences)
        assert attended * 100000 < target_units * (held + absences + 1)
    else:
        assert result.safe_absences == 0


@pytest.mark.parametrize("units", [1000, 28000, 33333, 33334, 50000, 66667, 75000, 99900])
def test_exhaustive_integer_inequality_oracle(units: int) -> None:
    cases = 0
    for held in range(31):
        for attended in range(held + 1):
            result = calculate_attendance(
                AttendanceInput.model_validate(
                    {
                        "classes_held": held,
                        "classes_attended": attended,
                        "min_required_pct": Decimal(units) / 1000,
                    }
                )
            )
            assert (result.recovery_classes, result.safe_absences, result.margin_classes) == (
                integer_oracle(held, attended, units)
            )
            if held:
                assert result.status == ("met" if attended * 100000 >= units * held else "below")
                assert_threshold_bounds(result, held, attended, units)
            else:
                assert result.status == "no_classes" and result.current_pct is None
            cases += 1
    assert cases == 496


@pytest.mark.parametrize("units", [33334, 75000, 99900])
def test_exhaustive_scenario_totals(units: int) -> None:
    cases = 0
    for held in range(11):
        for attended in range(held + 1):
            for future_attended in range(4):
                for future_missed in range(4):
                    scenario = AttendanceScenarioInput.model_validate(
                        {
                            "classes_held": held,
                            "classes_attended": attended,
                            "min_required_pct": Decimal(units) / 1000,
                            "future_attended": future_attended,
                            "future_missed": future_missed,
                        }
                    )
                    result = calculate_attendance_scenario(scenario)
                    total_held = held + future_attended + future_missed
                    total_attended = attended + future_attended
                    assert (
                        result.recovery_classes,
                        result.safe_absences,
                        result.margin_classes,
                    ) == integer_oracle(total_held, total_attended, units)
                    if total_held:
                        assert_threshold_bounds(result, total_held, total_attended, units)
                    cases += 1
    assert cases == 1056


@pytest.mark.parametrize("field", ["classes_held", "classes_attended"])
@pytest.mark.parametrize(
    "value", [-1, 100001, 1.0, 1.5, True, False, "1", None, float("nan"), float("inf")]
)
def test_invalid_counts(field: str, value: object) -> None:
    with pytest.raises(ValidationError):
        AttendanceInput.model_validate({"classes_held": 10, "classes_attended": 5, field: value})


@pytest.mark.parametrize(
    "target",
    [
        0,
        0.999,
        99.901,
        100,
        -75,
        True,
        False,
        "75",
        None,
        float("nan"),
        float("inf"),
        float("-inf"),
        Decimal("NaN"),
        Decimal("sNaN"),
        Decimal("Infinity"),
        Decimal("75.0001"),
        Decimal("75.0000"),
    ],
)
def test_invalid_targets(target: object) -> None:
    with pytest.raises(ValidationError):
        AttendanceInput.model_validate(
            {"classes_held": 40, "classes_attended": 30, "min_required_pct": target}
        )


@pytest.mark.parametrize("target", [1, 75.0, 99.9, Decimal("75.125")])
def test_numeric_target_inputs(target: object) -> None:
    request = AttendanceInput.model_validate(
        {"classes_held": 40, "classes_attended": 30, "min_required_pct": target}
    )
    assert request.min_required_pct == Decimal(str(target))


def test_counts_order_and_closed_request() -> None:
    for fields in (
        {"classes_held": 0, "classes_attended": 1},
        {"classes_held": 40, "classes_attended": 30, "role": "faculty"},
        {"classes_held": 40, "classes_attended": 30, "owner": "other"},
    ):
        with pytest.raises(ValidationError):
            AttendanceInput.model_validate(fields)


@pytest.mark.parametrize("field", ["future_attended", "future_missed"])
@pytest.mark.parametrize(
    "value", [-1, 100001, True, False, 1.0, 1.5, "1", None, float("nan"), float("inf")]
)
def test_invalid_future_counts(field: str, value: object) -> None:
    with pytest.raises(ValidationError):
        AttendanceScenarioInput.model_validate(
            {"classes_held": 40, "classes_attended": 30, field: value}
        )


@pytest.mark.parametrize(
    "held,attended,added,missed",
    [(100000, 100000, 1, 0), (100000, 0, 0, 1), (99999, 0, 1, 1), (0, 0, 100000, 1)],
)
def test_scenario_combined_bound(held: int, attended: int, added: int, missed: int) -> None:
    with pytest.raises(ValidationError):
        AttendanceScenarioInput(
            classes_held=held,
            classes_attended=attended,
            future_attended=added,
            future_missed=missed,
        )


def test_scenario_at_maximum_and_unchanged_scenario() -> None:
    result = calculate_attendance_scenario(
        AttendanceScenarioInput(
            classes_held=99998,
            classes_attended=99997,
            future_attended=1,
            future_missed=1,
            min_required_pct=Decimal("99.9"),
        )
    )
    assert result.status == "met" and result.margin_classes == 98
    unchanged = AttendanceScenarioInput(classes_held=40, classes_attended=29)
    assert calculate_attendance_scenario(unchanged) == calculate_attendance(
        AttendanceInput(classes_held=40, classes_attended=29)
    )


def test_display_rounding_never_decides_status() -> None:
    result = calculate_attendance(AttendanceInput(classes_held=100000, classes_attended=74999))
    assert result.current_pct == result.target_pct == 75.0
    assert result.status == "below" and result.recovery_classes == 4
    assert (
        calculate_attendance(AttendanceInput(classes_held=32, classes_attended=1)).current_pct
        == 3.13
    )


def test_float_threshold_regressions() -> None:
    target = 28.0 / 100
    assert ceil(target * 18 / (1 - target)) == 8
    assert floor(7 / target - 24) == 0
    assert ceil(target * 25) == 8
    assert (
        calculate_attendance(
            AttendanceInput(classes_held=18, classes_attended=0, min_required_pct=Decimal("28"))
        ).recovery_classes
        == 7
    )
    assert (
        calculate_attendance(
            AttendanceInput(classes_held=24, classes_attended=7, min_required_pct=Decimal("28"))
        ).safe_absences
        == 1
    )
    assert (
        calculate_attendance(
            AttendanceInput(classes_held=25, classes_attended=7, min_required_pct=Decimal("28"))
        ).margin_classes
        == 0
    )


def test_decimal_context_cannot_change_decisions_or_display() -> None:
    request = AttendanceInput(
        classes_held=100000, classes_attended=33333, min_required_pct=Decimal("33.333")
    )
    expected = calculate_attendance(request)
    with localcontext() as context:
        context.prec = 2
        assert calculate_attendance(request) == expected


def test_pure_frozen_models_and_no_files(tmp_path: Path) -> None:
    request = AttendanceInput(classes_held=40, classes_attended=29)
    original = request.model_dump_json()
    before = set(tmp_path.iterdir())
    first = calculate_attendance(request)
    assert calculate_attendance(request) == first
    assert request.model_dump_json() == original
    assert set(tmp_path.iterdir()) == before
    with pytest.raises(ValidationError):
        request.classes_attended = 30
    with pytest.raises(ValidationError):
        first.recovery_classes = 0


def test_unvalidated_model_copies_are_rechecked() -> None:
    request = AttendanceInput(classes_held=40, classes_attended=29)
    scenario = AttendanceScenarioInput(classes_held=40, classes_attended=29)
    for invoke in (
        lambda: calculate_attendance(request.model_copy(update={"classes_attended": 41})),
        lambda: calculate_attendance_scenario(
            scenario.model_copy(update={"future_missed": 100000})
        ),
    ):
        with pytest.raises(DomainError) as caught:
            invoke()
        assert caught.value.code is ErrorCode.VALIDATION
        assert str(caught.value) == "Invalid input." and caught.value.__cause__ is None


@pytest.mark.parametrize("version", [True, False, 1.0, "1", Decimal("1")])
def test_calculation_version_is_a_strict_integer(version: object) -> None:
    result = calculate_attendance(AttendanceInput(classes_held=40, classes_attended=30))
    with pytest.raises(ValidationError):
        AttendanceResult.model_validate(result.model_dump() | {"calculation_version": version})


@pytest.mark.parametrize(
    "case",
    GOLDENS.cases + GOLDENS.scenario_cases,
    ids=[case.id for case in GOLDENS.cases + GOLDENS.scenario_cases],
)
def test_golden_fixture_independent_integer_decimal_oracle(case: GoldenCase | ScenarioCase) -> None:
    request = case.input
    held, attended = request.classes_held, request.classes_attended
    if isinstance(request, AttendanceScenarioInput):
        held += request.future_attended + request.future_missed
        attended += request.future_attended
    with localcontext() as context:
        context.prec = 50
        units = int(request.min_required_pct * 1000)
        current = (
            float(
                (Decimal(attended) * 100 / held).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            )
            if held
            else None
        )
    recovery, safe, margin = integer_oracle(held, attended, units)
    oracle = AttendanceResult(
        current_pct=current,
        target_pct=float(request.min_required_pct),
        status="no_classes"
        if held == 0
        else "met"
        if attended * 100000 >= units * held
        else "below",
        recovery_classes=recovery,
        safe_absences=safe,
        margin_classes=margin,
        calculation_version=1,
    )
    assert oracle == case.expected
