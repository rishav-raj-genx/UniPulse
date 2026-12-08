export type Role = 'student' | 'cr' | 'faculty';
export type Semester = 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8;

export interface StudentTokenRequest { branch: 'CSE_AIML'; semester: Semester }
export interface StaffTokenRequest extends StudentTokenRequest { passcode: string }
export type LoginInput =
  | { role: 'student'; payload: StudentTokenRequest }
  | { role: 'cr' | 'faculty'; payload: StaffTokenRequest };

export interface PublicPrincipal {
  subject: string;
  role: Role;
  branch: 'CSE_AIML';
  semester: Semester;
  expires_at: string;
}

export interface ApiTokenResponse {
  access_token: string;
  token_type: 'bearer';
  expires_in: number;
  principal: PublicPrincipal;
}

export interface ApiErrorResponse {
  error: { code: string; message: string; trace_id: string };
}

export interface Capabilities {
  protocols: 'rest-v1'[];
  calculation_version: 1;
  citation_rule_version: 2;
  rag_mode: 'extractive' | 'live';
  search_backend: 'local' | 'azure';
  local_model_ready: boolean;
  remote_ai_enabled: boolean;
  remote_capability_verified: false;
  cr_login_enabled: boolean;
  faculty_login_enabled: boolean;
  degraded_reasons: string[];
}

export type RemoteState<T> =
  | { status: 'idle' | 'loading' }
  | { status: 'ready'; data: T }
  | { status: 'error'; message: string };

export function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

export function exactKeys(value: Record<string, unknown>, keys: readonly string[]): boolean {
  return Object.keys(value).length === keys.length && keys.every((key) => Object.hasOwn(value, key));
}

export function isRole(value: unknown): value is Role {
  return value === 'student' || value === 'cr' || value === 'faculty';
}

function isSemester(value: unknown): value is Semester {
  return value === 1 || value === 2 || value === 3 || value === 4 ||
    value === 5 || value === 6 || value === 7 || value === 8;
}

export interface AttendanceInput { classes_held: number; classes_attended: number; min_required_pct?: number }
export interface AttendanceScenario extends AttendanceInput { future_attended?: number; future_missed?: number }
export interface AttendanceResult {
  current_pct: number | null;
  target_pct: number;
  status: 'no_classes' | 'met' | 'below';
  recovery_classes: number;
  safe_absences: number;
  margin_classes: number;
  calculation_version: 1;
}
export interface AttendanceUpdate extends AttendanceInput { expected_version: number }
export interface AttendanceView extends AttendanceInput {
  course_id: string; min_required_pct: number; version: number; calculation: AttendanceResult;
}
export type EventKind = 'exam' | 'lab' | 'class' | 'holiday';
export type Provenance = 'synthetic' | 'manual' | 'official';
export interface SourceReference { doc_id: string; page: number }
export interface EventMetadata {
  event_id: string; branch: 'CSE_AIML'; semester: Semester; kind: EventKind; title: string;
  description: string; allowed_roles: Role[]; provenance: Provenance;
  source_doc_id: string | null; source_page: number | null; version: number;
}
export type Occurrence = EventMetadata & { occurrence_id: string; starts_at: string; ends_at: string } & (
  | { all_day: false; start_date: null; end_date: null }
  | { all_day: true; start_date: string; end_date: string }
);
export interface WeeklyRecurrence {
  weekdays: number[]; local_start: string; local_end: string; timezone: 'Asia/Kolkata'; until: string; exclusions: string[];
}
export interface CampusEvent extends EventMetadata {
  starts_at: string | null; ends_at: string | null; start_date: string | null; end_date: string | null;
  recurrence: WeeklyRecurrence | null;
}
export type EventCreate = { kind: EventKind; title: string; description: string; provenance: 'manual' } & (
  | { starts_at: string; ends_at: string; start_date?: never; end_date?: never }
  | { start_date: string; end_date: string; starts_at?: never; ends_at?: never }
);
export interface EventTitleUpdate { expected_version: number; title: string }
export type ConflictType = 'exam_exam' | 'exam_lab' | 'lab_lab' | 'class_overlap' | 'holiday_overlap';
export interface Conflict {
  conflict_id: string; pair_ids: [string, string]; event_ids: [string, string];
  branch: 'CSE_AIML'; semester: Semester; starts_at: string; ends_at: string;
  type: ConflictType; severity: 'blocking' | 'warning'; provenance: [Provenance, Provenance];
  source_references: [SourceReference | null, SourceReference | null];
}
export interface ScheduleWindow { from: string; to: string; kind?: EventKind }
export interface CalendarDownload { blob: Blob; filename: string }

export const ABSTENTION = 'Not specified in indexed circulars.';
export const degradedReasons = [
  'PROVIDER_UNAVAILABLE', 'PROVIDER_CONFIGURATION', 'PROVIDER_DISABLED', 'FREE_ELIGIBILITY_UNVERIFIED',
  'MODEL_CAPABILITY_UNVERIFIED', 'PROVIDER_RATE_LIMIT', 'PROVIDER_503', 'PROVIDER_TIMEOUT',
  'PROVIDER_INVALID_RESPONSE', 'PROVIDER_CIRCUIT_OPEN', 'CORPUS_CHANGED', 'LOCAL_MODEL_UNAVAILABLE',
  'EMBEDDING_MISMATCH', 'AZURE_UNAVAILABLE', 'AZURE_CONFIGURATION', 'AZURE_STALE', 'SEMANTIC_UNAVAILABLE',
] as const;
export type DegradedReason = typeof degradedReasons[number];
export interface Citation {
  doc_id: string; page: number; chunk_id: string; document_version: number; title: string; excerpt: string;
}
interface AnswerMetadata {
  text: string; citations: Citation[]; cache_hit: boolean; corpus_generation: number;
  degraded_reason: DegradedReason | null; trace_id: string;
}
export type Answer = AnswerMetadata & (
  | { mode: 'generated'; provider: 'gemini' | 'groq'; model: string }
  | { mode: 'extractive' | 'abstained'; provider: null; model: null }
);
export interface ChatQuestion { question: string }
export interface DocumentPage {
  doc_id: string; page: number; document_version: number; title: string; text: string;
  provenance: Provenance; source_url: string | null; pdf_endpoint: string;
}

export function trimQuestion(value: string): string {
  const whitespace = (point: string): boolean => {
    const code = point.codePointAt(0) ?? -1;
    return (code >= 9 && code <= 13) || (code >= 28 && code <= 32) || code === 133 || code === 160 || code === 5760 ||
      (code >= 8192 && code <= 8202) || code === 8232 || code === 8233 || code === 8239 || code === 8287 || code === 12288;
  };
  const points = Array.from(value); let start = 0; let end = points.length;
  while (start < end && whitespace(points[start] ?? '')) start++;
  while (end > start && whitespace(points[end - 1] ?? '')) end--;
  return points.slice(start, end).join('');
}
export function normalizeQuestion(value: string): string {
  const question = trimQuestion(value);
  const points = Array.from(question);
  if (points.length < 1 || points.length > 500 || points.some((point) => {
    const code = point.codePointAt(0) ?? 0; return code >= 0xd800 && code <= 0xdfff;
  })) throw new Error('Enter a question of 1–500 Unicode code points after trimming.');
  return question;
}

export function isDocumentId(value: unknown): value is string {
  return typeof value === 'string' && /^[A-Z0-9_-]{1,64}$/.test(value);
}
export function isCitation(value: unknown): value is Citation {
  return isRecord(value) && exactKeys(value, ['doc_id', 'page', 'chunk_id', 'document_version', 'title', 'excerpt']) &&
    isDocumentId(value.doc_id) && isDocumentId(value.chunk_id) && integer(value.page, 1, 300) && integer(value.document_version, 1) &&
    typeof value.title === 'string' && Array.from(value.title).length >= 1 && Array.from(value.title).length <= 120 &&
    typeof value.excerpt === 'string' && Array.from(value.excerpt).length >= 1 && Array.from(value.excerpt).length <= 1200;
}
export function citationForTag(tag: string, citations: readonly Citation[]): Citation | undefined {
  const match = /^\[([A-Z0-9_-]{1,64}):p\.([1-9][0-9]{0,2})\]$/.exec(tag);
  return match ? citations.find((citation) => citation.doc_id === match[1] && citation.page === Number(match[2])) : undefined;
}
export function isAnswer(value: unknown): value is Answer {
  if (!isRecord(value) || !exactKeys(value, ['text', 'citations', 'mode', 'provider', 'model', 'cache_hit', 'corpus_generation', 'degraded_reason', 'trace_id']) ||
    typeof value.text !== 'string' || Array.from(value.text).length < 1 || Array.from(value.text).length > 4000 ||
    !Array.isArray(value.citations) || value.citations.length > 64 || !value.citations.every(isCitation) ||
    new Set(value.citations.map((citation) => citation.chunk_id)).size !== value.citations.length ||
    typeof value.cache_hit !== 'boolean' || !integer(value.corpus_generation) ||
    !(value.degraded_reason === null || degradedReasons.some((reason) => reason === value.degraded_reason)) ||
    typeof value.trace_id !== 'string' || !/^[a-f0-9]{32}$/.test(value.trace_id)) return false;
  if (value.mode === 'abstained') return value.text === ABSTENTION && value.citations.length === 0 && value.provider === null && value.model === null;
  if (value.text.includes(ABSTENTION) || value.citations.length === 0) return false;
  const text = value.text;
  const citations = value.citations;
  const tags = text.match(/\[[^\]\r\n]*:p\.[^\]\r\n]*\]/g) ?? [];
  if (tags.length === 0 || tags.some((tag) => !citationForTag(tag, citations)) || citations.some((citation) => !text.includes(`[${citation.doc_id}:p.${String(citation.page)}]`))) return false;
  if (citations.some((citation) => citations.some((other) => other.doc_id === citation.doc_id && other.document_version !== citation.document_version))) return false;
  return value.mode === 'extractive' ? value.provider === null && value.model === null
    : value.mode === 'generated' && (value.provider === 'gemini' || value.provider === 'groq') && typeof value.model === 'string' && value.model.length > 0;
}
export function isDocumentPage(value: unknown): value is DocumentPage {
  return isRecord(value) && exactKeys(value, ['doc_id', 'page', 'document_version', 'title', 'text', 'provenance', 'source_url', 'pdf_endpoint']) &&
    isDocumentId(value.doc_id) && integer(value.page, 1, 300) && integer(value.document_version, 1) &&
    typeof value.title === 'string' && typeof value.text === 'string' && isProvenance(value.provenance) &&
    (value.source_url === null || typeof value.source_url === 'string') && value.pdf_endpoint === `/api/v1/documents/${value.doc_id}/file`;
}

export function isCourseId(value: unknown): value is string {
  return typeof value === 'string' && /^[A-Z0-9_-]{1,32}$/.test(value);
}
export function isUuid(value: unknown): value is string {
  return typeof value === 'string' && /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/.test(value);
}
export function isTimestamp(value: unknown): value is string {
  return typeof value === 'string' && /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$/.test(value) && Number.isFinite(Date.parse(value));
}
export function isDate(value: unknown): value is string {
  return typeof value === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(value) &&
    Number.isFinite(Date.parse(value)) && new Date(value).toISOString().slice(0, 10) === value;
}
function integer(value: unknown, minimum = 0, maximum = Number.MAX_SAFE_INTEGER): value is number {
  return typeof value === 'number' && Number.isSafeInteger(value) && value >= minimum && value <= maximum;
}
function percentage(value: unknown): value is number {
  return typeof value === 'number' && value >= 1 && value <= 99.9 && /^\d+(?:\.\d{1,3})?$/.test(String(value));
}
export function isAttendanceResult(value: unknown): value is AttendanceResult {
  return isRecord(value) && exactKeys(value, ['current_pct', 'target_pct', 'status', 'recovery_classes', 'safe_absences', 'margin_classes', 'calculation_version']) &&
    (value.current_pct === null || (typeof value.current_pct === 'number' && Number.isFinite(value.current_pct) && value.current_pct >= 0 && value.current_pct <= 100)) &&
    percentage(value.target_pct) && (value.status === 'no_classes' || value.status === 'met' || value.status === 'below') &&
    integer(value.recovery_classes) && integer(value.safe_absences) && integer(value.margin_classes, -100000) && value.calculation_version === 1;
}
export function isAttendanceView(value: unknown): value is AttendanceView {
  return isRecord(value) && exactKeys(value, ['course_id', 'classes_held', 'classes_attended', 'min_required_pct', 'version', 'calculation']) &&
    isCourseId(value.course_id) && integer(value.classes_held, 0, 100000) && integer(value.classes_attended, 0, value.classes_held) &&
    percentage(value.min_required_pct) && integer(value.version, 1) && isAttendanceResult(value.calculation);
}
export function isAttendanceList(value: unknown): value is AttendanceView[] {
  return Array.isArray(value) && value.every(isAttendanceView) && new Set(value.map((item) => item.course_id)).size === value.length;
}
export function isEventKind(value: unknown): value is EventKind {
  return value === 'exam' || value === 'lab' || value === 'class' || value === 'holiday';
}
function isProvenance(value: unknown): value is Provenance {
  return value === 'synthetic' || value === 'manual' || value === 'official';
}
function sourcePair(value: Record<string, unknown>): boolean {
  return (value.source_doc_id === null && value.source_page === null) ||
    (typeof value.source_doc_id === 'string' && /^[A-Za-z0-9_-]{1,128}$/.test(value.source_doc_id) && integer(value.source_page, 1, 300));
}
function isEventMetadata(value: Record<string, unknown>): boolean {
  return isUuid(value.event_id) && value.branch === 'CSE_AIML' && isSemester(value.semester) && isEventKind(value.kind) &&
    typeof value.title === 'string' && Array.from(value.title).length >= 1 && Array.from(value.title).length <= 120 &&
    typeof value.description === 'string' && Array.from(value.description).length <= 500 &&
    Array.isArray(value.allowed_roles) && value.allowed_roles.length >= 1 && value.allowed_roles.length <= 3 && value.allowed_roles.every(isRole) &&
    new Set(value.allowed_roles).size === value.allowed_roles.length && isProvenance(value.provenance) && sourcePair(value) &&
    (value.provenance !== 'official' || value.source_doc_id !== null) && integer(value.version, 1);
}
const metadataKeys = ['event_id', 'branch', 'semester', 'kind', 'title', 'description', 'allowed_roles', 'provenance', 'source_doc_id', 'source_page', 'version'];
export function isOccurrence(value: unknown): value is Occurrence {
  return isRecord(value) && exactKeys(value, [...metadataKeys, 'occurrence_id', 'starts_at', 'ends_at', 'all_day', 'start_date', 'end_date']) &&
    isEventMetadata(value) && isUuid(value.occurrence_id) && isTimestamp(value.starts_at) && isTimestamp(value.ends_at) &&
    Date.parse(value.ends_at) > Date.parse(value.starts_at) && typeof value.all_day === 'boolean' &&
    (value.all_day ? isDate(value.start_date) && isDate(value.end_date) && value.end_date > value.start_date
      : value.start_date === null && value.end_date === null);
}
export function isOccurrenceList(value: unknown): value is Occurrence[] {
  return Array.isArray(value) && value.length <= 1000 && value.every(isOccurrence) && new Set(value.map((item) => item.occurrence_id)).size === value.length;
}
function isRecurrence(value: unknown): value is WeeklyRecurrence {
  return isRecord(value) && exactKeys(value, ['weekdays', 'local_start', 'local_end', 'timezone', 'until', 'exclusions']) &&
    Array.isArray(value.weekdays) && value.weekdays.length >= 1 && value.weekdays.length <= 7 && value.weekdays.every((day: unknown) => integer(day, 0, 6)) &&
    typeof value.local_start === 'string' && /^\d{2}:\d{2}:\d{2}$/.test(value.local_start) && typeof value.local_end === 'string' && /^\d{2}:\d{2}:\d{2}$/.test(value.local_end) &&
    value.timezone === 'Asia/Kolkata' && isDate(value.until) && Array.isArray(value.exclusions) && value.exclusions.length <= 366 && value.exclusions.every(isDate);
}
export function isCampusEvent(value: unknown): value is CampusEvent {
  return isRecord(value) && exactKeys(value, [...metadataKeys, 'starts_at', 'ends_at', 'start_date', 'end_date', 'recurrence']) && isEventMetadata(value) &&
    ((isTimestamp(value.starts_at) && isTimestamp(value.ends_at) && Date.parse(value.ends_at) > Date.parse(value.starts_at) && value.start_date === null && value.end_date === null && (value.recurrence === null || isRecurrence(value.recurrence))) ||
      (value.starts_at === null && value.ends_at === null && isDate(value.start_date) && isDate(value.end_date) && value.end_date > value.start_date && value.recurrence === null));
}
function sourceReference(value: unknown): value is SourceReference | null {
  return value === null || (isRecord(value) && exactKeys(value, ['doc_id', 'page']) && typeof value.doc_id === 'string' && /^[A-Za-z0-9_-]{1,128}$/.test(value.doc_id) && integer(value.page, 1, 300));
}
export function isConflict(value: unknown): value is Conflict {
  return isRecord(value) && exactKeys(value, ['conflict_id', 'pair_ids', 'event_ids', 'branch', 'semester', 'starts_at', 'ends_at', 'type', 'severity', 'provenance', 'source_references']) &&
    isUuid(value.conflict_id) && Array.isArray(value.pair_ids) && value.pair_ids.length === 2 && value.pair_ids.every(isUuid) && value.pair_ids[0] !== value.pair_ids[1] &&
    Array.isArray(value.event_ids) && value.event_ids.length === 2 && value.event_ids.every(isUuid) && value.event_ids[0] !== value.event_ids[1] &&
    value.branch === 'CSE_AIML' && isSemester(value.semester) && isTimestamp(value.starts_at) && isTimestamp(value.ends_at) && Date.parse(value.ends_at) > Date.parse(value.starts_at) &&
    (value.type === 'exam_exam' || value.type === 'exam_lab' || value.type === 'lab_lab' || value.type === 'class_overlap' || value.type === 'holiday_overlap') &&
    (value.severity === 'blocking' || value.severity === 'warning') && Array.isArray(value.provenance) && value.provenance.length === 2 && value.provenance.every(isProvenance) &&
    Array.isArray(value.source_references) && value.source_references.length === 2 && value.source_references.every(sourceReference);
}
export function isConflictList(value: unknown): value is Conflict[] {
  return Array.isArray(value) && value.every(isConflict);
}

export function isPublicPrincipal(value: unknown): value is PublicPrincipal {
  return isRecord(value) && exactKeys(value, ['subject', 'role', 'branch', 'semester', 'expires_at']) &&
    typeof value.subject === 'string' && /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/.test(value.subject) &&
    isRole(value.role) && value.branch === 'CSE_AIML' && isSemester(value.semester) &&
    typeof value.expires_at === 'string' &&
    /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})$/.test(value.expires_at) &&
    Number.isFinite(Date.parse(value.expires_at));
}

export function isTokenResponse(value: unknown): value is ApiTokenResponse {
  return isRecord(value) && exactKeys(value, ['access_token', 'token_type', 'expires_in', 'principal']) &&
    typeof value.access_token === 'string' && /^[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+$/.test(value.access_token) &&
    value.access_token.length <= 65536 && value.token_type === 'bearer' &&
    typeof value.expires_in === 'number' && Number.isSafeInteger(value.expires_in) && value.expires_in > 0 &&
    isPublicPrincipal(value.principal);
}

export function isApiErrorResponse(value: unknown): value is ApiErrorResponse {
  return isRecord(value) && exactKeys(value, ['error']) && isRecord(value.error) &&
    exactKeys(value.error, ['code', 'message', 'trace_id']) &&
    typeof value.error.code === 'string' && typeof value.error.message === 'string' &&
    typeof value.error.trace_id === 'string' && /^[0-9a-f]{32}$/.test(value.error.trace_id);
}

export function isCapabilities(value: unknown): value is Capabilities {
  return isRecord(value) && exactKeys(value, [
    'protocols', 'calculation_version', 'citation_rule_version', 'rag_mode', 'search_backend',
    'local_model_ready', 'remote_ai_enabled', 'remote_capability_verified', 'cr_login_enabled',
    'faculty_login_enabled', 'degraded_reasons',
  ]) && Array.isArray(value.protocols) && value.protocols.every((item: unknown) => item === 'rest-v1') &&
    value.calculation_version === 1 && value.citation_rule_version === 2 &&
    (value.rag_mode === 'extractive' || value.rag_mode === 'live') &&
    (value.search_backend === 'local' || value.search_backend === 'azure') &&
    typeof value.local_model_ready === 'boolean' && typeof value.remote_ai_enabled === 'boolean' &&
    value.remote_capability_verified === false && typeof value.cr_login_enabled === 'boolean' &&
    typeof value.faculty_login_enabled === 'boolean' && Array.isArray(value.degraded_reasons) &&
    value.degraded_reasons.every((item: unknown) => typeof item === 'string');
}
