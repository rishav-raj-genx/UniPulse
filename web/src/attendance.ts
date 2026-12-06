import type { AttendanceInput, AttendanceResult, AttendanceScenario } from './types.ts';

const SCALE = 100000n;

export function validCount(value: unknown): value is number {
  return typeof value === 'number' && Number.isSafeInteger(value) && value >= 0 && value <= 100000;
}

export function targetUnits(value: number): bigint {
  if (!Number.isFinite(value) || value < 1 || value > 99.9 || !/^\d+(?:\.\d{1,3})?$/.test(String(value))) {
    throw new Error('Configured target must be 1–99.9%, with at most three decimal places.');
  }
  const [whole = '', fraction = ''] = String(value).split('.');
  return BigInt(whole) * 1000n + BigInt(fraction.padEnd(3, '0'));
}

function ceilPositive(numerator: bigint, denominator: bigint): bigint {
  return numerator <= 0n ? 0n : (numerator + denominator - 1n) / denominator;
}

export function calculateAttendance(input: AttendanceInput): AttendanceResult {
  const { classes_held: held, classes_attended: attended, min_required_pct: percentage = 75 } = input;
  if (!validCount(held) || !validCount(attended) || attended > held) {
    throw new Error('Use whole counts from 0–100000; attended cannot exceed held.');
  }
  const target = targetUnits(percentage);
  if (held === 0) return {
    current_pct: null, target_pct: percentage, status: 'no_classes', recovery_classes: 0,
    safe_absences: 0, margin_classes: 0, calculation_version: 1,
  };
  const h = BigInt(held);
  const a = BigInt(attended);
  const deficit = target * h - a * SCALE;
  const absences = a * SCALE / target - h;
  return {
    current_pct: Number((a * 20000n + h) / (2n * h)) / 100,
    target_pct: percentage,
    status: deficit <= 0n ? 'met' : 'below',
    recovery_classes: Number(ceilPositive(deficit, SCALE - target)),
    safe_absences: Number(absences > 0n ? absences : 0n),
    margin_classes: Number(a - ceilPositive(target * h, SCALE)),
    calculation_version: 1,
  };
}

export function projectAttendance(input: AttendanceScenario): AttendanceInput {
  calculateAttendance(input);
  const attended = input.future_attended ?? 0;
  const missed = input.future_missed ?? 0;
  if (!validCount(attended) || !validCount(missed) || input.classes_held + attended + missed > 100000) {
    throw new Error('Projected counts must be whole numbers and total at most 100000 classes.');
  }
  return {
    classes_held: input.classes_held + attended + missed,
    classes_attended: input.classes_attended + attended,
    min_required_pct: input.min_required_pct ?? 75,
  };
}

export function calculateScenario(input: AttendanceScenario): AttendanceResult {
  return calculateAttendance(projectAttendance(input));
}

export function sameCalculation(first: AttendanceResult, second: AttendanceResult): boolean {
  return first.current_pct === second.current_pct && first.target_pct === second.target_pct &&
    first.status === second.status && first.recovery_classes === second.recovery_classes &&
    first.safe_absences === second.safe_absences && first.margin_classes === second.margin_classes;
}

export function parseCounts(held: string, attended: string, target: string): AttendanceInput {
  if (!/^\d+$/.test(held) || !/^\d+$/.test(attended) || !/^\d+(?:\.\d{1,3})?$/.test(target)) {
    throw new Error('Enter whole counts and a configured target with at most three decimal places.');
  }
  const input: AttendanceInput = {
    classes_held: Number(held), classes_attended: Number(attended), min_required_pct: Number(target),
  };
  calculateAttendance(input);
  return input;
}
