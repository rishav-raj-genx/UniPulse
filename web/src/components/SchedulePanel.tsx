import { useCallback, useEffect, useRef, useState } from 'react';
import type { ReactNode, SubmitEvent } from 'react';
import { ApiError, scheduleQuery } from '../api';
import type { DashboardSession } from '../api';
import { isDate, isEventKind, isTimestamp } from '../types';
import type { Conflict, EventCreate, Occurrence, PublicPrincipal, RemoteState, ScheduleWindow } from '../types';
import { campusTime, ConflictBanner } from './ConflictBanner';
import { StatusPanel } from './StatusPanel';

interface SchedulePanelProps { session: DashboardSession; principal: PublicPrincipal; onUnauthorized: () => Promise<void> }
interface Snapshot { occurrences: Occurrence[]; conflicts: Conflict[] }
interface EventControlsProps { event: Occurrence; session: DashboardSession; onCommit: (message: string) => void; onFailure: (failure: unknown) => string }

function nextDate(date: string, days: number): string {
  return new Date(Date.parse(date) + days * 86400000).toISOString().slice(0, 10);
}
function initialWindow(): ScheduleWindow {
  const from = new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Kolkata', year: 'numeric', month: '2-digit', day: '2-digit' }).format(new Date());
  return { from, to: nextDate(from, 7) };
}

function EventControls({ event, session, onCommit, onFailure }: EventControlsProps): ReactNode {
  const [title, setTitle] = useState(event.title);
  const [confirm, setConfirm] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const controller = useRef<AbortController | null>(null);
  useEffect(() => () => { controller.current?.abort(); }, []);
  const mutate = async (remove: boolean): Promise<void> => {
    if (!remove && (Array.from(title).length < 1 || Array.from(title).length > 120)) { setError('Use an event title of 1–120 characters.'); return; }
    const request = new AbortController(); controller.current?.abort(); controller.current = request;
    setBusy(true); setError(null);
    try {
      if (remove) await session.deleteEvent(event.event_id, event.version, request.signal);
      else await session.renameEvent(event.event_id, { title, expected_version: event.version }, request.signal);
      if (!request.signal.aborted && !session.signal.aborted) onCommit(remove ? 'Event deleted by the server.' : 'Event title saved by the server.');
    } catch (failure: unknown) {
      if (!request.signal.aborted && !session.signal.aborted) setError(onFailure(failure));
    } finally { if (!request.signal.aborted && !session.signal.aborted) setBusy(false); }
  };
  return <div className="event-controls"><label>Event title<input aria-label={`Title for ${event.title}`} value={title} disabled={busy} onChange={(change) => { setTitle(change.target.value); }} /></label>
    <div className="action-row"><button type="button" className="text-button" disabled={busy} onClick={() => { void mutate(false); }}>Save event title</button>
      <button type="button" className="text-button" disabled={busy} onClick={() => { setConfirm(!confirm); }}>Delete event</button></div>
    <p className="field-note">Renaming or deleting affects every occurrence of this event. Version {event.version} is checked by the server.</p>
    {confirm && <div role="group" aria-label={`Confirm deletion of ${event.title}`}><p>Delete this event and its occurrences?</p><button type="button" className="text-button" disabled={busy} onClick={() => { void mutate(true); }}>Confirm event deletion</button><button type="button" className="text-button" onClick={() => { setConfirm(false); }}>Keep event</button></div>}
    {busy && <p role="status">Waiting for the server…</p>}{error && <StatusPanel kind="error" title={error} />}
  </div>;
}

export function SchedulePanel({ session, principal, onUnauthorized }: SchedulePanelProps): ReactNode {
  const [window, setWindow] = useState<ScheduleWindow>(initialWindow);
  const [dates, setDates] = useState<ScheduleWindow>(window);
  const [snapshot, setSnapshot] = useState<RemoteState<Snapshot>>({ status: 'loading' });
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [exporting, setExporting] = useState(false);
  const [creating, setCreating] = useState(false);
  const [allDay, setAllDay] = useState(false);
  const load = useRef<AbortController | null>(null);
  const download = useRef<AbortController | null>(null);
  const create = useRef<AbortController | null>(null);
  const urls = useRef(new Set<string>());
  const timers = useRef(new Set<ReturnType<typeof setTimeout>>());
  const staff = principal.role === 'cr' || principal.role === 'faculty';

  const report = useCallback((failure: unknown): string => {
    if (failure instanceof ApiError && failure.status === 401) void onUnauthorized();
    return failure instanceof ApiError ? failure.message : 'The schedule request could not be completed.';
  }, [onUnauthorized]);

  const reload = useCallback(async (): Promise<void> => {
    load.current?.abort();
    const request = new AbortController(); load.current = request;
    setSnapshot({ status: 'loading' });
    try {
      const [occurrences, conflicts] = await Promise.all([session.schedule(window, request.signal), session.conflicts(window, request.signal)]);
      if (!request.signal.aborted && !session.signal.aborted) setSnapshot({ status: 'ready', data: { occurrences, conflicts } });
    } catch (failure: unknown) {
      if (!request.signal.aborted && !session.signal.aborted) { request.abort(); setSnapshot({ status: 'error', message: report(failure) }); }
    }
  }, [session, window, report]);

  useEffect(() => {
    void reload(); download.current?.abort(); setExporting(false);
    return () => { load.current?.abort(); download.current?.abort(); };
  }, [reload]);

  useEffect(() => {
    const activeUrls = urls.current;
    const activeTimers = timers.current;
    const clear = (): void => {
      for (const timer of activeTimers) clearTimeout(timer);
      for (const url of activeUrls) URL.revokeObjectURL(url);
      activeUrls.clear(); activeTimers.clear();
    };
    session.signal.addEventListener('abort', clear, { once: true });
    return () => { clear(); create.current?.abort(); session.signal.removeEventListener('abort', clear); };
  }, [session]);

  const applyWindow = (event: SubmitEvent<HTMLFormElement>): void => {
    event.preventDefault(); setError(null); setNotice(null);
    try { scheduleQuery(dates); setWindow({ ...dates }); }
    catch (failure: unknown) { setError(report(failure)); }
  };

  const exportCalendar = async (): Promise<void> => {
    download.current?.abort(); const request = new AbortController(); download.current = request;
    setExporting(true); setError(null); setNotice(null);
    try {
      const result = await session.calendar(window, request.signal);
      if (request.signal.aborted || session.signal.aborted) return;
      const url = URL.createObjectURL(result.blob); urls.current.add(url);
      const link = document.createElement('a'); link.href = url; link.download = result.filename;
      document.body.append(link);
      try { link.click(); }
      catch (failure: unknown) { URL.revokeObjectURL(url); urls.current.delete(url); throw failure; }
      finally { link.remove(); }
      const timer = setTimeout(() => { URL.revokeObjectURL(url); urls.current.delete(url); timers.current.delete(timer); }, 0);
      timers.current.add(timer);
      setNotice(`Downloaded ${result.filename} for ${window.from} to ${window.to} (exclusive).`);
    } catch (failure: unknown) {
      if (!request.signal.aborted && !session.signal.aborted) setError(report(failure));
    } finally { if (!request.signal.aborted && !session.signal.aborted) setExporting(false); }
  };

  const onCommit = (message: string): void => { setNotice(message); setError(null); void reload(); };
  const createEvent = (event: SubmitEvent<HTMLFormElement>): void => {
    event.preventDefault(); const form = event.currentTarget; const data = new FormData(form);
    const title = data.get('title'); const kind = data.get('kind'); const start = data.get('start'); const end = data.get('end');
    if (typeof title !== 'string' || Array.from(title).length < 1 || Array.from(title).length > 120 || !isEventKind(kind) || typeof start !== 'string' || typeof end !== 'string' ||
      (allDay ? !isDate(start) || !isDate(end) || end <= start : !isTimestamp(start) || !isTimestamp(end) || Date.parse(end) <= Date.parse(start))) {
      setError('Provide an event title, kind and valid start/end. Timed events need UTC offsets; all-day end dates are exclusive.'); return;
    }
    const input: EventCreate = { title, kind, description: '', provenance: 'manual', ...(allDay ? { start_date: start, end_date: end } : { starts_at: start, ends_at: end }) };
    const request = new AbortController(); create.current?.abort(); create.current = request; setCreating(true); setError(null);
    const persist = async (): Promise<void> => {
      try {
        await session.createEvent(input, request.signal);
        if (!request.signal.aborted && !session.signal.aborted) { form.reset(); setAllDay(false); onCommit('Manual event created by the server.'); }
      } catch (failure: unknown) { if (!request.signal.aborted && !session.signal.aborted) setError(report(failure)); }
      finally { if (!request.signal.aborted && !session.signal.aborted) setCreating(false); }
    };
    void persist();
  };

  return <section className="surface dashboard-card" aria-labelledby="schedule-title">
    <div className="section-heading"><div><p className="section-label">YOUR COHORT</p><h2 id="schedule-title">The days ahead.</h2></div><button type="button" className="text-button" onClick={() => { void reload(); }} disabled={snapshot.status === 'loading'}>Reload schedule</button></div>
    <p className="muted">Campus times are shown in Asia/Kolkata (IST). Synthetic events are demo data, not official dates.</p>
    <form className="window-form" onSubmit={applyWindow}><label>From<input aria-label="Schedule from" type="date" value={dates.from} onChange={(event) => { setDates({ ...dates, from: event.target.value }); }} /></label>
      <label>To (exclusive)<input aria-label="Schedule to (exclusive)" type="date" value={dates.to} onChange={(event) => { setDates({ ...dates, to: event.target.value }); }} /></label>
      <label>Event kind<select aria-label="Event kind filter" value={dates.kind ?? ''} onChange={(event) => {
        const kind = event.target.value; setDates(isEventKind(kind) ? { ...dates, kind } : { from: dates.from, to: dates.to });
      }}><option value="">All events</option><option value="exam">Exam</option><option value="lab">Lab</option><option value="class">Class</option><option value="holiday">Holiday</option></select></label>
      <button className="text-button" type="submit">Apply dates</button></form>
    <div className="action-row"><button type="button" className="primary-button" disabled={exporting || snapshot.status !== 'ready'} onClick={() => { void exportCalendar(); }}>{exporting ? 'Preparing calendar…' : 'Download .ics'}</button>
      <p className="field-note">Showing {window.from} to {window.to} (exclusive), up to 366 days.</p></div>
    {error && <StatusPanel kind="error" title={error} />}{notice && <StatusPanel kind="info" title={notice} />}
    {snapshot.status === 'loading' ? <StatusPanel kind="loading" title="Loading your authorized schedule…" />
      : snapshot.status === 'error' ? <StatusPanel kind="error" title={snapshot.message} action={{ label: 'Retry schedule', onClick: () => { void reload(); } }} />
        : snapshot.status === 'ready' && <><ConflictBanner conflicts={snapshot.data.conflicts} occurrences={snapshot.data.occurrences} />
          {snapshot.data.occurrences.length === 0 ? <StatusPanel kind="empty" title="No visible events in this window." />
            : <ol className="schedule-list">{snapshot.data.occurrences.map((event) => <li key={event.occurrence_id}><article id={`occurrence-${event.occurrence_id}`} tabIndex={-1} aria-label={event.title}>
              <div className="event-meta"><span>{event.kind}</span><span className={`provenance provenance-${event.provenance}`}>{event.provenance === 'synthetic' ? 'Synthetic · demo' : event.provenance === 'manual' ? 'Manually entered' : 'Official source'}</span></div>
              <h3>{event.title}</h3><p>{event.all_day ? `${event.start_date} – ${event.end_date} (all-day; end exclusive)` : `${campusTime(event.starts_at)} – ${campusTime(event.ends_at)} IST`}</p>
              {event.description && <p>{event.description}</p>}{event.source_doc_id && <p className="field-note">Source {event.source_doc_id}, physical page {event.source_page}</p>}
              {staff && <EventControls key={`${event.event_id}:${String(event.version)}`} event={event} session={session} onCommit={onCommit} onFailure={report} />}
            </article></li>)}</ol>}</>}
    {staff && <form className="event-create" onSubmit={createEvent} noValidate><h3>Add a manual cohort event</h3><p className="field-note">The server verifies staff access. This form does not declare official policy or choose an audience.</p>
      <div className="form-grid"><label>Title<input aria-label="New event title" name="title" disabled={creating} /></label><label>Kind<select name="kind" disabled={creating}><option value="exam">Exam</option><option value="lab">Lab</option><option value="class">Class</option><option value="holiday">Holiday</option></select></label>
        <label><input type="checkbox" checked={allDay} onChange={(event) => { setAllDay(event.target.checked); }} disabled={creating} /> All-day event</label>
        <label key={`start-${String(allDay)}`}>{allDay ? 'Start date' : 'Start (include UTC offset)'}<input name="start" aria-label="New event start" type={allDay ? 'date' : 'text'} defaultValue={allDay ? window.from : `${window.from}T09:00:00+05:30`} disabled={creating} /></label>
        <label key={`end-${String(allDay)}`}>{allDay ? 'End date (exclusive)' : 'End (include UTC offset)'}<input name="end" aria-label="New event end" type={allDay ? 'date' : 'text'} defaultValue={allDay ? nextDate(window.from, 1) : `${window.from}T10:00:00+05:30`} disabled={creating} /></label></div>
      <button type="submit" className="primary-button" disabled={creating}>{creating ? 'Creating event…' : 'Create manual event'}</button>
    </form>}
  </section>;
}
