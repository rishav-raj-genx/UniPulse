import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import App from '../App';
import { ApiClient, dashboardSession, scheduleQuery } from '../api';
import { calculateAttendance } from '../attendance';
import { AuthProvider, SESSION_KEY } from '../auth';
import { AttendanceRadar } from '../components/AttendanceRadar';
import { ConflictBanner } from '../components/ConflictBanner';
import { isAttendanceList, isAttendanceResult, isCampusEvent, isConflictList, isOccurrenceList, isRecord } from '../types';
import type { AttendanceUpdate, AttendanceView, Capabilities, Conflict, ConflictType, Occurrence, PublicPrincipal, Role } from '../types';

const principal: PublicPrincipal = { subject: '00000000-0000-4000-8000-000000000001', role: 'student', branch: 'CSE_AIML', semester: 3, expires_at: '2099-12-06T12:00:00Z' };
const capabilities: Capabilities = { protocols: ['rest-v1'], calculation_version: 1, citation_rule_version: 2, rag_mode: 'extractive', search_backend: 'local', local_model_ready: true, remote_ai_enabled: false, remote_capability_verified: false, cr_login_enabled: true, faculty_login_enabled: true, degraded_reasons: [] };
const token = 'dashboard.synthetic.signature';
const uuid = (index: number): string => `00000000-0000-4000-8000-${String(index).padStart(12, '0')}`;
function row(course = 'MATH', held = 40, attended = 29, version = 1): AttendanceView {
  return { course_id: course, classes_held: held, classes_attended: attended, min_required_pct: 75, version, calculation: calculateAttendance({ classes_held: held, classes_attended: attended }) };
}
const events: Occurrence[] = (['exam', 'exam', 'lab', 'lab', 'class', 'holiday'] satisfies Occurrence['kind'][]).map((kind, index): Occurrence => ({
  event_id: uuid(index + 10), occurrence_id: uuid(index + 20), branch: 'CSE_AIML', semester: 3, kind,
  title: `Synthetic ${kind} ${String(index)}`, description: 'Synthetic test event.', allowed_roles: ['student', 'cr', 'faculty'],
  provenance: 'synthetic', source_doc_id: null, source_page: null, version: 1,
  starts_at: '2026-12-07T09:00:00+05:30', ends_at: '2026-12-07T10:00:00+05:30', all_day: false, start_date: null, end_date: null,
}));
const conflictTypes: readonly ConflictType[] = ['exam_exam', 'exam_lab', 'lab_lab', 'class_overlap', 'holiday_overlap'];
const conflicts: Conflict[] = conflictTypes.map((type, index) => {
  const pairs = [[0, 1], [0, 2], [2, 3], [0, 4], [0, 5]];
  const left = events[pairs[index]?.[0] ?? 0]; const right = events[pairs[index]?.[1] ?? 1];
  if (!left || !right) throw new Error('Missing conflict fixture');
  return { conflict_id: uuid(index + 40), pair_ids: [left.occurrence_id, right.occurrence_id], event_ids: [left.event_id, right.event_id],
    branch: 'CSE_AIML', semester: 3, starts_at: left.starts_at, ends_at: left.ends_at, type, severity: 'blocking', provenance: ['synthetic', 'synthetic'], source_references: [null, null] };
});
const ics = ['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//UniPulse fixture//EN', 'BEGIN:VEVENT', 'UID:synthetic@unipulse', 'DTSTAMP:20261206T000000Z', 'DTSTART:20261207T033000Z', 'DTEND:20261207T043000Z', 'SUMMARY:Synthetic lab', 'END:VEVENT', 'END:VCALENDAR', ''].join('\r\n');
const json = (body: unknown, status = 200): Response => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });
const failure = (status: number): Response => json({ error: { code: 'request_failed', message: 'PRIVATE_CANARY', trace_id: 'a'.repeat(32) } }, status);
const calendar = (type = 'text/calendar; charset=utf-8', filename = 'cohort-week.ics', content = ics): Response => new Response(content, { headers: { 'Content-Type': type, 'Content-Disposition': `attachment; filename="${filename}"` } });
const createUrl = vi.fn<(blob: Blob) => string>().mockReturnValue('blob:unit-calendar');
const revokeUrl = vi.fn<(url: string) => void>();
const clicked: HTMLAnchorElement[] = [];
const URLBase = URL;
beforeEach(() => {
  vi.stubGlobal('URL', class extends URLBase {
    static createObjectURL(value: Blob | MediaSource): string { if (!(value instanceof Blob)) throw new Error('Expected blob'); return createUrl(value); }
    static revokeObjectURL(value: string): void { revokeUrl(value); }
  });
  clicked.length = 0;
  vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (this: HTMLAnchorElement): void { clicked.push(this); });
});
interface RequestContext { url: URL; method: string; body: unknown; options: RequestInit | undefined }
type Handler = (request: RequestContext) => Response | Promise<Response> | undefined;
interface Harness { transport: ReturnType<typeof vi.fn<typeof fetch>>; rows: AttendanceView[] }
function counts(body: unknown): AttendanceUpdate {
  if (!isRecord(body) || typeof body.classes_held !== 'number' || typeof body.classes_attended !== 'number' || typeof body.min_required_pct !== 'number' || typeof body.expected_version !== 'number') throw new Error('Invalid test payload');
  return { classes_held: body.classes_held, classes_attended: body.classes_attended, min_required_pct: body.min_required_pct, expected_version: body.expected_version };
}
function mount(role: Role = 'student', handler?: Handler, saved: AttendanceView[] = [row()]): Harness {
  const harness: Harness = { transport: vi.fn<typeof fetch>(), rows: saved };
  harness.transport.mockImplementation((input: RequestInfo | URL, options?: RequestInit) => {
    const url = new URL(typeof input === 'string' ? input : input instanceof URL ? input.href : input.url);
    const method = options?.method ?? 'GET';
    const body: unknown = typeof options?.body === 'string' ? JSON.parse(options.body) : null;
    const custom = handler?.({ url, method, body, options });
    if (custom) return Promise.resolve(custom);
    if (url.pathname.endsWith('/auth/me')) return Promise.resolve(json({ ...principal, role }));
    if (url.pathname.endsWith('/auth/logout')) return Promise.resolve(new Response(null, { status: 204 }));
    if (url.pathname.endsWith('/capabilities')) return Promise.resolve(json(capabilities));
    if (url.pathname === '/api/v1/attendance' && method === 'GET') return Promise.resolve(json(harness.rows));
    if (url.pathname === '/api/v1/attendance/calculate' && isRecord(body) && typeof body.classes_held === 'number' && typeof body.classes_attended === 'number' && typeof body.min_required_pct === 'number') {
      return Promise.resolve(json(calculateAttendance({ classes_held: body.classes_held, classes_attended: body.classes_attended, min_required_pct: body.min_required_pct })));
    }
    if (url.pathname.startsWith('/api/v1/attendance/') && method === 'PUT') {
      const input = counts(body); const course = url.pathname.split('/').at(-1) ?? '';
      const old = harness.rows.find((item) => item.course_id === course);
      if ((old?.version ?? 0) !== input.expected_version) return Promise.resolve(failure(409));
      const savedRow: AttendanceView = { course_id: course, classes_held: input.classes_held, classes_attended: input.classes_attended, min_required_pct: input.min_required_pct ?? 75, version: input.expected_version + 1, calculation: calculateAttendance(input) };
      harness.rows = [...harness.rows.filter((item) => item.course_id !== course), savedRow];
      return Promise.resolve(json(savedRow));
    }
    if (url.pathname === '/api/v1/schedule' && method === 'GET') return Promise.resolve(json(events));
    if (url.pathname === '/api/v1/conflicts') return Promise.resolve(json(conflicts));
    if (url.pathname === '/api/v1/calendar.ics') return Promise.resolve(calendar());
    return Promise.resolve(failure(403));
  });
  sessionStorage.setItem(SESSION_KEY, token);
  render(<AuthProvider api={new ApiClient('https://api.example.test', harness.transport)}><App /></AuthProvider>);
  return harness;
}
async function openDashboard(): Promise<void> {
  await userEvent.click(await screen.findByRole('button', { name: /Open attendance & schedule/ }));
}
async function ready(): Promise<void> {
  await waitFor(() => { expect(screen.getByRole('button', { name: 'Reload saved counts' })).toBeEnabled(); expect(screen.getByRole('button', { name: 'Reload schedule' })).toBeEnabled(); });
}
function change(label: string, value: string): void { fireEvent.change(screen.getByLabelText(label), { target: { value } }); }
function requests(harness: Harness, suffix: string, method?: string): RequestInit[] {
  return harness.transport.mock.calls.flatMap(([url, options]) => typeof url === 'string' && url.split('?')[0]?.endsWith(suffix) && (method === undefined || (options?.method ?? 'GET') === method) && options ? [options] : []);
}
function deferred(): { promise: Promise<Response>; resolve: (response: Response) => void } {
  let resolve: (response: Response) => void = () => { throw new Error('Uninitialized'); };
  const promise = new Promise<Response>((done) => { resolve = done; }); return { promise, resolve };
}
async function settle(pending: ReturnType<typeof deferred>, response: Response): Promise<void> {
  await act(async () => { pending.resolve(response); await pending.promise; });
}

describe('attendance dashboard', () => {
  it('does not fetch business data until the verified user opens the dashboard', async () => {
    const harness = mount(); await screen.findByRole('button', { name: /Open attendance/ });
    expect(harness.transport).toHaveBeenCalledTimes(2);
    await openDashboard(); await ready(); expect(requests(harness, '/attendance')).toHaveLength(1);
    expect(screen.getByRole('table')).toHaveTextContent('MATH'); expect(screen.queryByRole('img', { name: /radar/ })).not.toBeInTheDocument();
    expect(screen.getByText(/75% is a configured starting target/)).toBeVisible();
  });
  it('plots only real measured courses and keeps every exact count in the table', () => {
    const rows = [row('MATH'), row('LAB', 40, 30), row('AI', 40, 32), row('NEW', 0, 0)];
    const { container } = render(<AttendanceRadar records={rows} busy={false} onEdit={() => undefined} />);
    expect(screen.getByRole('img', { name: /radar/ })).toBeVisible(); expect(container.querySelectorAll('polygon')).toHaveLength(2);
    expect(within(screen.getByRole('table')).getAllByRole('row')).toHaveLength(5);
    expect(screen.getByRole('row', { name: /MATH/ })).toHaveTextContent('29'); expect(screen.getByRole('row', { name: /NEW/ })).toHaveTextContent('No classes');
  });
  it('adds counts only after the server confirms version0 creation', async () => {
    const pending = deferred(); const harness = mount('student', ({ method }) => method === 'PUT' ? pending.promise : undefined, []);
    await openDashboard(); await ready(); change('Course ID', 'MATH'); change('Classes held', '40'); change('Classes attended', '29');
    await userEvent.click(screen.getByRole('button', { name: 'Save entered counts' }));
    expect(requests(harness, '/attendance/MATH', 'PUT')[0]?.body).toBe(JSON.stringify({ classes_held: 40, classes_attended: 29, min_required_pct: 75, expected_version: 0 }));
    expect(screen.queryByText(/Saved MATH/)).not.toBeInTheDocument(); expect(screen.queryByRole('table')).not.toBeInTheDocument();
    await settle(pending, json(row())); expect(await screen.findByText(/Saved MATH, version 1/)).toBeVisible();
  });
  it('saves explicit edits with current version and reads them back after reopening', async () => {
    const harness = mount(); await openDashboard(); await ready();
    await userEvent.click(screen.getByRole('button', { name: 'Edit MATH' })); change('Classes attended', '30');
    await userEvent.click(screen.getByRole('button', { name: 'Save entered counts' }));
    await screen.findByText(/Saved MATH, version 2/); expect(harness.rows[0]?.classes_attended).toBe(30);
    await userEvent.click(screen.getByRole('button', { name: 'Close dashboard' })); await openDashboard(); await ready();
    expect(screen.getByRole('row', { name: /MATH/ })).toHaveTextContent('75%'); expect(requests(harness, '/attendance')).toHaveLength(2);
  });
  it('saves base counts rather than slider totals when Save is explicitly pressed', async () => {
    const harness = mount(); await openDashboard(); await ready(); await userEvent.click(screen.getByRole('button', { name: 'Edit MATH' }));
    change('Classes attended', '30'); fireEvent.change(screen.getByRole('slider', { name: /Future attended/ }), { target: { value: '2' } });
    fireEvent.change(screen.getByRole('slider', { name: /Future missed/ }), { target: { value: '2' } });
    expect(within(screen.getByLabelText('Hypothetical results')).getByText('72.73%')).toBeVisible();
    await userEvent.click(screen.getByRole('button', { name: 'Save entered counts' })); await screen.findByText(/Saved MATH, version 2/);
    expect(harness.rows[0]).toMatchObject({ classes_held: 40, classes_attended: 30 });
    expect(requests(harness, '/attendance/MATH', 'PUT')[0]?.body).not.toMatch(/future_attended|future_missed/);
  });
  it.each(['math', '../MATH', 'MATH?owner=staff', 'X'.repeat(33)])('rejects unsafe course ID %s without a save', async (course: string) => {
    const harness = mount(); await openDashboard(); await ready(); change('Course ID', course);
    fireEvent.submit(screen.getByRole('button', { name: 'Save entered counts' }).closest('form') ?? document.body);
    expect(await screen.findByRole('alert')).toHaveTextContent('Course ID must use');
    expect(harness.transport.mock.calls.some(([, options]) => options?.method === 'PUT')).toBe(false);
  });
  it.each([['-1', '0', '75'], ['100001', '0', '75'], ['1.5', '0', '75'], ['10', '11', '75'], ['10', '1', '99.901'], ['10', '1', 'NaN']])('rejects invalid counts before save', async (held: string, attended: string, target: string) => {
    const harness = mount(); await openDashboard(); await ready(); change('Course ID', 'MATH'); change('Classes held', held); change('Classes attended', attended); change('Configured target (%)', target);
    await userEvent.click(screen.getByRole('button', { name: 'Save entered counts' })); expect(screen.getAllByRole('alert').length).toBeGreaterThan(0);
    expect(harness.transport.mock.calls.some(([, options]) => options?.method === 'PUT')).toBe(false);
  });
  it('updates mixed future math immediately, debounces250ms and never persists a scenario', async () => {
    const harness = mount(); await openDashboard(); await ready(); vi.useFakeTimers();
    change('Classes held', '40'); change('Classes attended', '30');
    fireEvent.change(screen.getByRole('slider', { name: /Future attended/ }), { target: { value: '2' } }); fireEvent.change(screen.getByRole('slider', { name: /Future missed/ }), { target: { value: '2' } });
    expect(within(screen.getByLabelText('Hypothetical results')).getByText('72.73%')).toBeVisible(); await act(async () => { await vi.advanceTimersByTimeAsync(249); });
    expect(requests(harness, '/attendance/calculate')).toHaveLength(0);
    await act(async () => { await vi.advanceTimersByTimeAsync(1); });
    expect(requests(harness, '/attendance/calculate')[0]?.body).toBe(JSON.stringify({ classes_held: 44, classes_attended: 32, min_required_pct: 75 }));
    expect(screen.getByText('Scenario matches the server.')).toBeVisible(); expect(harness.transport.mock.calls.some(([, options]) => options?.method === 'PUT')).toBe(false);
  });
  it('aborts rapid scenario checks and ignores stale replies that bypass transport cancellation', async () => {
    let attempt = 0;
    const old = deferred(); const harness = mount('student', ({ url }) => url.pathname.endsWith('/calculate') && attempt++ === 0 ? old.promise : undefined);
    await openDashboard(); await ready(); vi.useFakeTimers(); change('Classes held', '40'); change('Classes attended', '29');
    await act(async () => { await vi.advanceTimersByTimeAsync(250); }); const oldSignal = requests(harness, '/attendance/calculate')[0]?.signal;
    fireEvent.change(screen.getByRole('slider', { name: /Future attended/ }), { target: { value: '4' } }); expect(oldSignal?.aborted).toBe(true);
    await act(async () => { await vi.advanceTimersByTimeAsync(250); });
    expect(screen.getByText('Scenario matches the server.')).toBeVisible();
    await settle(old, json({ ...calculateAttendance({ classes_held: 40, classes_attended: 29 }), recovery_classes: 99 }));
    expect(screen.queryByText(/Server discrepancy/)).not.toBeInTheDocument(); expect(within(screen.getByLabelText('Hypothetical results')).getByText('75%')).toBeVisible();
    expect(screen.getByText('Scenario matches the server.')).toBeVisible(); expect(requests(harness, '/attendance/calculate')).toHaveLength(2);
  });
  it('flags a real server discrepancy without replacing immediate local results', async () => {
    mount('student', ({ url }) => url.pathname.endsWith('/calculate') ? json({ ...calculateAttendance({ classes_held: 40, classes_attended: 29 }), recovery_classes: 99 }) : undefined);
    await openDashboard(); await ready(); vi.useFakeTimers(); change('Classes held', '40'); change('Classes attended', '29');
    await act(async () => { await vi.advanceTimersByTimeAsync(250); });
    expect(screen.getByText(/Server discrepancy/)).toBeVisible(); expect(screen.queryByText('99')).not.toBeInTheDocument();
    expect(within(screen.getByLabelText('Hypothetical results')).getByText('72.5%')).toBeVisible();
  });
  it('preserves a409 draft and requires reload, reapply and another explicit save', async () => {
    const harness = mount(); await openDashboard(); await ready(); await userEvent.click(screen.getByRole('button', { name: 'Edit MATH' }));
    harness.rows = [row('MATH', 41, 30, 2)]; change('Classes attended', '30'); await userEvent.click(screen.getByRole('button', { name: 'Save entered counts' }));
    await screen.findByText(/Your draft is preserved/); expect(screen.getByLabelText('Classes attended')).toHaveValue('30');
    await userEvent.click(screen.getByRole('button', { name: 'Reload latest counts' })); await screen.findByRole('button', { name: 'Reapply my edits' });
    expect(requests(harness, '/attendance/MATH', 'PUT')).toHaveLength(1);
    await userEvent.click(screen.getByRole('button', { name: 'Reapply my edits' })); expect(requests(harness, '/attendance/MATH', 'PUT')).toHaveLength(1);
    await userEvent.click(screen.getByRole('button', { name: 'Save entered counts' })); await screen.findByText(/Saved MATH, version 3/);
    expect(requests(harness, '/attendance/MATH', 'PUT')[1]?.body).toContain('"expected_version":2');
    expect(harness.rows[0]?.classes_held).toBe(40);
  });
  it('aborts a pending save on logout and never publishes its late success', async () => {
    const pending = deferred(); const harness = mount('student', ({ method }) => method === 'PUT' ? pending.promise : undefined);
    await openDashboard(); await ready(); await userEvent.click(screen.getByRole('button', { name: 'Edit MATH' })); change('Classes attended', '30');
    await userEvent.click(screen.getByRole('button', { name: 'Save entered counts' })); const signal = requests(harness, '/attendance/MATH', 'PUT')[0]?.signal;
    await userEvent.click(screen.getByRole('button', { name: 'Sign out' })); expect(signal?.aborted).toBe(true);
    await settle(pending, json(row('MATH', 40, 30, 2))); expect(screen.queryByText(/Saved MATH/)).not.toBeInTheDocument();
    expect(sessionStorage.getItem(SESSION_KEY)).toBeNull(); expect(screen.queryByRole('table')).not.toBeInTheDocument();
  });
  it('reports list failures with a retry action and fails closed on invalid rows', async () => {
    let count = 0; mount('student', ({ url }) => url.pathname === '/api/v1/attendance' && count++ === 0 ? json([{ course_id: 'MATH', role: 'faculty' }]) : undefined);
    await openDashboard(); const retry = await screen.findByRole('button', { name: 'Retry attendance' });
    expect(screen.queryByRole('table')).not.toBeInTheDocument(); await userEvent.click(retry); await screen.findByRole('button', { name: 'Edit MATH' });
  });
  it('clears the authenticated dashboard when a business request returns401', async () => {
    mount('student', ({ url }) => url.pathname === '/api/v1/attendance' ? failure(401) : undefined);
    await openDashboard(); await screen.findByRole('button', { name: /Start a student session/ });
    expect(sessionStorage.getItem(SESSION_KEY)).toBeNull(); expect(screen.queryByRole('table')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Download .ics' })).not.toBeInTheDocument();
  });
});

describe('schedule and authorized calendar', () => {
  it('shows all conflict types, explicit synthetic provenance, IST times and focusable event links', async () => {
    mount(); await openDashboard(); await ready();
    for (const label of ['Exam / exam', 'Exam / lab', 'Lab / lab', 'Class overlap', 'Holiday overlap']) expect(screen.getByText(new RegExp(label))).toBeVisible();
    expect(screen.getAllByText('Synthetic · demo')).toHaveLength(6); expect(screen.getAllByText(/9:00 am/).length).toBeGreaterThan(0);
    const links = screen.getAllByRole('link', { name: 'Synthetic exam 0 · synthetic' });
    const first = links[0]; if (!first) throw new Error('Missing link'); await userEvent.click(first);
    expect(document.getElementById(`occurrence-${uuid(20)}`)).toHaveFocus(); expect(first).toHaveAttribute('href', `#occurrence-${uuid(20)}`);
    expect(screen.queryByRole('button', { name: 'Create manual event' })).not.toBeInTheDocument();
  });
  it('uses real empty/loading/error states without fabricated events', async () => {
    let failed = true; mount('student', ({ url }) => url.pathname === '/api/v1/schedule' ? (failed ? failure(503) : json([])) : url.pathname === '/api/v1/conflicts' ? json([]) : undefined);
    await openDashboard(); const retry = await screen.findByRole('button', { name: 'Retry schedule' }); failed = false;
    await userEvent.click(retry); expect(await screen.findByText('No visible events in this window.')).toBeVisible();
    expect(screen.getByText('No conflicts in this date window.')).toBeVisible();
  });
  it('validates exclusive windows and sends only applied date/kind query fields', async () => {
    const harness = mount(); await openDashboard(); await ready(); const before = requests(harness, '/schedule').length;
    change('Schedule from', '2026-12-08'); change('Schedule to (exclusive)', '2026-12-08'); await userEvent.click(screen.getByRole('button', { name: 'Apply dates' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('1–366 days'); expect(requests(harness, '/schedule')).toHaveLength(before);
    change('Schedule to (exclusive)', '2026-12-10'); change('Event kind filter', 'lab'); await userEvent.click(screen.getByRole('button', { name: 'Apply dates' }));
    await ready(); expect(harness.transport.mock.calls.some(([url]) => url === 'https://api.example.test/api/v1/schedule?from=2026-12-08&to=2026-12-10&kind=lab')).toBe(true);
  });
  it('aborts old date-window reads and discards late event snapshots', async () => {
    const pending = deferred(); const harness = mount('student', ({ url }) => url.pathname === '/api/v1/schedule' && url.searchParams.get('from') === '2026-12-08' && url.searchParams.get('to') === '2026-12-10' ? pending.promise : undefined);
    await openDashboard(); await ready(); change('Schedule from', '2026-12-08'); change('Schedule to (exclusive)', '2026-12-10');
    await userEvent.click(screen.getByRole('button', { name: 'Apply dates' })); const oldSignal = requests(harness, '/schedule').at(-1)?.signal;
    change('Schedule from', '2026-12-09'); await userEvent.click(screen.getByRole('button', { name: 'Apply dates' })); await ready();
    expect(oldSignal?.aborted).toBe(true); await settle(pending, json([{ ...events[0], title: 'STALE_EVENT' }])); expect(screen.queryByText('STALE_EVENT')).not.toBeInTheDocument();
  });
  it('downloads authenticated ICS bytes, preserves filename, parses contents and revokes the Blob URL', async () => {
    const harness = mount(); await openDashboard(); await ready(); await userEvent.click(screen.getByRole('button', { name: 'Download .ics' }));
    await screen.findByText(/Downloaded cohort-week.ics/); expect(new Headers(requests(harness, '/calendar.ics')[0]?.headers).get('Authorization')).toBe(`Bearer ${token}`);
    const anchor = clicked[0]; expect(anchor).toHaveAttribute('download', 'cohort-week.ics'); expect(anchor).toHaveAttribute('href', 'blob:unit-calendar');
    const blob = createUrl.mock.calls[0]?.[0]; if (!blob) throw new Error('Missing downloaded blob');
    const text = await new Promise<string>((resolve, reject) => { const reader = new FileReader(); reader.onload = () => { if (typeof reader.result === 'string') resolve(reader.result); else reject(new Error('Expected text')); }; reader.onerror = () => { reject(new Error('Read failed')); }; reader.readAsText(blob); });
    const lines = text.replace(/\r\n[ \t]/g, '').split('\r\n');
    expect(lines.filter((line) => line === 'BEGIN:VEVENT')).toHaveLength(1); expect(lines).toContain('DTSTART:20261207T033000Z'); expect(lines).toContain('DTEND:20261207T043000Z'); expect(lines).toContain('UID:synthetic@unipulse');
    await waitFor(() => { expect(revokeUrl).toHaveBeenCalledWith('blob:unit-calendar'); });
  });
  it.each([['application/json', 'cohort.ics', ics], ['text/calendar', '../escape.ics', ics], ['text/calendar', 'cohort.ics', '{"secret":"canary"}']])('rejects wrong media, filename and contents without creating a download', async (type: string, filename: string, content: string) => {
    mount('student', ({ url }) => url.pathname.endsWith('/calendar.ics') ? calendar(type, filename, content) : undefined);
    await openDashboard(); await ready(); await userEvent.click(screen.getByRole('button', { name: 'Download .ics' }));
    expect(await screen.findByRole('alert')).toBeVisible(); expect(createUrl).not.toHaveBeenCalled(); expect(document.body).not.toHaveTextContent('canary');
  });
  it('handles calendar403 without treating JSON as a file', async () => {
    mount('student', ({ url }) => url.pathname.endsWith('/calendar.ics') ? failure(403) : undefined); await openDashboard(); await ready();
    await userEvent.click(screen.getByRole('button', { name: 'Download .ics' })); expect(await screen.findByRole('alert')).toHaveTextContent('Access was denied'); expect(createUrl).not.toHaveBeenCalled();
  });
  it('revokes the allocated Blob URL if the browser download action fails', async () => {
    mount(); await openDashboard(); await ready(); vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => { throw new Error('Private browser error'); });
    await userEvent.click(screen.getByRole('button', { name: 'Download .ics' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('could not be completed');
    expect(revokeUrl).toHaveBeenCalledWith('blob:unit-calendar'); expect(document.body).not.toHaveTextContent('Private browser error');
    expect(document.querySelector('a[download]')).toBeNull();
  });
  it('aborts export on logout and suppresses late file creation', async () => {
    const pending = deferred(); const harness = mount('student', ({ url }) => url.pathname.endsWith('/calendar.ics') ? pending.promise : undefined);
    await openDashboard(); await ready(); await userEvent.click(screen.getByRole('button', { name: 'Download .ics' })); const signal = requests(harness, '/calendar.ics')[0]?.signal;
    await userEvent.click(screen.getByRole('button', { name: 'Sign out' })); expect(signal?.aborted).toBe(true); await settle(pending, calendar());
    expect(createUrl).not.toHaveBeenCalled(); expect(screen.queryByText(/Downloaded cohort/)).not.toBeInTheDocument();
  });
  it.each(['cr', 'faculty'] satisfies Role[])('shows %s controls but still honors server mutation denial', async (role: Role) => {
    const harness = mount(role); await openDashboard(); await ready(); change('New event title', 'Manual lab');
    await userEvent.click(screen.getByRole('button', { name: 'Create manual event' })); expect(await screen.findByRole('alert')).toHaveTextContent('Access was denied');
    const body = requests(harness, '/schedule', 'POST')[0]?.body; expect(typeof body).toBe('string');
    expect(body).not.toMatch(/allowed_roles|subject|owner|"role"|branch|semester/);
  });
  it('sends actual event IDs/versions for rename and confirmed deletion, handling stale denial', async () => {
    const harness = mount('faculty', ({ method }) => method === 'PATCH' || method === 'DELETE' ? failure(409) : undefined);
    await openDashboard(); await ready(); const event = screen.getByRole('article', { name: 'Synthetic exam 0' });
    fireEvent.change(within(event).getByLabelText('Title for Synthetic exam 0'), { target: { value: 'Revised manual title' } }); await userEvent.click(within(event).getByRole('button', { name: 'Save event title' }));
    expect(await within(event).findByRole('alert')).toHaveTextContent('Reload before saving');
    expect(requests(harness, `/schedule/${uuid(10)}`, 'PATCH')[0]?.body).toBe(JSON.stringify({ title: 'Revised manual title', expected_version: 1 }));
    await userEvent.click(within(event).getByRole('button', { name: 'Delete event' })); expect(harness.transport.mock.calls.some(([, options]) => options?.method === 'DELETE')).toBe(false);
    await userEvent.click(within(event).getByRole('button', { name: 'Confirm event deletion' }));
    await waitFor(() => { expect(harness.transport.mock.calls.some(([url, options]) => url === `https://api.example.test/api/v1/schedule/${uuid(10)}?expected_version=1` && options?.method === 'DELETE')).toBe(true); });
  });
  it('leaves changed/missing conflict targets as explicit reload text, never invented links', () => {
    render(<ConflictBanner conflicts={conflicts.slice(0, 1)} occurrences={[]} />); expect(screen.queryByRole('link')).not.toBeInTheDocument(); expect(screen.getAllByText('Event changed or left this window. Reload schedule.')).toHaveLength(2);
  });
});

describe('dashboard contract guards', () => {
  it('guards every used response union and rejects scope/shape/coercion attacks', () => {
    expect(isAttendanceList([row()])).toBe(true); expect(isAttendanceList([row(), row()])).toBe(false);
    expect(isAttendanceList([{ ...row(), classes_held: true }])).toBe(false); expect(isAttendanceResult({ ...row().calculation, status: 'eligible' })).toBe(false);
    expect(isOccurrenceList(events)).toBe(true); expect(isOccurrenceList([{ ...events[0], owner: 'other' }])).toBe(false);
    expect(isConflictList(conflicts)).toBe(true); expect(isConflictList([{ ...conflicts[0], severity: 'official-cancellation' }])).toBe(false);
    const first = events[0]; if (!first) throw new Error('Missing fixture');
    const { occurrence_id: omittedId, all_day: omittedAllDay, ...event } = first;
    expect(omittedId).toBeTruthy(); expect(omittedAllDay).toBe(false); expect(isCampusEvent({ ...event, recurrence: null })).toBe(true);
  });
  it('accepts366 days, rejects367/empty/reversed/non-calendar windows and encodes queries', () => {
    expect(scheduleQuery({ from: '2026-01-01', to: '2027-01-02', kind: 'lab' })).toBe('from=2026-01-01&to=2027-01-02&kind=lab');
    for (const window of [{ from: '2026-01-01', to: '2027-01-03' }, { from: '2026-01-01', to: '2026-01-01' }, { from: '2026-02-30', to: '2026-03-03' }, { from: '2026-02-02', to: '2026-02-01' }]) expect(() => scheduleQuery(window)).toThrow();
  });
  it('cannot manufacture a dashboard session from an unverified principal copy', () => {
    expect(() => dashboardSession({ ...principal })).toThrow('Verify your session');
  });
  it('invalidates the session facade and all child requests when auth aborts', async () => {
    const controller = new AbortController(); const transport = vi.fn<typeof fetch>().mockResolvedValue(json(principal));
    const api = new ApiClient('https://api.example.test', transport); const checked = await api.me(token, controller.signal);
    const session = dashboardSession(checked); controller.abort(); expect(session.signal.aborted).toBe(true);
    expect(() => session.attendance(new AbortController().signal)).toThrow('session has expired'); expect(() => dashboardSession(checked)).toThrow();
    expect(transport).toHaveBeenCalledTimes(1);
  });
});
