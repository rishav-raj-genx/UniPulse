import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type { ReactNode, SubmitEvent } from 'react';
import { ApiError } from '../api';
import type { DashboardSession } from '../api';
import { calculateAttendance, calculateScenario, parseCounts, projectAttendance, sameCalculation } from '../attendance';
import { isCourseId } from '../types';
import type { AttendanceInput, AttendanceResult, AttendanceView, RemoteState } from '../types';
import { AttendanceRadar } from './AttendanceRadar';
import { StatusPanel } from './StatusPanel';

interface AttendanceSimulatorProps { session: DashboardSession; onUnauthorized: () => Promise<void> }
interface Draft { course: string; held: string; attended: string; target: string; version: number }
type Preview = { valid: true; input: AttendanceInput; result: AttendanceResult } | { valid: false; message: string };
interface StaleDraft { draft: Draft; latestVersion: number | null }
const emptyDraft: Draft = { course: '', held: '0', attended: '0', target: '75', version: 0 };

export function AttendanceSimulator({ session, onUnauthorized }: AttendanceSimulatorProps): ReactNode {
  const [records, setRecords] = useState<RemoteState<AttendanceView[]>>({ status: 'loading' });
  const [draft, setDraft] = useState<Draft>(emptyDraft);
  const [futureAttended, setFutureAttended] = useState(0);
  const [futureMissed, setFutureMissed] = useState(0);
  const [saving, setSaving] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [stale, setStale] = useState<StaleDraft | null>(null);
  const [verification, setVerification] = useState('Waiting to check the scenario.');
  const loadController = useRef<AbortController | null>(null);
  const saveController = useRef<AbortController | null>(null);
  const sequence = useRef(0);

  const report = useCallback((failure: unknown): string => {
    if (failure instanceof ApiError && failure.status === 401) void onUnauthorized();
    return failure instanceof ApiError ? failure.message : 'The attendance request could not be completed.';
  }, [onUnauthorized]);

  const reload = useCallback(async (): Promise<AttendanceView[] | null> => {
    loadController.current?.abort();
    const controller = new AbortController();
    loadController.current = controller;
    setRecords({ status: 'loading' });
    try {
      const data = await session.attendance(controller.signal);
      if (controller.signal.aborted || session.signal.aborted) return null;
      setRecords({ status: 'ready', data });
      return data;
    } catch (failure: unknown) {
      if (!controller.signal.aborted && !session.signal.aborted) setRecords({ status: 'error', message: report(failure) });
      return null;
    }
  }, [session, report]);

  useEffect(() => {
    void reload();
    return () => { loadController.current?.abort(); saveController.current?.abort(); };
  }, [reload]);

  const preview = useMemo<Preview>(() => {
    try {
      const base = parseCounts(draft.held, draft.attended, draft.target);
      const scenario = { ...base, future_attended: futureAttended, future_missed: futureMissed };
      return { valid: true, input: projectAttendance(scenario), result: calculateScenario(scenario) };
    } catch (failure: unknown) {
      return { valid: false, message: failure instanceof Error ? failure.message : 'Invalid scenario.' };
    }
  }, [draft.held, draft.attended, draft.target, futureAttended, futureMissed]);

  useEffect(() => {
    const request = ++sequence.current;
    const controller = new AbortController();
    if (!preview.valid) { setVerification('Correct the counts before server validation.'); return () => { controller.abort(); }; }
    setVerification('Waiting to check the scenario.');
    const timer = window.setTimeout(() => {
      setVerification('Checking scenario with the server…');
      const verify = async (): Promise<void> => {
        try {
          const result = await session.calculate(preview.input, controller.signal);
          if (request !== sequence.current || controller.signal.aborted || session.signal.aborted) return;
          setVerification(sameCalculation(preview.result, result) ? 'Scenario matches the server.' : 'Server discrepancy: the server calculation differs. Do not rely on this preview; reload your counts.');
        } catch (failure: unknown) {
          if (request === sequence.current && !controller.signal.aborted && !session.signal.aborted) setVerification(report(failure));
        }
      };
      void verify();
    }, 250);
    return () => { window.clearTimeout(timer); controller.abort(); };
  }, [preview, session, report]);

  const edit = (record: AttendanceView): void => {
    setDraft({ course: record.course_id, held: String(record.classes_held), attended: String(record.classes_attended), target: String(record.min_required_pct), version: record.version });
    setFutureAttended(0); setFutureMissed(0); setStale(null); setNotice(null); setError(null);
  };

  const save = (event: SubmitEvent<HTMLFormElement>): void => {
    event.preventDefault();
    setError(null); setNotice(null);
    if (records.status !== 'ready') { setError('Load saved counts before saving.'); return; }
    let input: AttendanceInput;
    try {
      if (!isCourseId(draft.course)) throw new Error('Course ID must use 1–32 uppercase letters, digits, underscores or hyphens.');
      input = parseCounts(draft.held, draft.attended, draft.target);
    } catch (failure: unknown) {
      setError(failure instanceof Error ? failure.message : 'Invalid counts.'); return;
    }
    saveController.current?.abort();
    const controller = new AbortController(); saveController.current = controller;
    setSaving(true);
    const persist = async (): Promise<void> => {
      try {
        const saved = await session.save(draft.course, { ...input, expected_version: draft.version }, controller.signal);
        if (controller.signal.aborted || session.signal.aborted) return;
        if (saved.course_id !== draft.course || saved.classes_held !== input.classes_held || saved.classes_attended !== input.classes_attended || saved.min_required_pct !== input.min_required_pct || !sameCalculation(saved.calculation, calculateAttendance(input))) {
          setError('The server returned different saved counts or calculations. Reload before making another edit.'); return;
        }
        setRecords((previous) => ({ status: 'ready', data: [...(previous.status === 'ready' ? previous.data.filter((row) => row.course_id !== saved.course_id) : []), saved].sort((a, b) => a.course_id.localeCompare(b.course_id)) }));
        setDraft((previous) => ({ ...previous, version: saved.version }));
        setNotice(`Saved ${saved.course_id}, version ${String(saved.version)}. Only the entered counts were saved.`); setStale(null);
      } catch (failure: unknown) {
        if (controller.signal.aborted || session.signal.aborted) return;
        if (failure instanceof ApiError && failure.status === 409) setStale({ draft: { ...draft }, latestVersion: null });
        setError(report(failure));
      } finally { if (!controller.signal.aborted && !session.signal.aborted) setSaving(false); }
    };
    void persist();
  };

  const reloadStale = async (): Promise<void> => {
    if (!stale) return;
    const previous = stale;
    const rows = await reload();
    if (rows && !session.signal.aborted) setStale((current) => current === previous ? { draft: previous.draft, latestVersion: rows.find((row) => row.course_id === previous.draft.course)?.version ?? 0 } : current);
  };

  return <section className="surface dashboard-card" aria-labelledby="attendance-title">
    <div className="section-heading"><div><p className="section-label">YOUR COUNTS</p><h2 id="attendance-title">Attendance, with context.</h2></div>
      <button type="button" className="text-button" disabled={saving || records.status === 'loading'} onClick={() => { void reload(); }}>Reload saved counts</button></div>
    <p className="muted">75% is a configured starting target, not a statement of university policy. Counts are entered by you; nothing is silently seeded or saved.</p>
    {records.status === 'loading' ? <StatusPanel kind="loading" title="Loading your saved attendance…" />
      : records.status === 'error' ? <StatusPanel kind="error" title={records.message} action={{ label: 'Retry attendance', onClick: () => { void reload(); } }} />
        : records.status === 'ready' && (records.data.length === 0 ? <StatusPanel kind="empty" title="No saved courses yet.">Add your first course below.</StatusPanel>
          : <AttendanceRadar records={records.data} onEdit={edit} busy={saving} />)}
    <form className="counts-form" onSubmit={save} noValidate>
      <h3>{draft.version > 0 ? `Edit ${draft.course}` : 'Add a course'}</h3>
      <div className="form-grid"><label>Course ID<input aria-label="Course ID" value={draft.course} disabled={saving || draft.version > 0 || stale !== null} maxLength={32} onChange={(event) => { setDraft({ ...draft, course: event.target.value }); }} /></label>
        <label>Classes held<input aria-label="Classes held" inputMode="numeric" value={draft.held} disabled={saving || stale !== null} onChange={(event) => { setDraft({ ...draft, held: event.target.value }); }} /></label>
        <label>Classes attended<input aria-label="Classes attended" inputMode="numeric" value={draft.attended} disabled={saving || stale !== null} onChange={(event) => { setDraft({ ...draft, attended: event.target.value }); }} /></label>
        <label>Configured target (%)<input aria-label="Configured target (%)" inputMode="decimal" value={draft.target} disabled={saving || stale !== null} onChange={(event) => { setDraft({ ...draft, target: event.target.value }); }} /></label></div>
      <div className="action-row"><button type="submit" className="primary-button" disabled={saving || stale !== null || records.status !== 'ready'}>{saving ? 'Saving counts…' : 'Save entered counts'}</button>
        <button type="button" className="text-button" disabled={saving} onClick={() => { setDraft(emptyDraft); setFutureAttended(0); setFutureMissed(0); setStale(null); setError(null); setNotice(null); }}>Start another course</button></div>
    </form>
    {error && <StatusPanel kind="error" title={error} />}
    {stale && <div className="stale-state"><p>Your draft is preserved. Reload the latest version, then explicitly reapply and review your edits.</p>
      <button type="button" className="text-button" onClick={() => { void reloadStale(); }} disabled={records.status === 'loading'}>Reload latest counts</button>
      {stale.latestVersion !== null && <button type="button" className="text-button" onClick={() => {
        setDraft({ ...stale.draft, version: stale.latestVersion ?? 0 }); setStale(null); setError(null); setNotice('Draft reapplied to the latest version. Review it and press Save entered counts.');
      }}>Reapply my edits</button>}</div>}
    {notice && <StatusPanel kind="info" title={notice} />}
    <div className="scenario"><h3>What if your next classes change?</h3><p className="field-note">Hypothetical, using the counts currently in the editor. Moving a slider never saves attendance.</p>
      <label htmlFor="future-attended">Future attended: <span>{futureAttended}</span></label><input id="future-attended" type="range" min="0" max="100" step="1" value={futureAttended} onChange={(event) => { setFutureAttended(Number(event.target.value)); }} />
      <label htmlFor="future-missed">Future missed: <span>{futureMissed}</span></label><input id="future-missed" type="range" min="0" max="100" step="1" value={futureMissed} onChange={(event) => { setFutureMissed(Number(event.target.value)); }} />
      {preview.valid ? <dl className="scenario-result" aria-live="polite" aria-label="Hypothetical results"><div><dt>Projected attendance</dt><dd>{preview.result.current_pct === null ? 'No classes' : `${String(preview.result.current_pct)}%`}</dd></div>
        <div><dt>Recovery classes</dt><dd>{preview.result.recovery_classes}</dd></div><div><dt>Safe absences</dt><dd>{preview.result.safe_absences}</dd></div><div><dt>Margin classes</dt><dd>{preview.result.margin_classes}</dd></div></dl>
        : <StatusPanel kind="error" title={preview.message} />}
      <p role="status" className="field-note">{verification}</p>
      <p className="field-note">This is arithmetic against your configured target, not an eligibility, cancellation or policy decision.</p>
    </div>
  </section>;
}
