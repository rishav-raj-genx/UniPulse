import { describe, expect, it } from 'vitest';
import raw from '../../../tests/fixtures/attendance.json?raw';
import { calculateAttendance, calculateScenario, parseCounts, projectAttendance, targetUnits, validCount } from '../attendance';
import { isAttendanceResult, isRecord } from '../types';
import type { AttendanceResult, AttendanceScenario } from '../types';

interface Golden { id: string; input: AttendanceScenario; expected: AttendanceResult }
const fixture: unknown = JSON.parse(raw);
if (!isRecord(fixture) || !Array.isArray(fixture.cases) || !Array.isArray(fixture.scenario_cases)) throw new Error('Invalid shared fixture');
function golden(value: unknown): Golden {
  if (!isRecord(value) || typeof value.id !== 'string' || !isRecord(value.input) || !isAttendanceResult(value.expected) ||
    !validCount(value.input.classes_held) || !validCount(value.input.classes_attended)) throw new Error('Invalid golden case');
  const input: AttendanceScenario = { classes_held: value.input.classes_held, classes_attended: value.input.classes_attended };
  for (const key of ['min_required_pct', 'future_attended', 'future_missed'] satisfies (keyof AttendanceScenario)[]) {
    if (value.input[key] !== undefined) {
      const number = value.input[key]; if (typeof number !== 'number') throw new Error('Invalid golden number');
      input[key] = number;
    }
  }
  return { id: value.id, input, expected: value.expected };
}
const base = fixture.cases.map(golden);
const scenarios = fixture.scenario_cases.map(golden);

describe('shared attendance goldens', () => {
  it.each(base)('$id: entire expected object matches', ({ input, expected }: Golden) => {
    expect(calculateAttendance(input)).toEqual(expected);
  });
  it.each(scenarios)('$id: entire expected scenario object matches', ({ input, expected }: Golden) => {
    expect(calculateScenario(input)).toEqual(expected);
  });
  it('executes every shared case, rather than a copied subset', () => {
    expect(base).toHaveLength(16); expect(scenarios).toHaveLength(5);
  });
});

describe('exact boundary math', () => {
  it('satisfies independent integer inequalities for all small counts and five targets', () => {
    for (const units of [1000n, 28000n, 33333n, 75000n, 99900n]) {
      for (let held = 1; held <= 60; held++) {
        for (let attended = 0; attended <= held; attended++) {
          const result = calculateAttendance({ classes_held: held, classes_attended: attended, min_required_pct: Number(units) / 1000 });
          const h = BigInt(held); const a = BigInt(attended); const r = BigInt(result.recovery_classes); const s = BigInt(result.safe_absences);
          expect((a + r) * 100000n >= units * (h + r)).toBe(true);
          if (r > 0n) expect((a + r - 1n) * 100000n < units * (h + r - 1n)).toBe(true);
          expect(result.status === 'met').toBe(a * 100000n >= units * h);
          if (result.status === 'met') {
            expect(a * 100000n >= units * (h + s)).toBe(true);
            expect(a * 100000n < units * (h + s + 1n)).toBe(true);
          }
          let required = 0;
          while (BigInt(required) * 100000n < units * h) required++;
          expect(result.margin_classes).toBe(attended - required);
        }
      }
    }
  });
  it.each([NaN, Infinity, -Infinity, -1, .5, 100001, Number.MAX_SAFE_INTEGER])('rejects invalid held count %s', (value: number) => {
    expect(() => calculateAttendance({ classes_held: value, classes_attended: 0 })).toThrow();
  });
  it.each([0, .999, 99.901, 100, NaN, Infinity, 75.0001])('rejects invalid target %s', (value: number) => {
    expect(() => targetUnits(value)).toThrow();
  });
  it('rejects booleans, fractions, attended-over-held and overbound scenarios', () => {
    expect(validCount(true)).toBe(false); expect(validCount('40')).toBe(false);
    expect(() => calculateAttendance({ classes_held: 1, classes_attended: 2 })).toThrow();
    expect(() => calculateScenario({ classes_held: 100000, classes_attended: 75000, future_missed: 1 })).toThrow();
    expect(() => calculateScenario({ classes_held: 1, classes_attended: 0, future_attended: -.5 })).toThrow();
  });
  it.each([['', '0', '75'], ['1.5', '1', '75'], ['10', '-1', '75'], ['true', '0', '75'], ['10', '11', '75'], ['10', '1', '75.0001'], ['100001', '1', '75']])('rejects invalid editor strings', (held: string, attended: string, target: string) => {
    expect(() => parseCounts(held, attended, target)).toThrow();
  });
  it('combines both future totals correctly without mutating the saved input', () => {
    const input = Object.freeze({ classes_held: 40, classes_attended: 30, min_required_pct: 75, future_attended: 2, future_missed: 2 });
    expect(projectAttendance(input)).toEqual({ classes_held: 44, classes_attended: 32, min_required_pct: 75 });
    expect(input.classes_held).toBe(40);
    expect(calculateScenario(input)).toEqual({ current_pct: 72.73, target_pct: 75, status: 'below', recovery_classes: 4, safe_absences: 0, margin_classes: -1, calculation_version: 1 });
  });
  it('retains below status when display percentage rounds to the configured target', () => {
    expect(calculateAttendance({ classes_held: 100000, classes_attended: 74999 })).toMatchObject({ current_pct: 75, status: 'below', recovery_classes: 4 });
  });
});
