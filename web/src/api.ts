import { isApiErrorResponse, isCapabilities, isPublicPrincipal, isTokenResponse } from './types.ts';
import type { ApiTokenResponse, Capabilities, LoginInput, PublicPrincipal } from './types.ts';
import { isAttendanceList, isAttendanceResult, isAttendanceView, isCampusEvent, isConflictList, isCourseId, isDate, isOccurrenceList, isUuid } from './types.ts';
import type { AttendanceInput, AttendanceResult, AttendanceUpdate, AttendanceView, CalendarDownload, CampusEvent, Conflict, EventCreate, EventTitleUpdate, Occurrence, ScheduleWindow } from './types.ts';
import { calculateAttendance } from './attendance.ts';
import { isAnswer, isDocumentId, isDocumentPage, normalizeQuestion } from './types.ts';
import type { Answer, ChatQuestion, DocumentPage } from './types.ts';

export type FailureKind = 'http' | 'network' | 'response' | 'configuration' | 'session' | 'storage' | 'cancelled';
export type ErrorCode = 'invalid_token' | 'invalid_credentials' | 'role_disabled' | 'rate_limited' | 'PROVIDER_UNAVAILABLE' | 'request_failed';
interface ErrorOptions {
  status?: number;
  code?: ErrorCode;
  traceId?: string | null;
  retryAfter?: number | null;
}

export class ApiError extends Error {
  readonly kind: FailureKind;
  readonly status: number | null;
  readonly code: ErrorCode;
  readonly traceId: string | null;
  readonly retryAfter: number | null;

  constructor(kind: FailureKind, message: string, options: ErrorOptions = {}) {
    super(message);
    this.name = 'ApiError';
    this.kind = kind;
    this.status = options.status ?? null;
    this.code = options.code ?? 'request_failed';
    this.traceId = options.traceId ?? null;
    this.retryAfter = options.retryAfter ?? null;
  }
}

export function resolveApiOrigin(value: unknown, production: boolean): string {
  const input = value === undefined || value === '' ? (production ? '' : 'http://localhost:8000') : value;
  if (typeof input !== 'string' || !input || input.trim() !== input || /[\\\s]/.test(input)) {
    throw new ApiError('configuration', 'Set a valid VITE_API_BASE_URL API origin.');
  }
  if (input === 'local-loopback') {
    if (typeof globalThis.location === 'undefined') return input;
    try {
      const local = new URL(globalThis.location.origin);
      if (local.protocol !== 'http:' || !['localhost', '127.0.0.1', '[::1]'].includes(local.hostname)) throw new Error();
      return local.origin;
    } catch {
      throw new ApiError('configuration', 'Local packaging requires an HTTP loopback origin.');
    }
  }
  try {
    const url = new URL(input);
    const loopback = ['localhost', '127.0.0.1', '[::1]'].includes(url.hostname);
    if ((input !== url.origin && input !== `${url.origin}/`) || url.username || url.password || url.search || url.hash || url.pathname !== '/' ||
      (url.protocol !== 'https:' && !(url.protocol === 'http:' && loopback && !production))) {
      throw new Error();
    }
    return url.origin;
  } catch {
    throw new ApiError('configuration', production
      ? 'Set VITE_API_BASE_URL to an HTTPS API origin.'
      : 'Set VITE_API_BASE_URL to an HTTPS or local loopback API origin.');
  }
}

function errorCode(value: string): ErrorCode {
  switch (value) {
    case 'invalid_token': case 'invalid_credentials': case 'role_disabled': case 'rate_limited': case 'PROVIDER_UNAVAILABLE': return value;
    default: return 'request_failed';
  }
}

function httpError(status: number, body: unknown, retryHeader: string | null): ApiError {
  const code = isApiErrorResponse(body) ? errorCode(body.error.code) : 'request_failed';
  const messages: Record<number, string> = {
    400: 'The server could not read this request.',
    401: code === 'invalid_credentials' ? 'The staff passcode was not accepted.' : 'Your session is invalid or expired. Start a new session.',
    403: 'Access was denied by the server.',
    404: 'This item is unavailable in your session.',
    409: 'This item changed. Reload before saving again.',
    413: 'This request is too large.',
    415: 'The server requires a JSON request.',
    422: 'Check the submitted fields and try again.',
    429: 'Too many requests. Wait before trying again.',
    503: code === 'role_disabled' ? 'This staff login is disabled by the server.' : code === 'PROVIDER_UNAVAILABLE'
      ? 'The answer provider is unavailable. Retry when it is available.' : 'The service is temporarily unavailable. Try again.',
  };
  const seconds = retryHeader !== null && /^\d+$/.test(retryHeader) ? Number(retryHeader) : NaN;
  return new ApiError('http', messages[status] ?? 'The server could not complete this request. Try again.', {
    status, code,
    traceId: isApiErrorResponse(body) ? body.error.trace_id : null,
    retryAfter: Number.isSafeInteger(seconds) && seconds > 0 && seconds <= 86400 ? seconds : null,
  });
}

type ApiPath = '/auth/student' | '/auth/cr' | '/auth/faculty' | '/auth/me' | '/auth/logout' | '/capabilities' |
  '/attendance' | '/attendance/calculate' | `/attendance/${string}` | '/schedule' | `/schedule?${string}` |
  `/schedule/${string}` | `/conflicts?${string}` | `/calendar.ics?${string}` | '/chat' | `/documents/${string}/pages/${string}`;
interface RequestOptions {
  method: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE'; signal: AbortSignal; token?: string;
  body?: LoginInput['payload'] | AttendanceInput | AttendanceUpdate | EventCreate | EventTitleUpdate | ChatQuestion;
  expectedStatus?: 200 | 201 | 204;
}

export function scheduleQuery(window: ScheduleWindow): string {
  if (!isDate(window.from) || !isDate(window.to)) throw new ApiError('response', 'Use valid calendar dates.');
  const days = (Date.parse(window.to) - Date.parse(window.from)) / 86400000;
  if (days < 1 || days > 366) throw new ApiError('response', 'Choose a date window of 1–366 days; the end date is exclusive.');
  const query = new URLSearchParams({ from: window.from, to: window.to });
  if (window.kind !== undefined) query.set('kind', window.kind);
  return query.toString();
}

export interface DashboardSession {
  readonly signal: AbortSignal;
  attendance: (signal: AbortSignal) => Promise<AttendanceView[]>;
  save: (course: string, input: AttendanceUpdate, signal: AbortSignal) => Promise<AttendanceView>;
  calculate: (input: AttendanceInput, signal: AbortSignal) => Promise<AttendanceResult>;
  schedule: (window: ScheduleWindow, signal: AbortSignal) => Promise<Occurrence[]>;
  conflicts: (window: ScheduleWindow, signal: AbortSignal) => Promise<Conflict[]>;
  calendar: (window: ScheduleWindow, signal: AbortSignal) => Promise<CalendarDownload>;
  createEvent: (input: EventCreate, signal: AbortSignal) => Promise<CampusEvent>;
  renameEvent: (id: string, input: EventTitleUpdate, signal: AbortSignal) => Promise<CampusEvent>;
  deleteEvent: (id: string, version: number, signal: AbortSignal) => Promise<void>;
  chat: (question: string, signal: AbortSignal) => Promise<Answer>;
  page: (docId: string, page: number, signal: AbortSignal) => Promise<DocumentPage>;
  pdf: (docId: string, signal: AbortSignal) => Promise<Blob>;
}
const sessions = new WeakMap<PublicPrincipal, DashboardSession>();

export function dashboardSession(principal: PublicPrincipal): DashboardSession {
  const session = sessions.get(principal);
  if (!session || session.signal.aborted) throw new ApiError('session', 'Verify your session again.', { status: 401 });
  return session;
}

export class ApiClient {
  constructor(readonly origin: string, private readonly transport: typeof fetch = fetch.bind(globalThis)) {}

  private async request<T>(path: ApiPath, guard: (value: unknown) => value is T, options: RequestOptions): Promise<T> {
    try {
      options.signal.throwIfAborted();
      const headers = new Headers({ Accept: 'application/json' });
      if (options.token !== undefined) headers.set('Authorization', `Bearer ${options.token}`);
      if (options.body !== undefined) headers.set('Content-Type', 'application/json');
      const response = await this.transport(`${this.origin}/api/v1${path}`, {
        method: options.method, headers, signal: options.signal,
        credentials: 'omit', cache: 'no-store', redirect: 'error', referrerPolicy: 'no-referrer',
        ...(options.body === undefined ? {} : { body: JSON.stringify(options.body) }),
      });
      const text = await response.text();
      options.signal.throwIfAborted();
      let body: unknown = null;
      const limit = path.startsWith('/schedule') || path.startsWith('/conflicts') || path.startsWith('/documents') ? 8 * 1024 * 1024 : path === '/chat' ? 1024 * 1024 : 65536;
      if (text.length > limit) throw new ApiError('response', 'The server returned an invalid response.');
      if (text) {
        try { body = JSON.parse(text); }
        catch { if (response.ok) throw new ApiError('response', 'The server returned an invalid response.'); }
      }
      if (!response.ok) throw httpError(response.status, body, response.headers.get('Retry-After'));
      if (response.status !== (options.expectedStatus ?? (path === '/auth/logout' ? 204 : 200)) ||
        (response.status === 204 && text !== '') ||
        (response.status !== 204 && !/^application\/json(?:\s*;|$)/i.test(response.headers.get('Content-Type') ?? '')) || !guard(body)) {
        throw new ApiError('response', 'The server returned an invalid response.');
      }
      return body;
    } catch (error: unknown) {
      if (options.signal.aborted) throw new ApiError('cancelled', 'Request cancelled.');
      if (error instanceof ApiError) throw error;
      throw new ApiError('network', 'Could not reach the server. Check your connection and try again.');
    }
  }

  login(input: LoginInput, signal: AbortSignal): Promise<ApiTokenResponse> {
    return this.request(`/auth/${input.role}`, isTokenResponse, { method: 'POST', body: input.payload, signal });
  }

  async me(token: string, signal: AbortSignal): Promise<PublicPrincipal> {
    const principal = await this.request('/auth/me', isPublicPrincipal, { method: 'GET', token, signal });
    let secret: string | null = token;
    const authorized = (child: AbortSignal): { token: string; signal: AbortSignal } => {
      if (secret === null || signal.aborted || Date.parse(principal.expires_at) <= Date.now()) {
        throw new ApiError('session', 'Your session has expired. Start a new session.', { status: 401 });
      }
      return { token: secret, signal: AbortSignal.any([signal, child]) };
    };
    const session: DashboardSession = {
      signal,
      attendance: (child) => this.listAttendance(authorized(child)),
      save: (course, input, child) => this.saveAttendance(course, input, authorized(child)),
      calculate: (input, child) => this.checkAttendance(input, authorized(child)),
      schedule: (window, child) => this.request(`/schedule?${scheduleQuery(window)}`, isOccurrenceList, { method: 'GET', ...authorized(child) }),
      conflicts: (window, child) => this.request(`/conflicts?${scheduleQuery(window)}`, isConflictList, { method: 'GET', ...authorized(child) }),
      calendar: (window, child) => this.exportCalendar(window, authorized(child)),
      createEvent: (input, child) => this.request('/schedule', isCampusEvent, { method: 'POST', body: input, expectedStatus: 201, ...authorized(child) }),
      renameEvent: (id, input, child) => {
        if (!isUuid(id)) throw new ApiError('response', 'Invalid event identifier.');
        return this.request(`/schedule/${id}`, isCampusEvent, { method: 'PATCH', body: input, ...authorized(child) });
      },
      deleteEvent: async (id, version, child) => {
        if (!isUuid(id) || !Number.isSafeInteger(version) || version < 1) throw new ApiError('response', 'Invalid event version.');
        await this.request(`/schedule/${id}?expected_version=${String(version)}`, (value: unknown): value is null => value === null,
          { method: 'DELETE', expectedStatus: 204, ...authorized(child) });
      },
      chat: (question, child) => this.request('/chat', isAnswer, { method: 'POST', body: { question: normalizeQuestion(question) }, ...authorized(child) }),
      page: async (docId, page, child) => {
        if (!isDocumentId(docId) || !Number.isSafeInteger(page) || page < 1 || page > 300) throw new ApiError('response', 'Invalid source reference.');
        const source = await this.request(`/documents/${docId}/pages/${String(page)}`, isDocumentPage, { method: 'GET', ...authorized(child) });
        if (source.doc_id !== docId || source.page !== page) throw new ApiError('response', 'The server returned a different source reference.');
        return source;
      },
      pdf: (docId, child) => this.readPdf(docId, authorized(child)),
    };
    sessions.set(principal, session);
    signal.addEventListener('abort', () => { secret = null; sessions.delete(principal); }, { once: true });
    return principal;
  }

  capabilities(token: string, signal: AbortSignal): Promise<Capabilities> {
    return this.request('/capabilities', isCapabilities, { method: 'GET', token, signal });
  }

  async logout(token: string, signal: AbortSignal): Promise<void> {
    await this.request('/auth/logout', (value: unknown): value is null => value === null, { method: 'POST', token, signal });
  }

  private listAttendance(auth: { token: string; signal: AbortSignal }): Promise<AttendanceView[]> {
    return this.request('/attendance', isAttendanceList, { method: 'GET', ...auth });
  }

  private saveAttendance(course: string, input: AttendanceUpdate, auth: { token: string; signal: AbortSignal }): Promise<AttendanceView> {
    calculateAttendance(input);
    if (!isCourseId(course) || !Number.isSafeInteger(input.expected_version) || input.expected_version < 0) throw new ApiError('response', 'Invalid course or version.');
    return this.request(`/attendance/${course}`, isAttendanceView, { method: 'PUT', body: input, ...auth });
  }

  private checkAttendance(input: AttendanceInput, auth: { token: string; signal: AbortSignal }): Promise<AttendanceResult> {
    calculateAttendance(input);
    return this.request('/attendance/calculate', isAttendanceResult, { method: 'POST', body: input, ...auth });
  }

  private async exportCalendar(window: ScheduleWindow, auth: { token: string; signal: AbortSignal }): Promise<CalendarDownload> {
    try {
      auth.signal.throwIfAborted();
      const response = await this.transport(`${this.origin}/api/v1/calendar.ics?${scheduleQuery(window)}`, {
        headers: { Authorization: `Bearer ${auth.token}`, Accept: 'text/calendar' }, signal: auth.signal,
        credentials: 'omit', cache: 'no-store', redirect: 'error', referrerPolicy: 'no-referrer',
      });
      if (!response.ok) {
        let body: unknown = null;
        try { body = JSON.parse(await response.text()); } catch { body = null; }
        throw httpError(response.status, body, response.headers.get('Retry-After'));
      }
      if (response.status !== 200 || !/^text\/calendar(?:\s*;\s*charset=utf-8)?$/i.test(response.headers.get('Content-Type') ?? '')) {
        throw new ApiError('response', 'The server did not return a calendar file.');
      }
      const disposition = response.headers.get('Content-Disposition') ?? '';
      const encoded = /filename\*=UTF-8''([^;]+)/i.exec(disposition)?.[1];
      const filename = encoded === undefined
        ? /filename="([^"]+)"/i.exec(disposition)?.[1] ?? /filename=([^;\s]+)/i.exec(disposition)?.[1]
        : decodeURIComponent(encoded);
      if (filename === undefined || !/^[A-Za-z0-9][A-Za-z0-9_. -]{0,119}\.ics$/i.test(filename)) {
        throw new ApiError('response', 'The server returned an invalid calendar filename.');
      }
      const content = await response.arrayBuffer();
      auth.signal.throwIfAborted();
      const text = new TextDecoder('utf-8', { fatal: true }).decode(content);
      if (content.byteLength > 8 * 1024 * 1024 || !text.startsWith('BEGIN:VCALENDAR\r\n') || !text.endsWith('END:VCALENDAR\r\n')) {
        throw new ApiError('response', 'The server returned an invalid calendar file.');
      }
      return { filename, blob: new Blob([content], { type: 'text/calendar;charset=utf-8' }) };
    } catch (error: unknown) {
      if (auth.signal.aborted) throw new ApiError('cancelled', 'Request cancelled.');
      if (error instanceof ApiError) throw error;
      throw new ApiError('network', 'The calendar download could not be completed. Try again.');
    }
  }

  private async readPdf(docId: string, auth: { token: string; signal: AbortSignal }): Promise<Blob> {
    if (!isDocumentId(docId)) throw new ApiError('response', 'Invalid source reference.');
    try {
      auth.signal.throwIfAborted();
      const response = await this.transport(`${this.origin}/api/v1/documents/${docId}/file`, {
        headers: { Authorization: `Bearer ${auth.token}`, Accept: 'application/pdf' }, signal: auth.signal,
        credentials: 'omit', cache: 'no-store', redirect: 'error', referrerPolicy: 'no-referrer',
      });
      if (!response.ok) {
        let body: unknown = null;
        try { body = JSON.parse(await response.text()); } catch { body = null; }
        throw httpError(response.status, body, response.headers.get('Retry-After'));
      }
      if (response.status !== 200 || !/^application\/pdf(?:\s*;|$)/i.test(response.headers.get('Content-Type') ?? '')) throw new ApiError('response', 'The server did not return a private PDF.');
      const bytes = await response.arrayBuffer(); auth.signal.throwIfAborted();
      if (bytes.byteLength < 5 || bytes.byteLength > 20 * 1024 * 1024 || new TextDecoder().decode(bytes.slice(0, 5)) !== '%PDF-') throw new ApiError('response', 'The server returned an invalid PDF.');
      return new Blob([bytes], { type: 'application/pdf' });
    } catch (error: unknown) {
      if (auth.signal.aborted) throw new ApiError('cancelled', 'Request cancelled.');
      if (error instanceof ApiError) throw error;
      throw new ApiError('network', 'The private PDF could not be loaded. Try again.');
    }
  }
}
