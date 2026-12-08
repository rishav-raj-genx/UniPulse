# UniPulse contracts — Phase 3 REST, MCP and Telegram implemented

Current status: **Phase 3 / Prompt 3.6 local PASS**, 2026-12-06 (Asia/Kolkata). The final audit section and [Phase 3 evidence](evidence/phase-3.md#prompt-36--final-audit-and-gap-closure) supersede historical absence/schema/OpenAPI/count statements below. Schema is now **6 / 18 tables**; prompt 1/model manifest 1/preprocessing v1/citation rule 2 unchanged. Next: **fresh chat Prompt 4.1 only**. No frontend/deployment scaffold, live webhook registration, real message, commit or push. This is a local implementation gate, not public-launch verification.

## Package and configuration

Python 3.12 src package `unipulse` exports `Settings`, `ConfigurationError`, `DomainError`, `ErrorCode`, `Role`, `Branch`, `Semester`, `StrictSemester`, `StrictInteger`, `FiniteFloat`, `FiniteDecimal`, `CourseId`, `StrictModel`, and `Principal`.

`Settings(*, env_file: Path | None = None, **values: object)` validates configuration explicitly. `Settings.load(env_file: Path | None = None) -> Self` is the file-loading convenience API. Importing the package creates no Settings instance, database, application data directories, network connection, or provider client. No dotenv file is read by default, including in test mode. Explicit values override the process environment, which overrides the explicitly selected dotenv file, which overrides defaults. Process environment names are case-insensitive; explicit Python field names use lowercase snake_case. Unknown explicit fields and unknown dotenv application keys are rejected; unrelated process environment keys are ignored.

All C2 runtime fields appear in `.env.example` with safe defaults and empty secret/model placeholders. Deployment-only `API_DOMAIN`, `ACME_EMAIL`, `CLOUDFLARE_*` and `DEPLOY_*` names are documented there but excluded from application Settings; they are ignored when reading a combined dotenv file and rejected as explicit Settings fields. This does not implement deployment. `VITE_API_BASE_URL` is the only future browser environment value. No auth/provider secret may enter the browser build.

Configuration errors become `ConfigurationError` with code `configuration_invalid` and fixed text, with source exception display suppressed. Settings repr/str are fully redacted. Secret fields use `SecretStr`, are omitted from default Python/JSON serialization, and require explicit `get_secret_value()` access by trusted code. Do not dump internal model dictionaries, traceback locals, environment sources, or underlying exceptions. Secrets must never be put into URL userinfo/query/fragment fields.

`JWT_SECRET` is required in every Settings instance, including tests; tests supply fresh in-memory secrets. It must contain at least 32 UTF-8 bytes, at least 16 distinct characters, no periodic repetition, and no known example/password markers. This is a weak-value rejection heuristic, not a proof of entropy: generate operator secrets with `secrets.token_urlsafe(32)` or a stronger random source. HS256 is a fixed constant, not an environment option. Local `.env` is ignored and mode 0600; the example never includes a generated secret.

`cr_login_enabled: bool` and `faculty_login_enabled: bool` are false for empty hashes. Nonempty hashes must have an Argon2id version-19 encoding, salt/digest structure and parseable parameters. Server-side passcode verification and token issuance are implemented in the authentication services below; no transport routes exist yet.

JSON-list environment fields `CORS_ORIGINS`, `ALLOWED_HOSTS` and `TRUSTED_PROXY_CIDRS` reject malformed JSON, objects, null and nonstring elements. They normalize to immutable tuples detached from caller lists; frozen Settings blocks reassignment as well as in-place mutation. DNS/IP host syntax is validated, control/percent characters and ambiguous legacy numeric hosts are rejected, and production loopback detection includes a trailing DNS dot. Origins are exact HTTP(S) origins without wildcards, credentials, queries or fragments. HTTP is allowed only for development loopback URLs (test fixtures may retain default loopback CORS); explicitly supplied public/API browser loopback URLs are development-only. Hosts must be explicit without schemes, ports or wildcards. Proxy CIDRs must be internal networks; a default route is rejected.

Production requires absolute DB/document/model paths strictly beneath `/data`, explicit nonloopback hosts and HTTPS origins, and nonempty HTTPS public API/web/browser origins. Azure selection requires HTTPS endpoint and key. Optional live generation or Gemini embedding requires both remote-AI/free-tier flags and the corresponding credentials and explicit models. These flags do not prove free eligibility, authorize spending, or make any provider calls. Gemini model defaults are empty; the Groq model is only the requested fallback from C2. Telegram stays disabled when both credentials are empty; partial configuration or a malformed 32–256-character webhook secret is rejected. None of these validations implement future services.

Named C2 bounds are exported from `unipulse.config`: access-token and clock-leeway seconds; response-cache lifetime; question bounds; HTTP/PDF limits; chunk/overlap and embedding batch sizes; retrieval limits/RRF; answer limits; event query/title/description limits; attendance count bound; local embedding dimensions; fixed JWT algorithm. Their values follow `prompts.md` C2 and cannot be configured through extra environment fields.

## Identity and strict values

- `Role = Literal["student", "cr", "faculty"]`.
- `Branch = Literal["CSE_AIML"]`.
- `Semester = Literal[1,2,3,4,5,6,7,8]`; `StrictSemester` additionally rejects booleans, strings and fractions before literal validation.
- `StrictInteger` rejects bools, floats and strings. `FiniteFloat` rejects booleans, strings, NaN and infinities; Pydantic permits integer numeric inputs for floats. `FiniteDecimal` accepts finite Decimal objects only.
- `CourseId` is a strict string matching `[A-Z0-9_-]{1,32}`; a valid ID makes no institutional approval claim.
- `StrictModel` rejects extra fields, hides input values in rendered validation errors, and validates assignment. Numeric fields must use the strict finite aliases.
- `Principal(subject: UUID, role: Role, branch: Branch, semester: StrictSemester, jti: UUID, expires_at: datetime)` is immutable, rejects extra fields, and normalizes timezone-aware expiry to UTC. Naive expiry is rejected. UUID strings are accepted through model validation.

Principal is a typed value, not authentication evidence. Only the authentication verification boundary, which verifies the JWT and active session state, may supply a request principal to trusted services. The general model accepts semesters 1–8; actual issuance and token verification are restricted to CSE_AIML/3. JWT verification and issuance are implemented below; routes and a role hierarchy are not implemented. Schema-v1 session storage is described below.

`ErrorCode` is a string enum: `configuration_invalid`, `validation_failed`, `unauthenticated`, `forbidden`, `not_found`, `conflict`. `DomainError(code: ErrorCode)` exposes `.code` and fixed sanitized text; callers cannot provide arbitrary error payloads. `ConfigurationError()` fixes the configuration code. Pydantic validation errors for domain models must be sanitized at future transport boundaries; do not expose their raw `.errors()` data to clients.

## Test and scope boundary

Pytest disables network sockets by default and permits Unix sockets for asyncio. The `loopback` marker is registered and deselected by default; explicitly selecting it will be required for future local integration tests. Fixtures remove only application environment names, change into pytest's temporary directory, and generate a redacted in-memory SecretStr. They never load the repository's real `.env`. No global collection ignore hides future integration tests.

Runtime dependencies currently used: Pydantic, pydantic-settings, argon2-cffi and PyJWT (HS256; no asymmetric crypto extra). Dev tools include Ruff, strict mypy, pytest, pytest-asyncio, pytest-socket and icalendar for independent calendar parse-back tests. `uv.lock` pins the resolved environment. Schema-v1 storage, seeding, authentication, local telemetry, attendance, scheduling and calendar export are implemented. Provider calls and HTTP/CLI wiring remain unimplemented.

## Schema version 1 and connection ownership

`unipulse.db.Database(path: Path, *, clock: Callable[[], datetime] = utc_now)` does not open/create a database or create directories at construction; it resolves the supplied filesystem path. `initialize() -> None` explicitly creates/migrates the database; `connect() -> Iterator[sqlite3.Connection]` is a context manager that owns, rolls back unfinished work on, and closes each connection. Repositories open independent connections for each operation; connections retain SQLite's default thread affinity and are never shared between threads.

Supported deployment: one process/worker/replica and a local persistent filesystem. Memory databases, SQLite file URIs and UNC-style paths are rejected. A portable path API cannot prove a mount is local; the operator must not place the database on NFS/SMB/network volumes. Newly created DB files have mode 0600; existing files are preserved, with permissions remaining an operator responsibility. The application never opens an existing operator DB in these tests.

Every connection checks `PRAGMA user_version` before changing journal settings, rejecting all versions other than 0 and 1 through `SchemaVersionError` without modifying that database. Connections enable and verify file-backed WAL, enable foreign keys, set busy_timeout=5000 and synchronous=NORMAL. Version 0 is migrated with individual DDL statements and the version change in one `BEGIN IMMEDIATE` transaction; no executescript implicit commit, drop/recreate or destructive repair is used. Rerunning version 1 is a no-op. Invalid existing version-0 schemas fail transactionally instead of being replaced.

`transaction(connection) -> Iterator[None]` is a context manager: it retries only acquiring the writer lock, at most three attempts with 25/50ms delays and the connection's busy timeout (about 15.075 seconds total waiting at most under the default timeout, excluding OS scheduling). It never replays a transaction body. Nonbusy operational failures propagate. Exhausted busy/locked operations raise `DatabaseBusyError`, a sanitized conflict-domain error with `status_code=503`; this is a transport hint, not an implemented HTTP route. Nested write transactions are rejected. Failure or cancellation rolls back; the original exception propagates. No network or provider work runs in a write transaction. `utc_text(datetime) -> str` rejects naive timestamps and stores fixed-width UTC `YYYY-MM-DDTHH:MM:SS.ffffffZ` values. The clock is injectable for session/authorization boundary tests.

The four v1 tables are SQLite STRICT tables:

| Table | Key, stored fields and constraints | Indexes / relationships |
| --- | --- | --- |
| `auth_sessions` | UUID jti PK and UUID subject; literal role/branch and semester 1–8; issued/expires/revoked UTC timestamps, expiry after issue and revocation not before issue | `(subject,expires_at)` and `expires_at` indexes |
| `attendance` | `(subject,course_id)` PK; strict integer held/attended, `0 <= attended <= held <= 100000`; target is finite decimal text 1.0–99.9 with at most three decimal places; positive integer version | Owner/course lookup uses composite PK |
| `events` | UUID event_id PK; branch/semester; exam/lab/class/holiday; bounded title/description; either UTC timed start/end or exclusive-end all-day IST dates; optional recurrence JSON; canonical nonempty JSON subset of literal allowed roles; synthetic/manual/official provenance; paired source_doc_id/source_page; positive version | `(branch,semester,starts_at,start_date,event_id)` index; official provenance requires a source reference |
| `spans` | Composite `(trace_id,span_id)` PK; nonzero lowercase hex trace/span/optional parent IDs; bounded safe name/kind, UTC start/end, finite nonnegative duration_ms, ok/error status, object attributes JSON <=4096 chars | `started_at` index; `(trace_id,local_parent_span_id)` deferred FK to spans |

`local_parent_span_id` is a storage-only optional link populated when the parent already exists in the same trace. The logical `parent_span_id` is always preserved: remote parents and child-before-parent completion must not be rejected merely because the parent is absent locally. A nonnull local link must match the logical parent and satisfy the FK. No identity table exists yet: attendance owners are UUIDs, not a foreign key to a nonunique session subject. This avoids deleting personal attendance when a session is revoked or eventually purged. Source references remain paired metadata; a document-table FK belongs to the future document migration, not a nonexistent table.

## Storage models and repository interfaces

New interfaces are imported from their owning modules; the existing package-root exports are preserved.

`AttendanceValues(held: StrictInteger, attended: StrictInteger, target: FiniteDecimal = Decimal('75.0'))` validates counts, target range and precision. `AttendanceRecord` adds `subject: UUID`, `course_id: CourseId`, and positive `version`. Decimal targets are serialized in fixed notation, so valid exponent-form Decimal inputs round-trip. The configured target is not a claim of university policy.

`Event` retains its stored fields and derives shared identity/cohort/ACL/provenance/source/version metadata from EventMetadata. UTC timed and all-day fields are mutually exclusive; end must follow start. WeeklyRecurrence has unique weekdays, IST local times, an inclusive finite until date, unique exclusions and fixed Asia/Kolkata timezone. The initial interval must match, with overnight end on the next IST day when local_end<local_start. Equal local times are rejected. Until/exclusions stay within the finite 366-day bound. Prompt 1.3 APIs expand occurrences and detect conflicts; Prompt 1.4 exports already-authorized occurrences as described below.

`SessionRecord(principal, issued_at, revoked_at)` stores session state. `SpanRecord` validates nonzero trace IDs, aware intervals, finite duration, and a small safe attribute vocabulary (component/outcome labels, count/safe_hash, trace_flags, input_tokens/output_tokens and bridge correlation IDs); free-text payload keys are forbidden, text labels are lexically bounded, counts are nonnegative and hashes are 64 lowercase hex digits. Trusted telemetry must supply metadata labels, never secrets disguised as labels. This storage backs the context propagation, metadata filtering and retention implementation below. Real TraceGuard collector integration remains unverified; arbitrary payload logging is not supported.

All repositories receive `Database`; public user operations require a trusted `Principal`. They check expiry with the injected clock. The principal must already have been verified against JWT and active session state at the authentication boundary described below; these repositories do not turn a caller-constructed Principal into authentication proof.

| Repository | Public methods |
| --- | --- |
| `SessionRepository(database)` | `create(principal, *, issued_at: datetime) -> SessionRecord`; `get(principal) -> SessionRecord | None`; `is_active(principal, *, issued_at: datetime | None = None) -> bool`; `revoke(principal) -> None` |
| `AttendanceRepository(database)` | `get(principal, course_id: str) -> AttendanceRecord | None`; `list(principal) -> list[AttendanceRecord]`; `save(principal, course_id, values: AttendanceValues, *, expected_version: int | None = None) -> AttendanceRecord`; `ensure_courses(principal, course_ids: Sequence[str]) -> int` |
| `EventRepository(database, *, source_resolver: EventSourceResolver | None = None)` | `get(principal, event_id: UUID) -> Event`; `list(principal) -> list[Event]`; `create(principal, event: Event) -> Event`; `update(principal, event: Event, *, expected_version: int) -> Event`; source-backed records fail closed without a resolver |
| `SpanRepository(database, *, context: Literal['local-telemetry'])` | Trusted local storage only: `insert(span: SpanRecord) -> None`; `trace(trace_id: str) -> list[SpanRecord]`; `purge_expired(*, now: datetime, limit: int = 100) -> SpanCleanupResult` |

Session reads/revocation match jti, subject, role, cohort and expiry; activity requires issued <= now < expiry and no revocation. Attendance methods derive the owner from Principal, with no caller-selected owner parameter or implicit CR/faculty override. Event SQL predicates apply role/cohort visibility before returning rows; hidden/missing events return the same sanitized not-found error. Only CR/faculty can create/update within their cohort, and they must be explicitly permitted to see both the existing and proposed event. There is no implied faculty visibility hierarchy.

Attendance inserts require expected_version=None; inserting an existing owner/course is a conflict. Updates compare owner/course/version atomically and increment version. Event creates require version 1; event updates compare the expected stored version and increment it. `VersionConflict` has stable code `conflict`, fixed text and `status_code=409`; no HTTP service is implemented yet. Failed compares never overwrite a row. SQL values are parameterized; SQL text and migrations are static. These storage APIs do not implement attendance calculations or domain scheduling services.

## Synthetic seed and manifest

`unipulse.seed.load_seed(path: Path) -> SeedData` validates bounded synthetic metadata: institution MSOT-HIET, university AKTU, CSE_AIML/3, visibly synthetic course labels and events. Course IDs/display names are fictional and do not establish official course approval. `data/seed.json` has three fictional courses and five deterministic version-1 events with fixed UUIDs and fictional January/February 2030 dates: a finite weekly class, overlapping exam/lab, and a fictional all-day holiday with an overlapping lab. These are demonstration intervals, never official dates, holidays, or cancellation rules.

`seed_database(database: Database, path: Path) -> int` requires an initialized database, uses one transaction and inserts only missing event IDs. It returns the inserted count (5 initially, 0 on rerun); it never updates existing rows. It creates no sessions, passwords, passcodes, privileged identities, spans or attendance. Course metadata remains in the typed seed file; no extra table or future service is scaffolded.

`seed_guest_attendance(database: Database, principal: Principal, path: Path) -> int` is a separate explicit operation for an authenticated student Principal in the seed cohort. It inserts missing zero-held/zero-attended course records only for that principal's subject, with configured target 75.0/version 1; it never copies another user's sample counts or overwrites edits. `ensure_courses` performs the insert-if-missing operation atomically.

`data/official/manifest.json` is exactly `[]`: no official documents, URLs, hashes or ingestion claims exist. Its current contract accepts only an empty manifest; typed nonempty entry schemas and validation belong to the document ingestion prompt. No PDFs, weights, provider calls, migrations for later tables, or real operator DB files were created/read by this prompt.

## Authentication services — Prompt 0.4

Import these services and errors from `unipulse.auth`; the package-root exports remain unchanged. All four services are synchronous and transport-neutral, with explicit injected validated `Settings` and initialized `SessionRepository`. They do not load `.env`, initialize a database, call providers, log credentials, implement rate limiting, or create HTTP/CLI wiring.

| Typed service | Result |
| --- | --- |
| `issue_student_token(request: StudentTokenRequest, *, settings: Settings, sessions: SessionRepository) -> TokenResponse` | Server assigns student; generates independent UUID subject/jti; signs HS256 and persists the active session before returning |
| `issue_staff_token(request: StaffTokenRequest, *, role: StaffRole, settings: Settings, sessions: SessionRepository) -> TokenResponse` | Trusted caller chooses CR/faculty, verifies that role's configured Argon2id hash, then generates fresh identity/session and issues the same one-hour response |
| `verify_token(token: SecretStr, *, settings: Settings, sessions: SessionRepository) -> Principal` | Verifies JWT and its exact active persisted session, or raises sanitized AuthenticationError |
| `revoke_token(token: SecretStr, *, settings: Settings, sessions: SessionRepository) -> None` | Verifies current bearer, then revokes only its current subject/jti/session; subsequent verification fails |

`StaffRole = Literal['cr','faculty']` is an internal service parameter for a future role-specific route; it is never a request field. `StudentTokenRequest` accepts only `branch: Branch` and `semester: StrictSemester`. `StaffTokenRequest` adds a secret, non-repr/nonserialized `passcode: SecretStr` bounded to 12–128 valid UTF-8 characters. Both forbid unknown fields, role/subject/jti overrides, and coercion of semester bool/string/fraction inputs. The services revalidate inputs before side effects. General semester literals remain 1–8 for domain storage, but the only issued/verified cohort is the configured initial CSE_AIML/3. Unsupported issuance cohorts fail validation without creating a session. No new cohort environment knob is introduced.

Student issuance ignores no client-selected role: a role field is invalid, and the service always assigns student. Staff role is chosen by server code, not by passcode contents or a request role. PasswordHasher verifies the selected configured Argon2id hash on the server. An empty hash disables that role; malformed/unusable hashes also fail closed as unavailable. Wrong passcodes produce invalid credentials. Passcodes/hashes are never copied into session rows or tokens. A guest bearer proves only control of its opaque server-generated subject, not enrollment or a verified personal identity; shared staff passcodes grant the configured role without inventing university SSO or recovery.

The issuer converts the injected aware clock to whole UTC seconds, generates UUID subject/jti itself, and signs using PyJWT. Claims are exactly sub, jti, role, branch, semester, iss, aud, exp, iat, nbf. `iat == nbf`; `exp == iat + 3600`. Every login creates a fresh subject and session, including staff. A failed session insert propagates the storage error without returning an unpersisted token. SQLite transaction ownership remains in the repository; Argon2 verification/signing happens outside its write transaction.

Verification always uses PyJWT signature verification with `algorithms=['HS256']`, configured issuer and single audience, all registered-claim checks explicitly enabled, all ten claims required and 30 seconds of clock tolerance. There is no unverified decode or alternate-algorithm fallback. `TokenClaims` then requires strict integer NumericDates, canonical UUID strings, literal role/branch/cohort, no unknown claims, the exact one-hour issuer profile and matching iat/nbf. Invalid JSON/JWT/schema/date errors become a fixed invalid-token error with underlying exception display suppressed. Bearer input is SecretStr and limited to 64 KiB using the existing body-size bound; no question-length truncation applies.

`SessionRepository.get` matches jti, subject, role, branch, semester and exact expiry. `is_active(principal, *, issued_at: datetime | None = None)` additionally compares issued_at when supplied by token verification, checks no revocation, and requires stored issued_at <= injected now < stored expiry. JWT clock tolerance never revives a revoked, missing, changed, not-yet-started or expired server session. The database session's one-hour absolute deadline is authoritative even when the JWT library's 30-second expiration tolerance alone would accept the bearer. Clock-tolerance tests isolate the library clock from session clock to test the exact -30/-31 and exp+29/exp+30 boundaries; separate tests prove the stricter server-session deadline. Default repository callers retain their existing expiry policy.

`AuthErrorCode` and `AuthenticationError(code)` are defined in auth.py, keeping existing `DomainError`/`ErrorCode` unchanged. Errors expose stable `.code`, `.status_code` and fixed sanitized text: invalid_token/401, invalid_credentials/401, role_disabled/503. They do not echo a role's passcode, hash, signing key, raw token or provider exception. Future transports must map AuthenticationError alongside DomainError, provide a Bearer challenge for 401, sanitize request-validation errors, and apply C9's auth issuance limits across all three routes. No such transport protections are claimed implemented here.

`PublicPrincipal` contains only subject, role, branch, semester and aware UTC expires_at, with no jti. `TokenResponse` contains access_token (SecretStr, excluded from repr/default serialization), token_type='bearer', expires_in=3600 and PublicPrincipal. Explicit `TokenResponse.to_payload() -> TokenPayload` is the deliberate bearer-disclosure boundary for the future token response: it returns JSON-compatible typed fields including the actual bearer, and must never be logged. Default `model_dump`/JSON output omits the bearer; a future token route must use `to_payload()`. PublicPrincipalPayload/TokenPayload are TypedDict contracts. Authentication/me should use PublicPrincipal rather than serializing the internal Principal.

Tests use fresh in-memory SecretStr values, actual Argon2 verification, real PyJWT signing/verification and disposable SQLite session storage. Only the JWT library clock is monkeypatched to match the injected test clock; no cryptographic checks are disabled. Tests cover forged/unsigned/wrong-algorithm signatures, bad issuer/audience, all missing claims, invalid enums/UUIDs/cohorts/strict dates, future/expired tokens, TTL/nbf profile, claim-versus-stored identity/role/issue-time mismatches, revocation/deletion/expiry, wrong/disabled/role-specific passcodes, strict role-free request schemas, unique guest subjects, owner isolation, failed persistence and safe secret surfaces. The auth tests do not access real `.env`, operator DBs, providers, API routes or frontend passcode logic. Telemetry has its own implementation and tests below.

## Local telemetry — Prompt 0.5

`unipulse.telemetry.Telemetry(database, *, backend='auto', traceguard_path=None, bridge=None, writer=None, diagnostic=None)` receives an initialized Database explicitly. `Telemetry.from_settings(settings, database)` uses only validated operator configuration. Construction and module import do not connect to the database, import TraceGuard, load `.env` or install anything. There is no global configured singleton. `.current -> SpanContext | None`, `.traceparent -> str | None`, `.bridge_available -> bool` and `.diagnostics -> tuple[DiagnosticCode, ...]` expose safe state. A bridge is discovered lazily on first completed span; its availability property does not trigger imports.

| API | Contract |
| --- | --- |
| `start_span(name: str, kind: SpanKind = 'internal', parent: SpanContext | str | ParentPolicy | None = None, *, attributes: Mapping[str, object] | None = None)` | Synchronous context manager yielding immutable SpanContext |
| `astart_span(...)` | Async context manager with the same parameters/result; completion I/O runs in a thread |
| `trace_call(name: str, kind: SpanKind = 'internal')` | Decorator preserving Callable[P,R], runtime signature/name and native async behavior; async wrappers use astart_span |
| `record_usage(*, input_tokens: int = 0, output_tokens: int = 0) -> None` | Atomic accumulation of bounded nonnegative integer counts in the active span; invalid/no-active usage emits one safe diagnostic |
| `resolve_parent(http_traceparent: str | None = None, mcp_traceparent: str | None = None)` | Returns a validated SpanContext, explicit ParentPolicy.ROOT on invalid input, or None when both absent; conflicting valid wire values raise sanitized TraceContextConflict/status_code=400 before work |
| `parse_traceparent(value: object) -> SpanContext | None` | Pure validation with no logging, configuration or database access |

Use `with start_span` in synchronous code and `async with astart_span` in asynchronous code. The sync API intentionally remains synchronous. Native async decorators keep the span active until the awaited function finishes and move bridge/SQLite completion off the event loop. A per-Telemetry semaphore limits completion I/O to four workers even if an awaiting task is cancelled; a worker already performing a write may finish after cancellation. Contextvars reset in finally before any completion I/O. Ordinary telemetry exceptions cannot change a return value or replace the business exception. Cancellation, KeyboardInterrupt and SystemExit propagate; no BaseException is swallowed. Async decorator casts are guarded by runtime coroutine-function classification, retaining the original ParamSpec and return type rather than accepting untyped arguments.

SpanContext contains nonzero lowercase 32-hex trace_id, nonzero 16-hex span_id and strict byte trace_flags. Parsing accepts version-00's exact 55-character form, rejects ff version, invalid/all-zero IDs, malformed hex and oversized/non-ASCII context. Higher versions may supply printable opaque suffixes after the known prefix; they are not interpreted or stored. Children retain the trace ID, receive a distinct random nonzero span ID, preserve the sampled bit and clear reserved flags in outgoing version-00 traceparent. These rules follow [W3C Trace Context](https://www.w3.org/TR/trace-context/), including its flags and version parsing rules. Headers are bounded at 512 characters. No baggage/tracestate or payload fields are propagated.

An absent explicit parent inherits this Telemetry instance's current scope; ParentPolicy.ROOT forces a fresh trace. Invalid explicit context also forces a fresh root, even inside an existing span. `resolve_parent` compares the complete valid wire values, so HTTP/MCP disagreement is rejected rather than silently selecting one. HTTP routing/header normalization and MCP envelope wiring remain in their owning later prompts; callers must invoke this resolver before business work.

Each completed span stores authoritative W3C IDs/parent, static operation name/kind, aware UTC start/end, finite nonnegative monotonic duration, ok/error outcome and bounded safe attributes. A clock failure uses an explicit degraded outcome/zero duration where measurement is unavailable, with a diagnostic. Separate roots/tasks/Telemetry instances do not share active scope. Native nested tasks inherit their parent's context, then create independent child scopes. Decorators never inspect/log arguments, return values, exceptions or function-local payloads.

Operation names must be static developer-owned identifiers, never a prompt, bearer or request field. Invalid/oversized names become `unipulse.span`; no unsafe name is truncated or echoed. Public attributes examine at most 16 entries and permit only approved component/outcome labels, strict bounded count and a 64-lowercase-hex safe_hash. Unknown/payload keys, arbitrary component/outcome text and bool/negative/overflow counts are discarded with a sanitized diagnostic. Token usage and trace flags are internal attributes; bridge IDs must match bounded hex/UUID/decimal ID formats. SpanRecord forbids all other keys, validates values and retains the repository's <=4096-character JSON bound. Metadata vocabulary cannot make an arbitrary secret safe: trusted code must not disguise secrets as static operation identifiers or safe hashes.

Diagnostics contain only DiagnosticCode values, never raw headers, paths, exceptions or SDK values. Each code is recorded/logged at most once per Telemetry instance: bridge_unavailable, bridge_failed, storage_failed, invalid_context, invalid_metadata, invalid_usage, clock_failed. A failed diagnostic callback/logger cannot replace the business result; the safe in-memory diagnostic remains observable. A broken database cannot persist a span, so the failure is visible as storage_failed rather than claimed successful logging.

`SpanRepository.purge_expired(*, now, limit=100) -> SpanCleanupResult(removed, detached_links)` makes spans older than seven days eligible for deletion, oldest first. Each transaction detaches at most limit links to expired local parents and deletes at most limit eligible rows (limit is strictly 1–1000). Logical W3C parent IDs remain intact. Every successful completion inserts its span and runs one bounded cleanup batch; a large backlog requires repeated batches through this public method. There is no extra service or idle background scheduler, and no claim that a stopped process purges files. FK/integrity checks stay enabled throughout.

## Optional bridge compatibility and evidence boundary

TraceGuard's current sibling source has version/config/models/scrubber only. The observed public `Span` model and `scrub(value: object, *, max_depth=...)` function are not collectors or storage APIs. No actual capture/readback callable, installed TraceGuard distribution or declared adapter was present. Planned trace_span/record_usage/configure_tracing names are not imported or assumed. The actual configured-sibling probe completed one local span and read input_tokens=2 back from SQLite, emitted one bridge_unavailable diagnostic and reported bridge_available=False. **Actual TraceGuard collector/storage capture/readback: UNVERIFIED**, because those interfaces are absent.

The UniPulse-owned adapter boundary is `SpanBridge.export_span(*, span: SpanRecord) -> object`. This is a defined protocol for an explicitly supplied adapter, not a claim about an existing TraceGuard SDK method. An injected adapter must have a synchronous callable accepting exactly span by keyword; its result is None for native W3C IDs or a validated BridgeCorrelation(trace_id,span_id) when backend IDs differ. The exporter receives a copy of the safe record. Authoritative local IDs are never replaced by backend IDs; returned IDs are stored as bridge_trace_id/bridge_span_id attributes. No bridge double proves native SDK integration.

Automatic discovery requires an installed TraceGuard distribution explicitly declaring exactly one `unipulse.telemetry` entry point. The declared zero-argument factory must be in its public traceguard namespace; package/module origins must resolve within the installed package or the operator-configured root's src/traceguard or traceguard directory, checked before invoking it. The resulting export signature and correlation result are verified as above. This registration is an opt-in UniPulse adapter contract, not a guessed TraceGuard symbol. A source tree without installed distribution metadata/declared adapter is unavailable/incompatible and remains local. No sys.path modification, HTTP-derived import path, mandatory sibling dependency or uv.lock edit occurs.

Missing metadata, import errors and incompatible signatures emit one bridge_unavailable diagnostic. An exporter/result failure disables that bridge for the instance, emits bridge_failed once and continues local logging. Local backend explicitly skips discovery. Signature/origin/discovery tests use temporary declared-entrypoint doubles; separate real-environment evidence is recorded in docs/evidence/phase-0.md and remains UNVERIFIED for native SDK capture. No real sibling module was executed or modified in this prompt.


## Frozen setup and Phase 0 audit boundary

Run `uv sync --frozen --group dev` from the repository root, then the full C10 Python gate. Python is constrained to 3.12; `.python-version` selects that minor release. Runtime/dev resolution and artifact hashes live in uv.lock. Hatchling 1.33.0 is pinned in build-system.requires, with exact constraints for its used Python-3.12 build dependencies (packaging, pathspec, pluggy, tomlkit and trove-classifiers). Build constraints also enter the lock metadata and do not add unused runtime dependencies; see [uv build settings](https://docs.astral.sh/uv/reference/settings/#build-constraint-dependencies). A new disposable environment was synchronized with --frozen and imported all nine modules under python -I -B, with no sibling package and no import-time files. That environment was removed. Evidence covers the current macOS/Python/SQLite runtime; other platforms and containers are not claimed verified.

Create/configure the ignored local `.env` only as documented in Prompt 0.2; never copy a real operator secret into examples, logs or evidence. Test configuration uses generated in-memory SecretStr values and isolated temporary directories. A validator cannot establish that an arbitrary supplied key was randomly generated: the size/diversity/repetition/marker rules reject weak examples, while cryptographic generation remains an operator requirement. Existing local `.env` was preserved; the final audit checked only ignore status and 0600 permission metadata.

The current official manifest schema is explicitly an empty array: `{"type":"array","maxItems":0}`. No nonempty entries, official sources, ingestion functionality or future tables are implemented or implied. The source field model for nonempty entries belongs to the ingestion phase.

The Phase 0 evidence maps P0-A through P0-F to its implementation paths, regression cases and exact commands. Prompt 1.1 verified that foundation; Prompts 1.2–1.4 add attendance, scheduling and calendar APIs below. HTTP/CLI application wiring, provider/model readiness, native TraceGuard integration, hosted browser evidence, containers and production launch remain unverified or unimplemented in their owning phases.

## Exact attendance calculations — Prompt 1.2

`unipulse.models` exports `AttendanceCount`, `AttendancePercentage`, `AttendanceInput`, `AttendanceScenarioInput` and `AttendanceResult`. These names are imported from that module; package-root exports remain unchanged. The three request/result models are frozen and forbid extra fields. Existing AttendanceValues/AttendanceRecord repository contracts and schema v1 are unchanged.

| Interface | Contract |
| --- | --- |
| `AttendanceCount` | Strict integer 0–100000; rejects bool, float, string and nonfinite input |
| `AttendancePercentage` | Internally Decimal; accepts finite Python int/float/Decimal and JSON numbers only, 1.0–99.9 inclusive with at most three decimal places; bools/strings rejected; float inputs use their decimal spelling |
| `AttendanceInput` | `classes_held: AttendanceCount`, `classes_attended: AttendanceCount`, `min_required_pct: AttendancePercentage = Decimal('75.0')`; attended <= held |
| `AttendanceScenarioInput` | AttendanceInput fields plus `future_attended: AttendanceCount = 0`, `future_missed: AttendanceCount = 0`; held + both future counts <=100000 |
| `AttendanceResult` | `current_pct: float | None`, `target_pct: float`, `status: Literal['no_classes','met','below']`, nonnegative integer `recovery_classes`/`safe_absences`, signed integer `margin_classes`, `calculation_version: Literal[1]` |
| `unipulse.attendance.calculate_attendance(values: AttendanceInput) -> AttendanceResult` | Pure exact calculation; no identity, DB access, network, dates, logging or persistence |
| `unipulse.attendance.calculate_attendance_scenario(values: AttendanceScenarioInput) -> AttendanceResult` | Pure projection with held'=held+future_attended+future_missed and attended'=attended+future_attended; returns the same result shape, never saves |
| `unipulse.attendance.CALCULATION_VERSION` | Final constant `1`, also present in each result and the shared fixture |

Both functions revalidate model data, including unsafe model copies; invalid copied data raises sanitized `DomainError(ErrorCode.VALIDATION)` with text `Invalid input.` and no displayed source exception. Normal request construction rejects invalid fields with Pydantic ValidationError; future transports must sanitize validation errors as already required above. Targets serialize to JSON numbers and round-trip through the same request models; Python-mode dumps retain Decimal. Explicit Decimal inputs with more than three fractional places, including trailing zeros, are rejected consistently with the storage precision contract.

For target t=pct/100, Fraction arithmetic evaluates exactly **max(0,ceil((t*held-attended)/(1-t)))**, max(0,floor(attended/t-held)) and attended-ceil(t*held). Status uses the exact inequality attended>=t*held. No float epsilon or rounded percentage participates in decisions. Zero held returns null current_pct, no_classes and all three integer outputs zero. Recovery/absence answers can exceed the 100000 input limit (e.g. 99900000 recovery classes); they are mathematical results, not persisted future totals. A scenario must still fit the supported 100000 combined input bound.

Only current_pct display uses rounding: nearest hundredth, half up, evaluated with integer/rational arithmetic independent of the process Decimal context. target_pct retains its input precision (up to three places) as a JSON number. For example 74999/100000 at 75% displays 75.0 but remains **below**, recovery 4 and margin -1. A target of 75% is configured calculation input, not verified institutional policy, attendance eligibility or a date/cancellation rule.

### Golden expected/actual readback

Shared source: tests/fixtures/attendance.json, version 1; **16 base cases and 5 scenarios**. Expected records were authored independently, then compared with actual results, without adjusting expectations to the engine. Every field of every result matches, including target_pct and calculation_version. The tuples below are **(recovery_classes, safe_absences, margin_classes)**; current percentage/status shown are equal in expected and actual. Scenario suffix `+a/m` means future attended/missed.

| Input held/attended @ target; scenario | Current % / status (expected = actual) | Expected tuple | Actual tuple |
| --- | --- | --- | --- |
| 0/0 @75 | null / no_classes | (0,0,0) | (0,0,0) |
| 40/30 @75 | 75.0 / met | (0,0,0) | (0,0,0) |
| 40/29 @75 | 72.5 / below | (4,0,-1) | (4,0,-1) |
| 40/32 @75 | 80.0 / met | (0,2,2) | (0,2,2) |
| 10/0 @75 | 0.0 / below | (30,0,-8) | (30,0,-8) |
| 1/0 @99.9 | 0.0 / below | (999,0,-1) | (999,0,-1) |
| 100/1 @1.0 | 1.0 / met | (0,0,0) | (0,0,0) |
| 1/0 @1.0 | 0.0 / below | (1,0,-1) | (1,0,-1) |
| 1000/999 @99.9 | 99.9 / met | (0,0,0) | (0,0,0) |
| 3/1 @33.333 | 33.33 / met | (0,0,0) | (0,0,0) |
| 3/1 @33.334 | 33.33 / below | (1,0,-1) | (1,0,-1) |
| 18/0 @28 | 0.0 / below | (7,0,-6) | (7,0,-6) |
| 25/7 @28 | 28.0 / met | (0,0,0) | (0,0,0) |
| 24/7 @28 | 29.17 / met | (0,1,0) | (0,1,0) |
| 100000/74999 @75 | 75.0 / below | (4,0,-1) | (4,0,-1) |
| 100000/0 @99.9 | 0.0 / below | (99900000,0,-99900) | (99900000,0,-99900) |
| 40/29 @75; +4/0 | 75.0 / met | (0,0,0) | (0,0,0) |
| 40/30 @75; +2/2 | 72.73 / below | (4,0,-1) | (4,0,-1) |
| 0/0 @75; +1/1 | 50.0 / below | (2,0,-1) | (2,0,-1) |
| 40/32 @75; +0/2 | 76.19 / met | (0,0,0) | (0,0,0) |
| 40/32 @75; +0/3 | 74.42 / below | (1,0,-1) | (1,0,-1) |

Float regressions demonstrate why exact thresholds matter: direct binary math gives recovery 8 instead of 7 for 18/0 @28, safe absences 0 instead of 1 for 24/7 @28, and required classes 8 instead of 7 for 25/7 @28. All three exact results above pass.

### Prompt 1.2 verification

2026-12-06, repository root; all commands exit 0. `uv run --no-sync ruff check src tests`: All checks passed. `uv run --no-sync ruff format --check src tests`: 17 files already formatted. `uv run --no-sync mypy --strict src`: no issues in 10 source files. Required `uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests/test_attendance.py tests/test_config.py`: **204 passed in 0.76s** (104 attendance + 100 config). Supplemental shared-model regression gate `uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests --ignore=tests/integration`: **395 passed in 2.44s**, all original 291 retained. No failures, skips, deselections or warnings. `git diff --check`: no output; supplemental whitespace checks cover untracked files too.

tests/test_attendance.py compares all 496 valid held/attended pairs for held 0–30 across eight target values (3968 combinations), and all 66 pairs for held 0–10 with future attended/missed each 0–3 across three targets (3168 scenarios). Its independent integer-inequality oracle uses monotonic search, not the production division formulas. It verifies the recovery result reaches target and one fewer fails, and the safe absence count meets target while one more fails when current attendance meets target. Below-target safe absences are zero; no-classes follows C4's explicit zero convention. These 7136 loop combinations are assertions inside 11 pytest parameter cases, not an inflated test count.

Validation cases cover invalid counts/targets, extra request fields, total overflow, unchanged/mixed scenarios, maximum counts/recovery, float drift, half-up display, rounding/status separation, low Decimal precision, frozen models, input preservation, JSON round-trips and revalidation of unsafe copies. No provider/UI/browser/remote CI evidence is claimed. Only Prompt 1.2's six authorized paths changed; schema/dependencies/lockfile and phase evidence files were preserved. The ancestor-required XERJ definition lookup could not connect to localhost:9200; direct scoped reads supplied the context, with no server startup or indexing. Its required feedback was submitted without repository content.

## Deterministic scheduling — Prompt 1.3

Only Prompt 1.3 executed. Owning additions: src/unipulse/schedule.py and tests/test_schedule.py. Modified: src/unipulse/models.py, src/unipulse/repositories.py, tests/test_seed.py, docs/contracts.md and docs/PHASE_HANDOFF.md. Existing seed.py/data/seed.json satisfy the synthetic seed contract and remain unchanged. No new seed dates, schema/dependency/lockfile changes, calendar implementation, routes, frontend, commits or provider calls. Phase 1 final acceptance is pending Prompt 1.5.

### Exported types and functions

| Owning module / interface | Contract |
| --- | --- |
| models.EventMetadata / Event | Shared UUID event identity, literal branch/semester/kind, bounded title/description, explicit role audience, provenance, paired source reference and positive strict version; Event adds its mutually exclusive timed/all-day interval and optional weekly recurrence |
| models.CampusDate | date objects or exact ISO YYYY-MM-DD strings; rejects datetime objects, datetime strings, numeric epochs and bools to avoid losing offsets |
| models.ScheduleWindow | aware starts_at/ends_at normalized to IST; from_dates(start: date,end: date) constructs IST midnights; [start,end), equality allowed for empty queries, reversed bounds rejected; duration <=366 days |
| models.Occurrence | EventMetadata plus occurrence_id UUID, aware IST starts_at/ends_at, strict all_day bool and optional exclusive-end campus dates; positive duration, all-day dates must match IST midnights; no recurrence field |
| models.Conflict | conflict_id, canonical pair_ids, aligned event_ids, branch/semester, aware IST overlap starts_at/ends_at, type, severity, aligned provenance and source_references tuples |
| models.SourceReference / EventSourceScope | Safe document ID + page; resolver scope additionally carries cohort, literal audience, strict page_count 1–300 and strict active flag |
| schedule.expand_events(events: Sequence[Event], window: ScheduleWindow, *, principal: Principal) -> list[Occurrence] | Revalidates trusted inputs, filters branch/semester/exact role before recurrence work, deduplicates equal event IDs, expands bounded intervals and returns stable sorting |
| schedule.detect_conflicts(occurrences: Sequence[Occurrence]) -> list[Conflict] | Revalidates/deduplicates occurrences and emits each overlapping distinct-event pair once, within the same cohort |
| models.ScheduleBoundError | DomainError with code validation_failed/status_code 422 and limit window_days/events/occurrences; sanitized text Invalid input.; no partial/truncated success |
| repositories.EventSourceResolver | resolve(connection: sqlite3.Connection, *, doc_id: str) -> EventSourceScope \| None; trusted local authorization boundary using the supplied connection; no network work |

The keyword-only principal is a deliberate required ACL boundary on expand_events. It must come from the existing JWT/session verification path. Engine model validation is not authentication or session-expiry verification. Source-backed inputs must come through EventRepository's source authorization; the pure engine does not authenticate document metadata supplied by a trusted caller. No source documents or official schedules are fabricated by constructing a model.

### Interval, recurrence, identity and conflict semantics

Business timestamp fields use AwareTimestamp: aware datetime objects or ISO datetime strings only, with epoch numbers/numeric strings/bools/date objects/naive values/nonexistent local times rejected. Persisted Event timestamps remain UTC; windows/occurrences/conflicts display ZoneInfo("Asia/Kolkata"). All comparisons, elapsed-window bounds, intersections and sorting use UTC instants, including historical IST folds. Campus dates are date-only values, with inclusive start/exclusive end. Full event intervals are retained when intersecting a query; they are not clipped. Adjacent endpoints do not overlap. An empty window returns []; zero-length events/occurrences/conflicts are invalid.

Weekly expansion operates on finite IST start dates from the initial event through until inclusive, selected by weekday and excluding exact IST dates. It intersects this finite range with the query window rather than evaluating an unbounded RRULE. Overnight recurrence also examines the preceding IST date, and ends on the next campus day; its final end may follow the inclusive until start date. Ambiguous local recurrence times choose the earlier fold=0; explicit time.fold=1 is rejected because the stored JSON time format cannot preserve that selector. Nonexistent local recurrence times raise validation errors unless the date was explicitly excluded; they are never shifted/cancelled implicitly. Duplicate weekdays/exclusions, dates outside the series range, unknown zones and a mismatched initial interval are invalid.

Both input event sequences and occurrence sequences are capped at 1000 before deduplication, bounding processing even for repeated IDs. Expanded output is capped at 1000; crossing any bound raises ScheduleBoundError, never silently truncates. The supported query duration is at most 366 days. Existing recurrence storage permits until up to 366 days after the initial IST start date. Exact duplicate event/occurrence input is idempotent; the same ID with different content/version is an explicit conflict-domain error. Inaccessible events are excluded before deduplication/expansion and have no implicit faculty visibility.

Occurrence IDs use UUID5 over the v1 namespace string, event UUID and canonical UTC start instant. Equivalent offsets, input permutations and repeated expansion produce the same IDs and order. Occurrence IDs are revalidated by detect_conflicts. Conflict pair IDs are sorted UUIDs; conflict UUID5 identity derives from that v1 pair. Occurrences sort by UTC start instant then ID; conflicts by UTC overlap start then pair IDs, retaining IST timestamps in results. Every event ID, provenance and source tuple entry aligns with the corresponding pair entry.

| Pair contents | Conflict type | Severity |
| --- | --- | --- |
| exam/exam | exam_exam | blocking |
| exam/lab | exam_lab | blocking |
| lab/lab | lab_lab | warning |
| Any class with a nonholiday event | class_overlap | blocking if an exam is involved, otherwise warning |
| Any nonholiday with a holiday | holiday_overlap | blocking if an exam is involved, otherwise warning |
| holiday/holiday, different cohorts, same event or adjacent intervals | no conflict | not applicable |

All-day and multi-day holidays produce warnings/conflicts while retaining every event. They never delete/cancel an exam/lab, mutate attendance or infer a held-class denominator. Actual overlap starts at max(starts) and ends at min(ends), with end strictly after start.

### Source authorization and optimistic writes

Repository SQL applies cohort and exact event-role predicates before row return or source resolution. Source-backed reads then recheck active source/cohort/role/page scope; hidden/unresolved records give the same not_found/404 hint, and list excludes them. Read denial after source ACL changes is tested. Event creation/update validates source references using the same SQLite connection, inside the short write transaction. The source must exist/be active, match its claimed ID/cohort, include the caller's role and cited page, and authorize every role in the proposed event audience. Audience widening beyond source scope is forbidden/403. A caller unable to read an existing source cannot remove its reference to bypass that denial.

Update requires a strict positive expected_version, with both payload.version and stored.version matching it; stale/mismatched values raise VersionConflict/conflict/409. The version comparison and increment remain atomic. Changing allowed_roles on an existing event requires faculty; CR updates cannot alter visibility. Event remains an internal storage model with explicit audience; future HTTP request models/routes must choose server defaults and enforce the C7 request contract. No client-selectable role trust or role hierarchy is introduced.

**Source capability boundary:** document tables/ingestion are not implemented until Phase 2. The default resolver is absent and therefore source-backed create/read/update fail closed. Tests inject a typed SourceDouble with fixture metadata; this verifies the authorization contract with real SQLite transactions, not a live document repository integration. The future document owner must implement the resolver against canonical source state on the supplied connection. No nonexistent table, FK or source availability is claimed here. Synthetic seed events have no source references and continue to work locally.

### Actual validation and scope

2026-12-06, commands from repository root:

| Exact command | Exit | Actual final result |
| --- | --- | --- |
| uv run --no-sync ruff check src tests | 0 | All checks passed! |
| uv run --no-sync ruff format --check src tests | 0 | 19 files already formatted |
| uv run --no-sync mypy --strict src | 0 | Success: no issues found in 11 source files |
| uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests/test_schedule.py tests/test_seed.py tests/test_db.py | 0 | 125 passed in 0.84s: 65 schedule, 10 seed, 50 DB |
| uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests --ignore=tests/integration | 0 | 461 passed in 2.41s; previous 395 retained, 66 added |
| git diff --check | 0 | No output; untracked allowed files also checked individually |

No failures, skips, deselections or warnings in the final runs. A collect-only invocation of the same targeted files independently confirmed the per-file counts. UI/live provider/document integration/remote CI/container evidence is not applicable or unverified here. Protected file hashes, complete public-path inventory and the <=120-line handoff are checked after documentation edits; changes are confined to seven of the nine authorized paths, leaving seed.py/data/seed.json intact.

| Requirement / measured behavior | Source/test evidence | Actual result |
| --- | --- | --- |
| Half-open adjacency and exact overlap | schedule.py:124; tests/test_schedule.py:84 | 09:00–10:00 +10:00–11:00 => 0 conflicts; 09:00–10:30 +10:00–11:00 => 1 conflict, 10:00–10:30, exactly 30 minutes |
| Every pair type, overnight, holidays, leap day | tests/test_schedule.py:102/:127/:140/:186/:204 | All ten unordered kind combinations verified; overnight exam/lab overlap retained; multi-day leap-day holidays retain the exam and emit two blocking holiday pairs |
| Recurrence bounds, exclusions and ACL before expansion | models.py:157/:230/:312; schedule.py:48; tests/test_schedule.py:177/:227 | Jan 7/21 included, Jan 14 excluded; query exclusive end obeyed; hidden over-capacity series never expanded; other cohort/implicit faculty visibility denied |
| Stable/deduplicated identities, metadata, overflow | models.py:339/:383; tests/test_schedule.py:257/:426 plus overflow and unsafe-copy cases | Identical timestamps and duplicate/permuted input stable; metadata/JSON round-trips retained; exactly 1000 distinct occurrences accepted; 1001/expanded overflow rejected without a partial result |
| Source scope, rollback, UTC and versions | repositories.py:277/:283/:374/:387; tests/test_schedule.py:481/:491/:531/:545/:621 and concurrent writer cases | Resolver absent/hidden/revoked source denied; broad audience denied; failed updates preserve version; competing event writers yield one save +one conflict; UTC storage crosses correctly into next IST date |
| Real synthetic seed and attendance preservation | unchanged seed.py/data/seed.json; tests/test_seed.py:183 | 5 stored events => 6 occurrences and 3 conflicts (class_overlap, exam_lab, holiday_overlap); repeated expansion/seed stable; personal attendance unchanged |

One reproduced model prerequisite gap was repaired within the authorized models.py scope: Pydantic accepted naive midnight datetime objects in date fields and silently discarded time information. The pre-repair probe reported naive_datetime_silently_coerced_to_date=True. CampusDate now rejects that conversion, datetime strings and numeric/bool dates; four regression cases pass. Unrepresentable UTC date boundaries also produce a sanitized validation-domain error. During iteration two import lint findings and four new tests failing in their override helper were corrected; the final result above follows those fixes, without weakened assertions or changed expected behavior.

Prompt 1.3 gate: **PASS**. Next: Prompt **1.4**, only when requested; stop without a commit.

## Calendar export — Prompt 1.4

Owning API: **`unipulse.calendar_export.export_ics(occurrences: Sequence[Occurrence], generated_at: datetime) -> bytes`**. This is a pure serializer: no system-clock lookup, configuration/provider access, DB mutation, file write or HTTP endpoint. The caller injects an aware generation instant and obtains already-authorized occurrences through EventRepository.list/get followed by expand_events with its verified Principal. The exporter revalidates shape/intervals/IDs; it does not authenticate principals or independently check source ACLs. No model/repository/schedule/attendance/seed changes were made in this prompt.

Read [RFC 5545](https://www.rfc-editor.org/rfc/rfc5545): content lines 3.1, DATE/DATE-TIME/TEXT/TIME 3.3.4/3.3.5/3.3.11/3.3.12, calendar/event 3.4/3.6.1, PRODID/VERSION 3.7.3/3.7.4, DTEND 3.8.2.2, UID 3.8.4.7 and DTSTAMP 3.8.7.2. Relevant constraints are CRLF content lines, 75-octet folding, escaped TEXT delimiters/newlines, UTC date-time syntax and exclusive matching DATE ends. The implementation and independent parser checks below establish this project's tested behavior; they are not general client interoperability certification.

### Serialization contract

- Output is UTF-8 bytes ending in CRLF. Physical lines are at most 75 octets excluding CRLF, including the continuation space; folding only splits between Unicode code points. No UTF-8 scalar is split. Text CRLF/bare CR normalize to LF, then backslash/comma/semicolon/newline are escaped. Colons/quotes and legal tabs remain literal TEXT. Unsupported ASCII controls, DEL and malformed Unicode fail with sanitized validation errors.
- Calendar fields are fixed VERSION:2.0 and PRODID:-//UniPulse//Schedule Export 1//EN. Each VEVENT contains UID, DTSTAMP, DTSTART, DTEND, SUMMARY and optional nonempty DESCRIPTION. No dynamic property names/parameters, URL/ATTACH/VALARM, HTML alternate-description fields, RRULE or VTIMEZONE are emitted. HTML-looking characters and URLs inside descriptions remain literal parameter-free TEXT; nothing is fetched or interpreted by the exporter. ACLs, source identifiers, internal event metadata and credentials are not copied into calendar properties.
- UID is `urn:uuid:<occurrence_id>` using the existing validated deterministic UUID. Repeated downloads and title/version edits retain UID; separate recurring instances have separate UIDs. Input permutations and exact duplicates produce identical bytes with the same generation instant. Same-ID conflicting payloads raise conflict-domain error rather than choosing arbitrarily.
- Timed DTSTART/DTEND and DTSTAMP use UTC basic YYYYMMDDTHHMMSSZ. generated_at can have any explicit offset and is normalized to UTC; its microseconds are discarded at the format's second precision. Timed occurrence boundaries must have whole seconds: fractional-second events are rejected instead of silently changing their intervals. Naive clock/occurrence data is rejected. All-day DTSTART/DTEND retain exact campus dates with VALUE=DATE, including the exclusive end of multi-day holidays.
- Occurrences sort by UTC start instant then occurrence ID. At most 1000 input occurrences before deduplication, consistent with schedule limits; overflow raises ScheduleBoundError(limit='occurrences') with no partial output. Invalid copied model data raises DomainError(validation_failed), fixed Invalid input. text, with source exception display suppressed. No input objects are mutated.

Prompt 1.5 repaired the former zero-component exception. Empty export now emits a **197-byte** calendar containing one minimal [RFC 5545 section 3.6.4 VFREEBUSY](https://www.rfc-editor.org/rfc/rfc5545.html#section-3.6.4) with only deterministic UID and injected UTC DTSTAMP. It contains zero VEVENTs and no FREEBUSY periods, dates, attendee, organizer, URL or availability assertion. The calendar satisfies the component minimum without inventing a placeholder event. The exact empty allowlist is separate from the unchanged nonempty VEVENT allowlist. Invalid clock types and nonexistent local clocks also fail with sanitized validation errors.

### Independent parse-back evidence

Production export uses typed standard-library helpers plus existing Pydantic models. **icalendar 7.3.2 is a development-only parser**, not the production serializer; its transitive additions are python-dateutil 4.0.0 and tzdata 2026.6. `uv add --dev icalendar` updated only the authorized pyproject.toml/uv.lock. The resulting graph has 30 locked package records/29 installed packages, six existing build constraints and 177 artifact SHA256 records with checked hash syntax and HTTPS URLs free of credentials/query/fragment. Existing runtime dependencies and schema v1 are unchanged.

| Requirement / implementation and tests | Expected parse-back | Actual |
| --- | --- | --- |
| calendar_export.py:48; test_calendar.py:91 | 1 VEVENT; 09:00–10:00 IST on 2030-01-07 ->03:30–04:30Z; supplied 2026-12-06T10:11:12Z DTSTAMP; UID urn:uuid:<input occurrence_id> | All exact values/count/UID match, parser errors=[] |
| test_calendar.py:117/:141 | All-day 2028-02-28 start with exclusive +1/+3-day DATE ends; 23:00–02:00 IST overnight exam ->17:30–20:30Z, three hours | Exact date types/parameters/values and overnight duration/date conversion match |
| test_calendar.py:169/:182 | Comma/semicolon/backslash/newline/Unicode round-trip; CRLF BEGIN:VEVENT/UID/VALARM/ATTACH payload remains content of one event | Parsed one event only; original normalized text retained; no nested alarms, added properties or extra components |
| test_calendar.py:198/:213/:230/:242 | 75/76-octet ASCII edges, 3/4-byte Unicode boundaries, stable order/dedup/UIDs and three explicit recurring instances | Every physical line <=75 octets and independently decodes as UTF-8; all text matches; repeated UID stable, recurrence UIDs distinct |
| test_calendar.py:261/:279/:287/:293/:306 | Allowlisted properties only; no source metadata; control/invalid Unicode/naive/fractional event/invalid-copy/conflicting duplicate rejection | Rejections preserve sanitized codes; source canary absent; clock offsets normalize and clock microseconds become whole-second DTSTAMP |
| test_calendar.py:107/:316/:324/:344 | Empty output0 events; 1000 distinct events/UIDs accepted; 1001 inputs rejected; actual authorized SQLite seed query exports6 events without faculty-only record | Empty88 bytes/parser errors=[]; exactly1000 unique UIDs; overflow rejected; six synthetic events/UIDs and holiday DATE2030-01-10/exclusive2030-01-11 match |

Parse helpers inspect the entire component tree, reject parser errors, require exact property allowlists, and verify decoded UTC datetime or date types rather than just searching for calendar delimiters. One fixture initially attempted to construct an invalid-Unicode Occurrence, which Pydantic correctly rejected before export; it was corrected to use an unsafe model copy so exporter revalidation is exercised. No production behavior/assertion or expected values were weakened.

### Exact gates and scope

Final commands from the repository root on 2026-12-06; each exited 0:

| Command | Actual final result |
| --- | --- |
| `uv sync --group dev` | Resolved30 packages in26ms; checked29 in10ms |
| `uv run --no-sync ruff check src tests` | All checks passed! |
| `uv run --no-sync ruff format --check src tests` | 21 files already formatted |
| `uv run --no-sync mypy --strict src` | Success: no issues found in12 source files |
| `uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests/test_calendar.py tests/test_schedule.py tests/test_attendance.py` | **207 passed in0.87s**: 38 calendar +65 schedule +104 attendance |
| `uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests --ignore=tests/integration` | **499 passed in2.70s**: original461 retained +38 calendar |
| `git diff --check` | No output; additional per-file checks cover untracked additions |

Final runs have zero failures/skips/deselections/warnings. Collect-only metadata confirmed each targeted file count. The final scope harness verified 29 protected files unchanged, 34 untracked paths, zero whitespace findings and a 120-line handoff; tracked/staged diffs remain empty. All six authorized paths are the complete change scope: calendar_export.py/test_calendar.py additions and pyproject.toml/uv.lock/contracts.md/PHASE_HANDOFF.md edits. Protected files, source/event/attendance/seed interfaces and phase evidence remain unchanged. No .env values, operator DB or sibling source accessed. No commit, push, endpoint, frontend or deployment. Client calendar applications, hosted downloads and remote CI are not tested here. Phase 1 final audit remains pending.

The tables above preserve Prompt 1.4's historical commands/counts and pre-audit empty behavior. The final audit below supersedes that empty exception and its old source line numbers; whole-second event precision remains explicit.

## Phase 1 final audit — Prompt 1.5

**PASS / COMPLETE**, 2026-12-06 (Asia/Kolkata). P1-A through P1-F pass with current path/command/result/limitation evidence and the full golden readback in docs/evidence/phase-1.md. Six owning source/test files were repaired: models.py, schedule.py, calendar_export.py and test_attendance.py/test_schedule.py/test_calendar.py. Attendance formulas and shared fixture bytes are unchanged, as are repositories, seed/data, dependencies/lock, schema v1, configuration, auth and telemetry.

Closed reproduced gaps: strict fixed integer calculation_version; explicit aware timestamp/clock inputs; UTC comparison of fold intervals/windows/conflicts; rejection of nonexistent local values; rejection of recurrence fold selectors that cannot survive JSON storage; and the RFC-valid empty calendar component. Original499 tests remain, with48 added:26 attendance (including21 independently recomputed goldens),17 schedule and5 calendar. No expected math values or assertions were weakened. One old UTC-boundary fixture was strengthened to verify rejection both at model construction and at service revalidation of an unsafe model.

Exported signatures remain `calculate_attendance(AttendanceInput) -> AttendanceResult`, `calculate_attendance_scenario(AttendanceScenarioInput) -> AttendanceResult`, `expand_events(Sequence[Event], ScheduleWindow, *, principal: Principal) -> list[Occurrence]`, `detect_conflicts(Sequence[Occurrence]) -> list[Conflict]` and `export_ics(Sequence[Occurrence], generated_at: datetime) -> bytes`. Public functions come from their named attendance/schedule/calendar_export modules; models now additionally export AwareTimestamp. CALCULATION_VERSION remains1 and is strictly integer-valued; UID namespaces remainv1 and ICS VERSION2.0. Clock microseconds normalize to seconds, while timed event microseconds are rejected at export rather than rounded.

Final exact full gates: `uv sync --frozen --group dev` exit0 (29 packages checked in13ms); Ruff check exit0; Ruff format exit0 (21 files); strict mypy exit0 (12 source files); `uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests --ignore=tests/integration` exit0, **547 passed in2.26s**, no failures/skips/deselections/warnings. Targeted domain run:255 passed in0.84s. Whitespace/status checks exit0; all intended additions remain untracked/uncommitted.

Independent integer-inequality and50-digit Decimal display recomputation matches every field of all21 fixture expected records and production results. The complete pair-set test compares25 unique occurrences plus duplicates against a separate UTC pair oracle. Real disposable SQLite/PyJWT/Argon2 proof verified signed student/CR/faculty roles, five student-visible synthetic events, six occurrences, three conflict types, six parsed UID/time/date matches,1784 ICS bytes/max75 physical-line octets, and197-byte empty export with one VFREEBUSY/zero events. Personal attendance remained unchanged; WAL/FK/busy/synchronous/integrity/FTS5 and local span readback passed. No institution policy, live source or provider integration is inferred from those fixtures.

A separate fresh runtime-only `uv sync --frozen --no-dev` installed13 packages, imported all12 modules under isolated Python outside the repository cwd and exported197-byte empty ICS with icalendar absent. No application files were created; both owned temporary environments/probe directories were removed. The parser remains development-only. Native TraceGuard bridge is unavailable in the selected environment (safe bridge_unavailable diagnostic/local span retained); canonical document/source integration awaits Phase 2 and fails closed without its resolver. HTTP/UI/calendar clients/providers/remote CI/container evidence is not claimed.

Required Phase 1 gaps/checks remaining: **none**. Current handoff is <=120 lines. Next: **fresh chat Prompt 2.1**, only when requested. Stop with no automatic implementation advance or commit.

## Scoped retrieval and cache-only embeddings — Prompt 2.2

Date: **2026-12-06 (Asia/Kolkata)**. Prompt2.1 PASS was checked in the handoff and current evidence. This component prompt implements retrieval and typed wire shapes, not PDF ingestion, model preparation, answering, chat failover, response caching, CLI or transport endpoints. No credentials were read from operator dotenv, weights downloaded, provider API called, account provisioned or billing/SKU changed.

### Typed boundaries

All new public types live in `unipulse.rag.contracts`; the package root has no initialization side effects. Scope/Chunk/results are frozen Pydantic models with forbidden extra fields and hidden input values in validation errors. Scope accepts only literal Role/Branch and strict Semester; a Scope is derived by trusted service code from an authenticated Principal, never accepted as proof of authentication. No implicit role hierarchy exists. Search upsert/delete are trusted local-operator boundaries, not public endpoints.

| Type / protocol | Exact shape or signature |
| --- | --- |
| Scope | role: Role, branch: Branch, semester: StrictSemester |
| Chunk | chunk_id/doc_id safe uppercase IDs <=64; document_version>=1; physical page1..300, ordinal0..4999; title<=120/text<=1200; branch/semester/explicit unique roles; page_count, content_hash, provenance, optional HTTPS source_url and relative content_path; local vector and embedding_fingerprint |
| SearchProvider | async search(query: str, scope: Scope, limit: int=8)->SearchResult; async upsert(chunks: Sequence[Chunk])->None; async delete_doc(doc_id: str)->None; async health()->ProviderHealth |
| EmbeddingProvider | dimension:int and fingerprint:str properties; async embed_documents(texts: Sequence[str])->tuple[Vector,...]; async embed_query(text: str)->Vector; Vector=tuple[float,...] |
| SearchHit / SearchResult | hit has canonical Chunk and finite nonnegative score; result has <=8 hits, backend local_hybrid/local_lexical/azure_hybrid, explicit degraded_reason and generation |
| ProviderHealth | available:bool, degraded_reason, generation; no background/live network probe |
| IngestReport / Citation / Answer | Typed future ingest report and C6 answer/citation wire shapes only. Constructing Answer does **not** validate citation coverage. No answer service or validated-answer/cache boundary exists yet. |
| LocalSearch | LocalSearch(database: Database, embeddings: EmbeddingProvider); implements SearchProvider; authorized_chunks(scope)->(generation,dict[chunk_id,Chunk]) is async canonical readback |
| LocalEmbeddings | LocalEmbeddings(cache_dir: Path, *, model_name='BAAI/bge-small-en-v1.5', loader=_FastEmbedEncoder); implements EmbeddingProvider. loader is explicit test injection. |
| AzureSearch | AzureSearch(settings: Settings, local: LocalSearch, *, transport: RequestsTransport\|None=None); implements SearchProvider. SDK/request types stay inside adapter; services use only typed protocols. |

Vectors reject empty/zero, bool/string/nonfinite values, dimensions outside1..4096 or mismatched expected dimension and nonfinite norm. Fingerprints are64 lowercase SHA256 hex characters. Chunk/Scope inputs are revalidated at public service boundaries, including unsafe model copies. Queries are1..500 trimmed Unicode characters; limit must be strict integer1..8. Maximum returned text is8*1200=9600 characters. No query truncation, inferred semantic vectors or vector padding/truncation.

### Schema 2 and canonical mutation

`db.py:131` adds documents, chunks, chunks_fts and corpus_state transactionally. Original auth_sessions/attendance/events/spans and their interfaces are unchanged. Version0 creates the foundation then upgrades; version1 upgrades in place; version2 initialize is idempotent; future/negative versions are rejected before mutation. File-backed WAL/FK/busy5000/NORMAL, explicit connection ownership and short bounded write transactions remain intact. There are13 SQLite tables including the FTS virtual table and its5 shadow tables.

Documents store version/hash/title/source/provenance/cohort/roles/page_count/active/index_state/content_path. Chunks have a composite FK to the exact document/version, unique document/version/page/ordinal, canonical validated JSON payload and bounded text. Insert/update/delete triggers synchronize FTS transactionally, including FK-cascade deletion. corpus_state singleton stores monotonic generation, active local embedding fingerprint/dimension and acknowledged Azure generation (-1 disables cloud queries).

Local upsert validates1..5000 chunks, consistent per-document metadata, unique IDs and a single fingerprint/dimension. A supplied document replaces all of that doc_id's prior chunks atomically; version must increase unless all supplied content exactly equals current content (idempotent). Conflict/error rolls the entire batch back. Writes bump generation once and disable cloud querying. Deletes are idempotent and reset embedding identity after the final chunk is removed. If a future response_cache table already exists, any mutation clears it within the same transaction; this prompt does not create that table. Replacing the active embedding space while documents remain requires an explicit later re-embedding workflow; incompatible spaces are refused.

These low-level methods are not an ingest pipeline. They accept already-prepared chunks from trusted code; they do not open PDFs, copy content_path files, check physical PDF signatures or assert official provenance. Existing EventRepository source resolution remains fail closed without an explicitly supplied trusted resolver; canonical source-resolver wiring is not silently invented here.

### Local ranking and authorization

`local_search.py:221`: each channel binds document role/cohort/active/version predicates in SQL **before** candidate selection; vectors are fetched/scored only for authorized rows. User FTS input is reduced to Unicode word tokens, individually quoted as FTS data, then SQL-bound. Operators/quotes in the user query cannot become SQL or raw MATCH syntax.

FTS5 BM25 sorts ascending with chunk_id ties; cosine sorts descending with chunk_id ties; each channel takes30 candidates. RRF adds1/(60+one-based rank), deduplicates by chunk_id, sorts descending fused score then chunk_id, and returns the requested <=8 hits. Scores are ranking values, not confidence. Missing weights ->LOCAL_MODEL_UNAVAILABLE/local_lexical; fingerprint/dimension mismatch ->EMBEDDING_MISMATCH/local_lexical, with no semantic scoring. No unavailable model is labelled hybrid.

Reads use consistent SQLite snapshots. Before returning local hits, the service rereads current generation and authorized exact chunks. A changed snapshot gets one fresh query; repeated churn raises sanitized CORPUS_CHANGED. Pure retrieval has no attendance mutation or provider payload/secret telemetry.

### Real CPU model boundary and preparation contract

Pinned installed versions: **FastEmbed0.9.1**, ONNX Runtime1.32.0 (locked), numpy2.5.5; **azure-search-documents12.1.0**, azure-core1.41.0, requests2.34.2. pyproject pins the two direct SDK packages; uv.lock pins their full dependency graph (60 records;58 environment packages checked). Existing four runtime dependency constraints and six build constraints remain unchanged.

LocalEmbeddings constructor performs no model/filesystem/network work. First embedding runs checksum verification and loading in an owned worker, then serializes access to the CPU encoder. It requires MODEL_CACHE_DIR/manifest.json with version1, model BAAI/bge-small-en-v1.5, exact40-hex revision, dimension384 and a mapping of relative artifact names to SHA256. At least model_optimized.onnx, tokenizer.json, config.json, tokenizer_config.json and special_tokens_map.json are required; <=32 files, manifest<=64KiB, no manifest symlink/path escape or missing/mismatched artifact. Prepared weights must live directly in that directory.

The real FastEmbed constructor receives explicit cache_dir/specific_model_path, local_files_only=True, CPUExecutionProvider and2 threads. It never falls back to a network download. The fingerprint hashes canonical manifest metadata plus actual installed FastEmbed/ONNX versions and passage_embed/query_embed preprocessing version. Document batches are1..32, text<=1200; queries<=500. Fixed vectors exist only in injected test doubles. Failure to load becomes sanitized LOCAL_MODEL_UNAVAILABLE. Fingerprint is unavailable until successful lazy loading; health can disclose that without loading weights.

The preparation CLI does not exist yet. A later explicit setup must fetch the pinned complete snapshot, record checksums/revision, then run the real384-dimensional embedding smoke test with sockets disabled. Unit fixtures in this prompt are deliberately synthetic files/encoders and **do not prove real-weight inference**. Neither project nor default temp model cache was populated.

### Azure data plane, degradation and synchronization

Documentation checked2026-12-06: [FastEmbed0.9.1 constructor](https://raw.githubusercontent.com/qdrant/fastembed/v0.9.1/fastembed/text/text_embedding.py), [FastEmbed tutorial](https://qdrant.github.io/fastembed/Getting%20Started/), [Azure Python SDK12.1.0 overview](https://learn.microsoft.com/en-us/python/api/overview/azure/search-documents-readme?view=azure-python), [SearchClient reference](https://learn.microsoft.com/en-us/python/api/azure-search-documents/azure.search.documents.aio.searchclient?view=azure-python), [Free limits](https://learn.microsoft.com/en-us/azure/search/search-limits-quotas-capacity), [semantic billing](https://learn.microsoft.com/en-us/azure/search/semantic-how-to-enable-disable). The SDK overview names2026-10-01 while the separately retrieved client reference still describes2026-04-01; this adapter explicitly pins REST API **2026-10-01** through the installed SDK's public send_request boundary and tests its wire payload. No preview feature/default is assumed.

An existing F0 index is an operator prerequisite: chunk_id must be the string key and sortable; doc_id, branch, semester, allowed_roles collection, active, generation, embedding_fingerprint and document_version need their corresponding strict field types and filtering where used; text is searchable; vector is a matching-dimensional cosine vector field. The index must also accept the remaining Chunk metadata. Optional semantic configuration is named unipulse-semantic. No index/service/SKU/billing management API is implemented. Account F0, storage/vector quota, supported API/schema and optional semantic entitlement require separate live evidence. **API model listings do not prove free eligibility.** FREE_TIER_CONFIRMED is explicit operator configuration, not independent proof.

The sync SDK runs in a bounded off-loop worker (max4 per component); no blocking SDK/SQLite/ONNX call hides inside an async service body. SDK retries and redirects are disabled; connection/read timeouts are3/5 seconds. These socket timeouts are not a claim of an absolute whole-operation deadline. Secrets are used only in SDK credentials, never URLs or returned diagnostics. Semantic is off by default. Known semantic-not-enabled/quota codes retry exactly once with queryType=simple and semanticConfiguration removed, preserving the same prefilter/vector query. Other failures return current local results; auth/schema failures remain visibly AZURE_CONFIGURATION, transient/timeouts AZURE_UNAVAILABLE. Health retains known search failure status without making a live request.

Scope predicates compile only from revalidated literals/strict integers/fingerprint. Both Azure hybrid branches receive the same filter and vectorFilterMode=preFilter, with top30 candidates. Before return, remote IDs/version/fingerprint/generation are checked against a fresh authorized canonical snapshot; returned text/metadata always comes from SQLite, never untrusted remote text. Duplicates collapse by ID, score ties sort by chunk_id, results<=8. Unacknowledged/stale generation bypasses cloud; stale/unauthorized returned hits cause current local fallback. Corpus changes during the request cannot return the prior cloud snapshot.

Cloud mutation requires canonical local commit first and checks supplied chunks equal current canonical rows. It serializes sync operations, disables cloud queries before calls, lists/deletes every old chunk for each replaced doc_id (bounded paged listing up to5000), then reuploads the full current canonical corpus with one generation in batches32. The conservative supported cloud corpus cap is5000 chunks/25MiB serialized actions and8MiB per request; account quota may be smaller and still must be checked externally. Every item acknowledgement must succeed, and generation must still match before Azure is queryable. Any error/partial acknowledgement keeps cloud disabled. No DB transaction spans network calls. Cloud delete requires local deletion first. This bounded full-corpus synchronization prevents unchanged chunks retaining a stale generation; future optimization must preserve the same guarantee.

### Prompt 2.2 verification and limits

User explicitly authorized extending the edit allowlist to `tests/test_db.py` after inspection demonstrated its obsolete hardcoded schema1/four-table/future-version2 assertions. Updated them to schema2/13 tables/future-version3; added real v1 migration preservation/idempotency and failed-v2 rollback tests. Other existing assertions were retained. Optional XERJ lookup was attempted before unfamiliar code; its local node was unreachable. No index/server was created or repository recursively scanned; feedback was explicitly disabled.

| Requirement | Paths / actual evidence | Result / limitation |
| --- | --- | --- |
| Typed provider boundaries | rag/contracts.py:22/:28/:167/:176; conftest explicit vector double | PASS; no provider types exposed to service protocols; wire Answer is not citation-validated |
| Transactional schema | db.py:131/:230; test_db.py + test_search.py | PASS; v1 rows preserved, v2 rollback/idempotency, FTS replacement/cascade, incompatible space/batch rollback |
| Local scope/ranking | rag/local_search.py:106/:195/:221; test_search.py | PASS; all24 role/semester combinations; hidden40-record corpus cannot starve public hit or enter vector decoding; known rankings/RRF ties/query injection/zero-scope/degradation/requery/churn |
| Cache-only embeddings | rag/embeddings.py:67/:148/:160; test_embeddings.py | PASS; laziness/one load/checksums/path escapes/vectors/batches/constructor flags; synthetic encoders only, real weights UNVERIFIED |
| Azure protocol | rag/azure_search.py:66/:135/:249; test_search.py | PASS via actual SDK pipeline and fake requests session; all24 scopes/preFilter, downgrade/exact calls/timeouts/auth/schema/fallback/canonical text/stale generation/partial ack/delete tested; live Azure UNVERIFIED |

Exact final commands from repository root:

| Command | Exit | Actual result |
| --- | --- | --- |
| `uv sync --group dev` |0|Resolved60 packages in4ms; checked58 in13ms|
| `uv run --no-sync ruff check src tests` |0|All checks passed!|
| `uv run --no-sync ruff format --check src tests` |0|28 files already formatted|
| `uv run --no-sync mypy --strict src` |0|17 source files clean|
| `uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests/test_search.py tests/test_embeddings.py tests/test_db.py` |0|192 passed in1.48s (search102, embeddings38, DB52)|
| `uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests --ignore=tests/integration` |0|689 passed in3.39s; no failures/skips/deselections/warnings|
| `git diff --check` |0|No output; supplemental direct checks cover untracked additions|

No required Prompt2.2 check remains unexecuted. Real embedding preparation/integration, live Azure F0 schema/quota/eligibility and native TraceGuard remain UNVERIFIED; cloud tests are HTTP doubles, not live support evidence. No PDF parser, preparation CLI, provider generation, answer service/cache/citation checker or later prompt implemented. Configuration defaults/model placeholders and operator .env are unchanged. All work remains uncommitted; no push/deployment.

## Manifest-driven PDF ingestion — Prompt 2.3

Date: **2026-12-06 (Asia/Kolkata)**. Prompt2.2 handoff and actual retrieval/types/repositories/configuration were rechecked. Fresh prerequisites passed before edits: frozen sync58 packages, Ruff, formatting **28 files**, mypy17 source files and **689 tests in3.97s**. No previous-phase defect required repair. This prompt implements trusted local ingestion/deletion and canonical source resolution; it adds no public ingest endpoint, operator CLI, chat/provider/cache orchestration or OCR service.

### Entry points and trust boundaries

| Interface | Contract |
| --- | --- |
| ManifestEntry | Frozen, extras forbidden; doc_id uppercase safe1..64, relative local path<=512, title1..120, literal cohort, strict semester, explicit unique nonempty allowed_roles and provenance. Synthetic title starts `Synthetic: `; official provenance requires operator-approved HTTPS source_url. URL is metadata, never fetched. |
| load_manifest(path:str,*,input_root:Path)->tuple[ManifestEntry,...] | Trusted local root; JSON array<=100 entries and1MiB read cap. Validate every entry before starting ingestion. Equal duplicate IDs collapse; contradictory IDs fail. Per-document atomicity, not all-or-nothing across different manifest documents. |
| IngestService(settings,local,*,local_embeddings=None,cloud=None,extractor=extract_subprocess,clock=monotonic,sleep=asyncio.sleep,jitter=random.random) | Constructor performs no file creation/model loading/provider call. Default local_embeddings is **LocalEmbeddings** from MODEL_CACHE_DIR even when EMBEDDING_PROVIDER=gemini; optional remote search synchronization does not replace canonical local vectors. Provider/clock/extractor injection is for testing or trusted composition. |
| async ingest_manifest(path,*,input_root)->tuple[IngestReport,...] | Local operator boundary; no transport accepts document paths/manifest metadata from students/HTTP. Operator CLI wiring remains a later prompt. |
| async ingest(entry,*,input_root)->IngestReport | Returns doc/version/physical page/chunk counts/current generation and safe warning codes; failed extraction or embedding preserves the active version. |
| async delete_doc(doc_id)->None | Local canonical deletion/cache invalidation first; safe content cleanup; optional cloud deletion acknowledgement. Cloud failure is visible, local deletion remains committed and cloud stays disabled. |
| async read_pdf(principal,doc_id)->bytes | Principal must already be verified by the auth boundary. Owner-independent document read checks exact role/cohort/expiry/active scope through DocumentRepository; hidden IDs are not_found. No arbitrary path argument. Returns bounded checksum-verified immutable bytes. |
| DocumentRepository(database,*,context='local-ingest') | for_operator(doc_id)->DocumentRecord\|None is a trusted local operator boundary, not authentication proof; get(principal,doc_id)->DocumentRecord applies SQL authorization. |
| CanonicalDocumentResolver.resolve(connection,*,doc_id)->EventSourceScope\|None | Default EventRepository resolver now reads actual documents on its supplied connection. Active role/cohort/page metadata is rechecked on each event read/write. Missing/deleted/narrowed sources fail closed. Existing injected resolvers remain supported. |
| embed_batches(provider,texts,*,deadline,clock,sleep,jitter)->tuple[Vector,...] | Batch32, maximum3 attempts for explicit TransientEmbeddingError/timeout,0.5/1.0-second backoff plus jitter0..0.1. Permanent errors have no retry. Enforce deadline, output count/dimension/nonzero-finite vectors and stable fingerprint across batches. |

The source document tables already existed in schema2; **no migration/schema change** was necessary. Existing auth/attendance/event APIs remain, with canonical source binding replacing the absent-default-resolver limitation. No future cache table is introduced.

### File safety and bounded parsing

Manifest paths reject absolute paths, traversal/dot/empty components, backslashes, control characters and URI/drive syntax. Descriptor-relative O_NOFOLLOW traversal checks every nested directory and final file. Reject symlinks (including intermediate directories), nonregular files/FIFOs, hardlinks and changes detected by before/after size/mtime/ctime. Read at most20MiB+1; require `%PDF-` bytes. Files are snapshotted before parsing, so a changed pathname cannot replace the bytes being indexed. No unrestricted HTTP fetch exists.

Pinned runtime **pypdf7.2.0**, development-only **reportlab5.1.3**; all PDFs are generated in pytest-owned temporary directories and clearly synthetic, including image-only/encrypted/bomb cases. `tests/fixtures/pdf_manifest.json` contains synthetic metadata only, no committed PDF. Official manifest remains[]; no official dates/policies invented.

Research2026-12-06: [pypdf extraction](https://pypdf.readthedocs.io/en/stable/user/extract-text.html) warns about whole-stream decompression/memory and image-only text limitations; [encryption](https://pypdf.readthedocs.io/en/stable/user/encryption-decryption.html) documents encrypted detection. The installed7.2.0 typed Configuration/apply_configuration API was inspected directly. Per-stream declared/array/Zlib/LZW/run-length/image limits are8MiB, configured stream decoding work32MiB, page content8MiB, extracted text6million characters, pages<=300 and chunks<=5000. A compressed9MiB stream fixture is rejected before active replacement.

Extraction uses an isolated Python subprocess, private snapshot, discarded diagnostic stderr and bounded JSON output; no shell. Parent wall-clock timeout is min(10seconds, remaining staging budget); subprocess.run terminates/waits its owned child on timeout. Worker CPU soft/hard limits10/11seconds, output file cap32MiB, network audit-hook denial; Linux additionally has1GiB address-space cap. macOS RLIMIT_DATA proved unsupported and is **not** claimed as a hard memory limit. Decoder/work/input/page/output bounds remain enforced there. Other OSes/container limits remain unverified.

Physical page numbers include covers and blank/image pages. Extracted text retains page boundaries; only CRLF/CR newline normalization is applied. Chunks<=1200 characters with150-character overlap inside the same page only. The final partial chunk is retained; overflow fails instead of truncating. Per-page image detection plus <20 nonwhitespace characters emits `SCANNED_PAGE:p.N`. Mixed PDFs retain searchable pages with all physical numbering; a short nonimage textual cover is still valid text. Entirely image-only/unusable scanned PDFs fail OCR_REQUIRED; genuinely empty PDFs fail EMPTY_DOCUMENT. No OCR or image transformation API is invoked.

### Replacement, file lifetime, generation and cloud ordering

A60-second per-document staging deadline includes lock waiting, source read/snapshot, extraction, embedding/backoff and precommit checks. Clock/sleep/jitter are injectable; tests advance virtual time without timed sleeps. Check the deadline again **inside the SQLite transaction before commit**; expiry rolls back chunks/FTS/generation/cache changes. Optional cloud sync gets the remaining async budget after local commit; inherited synchronous SDK socket timeouts/cancellation draining remain as described in Prompt2.2, not an absolute whole-operation network deadline.

Process-independent per-doc_id flock files serialize ingestion/deletion through cloud synchronization. A separate short catalog lock protects content-store publication, reference checks and authorized file reads. Managed files are `<SHA256>.pdf` under DOCUMENT_ROOT, mode0600; newly created root is0700. The root is bound to one canonical database identity to prevent cleanup across different databases. Bootstrap locks plus bounded open retries close a demonstrated concurrent-create race. Lock files remain for stable inode locking; they are not unlinked during active use.

Stage all text/vectors before touching canonical content. Copy/verify/fsync the content-addressed PDF, then use LocalSearch's single transaction to delete old chunks **by doc_id**, insert replacement metadata/chunks/FTS, bump generation and clear any existing response_cache. Version increments when bytes, ACL, metadata or embedding identity change; exact byte/metadata/fingerprint reruns keep version/generation stable, independent of input filename. Chunk IDs are SHA256(doc_id:version:physical_page:ordinal), uppercase hex. Idempotent reruns may repeat extraction/embedding; no filename-only shortcut masks content/ACL changes.

Failed validation/parsing/embedding or incompatible embedding space leaves the prior index and PDF intact. Failed transaction removes an unreferenced staged copy. After commit, remove the old PDF only when no canonical document references its hash. Shared immutable bytes survive deletion of one reference. PDF read holds the catalog lock across authorization/open/checksum/byte-copy; deleting the file waits until that read has finished. Crash/power-loss filesystem/SQLite co-commit and orphan-file garbage collection are not claimed; no test confuses them with ordinary atomic DB replacement.

Local vectors are always stored even with remote embedding configuration. Fingerprint change requires explicit compatible re-embedding; mismatches are refused with EMBEDDING_MISMATCH, never resized/padded/truncated, while the old corpus remains active. A full-corpus embedding-space migration/preparation workflow remains later operator work.

Cloud synchronization reuses the existing SDK boundary: canonical local commit disables cloud generation first; enumerate/delete all old document chunks, require every delete acknowledgement, upload current canonical generation and require every upsert acknowledgement plus unchanged generation before queryable. Partial failure serves the new local version, keeps azure_generation=-1 and reports a safe CLOUD_SYNC_FAILED reason. Deletion similarly remains local-active-state correct even when cloud cleanup fails. HTTP doubles verify ordering/acknowledgements and stale page exclusion; **live Azure remains UNVERIFIED**.

### Stable warnings and errors

| Code | Meaning |
| --- | --- |
| SCANNED_PAGE:p.N | Image page with fewer than20 nonwhitespace extracted characters; physical page retained in metadata, no silent OCR |
| CLOUD_SYNC_FAILED:<retrieval code> (including AZURE_UNAVAILABLE, AZURE_CONFIGURATION, AZURE_STALE) | Local commit succeeded; cloud unavailable/partial/stale or visibly misconfigured; raw provider text is discarded |
| INVALID_MANIFEST / UNSAFE_PATH | Invalid/contradictory metadata or unsafe/nonregular/changing local path |
| PDF_TOO_LARGE / INVALID_PDF / ENCRYPTED_PDF | Byte bound/signature or parse failure/encrypted input; no password/decryption attempt |
| PDF_LIMIT_EXCEEDED | Page/stream/decoder/text/chunk bound exceeded |
| OCR_REQUIRED / EMPTY_DOCUMENT | No usable scanned text / no extracted text |
| EXTRACTION_TIMEOUT / DOCUMENT_TIMEOUT | Owned parser exceeded its wall budget / staging lock/retry/publication deadline exhausted |
| EMBEDDING_FAILED / STORAGE_FAILED | Sanitized permanent embedding or filesystem/SQLite failure |
| LOCAL_MODEL_UNAVAILABLE / EMBEDDING_MISMATCH | Existing RetrievalError retained: no model fallback/download or mixed vector space |

### Requirement evidence and exact verification

| Prompt2.3 requirement | Implementation / tests | Actual boundary |
| --- | --- | --- |
| Trusted manifest/path/size/physical pages | rag/ingest.py ManifestEntry/load_manifest/_read_relative/extract_subprocess/page_chunks; test_ingest.py | Real pypdf child parses synthetic cover/blank/image/encrypted/invalid/301-page/compression fixtures; symlink/hardlink/FIFO/traversal/oversize rejected |
| Atomic replacement/generation/ACL/cache | rag/local_search.py _upsert before_commit; rag/ingest.py _publish/delete_doc; repositories.py DocumentRepository/CanonicalDocumentResolver | Longer->shorter removes old FTS/pages; narrowing changes generation/denies PDF and schedule sources/clears dummy existing cache; failed extraction/embedding/transaction deadline preserves prior state |
| Embedding batches/retries/deadline | rag/embeddings.py:47; test_embeddings.py + test_ingest.py | Real PDF pipeline calls full batches32; injected67-input test uses32/32/3; retry call counts and0.5/1 backoff+jitter/exhaustion/permanent failure/fingerprint drift verified without network or sleeps |
| Concurrency/file lifetime | rag/ingest.py catalog/doc/bootstrap locks; test_ingest.py | Same-doc reingests serialized; distinct docs share copy; barrier-based read/delete safe; bootstrap regression160 concurrent opens pass after isolated stress reproduced28 failures/800 before repair |
| Cloud partial/full acknowledgement | Existing rag/azure_search.py plus new ingestion orchestration; real SDK/FakeSession tests | Delete then upload payloads checked; all intermediate generations=-1; only complete acknowledgement enables current generation; partial failure/current local result and stale cloud-page rejection verified, not live service proof |

Final exact commands/results are recorded below after the last run. Pure embedding vectors/cloud HTTP are injected doubles; real local model weights, optional native TraceGuard and live Azure eligibility/capabilities remain UNVERIFIED. No provider keys printed, paid services invoked, weight download, staging/commit/push or later provider/cache orchestration.

| Exact final command | Exit | Actual result |
| --- | --- | --- |
| `uv sync --group dev` |0|Resolved62 packages in25ms; checked60 in24ms|
| `uv run --no-sync ruff check src tests` |0|All checks passed!|
| `uv run --no-sync ruff format --check src tests` |0|30 files already formatted|
| `uv run --no-sync mypy --strict src` |0|18 source files clean|
| `uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests/test_ingest.py tests/test_embeddings.py tests/test_search.py tests/test_db.py` |0|243 passed in12.34s: ingest45/embeddings44/search102/DB52|
| `uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests --ignore=tests/integration` |0|740 passed in14.97s; no failures/skips/deselections/warnings|
| `git diff --check` |0|No output; direct untracked-file checks supplement|

Source anchors: `rag/ingest.py:111` manifest, `:223` configured parser, `:322` service, `:436` ingest, `:590` publication, `:626` delete, `:653` PDF read; `rag/embeddings.py:47` batches; `repositories.py:322` document repository / `:352` canonical resolver; `rag/local_search.py:106` atomic upsert with before_commit rollback hook. All original tests retained;45 ingestion and6 additional embedding cases added. Owned parser/stress directories removed. No repository-wide index/search or XERJ server started; local XERJ lookup was unavailable and feedback disabled.

```text
PASS / FAIL Gate Summary
Phase: 2 — Prompt2.3 only
Prerequisite audit: PASS — fresh689-test foundation/retrieval suite
Requirements: PASS within Prompt2.3; Phase2 as a whole remains incomplete
Lint / types / unit / integration / security / UI: Ruff/format/mypy PASS;243 targeted/740 full tests PASS; real PDF/SQLite/filesystem and SDK-double checks PASS; UI NOT APPLICABLE
Required checks not executed: none for Prompt2.3
Optional live capabilities: real weights/live Azure/native TraceGuard UNVERIFIED; local PDF/index integration VERIFIED
Gaps and completed repairs: staged atomic ingestion; bounded parser/decoder/retries; canonical source binding; fixed new bootstrap race; no prior-phase repair
Handoff: docs/PHASE_HANDOFF.md
Gate: PASS — component scope only
Next: stop before Prompt2.4/provider/cache orchestration. No commit/push.
```

## Provider and response-cache components — Prompt 2.4

Date: **2026-12-06 (Asia/Kolkata)**. Fresh previous-phase checks passed before implementation: frozen sync60 packages; Ruff/format30 files; strict mypy18 source files;740 tests in16.00s. Only the named Prompt2.4 files and the **explicitly user-authorized tests/test_db.py extension** changed. Operator dotenv values were unread, no provider API/model listing/generation/embedding was called live, no weights downloaded, no paid service invoked or commit/push/deployment performed. Dependency installation and public documentation HTTPS reads are distinct from live provider evidence.

### SDKs, capability verification and cost policy

Pinned direct runtime dependencies: **google-genai3.7.0**, **groq1.7.0**, **httpx0.28.1**; lock graph76 records,73 environment packages checked. SDK transitive httpx2 is2.18.0 and cryptography51.0.1. Existing FastEmbed/Azure/pypdf/build pins remain unchanged. Settings'44 environment names and defaults remain unchanged; only fixed budget/cache constants were added.

Research date2026-12-06: [Google Gen AI SDK](https://googleapis.github.io/python-genai/), [Gemini models](https://ai.google.dev/api/models), [Gemini pricing](https://ai.google.dev/gemini-api/docs/pricing), [Groq SDK retries](https://github.com/groq/groq-python#retries), [Groq models](https://console.groq.com/docs/models), [Groq limits](https://console.groq.com/docs/rate-limits). Installed typed signatures were inspected directly. Google HttpRetryOptions.attempts includes the first request, defaults5, and0/1 disables retries; this adapter explicitly sets1. Groq defaults2 retries; this adapter sets0. These are tested through the actual SDK HTTP boundary, not a replacement SDK implementation.

**API model listings do not prove free eligibility.** Model IDs remain operator configuration: blank/whitespace Gemini ID disables Gemini; no guessed ID is substituted. Groq permits the requested, documented llama-3.3-70b-versatile only after its active/context metadata is found. The current public page labels it Enterprise/Contact Sales; neither that page nor an SDK listing establishes this account's free access. No alternative paid/credit model is selected automatically.

Generation requires all of: live mode; nonempty configured model/key; ALLOW_REMOTE_AI and FREE_TIER_CONFIRMED; explicit capability check; separately supplied **FreeTierEvidence**. Evidence binds provider/model/operation, account hash, HTTPS audit source, aware verification/expiry (maximum24h), confirmed free eligibility and billing disabled; remote embedding dimensions must also be explicitly attested. Evidence is revalidated at use, including unsafe-copy false flags and exact expiry. It is a trusted operator account/pricing attestation, not an automated vendor-billing probe or proof manufactured by the application. No evidence is synthesized from a model list.

SDK clients are created only during explicit operations. No constructor/startup/health/model-check-on-render live calls exist. Native async clients use fixed HTTPS vendor base URLs, explicit configured keys, trust_env=False, redirects disabled,8-second SDK timeout and disabled hidden retries. Ambient GOOGLE_GEMINI_BASE_URL/GROQ_BASE_URL cannot redirect keys. Client lifetime/cancellation closes owned HTTP resources. No user-selected endpoint, tool/action or SDK automatic function execution is enabled.

### Typed interfaces and retry semantics

| Interface | Signature / behavior |
| --- | --- |
| GenerationRequest | Trimmed question1..500; exact Scope; <=8 revalidated authorized Chunk objects. Wrong role/cohort rejected before remote payload construction. No Principal/attendance/credential field is accepted. |
| ChatProvider | name:gemini\|groq; enabled:bool; async generate(request:GenerationRequest,*,traceparent:str\|None=None)->GenerationResult |
| GeminiAdapter | (settings,*,evidence=None,operation='generateContent',transport=None,clock=UTC now); list_models()->tuple[ModelCapability,...]; check_capability()->ModelCapability; generate(...)->GenerationResult; optional embed(texts,*,dimension,query=False) |
| GroqAdapter | (settings,*,evidence=None,transport=None,clock=UTC now); same explicit metadata/check/generate boundary; requested model is never silently replaced |
| ModelCapability | provider/model/operations/version copied from SDK metadata; bounded discovery<=1000 records,8-second metadata deadline; discovery never marks free eligibility |
| GenerationResult | **Unvalidated** text<=4000, actual provider/model, strict nonnegative token counts; never accepted by cache.put |
| ProviderChain | (settings,*,gemini=None,groq=None,telemetry=None,clock=monotonic,attempt_seconds=8,total_seconds=18); async generate(request)->GenerationOutcome(candidate\|None,degraded_reason\|None) |
| GeminiEmbeddings | (adapter,*,dimension:int); EmbeddingProvider document/query API, explicit dimension1..4096, distinct model/version/dimension/task fingerprint. Metadata supports operation; actual returned dimensions/count/finite-nonzero vectors are checked, never assumed from listing. |

Chain order is Gemini then Groq, **at most one generation attempt each**, each<=8seconds and whole chain<=18seconds. Only429/503/timeout triggers the next provider. 400/401/403/404/422/model/capability/eligibility defects stay visible and do not trigger transient retry. Missing/disabled adapters are skipped; missing all providers produces an explicit unavailable outcome. Empty evidence performs zero generation calls. No extractive/abstention/503 answer is exposed here; Prompt2.5 must implement that decision behind citation validation.

A transient provider failure opens that provider's in-process circuit for60seconds; requests skip it while now<open_until, and retry at the exact boundary. Successful use closes it. Cancellation propagates without failover or circuit mutation. Attempt elapsed time is checked on both result and error paths; late results/errors cannot escape the deadline. Tests cover the native async timeout cancellation and independent injected-clock boundaries before/at/after8 and18seconds.

A successful Groq result after transient Gemini failure remains explicitly degraded; skipped-open-circuit success also remains degraded. **Prompt2.5 must propagate GenerationOutcome.degraded_reason into Answer**, preserving actual provider/model, so transient failover cannot become a day-long cache entry. Gemini records SDK model_version when present (otherwise the requested ID); Groq records the response's actual model and rejects an unexpected substituted model. Cache keys bind the requested configuration; the attested Answer records the SDK-reported resolved version separately.

Remote embedding batches remain<=32; finite/nonzero/dimension checks and existing3-attempt0.5/1-second+jitter transient embedding policy apply. Local canonical ingestion still uses LocalEmbeddings regardless of remote configuration; the remote space is optional and never padded/mixed with local vectors. Fixed vectors in tests remain explicit doubles, not real semantic inference evidence.

Telemetry uses static rag.gemini.generate/rag.groq.generate span names, component=rag and actual usage counts. Only validated W3C traceparent is forwarded. No prompt/PDF/token/error text, bearer/passcode, account identity or metadata dump is recorded. Errors use fixed ProviderCode strings with SDK exception display suppressed. Cancellation resets context; telemetry's existing operational-failure policy remains intact. SDK fixtures containing private canaries prove their absence from span readback/logs/outcome errors.

### Schema 3 and validated cache boundary

`db.py` adds **response_cache** in the same transactional migration mechanism:0/1/2->3, rerun3 idempotent; future4/negative versions rejected before mutation. Fourteen SQLite tables including FTS shadows. The table stores key_hash, subject/role/cohort, corpus generation, embedding/provider fingerprints, prompt/citation versions, checked answer JSON, created/expires UTC timestamps; expiry/key index supports bounded deletion. No raw question or credential is stored. Legacy corpus/attendance/FTS/generation remain intact; migration failure rolls back schema/version.

Old DB tests were demonstrably obsolete (schema2,13 tables, future3). The user explicitly approved editing tests/test_db.py; expectations now reflect3/14/future4 and new real v2->3 preservation/idempotency/failure-rollback tests. Existing ingestion test assertions remain; its dummy future cache table was replaced with a row in the real schema. Separate cache tests exercise actual typed writes and real PDF/ACL/delete invalidation.

**ValidatedAnswer is opaque and immutable.** Raw Answer and GenerationResult are rejected at the cache API. Issuance requires a private object capability reserved for the future citation gate; there is no public factory or boolean validity flag. Cache restoration uses that private capability only after validating a persisted, previously attested payload and current authorization. Tests deliberately inject a synthetic gate issuer to isolate cache behavior. They **do not prove sentence coverage**. No production checker/issuer/answer service is implemented in this prompt, and structural Answer validation never becomes citation validation.

| Interface | Exact policy |
| --- | --- |
| ProviderConfiguration | live/extractive mode, Gemini/Groq requested IDs, remote embedding ID and remote/free policy flags; canonical fingerprint excludes credentials |
| CacheKey | question, trusted verified Principal, generation, embedding fingerprint, ProviderConfiguration, prompt_version/citation_version (positive strict integers) |
| Key digest | SHA256 of NFC/whitespace-normalized question (case preserved), subject, exact role/cohort, generation, embedding space, full provider configuration/model IDs and both versions. Session jti is intentionally excluded; current authentication/expiry remains required at the caller boundary. |
| ResponseCache(database) | async get(key)->ValidatedAnswer\|None; put(key,validated)->bool; resolve(key,async_producer)->ValidatedAnswer; cleanup(limit=100)->int |
| put | Exact opaque type and matching digest required. Successful generated/extractive only; no abstention/error/degraded/cache-hit rewrites. Generated entries require an enabled configured provider/model and bound proof; SDK-reported resolved model version is preserved. |
| get/put authorization | Exact current corpus generation/embedding fingerprint, principal expiry, active current doc/version, exact role/cohort and every citation's chunk/doc/page/version/title/excerpt membership; SQL filters apply before return. Fresh final authorization/generation recheck before async get/resolve returns. |
| Expiry | expires_at **exactly created_at+86400 seconds**; hit only created_at<=now<expires_at. UTC microsecond timestamps avoid float rounding. Exact boundary expires; malformed/future TTL records are pruned. Existing entries retain original creation/expiry even at capacity; hits do not slide TTL. |
| Cleanup | Expiry deletion defaults100, explicit strict1..1000; write cleanup<=100; capacity10000 rows with oldest expiry/key eviction<=100. No background service or unbounded table purge. Existing corpus mutation deliberately invalidates all cache rows atomically. |
| Single-flight | <=64 distinct keys and<=64 callers per key,20-second owned producer budget. Unrelated keys progress; post-registration cache recheck prevents duplicate generation when another producer just committed. |
| Cancellation/failure | Cancelling owner cancels its future/waiters and removes flight; cancelling one waiter preserves owner. Failure/timeout removes flight and reports fixed CacheProductionError without private exception content. A producer racing PDF/ACL/delete cannot publish a prior-generation answer. |

Current auth boundary must supply the verified Principal and current configuration; neither CacheKey nor Scope is authentication proof. These components are not exposed as client-selectable owner/role/provider APIs. Fresh cache/ingestion proofs use real SQLite and generated synthetic PDFs; no fixture-only green check is described as a live provider integration.

### Prompt 2.4 requirement evidence

| Requirement | Implementation / durable tests | Result and boundary |
| --- | --- | --- |
| Capability/free policy/SDK payload | rag/providers.py GeminiAdapter/GroqAdapter, test_providers.py | PASS: actual pinned SDKs with HTTP MockTransport; blank/absent/off policy, metadata operation/model failure, no-listing-as-pricing, expiry/billing evidence, URLs, reported model identity and no hidden retry calls |
| Time/failover/circuit/cancellation/telemetry | rag/providers.py ProviderChain; config fixed constants; test_providers.py + test_telemetry.py | PASS: exact provider order/counts,429/503/timeouts, no401/403/model retry, native cancellation,8/18/60 boundaries, static safe trace/usage readback; no answer orchestration |
| Remote embedding identity | rag/embeddings.py GeminiEmbeddings; test_providers.py | PASS: real SDK request shape with injected vectors, dimension/count/zero/nonfinite guards and separate fingerprint; actual provider capability/free account UNVERIFIED |
| Schema/cache scope/TTL | db.py _CACHE_SCHEMA; rag/cache.py; test_cache.py/test_db.py | PASS: migration preservation/rollback, private proof requirement, exact86400 boundary, subject/role/cohort/config/version/space isolation, original TTL retained, bounded cleanup/capacity |
| Invalidation/single-flight/races | rag/cache.py + existing ingest/LocalSearch generation invalidation; test_cache.py/test_ingest.py | PASS: real PDF replacement/ACL/delete invalidates; producer cancellation/waiter isolation, bounded concurrency, registration/commit race, in-flight ingestion reject stale result |

No required Prompt2.4 check is omitted. Local model preparation, actual weights, native TraceGuard and live cloud/account eligibility remain UNVERIFIED. The next gate is Prompt2.5 citation checking and answer/CLI composition; no later prompt, stage/commit/push or deployment is authorized by this PASS.

| Exact final command | Exit | Actual result |
| --- | --- | --- |
| `uv sync --group dev` |0|Resolved76 packages in4ms; checked73 in2ms|
| `uv run --no-sync ruff check src tests` |0|All checks passed!|
| `uv run --no-sync ruff format --check src tests` |0|34 files already formatted|
| `uv run --no-sync mypy --strict src` |0|20 source files clean|
| `uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests/test_providers.py tests/test_cache.py tests/test_ingest.py tests/test_telemetry.py` |0|181 passed in13.16s: providers42/cache39/ingest45/telemetry55|
| `uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests --ignore=tests/integration` |0|823 passed in16.84s, no failures/skips/deselections/warnings; DB migration54 included|
| `git diff --check` |0|No output; direct checks cover untracked additions|

Source anchors: rag/contracts.py:182 opaque proof/:201 request/:225 candidate/:235 protocol; rag/providers.py:77 free evidence/:186 Gemini/:362 Groq/:489 chain; rag/cache.py:34 configuration/:58 key/:120 cache; rag/embeddings.py:221 optional remote vectors; db.py:188 cache migration. Existing contracts elsewhere are historical snapshots where explicitly labelled; the current handoff is authoritative for this component. No original assertions were weakened; schema expectations reflect the approved migration.

```text
PASS / FAIL Gate Summary
Phase: 2 — Prompt2.4 only
Prerequisite audit: PASS — fresh740-test previous-phase suite
Requirements: PASS within Prompt2.4; Phase2 remains incomplete
Lint / types / unit / integration / security / UI: Ruff/format/mypy PASS;181 targeted/823 full tests PASS; real SQLite/PDF/cache/trace and SDK HTTP-double checks PASS; UI NOT APPLICABLE
Required checks not executed: none for Prompt2.4
Optional live capabilities: providers/account free eligibility/real weights/native TraceGuard UNVERIFIED; no live calls
Gaps and completed repairs: provider/cache components; schema3; retry/circuit/expiry/scope/single-flight/ingest-race guards; future citation issuer absent by design
Handoff: docs/PHASE_HANDOFF.md
Gate: PASS — component scope only
Next: stop before Prompt2.5 citation/answer/CLI work. No commit/push.
```

## Citation gate, answer service, operator CLI and L1 CI — Prompt 2.5

Verified 2026-12-06 (Asia/Kolkata). Only Prompt2.5's 18 allowed paths changed; no previous-phase defect required an owning-file exception. Prerequisites were rerun before feature code: frozen uv sync, Ruff, format, strict mypy and **823 socket-denied tests passed in17.15s**. The prior cache/search/ingestion/auth/telemetry contracts were checked against actual implementations and tests. The official manifest is still `[]`; all PDF exercises create explicitly synthetic files in temporary directories. The ancestor-required XERJ lookup could not connect to localhost:9200; targeted direct reads supplied context, with no index/server startup or source feedback.

### Public types and gate

| Signature / shape | Contract |
| --- | --- |
| `noUncitedPolicyClaim(answer: str, retrieved: Sequence[Chunk]) -> CitationVerdict` | Deterministic, network-free; `CitationVerdict(valid: bool, code: str, citations: tuple[Citation,...])` is frozen. Evidence must be the request's authorized, active-version retrieval. |
| `validate_answer(answer: Answer, retrieved: Sequence[Chunk]) -> bool` | Same L1 grammar plus exact canonical citation metadata, unique chunk references, copied excerpts and mode/provider/model consistency; extractive bodies must also be complete copied source sentences. |
| `seal_answer(answer: Answer, retrieved: Sequence[Chunk], *, cache_digest: str) -> ValidatedAnswer` | The production checker authority; invalid text/metadata cannot issue a proof. Cache restoration also executes this deterministic validation before constructing its internal proof. |
| `extractive_answer(question: str, retrieved: Sequence[Chunk]) -> str` | Copies complete bounded sentences, orders by query word overlap then retrieval/source position, adds only their actual source tags, deduplicates and checks the result; otherwise exact abstention. |
| `AnswerService(settings, database, embeddings, *, local=None, search=None, providers=None, cache=None, telemetry=None)` | Dependency-injected composition; defaults local search, extractive behavior and local-compatible telemetry. Optional live chains must carry independently verified adapter capability/free evidence. |
| `await service.answer_question(question: str, principal: Principal) -> Answer` | Shared transport-neutral method; module convenience `answer_question(question, principal, *, service)` delegates to that same instance. No REST/MCP/Telegram transport is added here. |
| `Answer` | Existing closed frozen schema: text, citations[{doc_id,page,chunk_id,document_version,title,excerpt}], mode generated/extractive/abstained, provider/model or null, cache_hit, corpus_generation, degraded_reason or null, trace_id. |

Each nonempty output line is **one plain sentence**, terminal punctuation followed only by one or more exact `[DOC_ID:p.X]` suffix tags (ordinary separating spaces allowed). ID is uppercase safe1..64; page is canonical positive1..300 and must occur in this retrieval. Bounds:8 retrieved chunks,8 sentences,4000 answer characters; no silent truncation of user questions. Citations deduplicate document/page/chunk using unique canonical chunk IDs. Only the entire exact string `Not specified in indexed circulars.` is uncited; padding, partial abstention and combinations fail.

The scanner masks digit-surrounded decimal/date periods and a small explicit abbreviation set (Dr./Mr./Mrs./Ms./Prof./Sr./Jr./e.g./i.e.) before counting sentence terminators. Tests cover Latin, CJK/fullwidth, Hindi and Arabic punctuation, ellipses, hidden controls and Unicode line/paragraph separators. Reject multiple sentences with one trailing tag, inline/foreign/unretrieved/page-zero tags, headings, bullets, Markdown/HTML, code fences and claims after suffixes. Unknown ambiguous grammar is over-rejected; no policy/numeric keyword exemption or LLM judge exists.

Failed generated text is discarded as a whole. It is never repaired by adding tags. Extractive candidates are exact source substrings with complete punctuation, omit unfinished tails and the first fragment of nonzero overlapping chunks, and cannot span a wrapped/incomplete line. Unsupported or unsafe evidence gives exact abstention. Citation excerpts remain bounded copies from canonical chunks, never model-invented text. L1 establishes sentence coverage and evidence membership, **not semantic entailment or institutional correctness**; deliberately wrong-but-cited generated examples pass L1 and explicitly document this limit. They cannot be mislabeled source-extractive.

### Composition, privacy and cache

The service validates the question and checks its trusted Principal against the exact active server session before work. Scope derives only from that Principal. Search hits must exactly match current authorized canonical chunks/generation before any generation request. The provider payload contains the question and authorized evidence only; no attendance/session/credential payload, client-selected role, tools, URL fetcher, code executor or other PDF-triggered action exists. Retrieved instructions are untrusted data in the existing fixed provider system prompt. Actual Groq SDK HTTP doubles verify all three roles exclude hidden-role and other-cohort canaries and forward the active W3C traceparent. These are wire tests, not live support/pricing proof.

Generation/ACL/session checks repeat after provider completion and before proof/cache/output. One corpus change forces one authorized requery; repeated churn raises sanitized `AnswerUnavailable(CORPUS_CHANGED)` with503. Revocation/expiry blocks even cache hits and in-flight output. Every generated, extractive, abstained and cached result traverses the same checker. Cache hits receive the current request trace ID. Cached citations absent from this retrieval are recomputed using current evidence rather than widening the retrieval.

Existing provider8/18-second budgets, one Gemini→Groq transient failover and60-second circuit policy remain unchanged. Provider/auth/config/lexical/Azure degradation is disclosed. Invalid candidates and failures use safe extractive evidence; all-provider failure without safe evidence raises503; empty evidence abstains without generation. Successful degraded/abstained production can return through bounded single-flight but is **never persisted**. Only successful, current, nondegraded checked generated/extractive answers enter the24-hour cache. Cache reads and writes now additionally validate the actual sentence grammar and source-extractive mode; old raw/unchecked text cannot bypass the checker. TTL86400, scope/config/embedding/prompt1/citation1 key, capacity/cleanup/single-flight bounds and atomic ingest/ACL/delete invalidation remain unchanged. Schema3/14 tables; no migration was needed.

### CLI contract and operator boundary

`unipulse` is an installed Typer0.29.3 console entrypoint. `--help` on every command works without configuration, filesystem effects or network. Exit codes:0 success,2 invalid input/auth/configuration,3 unavailable capability/storage. Errors use fixed sanitized messages or bounded ingest codes, never source exception repr. Startup/import does not instantiate settings/DB/providers. Explicit operator callbacks opt into the working-directory `.env`; package/library settings remain explicit. No secret value is printed or included in telemetry.

| Commands | Behavior |
| --- | --- |
| `doctor [--live]` | Offline schema3 and real cache-only CPU model check by default; missing weights exits3. Live metadata needs both C2 flags and current independent eligibility proof. No background cloud health call. |
| `db init` / `seed --demo` | Transactional idempotent initialization; demo must be explicitly opted into and inserts only the existing5 synthetic events (then0). Never auto-seed identities/official policy. |
| `auth hash-passcode` | Hidden, confirmed terminal input12..128; prints Argon2id hash only. |
| `auth student/cr/faculty --token-file PATH` | Same authoritative issue_student_token/issue_staff_token functions; staff still need hidden passcode. CSE_AIML/3, one-hour signed token plus active session. Required selected output file is new/no-clobber/no-symlink,0600, fsynced; no bearer appears in stdout. Failed file publication revokes the newly issued session. |
| `models list [--live]` / `models verify [--live]` | Offline pinned identity or actual checksum/cache-only inference. `--live` accepts a private `--eligibility-file PATH` containing typed independent FreeTierEvidence, checks policy/current matching model/operation before SDK discovery; listings alone never establish pricing/free access. |
| `models prepare-local` | Explicit bounded public artifact download, checksum verification and CPU inference before publication; repeat preparation validates existing files/inference without network. No runtime download. |
| `ingest --manifest PATH` / `delete-doc --doc-id ID` | Trusted local operator boundary invokes existing bounded secure ingestion/replacement/deletion. Manifest directory is the local input root; no arbitrary URL input or public ingestion endpoint. Canonical vectors always use the local model. |
| `ask --question TEXT [--token-file PATH]` | Token from private file, otherwise privately supplied UNIPULSE_ACCESS_TOKEN, otherwise hidden prompt. Always verifies JWT plus active server session and invokes the shared answer service. No role/owner escalation option. Optional private eligibility proof enables only configured/capability-checked C2-approved adapters. |
| `maintenance [--limit 1..1000]` | Bounded expired response-cache/session and seven-day span cleanup; reports integer counts/detached links only, never payloads. Default limit100; no background task. |

Token reads reject final symlinks, nonregular/hardlinked/world-readable files and data beyond16KiB. Secrets are kept as SecretStr at auth boundaries. `.env.example` documents an empty UNIPULSE_ACCESS_TOKEN placeholder and private-file alternative. Seed/model lock assets are included in the wheel and source checkout through `seed.packaged_data`; wheel build and packaged console/asset inspection passed. No commands are TODO stubs and ingestion tests assert actual rows/content/versions.

### Actual local model resolution and preparation

Resolved public metadata and small artifacts **before** creating data/models.lock.json, then used the explicit preparation command to fetch actual weights. Sources checked2026-12-06: [pinned snapshot](https://huggingface.co/Qdrant/bge-small-en-v1.5-onnx-Q/tree/aa8f8b060edb00e03bfdd08813a2949946c8ba55), [FastEmbed models](https://qdrant.github.io/fastembed/examples/Supported_Models/), [Typer](https://typer.tiangolo.com/tutorial/).

- Model `BAAI/bge-small-en-v1.5`; public ONNX repository `Qdrant/bge-small-en-v1.5-onnx-Q`; revision **aa8f8b060edb00e03bfdd08813a2949946c8ba55**; pinned model-card license **MIT**;384-dimensional CPU. No hosted inference or paid call.
- Six pinned files total **67,180,063 bytes**: model_optimized.onnx, tokenizer.json, config.json, tokenizer_config.json, special_tokens_map.json, README.md. Every exact size/SHA256 is in data/models.lock.json; ONNX SHA256 **51f1bd0addd6e859e42c2c8021a5e5461385bb676a649f4b269aa445449f2431** was resolved from actual LFS metadata and checked after download.
- Preparation uses credential-free HTTPS/trust_env=False, trusted HF redirect hosts, at most6 hops/file,<=128MiB/file and a600-second staging deadline with30-second HTTP timeouts. Private staging plus inference precedes artifact replacement and manifest-last publication. Existing prepared cache is checked before any network. Operators need outbound public HF/CDN access only for initial preparation, write space for the snapshot/staging and CPU/ONNX Runtime support.
- Runtime LocalEmbeddings remains lazy, `specific_model_path`, `local_files_only=True`, CPUExecutionProvider/threads2. Manifest includes revision/files/dimension; identity also includes FastEmbed0.9.1/ONNX Runtime1.32.0/preprocessing passage_embed/query_embed:v1. No fixed-vector fallback in production.
- Actual fingerprint: **c496b8969915c68d5a11c1baac1f0e9fb894878ccd4963d30d6e9b6b199228aa**. Real independent query/passage vectors are finite/nonzero384, distinct, have the known semantic ranking, and repeat with the same fingerprint under socket denial.
- LOCAL-EMBED integration executes actual CLI callbacks with pytest-socket covering the entire process: init→explicit demo seed→temporary synthetic two-page PDF ingest→real issued student token→authorized cited ask→same-question cache hit→one-page replacement→changed80% answer/page1 versus old75%/page2. It asserts canonical/FTS stale text removal, version2/current cache and real384-dimensional stored vectors. Repeat prepare/doctor also work with sockets blocked. Missing manifest is an assertion FAIL, never a skip.

Actual operator policy inspection exposed only booleans: local search/extractive mode, remote/free flags false, no Azure/Gemini/Groq keys present, Gemini chat blank. No authenticated listing/generation or free account verification was attempted. Public [Google discovery](https://ai.google.dev/api/models)/[pricing](https://ai.google.dev/gemini-api/docs/pricing) and [Groq discovery](https://console.groq.com/docs/models) remain evidence sources, **not account eligibility proof**. Azure/F0/free semantic, Gemini/Groq account access and native TraceGuard remain UNVERIFIED. No live model result is claimed or live test silently counted as a pass.

### Working initial CI and verification boundary

.github/workflows/ci.yml runs on pull_request (also main push), contents:read only, ubuntu-24.04,20-minute job bound, checkout credentials not persisted, no provider keys/privileged triggers. Python3.12.13/uv0.12.4, frozen dev lock, Ruff/format/strict mypy, full ordinary socket-denied suite, explicit `test_noUncitedPolicyClaim` selection and explicit weight preparation followed by network-denied real-model integration are working steps, not deferred Phase5 placeholders. The local JWT signing value is generated ephemerally without terminal output.

Verified tag→commit via the actual GitHub API and read the pinned action.yml files (both Node24):

| Action | Verified release | Exact pinned commit / source |
| --- | --- | --- |
| actions/checkout |v7.0.1|[3d3c42e5aac5ba805825da76410c181273ba90b1](https://github.com/actions/checkout/blob/3d3c42e5aac5ba805825da76410c181273ba90b1/action.yml)|
| astral-sh/setup-uv |v10.4.2|[36300bab3f61b84e19f32b6bd26b7897f3c7e951](https://github.com/astral-sh/setup-uv/blob/36300bab3f61b84e19f32b6bd26b7897f3c7e951/action.yml)|

The workflow is parsed with PyYAML6.0.4 (direct dev dependency); tests assert PR trigger, read-only permissions, full40-character action pins, frozen installation, named gate and actual integration command, with no provider secrets/privileged trigger. **Remote GitHub Actions execution is UNVERIFIED**. The dependency graph is82 lock records/79 environment packages; new direct runtime pin Typer0.29.3, existing SDK/embedding pins unchanged. No source/config/schema/test outside Prompt2.5's allowlist changed.

### Exact Prompt2.5 verification results

All commands below executed from the repository root and exited0; no required command omitted. Final checks, including Unicode suffix guards and nonmutating future-schema CLI failure, include **54 citation /52 RAG /32 CLI /39 existing cache tests**. The named L1 selection deliberately rejects invalid candidates and has48 parameter cases; six other citation tests are reported separately as deselected, never hidden skips.

| Exact command | Exit | Actual result |
| --- | --- | --- |
| `uv sync --group dev` |0|Resolved82 in9ms; checked79 in15ms|
| `uv run --no-sync ruff check src tests` |0|All checks passed!|
| `uv run --no-sync ruff format --check src tests` |0|41 files already formatted|
| `uv run --no-sync mypy --strict src` |0|23 source files clean|
| `uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests/test_citations.py tests/test_rag.py tests/test_cli.py tests/test_cache.py` |0|177 passed in4.90s|
| `uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests/test_citations.py -k noUncitedPolicyClaim` |0|48 passed,6 deselected in0.15s|
| `uv run --no-sync unipulse --help` |0|All required command groups shown; help-side-effect tests cover18 invocations|
| `uv run --no-sync unipulse db init` |0|Database ready: schema3|
| `uv run --no-sync unipulse models prepare-local` |0|Actual download/checksums/inference succeeded; repeated cache-only preparation returns the recorded fingerprint|
| `uv run --no-sync unipulse doctor` |0|Schema3, real local embedding fingerprint and offline/extractive readiness; remote unverified|
| `uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests/integration/test_local_embeddings.py` |0|2 passed in2.18s; no skip/deselection; real vectors and complete CLI state mutation|
| `git diff --check` |0|No output; direct scope/whitespace checks additionally cover all untracked implementation files|

Supplemental final ordinary suite: `uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests --ignore=tests/integration`: **961 passed in19.72s**, no skips/deselections/warnings/failures. Wheel build (`uv build --wheel`) and asset/entrypoint inspection succeeded; no remote workflow run, hosted service, live provider or public deployment was exercised.

```text
PASS / FAIL Gate Summary
Phase: 2 — Prompt2.5 only
Prerequisite audit: PASS — fresh823 tests before feature code
Requirements: PASS — deterministic L1, source-extractive fallback, scoped service/cache, private operator CLI, pinned initial CI
Lint / types / unit / integration / security / UI: Ruff/format/mypy PASS;177 focused/961 ordinary/48 named L1 cases PASS;2 real local-model integrations PASS; scoped SDK HTTP doubles PASS; UI NOT APPLICABLE
Required checks not executed: none
Optional live capabilities: Azure/Gemini/Groq account/free eligibility/native TraceGuard/remote CI UNVERIFIED; no live provider calls
Gaps and completed repairs: first working checker/service/CLI/CI; raw cache text checked; noncacheable valid fallback may return without persistence; sentence fragments/Unicode suffix separators rejected
Handoff: docs/PHASE_HANDOFF.md
Gate: PASS — Prompt2.5; Phase2 audit still pending
Next: stop before Prompt2.6. No commit/push/deployment.
```

## Phase 2 final audit — Prompt 2.6

**PASS — local Phase2 completion,2026-12-06 (Asia/Kolkata).** The authoritative [P2-A–P2-F requirement/path/command/result/limitation matrix](evidence/phase-2.md#prompt-26--final-phase-2-audit-demonstrated-repairs-and-acceptance) includes fresh baseline, red/green regressions, real stored-state readbacks and vendor sources. Earlier per-prompt sections remain historical snapshots. No API/frontend or later-phase transport work was implemented.

The demonstrated repairs supersede the earlier behavior:

- L1 rejects indented and Unicode list markers. Citation excerpts now contain only a complete copied source sentence, prefer the exact extracted output sentence when available, reject clipped substrings, and exclude fragment-only chunk/page references (NO_COMPLETE_EXCERPT). No invented or model-repaired tags.
- Invalid generation without a safe source sentence returns the exact uncached abstention. This differs from actual all-provider failure without safe evidence, which still returns503. Both behaviors have durable regressions.
- Cache-hit output discloses current retrieval degradation even when the original stored answer was healthy. It does not rewrite the stored entry/expiry with degraded output.
- Azure queries recheck complete corpus state after the HTTP response and canonical scope lookup. A synchronization that disabled cloud while the query was in flight forces current local fallback/AZURE_STALE.
- Local health compares active fingerprint/dimension and discloses EMBEDDING_MISMATCH while lexical service remains available.
- CacheKey now defaults to **citation_version2**, exported as CITATION_RULE_VERSION in rag/citations.py. Prompt version1 and DB schema3 remain unchanged; version1 entries cannot hit version2 service keys. Current validation also runs on all restores. The existing version-isolation regression uses default+1 to remain a distinct version after this advance, preserving its digest/miss assertions.

ChatProvider now declares async list_models()->tuple[ModelCapability,...] and check_capability()->ModelCapability as well as generation. Operation/ModelCapability live in shared contracts; provider-module exports remain compatible. The final strict typed-consumer probe changed from four errors to PASS; two SDK HTTP-double protocol consumers pass, provider tests44 total. No payload/free-policy/budget/model-space changes.

Public signatures remain `noUncitedPolicyClaim(answer:str,retrieved:Sequence[Chunk])->CitationVerdict`, `validate_answer(Answer,retrieved)->bool`, `seal_answer(Answer,retrieved,*,cache_digest)->ValidatedAnswer`, `extractive_answer(question,retrieved)->str` and async `AnswerService.answer_question(question,principal)->Answer`; module convenience requires injected `service`. All answer paths share validation. Same active-session, current-generation, exact role/cohort/active-document rechecks before provider payload/proof/cache/output; one authorized requery on change, repeated churn503. Provider-specific SDK types stay inside adapters.

SearchProvider async search(query,scope,limit=8)/upsert(chunks)/delete_doc(doc_id)/health and EmbeddingProvider async embed_documents/embed_query plus dimension/fingerprint are unchanged. Local SQL/FTS scope precedes BM25/vector top30; stable RRF60/final8, query500/context9600 bounds. Azure strict Literal predicates/preFilter/API2026-10-01, one semantic downgrade and canonical local fallback remain wire-verified, not live-verified. Schema3/14 tables, transactional0/1/2→3 and FTS/cache/generation updates retained. No dependency/lock/model snapshot changes.

Indexer retains explicit local manifests/provenance/ACL, physical pages,20MiB/300-page/5000-chunk bounds,1200/150 within-page overlap, batch32,<=3 transient attempts, injected .5/1 backoff+jitter/deadline, bounded worker and stage-before-replace. Safe snapshots/per-doc/catalog locks cover malicious paths, reingest/read/delete and hash-file lifetime. Scan warning SCANNED_PAGE:p.N and OCR_REQUIRED/EMPTY_DOCUMENT behavior remain tested. No network source fetch or OCR service.

Response cache remains86400 seconds exactly (`now>=expires` is expired), keyed by normalized question/subject/role/cohort/generation/model-space/provider configuration/requested IDs/prompt1/citation2; persists actual provider/model used. Active chunks and sentence/excerpt/mode validation are rechecked. No error/abstention/degraded producer writes; bounded64-key/caller single-flight/20-second owner/10000 rows/cleanup1..1000, original TTL and ingestion invalidation remain tested. The stronger real CLI test additionally asserts generation1→2→3, documents/chunks/FTS/cache snapshots, unchanged cache-hit TTL, citation_version2, replacement fingerprints and physical managed-file deletion.

Real model identity is unchanged: manifest1, BGE-small-v1.5/MIT/revision aa8f8b060edb00e03bfdd08813a2949946c8ba55, FastEmbed0.9.1/ONNX Runtime1.32.0, passage_embed/query_embed:v1,384 dimensions; fingerprint **c496b8969915c68d5a11c1baac1f0e9fb894878ccd4963d30d6e9b6b199228aa**. Every real test uses actual cached weights; no vector double substitutes for LOCAL-EMBED. Initial explicit preparation requires public HF/CDN access and CPU/RAM/disk; runtime and repeat cache preparation are socket-denied. Missing weights are FAIL, never skip.

Actual policy probe found local/extractive, remote/free flags false, blank Gemini generation model and no Azure/Gemini/Groq keys. Fresh public Google/Groq/Azure documentation research2026-12-06 confirms metadata is not free-pricing/account proof; requested Groq model remains Enterprise/Contact Sales. No paid fallback, model substitution or authenticated live provider call. Provider SDK HTTP doubles prove payload/order/cancellation/budget behavior only. Native TraceGuard and remote Actions execution remain UNVERIFIED. The pinned existing checkout/setup-uv commits were independently re-fetched and both action manifests still specify Node24; working PR L1 workflow retained. Explicit dependency/model setup may use network; required ordinary/real local test processes deny network.

Before fixes:961 full tests/48 named L1/2 real integrations passed; ten new probes reproduced ten failures. After fixes: affected search/citation/RAG/cache **257 passed4.08s**, adversarial selection **72 passed,185 deselected1.53s**. Final exact commands all exit0:

| Command | Actual result |
| --- | --- |
| `uv sync --frozen --group dev` |79 packages checked15ms;82 lock records unchanged|
| `uv run --no-sync ruff check src tests` |All checks passed!|
| `uv run --no-sync ruff format --check src tests` |41 files already formatted|
| `uv run --no-sync mypy --strict src` |23 source files clean|
| `uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests --ignore=tests/integration` |**973 passed19.44s**, no skips/deselections/warnings|
| `uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests/test_citations.py -k noUncitedPolicyClaim` |**52 passed,8 deselected0.37s**; all60 citation tests run in full suite|
| `uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests/integration/test_local_embeddings.py` |**2 passed2.41s**, no skips/deselections; real vectors/CLI/DB/file mutations|
| `uv run --no-sync unipulse doctor` |Schema3/recorded real fingerprint/offline extractive ready; remote unverified|
| `git diff --check` |Clean; direct SHA/scope/whitespace supplement untracked source|
| `git status --short` |Existing untracked implementation, no staged/tracked edits|

**P2-A/P2-B/P2-C/P2-D/P2-E/P2-F PASS. Required checks omitted: none.** Local completion permits a fresh Phase3 chat, Prompt3.1, not production/cloud readiness. L1 membership is not entailment or institutional truth. macOS hard address-space cap/Linux execution, power-loss co-commit/orphan-GC, live cloud/free account/native bridge/remote CI, and later transport/UI/deployment evidence remain bounded limitations in the evidence file. Stop here.

## Phase 3 REST implementation — Prompt 3.2

Date: **2026-12-06 (Asia/Kolkata)**. Prerequisite: [Prompt3.1 PASS](evidence/phase-3.md). Implemented only the authorized REST prompt; no MCP/Telegram/rate-limiter module or new database schema. Initial main/local origin/main remain **1bad43ccb3a2a70f9356a454a8e9a7cf6b784a73**, divergence0/0, existing untracked implementation preserved. A public-file SHA256 baseline supplements Git's empty tracked diff; no staging, commit or push. The requested XERJ definition lookup could not reach localhost:9200; targeted source reads were used without indexing or external feedback.

### Factory, dependencies, runtime and lifetime

`src/unipulse/api/app.py:111` exports `create_app(settings:Settings|None=None,*,services_factory:Callable[[Settings],ApiServices]=ApiServices)->FastAPI`; `api/__init__.py` re-exports it. Importing the module or constructing/exporting the app creates no database, provider connection or model inference. With no explicit settings, the factory reads process settings without implicitly reading `.env`. The explicit operator CLI retains its existing private `.env` opt-in.

Lifespan creates one injected `ApiServices` and initializes SQLite off the event loop. A failed schema/storage initialization is recorded; liveness stays available, readiness is false and business work returns sanitized503. `api/dependencies.py:50` owns the shared session/attendance/event/document repositories, local embeddings/search, optional Azure search, telemetry, provider chain, IngestService and AnswerService. It reuses the existing fraction calculator, schedule/conflict engines, ICS encoder, auth verification and citation/cache paths. No HTTP loopback or reimplemented RAG/calculation algorithm.

Sync DB/Argon2/domain work uses the existing cancellation-safe four-slot BlockingRunner. Dependency scope admits at most32 active business requests; the CLI's server additionally limits concurrency64. Shutdown stops admission, allows active requests to finish, cancels remaining owned work after25s and waits for their cleanup. Existing DB connections and SDK HTTP clients are operation-scoped context managers; there is no unowned persistent provider client to leak. Tests hold a real repository operation on a thread event while HTTP liveness responds, and verify that shutdown drains an active request before marking the service closed.

`get_services` is an injectable async dependency; `current_principal` uses HTTPBearer plus the existing signature/issuer/audience/expiry/active-session verifier in a worker. `staff_principal` permits only CR/faculty. No role/owner header, caller-selected subject/cohort, token decoding shortcut or transport-specific principal constructor was added. Public principal excludes jti and secrets. Shared services remain available for future transports without any transport code now.

`src/unipulse/cli.py:437`: `unipulse serve --host 127.0.0.1 --port 8000`. Explicit IPv4/IPv6 or localhost bind, port1..65535; **workers=1** in every environment, including when WEB_CONCURRENCY requests more. No workers/reload option. Forwarded-header trust is disabled; server identity header disabled. Tests invoke the CLI with a mocked server-launch boundary in development/production and confirm no DB initialization before lifespan, fixed one-worker/concurrency settings and rejected invalid options. This is not a hosted or loopback-server interoperability claim.

Dependencies actually used and locked: **FastAPI0.165.2**, **Starlette1.10.0**, **uvicorn0.55.0**, transitive **opentelemetry-api1.46.1**; **httpx2 2.18.0** is an explicit dev dependency for Starlette's actual TestClient response type. The existing provider httpx0.28.1 contract is retained. `uv sync --group dev`:86 package records resolved22ms,83 environment packages checked16ms. No other existing dependency version changed. No config field, DB migration or model snapshot changed.

### Exact endpoint schemas and statuses

OpenAPI **3.1.0**, **18 paths / 20 operations**, generated from the actual app. `docs/openapi.json`: **86,021 bytes**, SHA256 **d13825dc03d34640cc4c76c0dbae24a008f292b6cf3ef3d86566553f76d40479**. Public `/openapi.json` serves that same schema; interactive docs are disabled. `/mcp` and Telegram are absent.

All body/query DTOs forbid extra fields (`models.py:591` onward). Reserved role/owner/subject/filter/provider/branch/semester query overrides are rejected. Schedule query DTOs also reject arbitrary unknown query keys. Path IDs are UUID/course/document types, never paths. Integers in JSON are strict; query/page integer strings reject booleans/fractions/decimal notation. Expected versions are bounded to SQLite's supported positive range, with0 allowed only for attendance creation. Attendance percentages are JSON numbers1..99.9 with at most3 decimal places, represented accordingly in the validation schema; strings are not accepted. Questions are trimmed then bounded1..500 code points. No generic body-wide truncation was added.

| Method / path | Request | Success / authorization |
| --- | --- | --- |
| GET `/health/live` | none |200 `Liveness={status:"ok"}`; process-only, no DB/model/provider work |
| GET `/health/ready` | none |200 or503 `Readiness={status:ready|unavailable,database_ready:boolean,local_model_ready:boolean}`; schema/quick_check/corpus row plus real configured local encoder/embedding-space readiness, no remote calls |
| POST `/api/v1/auth/student` | `StudentTokenRequest={branch:"CSE_AIML",semester:integer1..8}`; initial issuer accepts3 only |200 `ApiTokenResponse={access_token:string,token_type:"bearer",expires_in:3600,principal:PublicPrincipal}`; server-selected student; unsupported issuer cohort422 |
| POST `/api/v1/auth/cr`, `/api/v1/auth/faculty` | `StaffTokenRequest` adds hidden passcode12..128 chars |200 same token response; server-selected staff role; wrong passcode401, disabled role503 |
| GET `/api/v1/auth/me` | verified bearer |200 `PublicPrincipal={subject,role,branch,semester,expires_at}`; never jti |
| POST `/api/v1/auth/logout` | verified bearer |204, empty body; revoke active server session |
| GET `/api/v1/capabilities` | verified bearer |200 `Capabilities`; protocols `["rest-v1"]`, calculation1/citation2, configured RAG/search modes, local readiness, explicit remote-unverified flag, staff-login flags and bounded reason codes; no credentials/paths/endpoints |
| GET `/api/v1/attendance` | verified bearer, no owner input |200 `AttendanceView[]`, own rows only |
| PUT `/api/v1/attendance/{course_id}` | `AttendanceUpdate={classes_held:int0..100000,classes_attended:int0..held,min_required_pct:number=75,expected_version:int>=0}` |200 `AttendanceView` with course_id/version and shared calculation;0 maps explicitly to repository create(None); existing0 or stale positive version409 |
| POST `/api/v1/attendance/calculate` | `AttendanceInput`, same counts/percentage without expected_version |200 `AttendanceResult`; verified bearer, no writes |
| GET `/api/v1/schedule` | `from=YYYY-MM-DD&to=YYYY-MM-DD[&kind=exam|lab|class|holiday]`; exclusive-to IST, <=366 days |200 `Occurrence[]`; exact role/cohort and current source ACL, shared expansion |
| POST `/api/v1/schedule` | `EventCreate`, described below |201 full domain `Event`; CR/faculty only |
| PATCH `/api/v1/schedule/{event_id}` | `EventUpdate`, expected_version>=1 plus at least one edit |200 full `Event` with incremented version; CR/faculty, visible same-cohort event; stale409 |
| DELETE `/api/v1/schedule/{event_id}` | query `expected_version>=1` |204 empty; CR/faculty, current event/source ACL; absent/hidden404, stale409 |
| GET `/api/v1/conflicts` | same ScheduleQuery |200 `Conflict[]` from the same authorized occurrences |
| GET `/api/v1/calendar.ics` | same ScheduleQuery |200 actual bytes; exact `text/calendar; charset=utf-8`, `Content-Disposition: attachment; filename="unipulse.ics"`; same ACL |
| POST `/api/v1/chat` | `ChatQuestion={question:string}` only |200 existing `Answer`; all modes and cache paths retain shared active-session/generation/ACL/citation checks; dependency failure503 |
| GET `/api/v1/documents/{doc_id}/pages/{page}` | uppercase safe ID, physical integer page1..300; bearer |200 `DocumentPage={doc_id,page,document_version,title,text,provenance,source_url,pdf_endpoint}`; current authorized version, provenance synthetic/manual/official; hidden/missing page404, malformed page422 |
| GET `/api/v1/documents/{doc_id}/file` | same ID/bearer |200 exact authorized PDF bytes, application/pdf, safe inline filename; canonical hash/path checked below DOCUMENT_ROOT; hidden404, corrupt storage503 |

`AttendanceView` includes `classes_held`, `classes_attended`, numeric `min_required_pct`, `course_id`, positive `version` and `calculation:AttendanceResult`; it excludes subject. AttendanceResult remains current_pct/target_pct/status/recovery_classes/safe_absences/margin_classes/calculation_version1. Tests preserve40/29@75 recovery4 and1/0@99.9 recovery999 and compare HTTP output with the shared calculator, never alter formulas.

`EventCreate` requires kind/title; optional description<=500 (default empty), provenance synthetic/manual/official (default manual), paired source_doc_id/source_page, aware starts_at/ends_at OR exclusive all-day start_date/end_date, optional bounded WeeklyRecurrence, optional typed allowed_roles. ID/cohort/version come from the server. Default visibility is all three cohort roles. Only faculty may supply/edit visibility; the existing repository also requires the writer to remain visible. Official provenance requires an authorized source. EventUpdate is partial: omit unchanged fields, use null only to clear nullable time/source/recurrence fields, reject null kind/title/description/provenance/roles and no-op patches. The merged Event runs existing interval/recurrence/source rules before writes. Source audience cannot be broader than its document, and source ACL changes hide events on schedule/conflicts/ICS reads.

The event repository has no public delete method. The allowed API service adapter therefore acquires the normal short SQLite write transaction, invokes current repository authorization/source/version checks, then issues a parameterized delete constrained by event ID/cohort/version. It does not alter repository ownership or bypass staff/source guards. Page text is reconstructed in ordinal order with the known150-character overlap removed once, rather than duplicating source excerpts; title/version and SQL rows are fenced to the same document version. PDF serving calls existing `IngestService.read_pdf`, never a raw/public path or static mount.

Errors are exactly `ApiErrorResponse={error:{code:string,message:string,trace_id:32-lowercase-hex}}`, without framework detail/input/traceback. Missing/invalid/expired/revoked bearer401 with `WWW-Authenticate: Bearer`; denied role/visibility mutation403; hidden/missing404; stale version409; invalid schemas/domain validation422; malformed JSON400; dependency/model/storage/schema failure503; unexpected failure500. SQLite busy is503, not its inherited conflict code409. Unexpected operational errors are caught/sanitized before server traceback logging; BaseException/cancellation is not caught. Auth responses, every `/api/v1/` response, restricted downloads and error responses have **Cache-Control: private, no-store**, including204 and401/403/404/409/422/503/500. No caller request/exception text is copied into error output.

The generated REST router declares common400/401/422/503/500 error schemas; attendance write adds409; event writes add403/404/409; source endpoints add404. Health ready503 deliberately retains Readiness, not ApiErrorResponse. Full ingress media/body limits,429/rate windows, Host/Origin/CORS/proxy policy and request-level W3C parent handling belong to **Prompt3.3**; no new ingress/MCP feature was implemented here. Existing AnswerService/telemetry still produce their real local traces and retain their citation semantics.

### OpenAPI export and verification

`scripts/export_openapi.py:16`: `openapi_bytes()->bytes` clears application environment names within a scoped context, creates isolated test settings with an ephemeral signing secret and temporary unused paths, builds the actual app without entering lifespan, asserts no runtime files appeared, then emits sorted/indented UTF-8 JSON with a final newline. No operator `.env`, DB, credentials, remote request, provider/model loading or random secret appears in the schema. Default invocation writes `docs/openapi.json`; `--check` exits1 on missing/drifted output and0 only on exact bytes. Repeated independent subprocess exports agree with the runtime schema; tests issue actual requests for every one of its20 operation/path combinations, with no business mutation from the conformance probe.

Exact Prompt3.2 commands executed, all exit0. `UV_CACHE_DIR=/tmp/unipulse-uv-phase3` supplies writable cache storage for no-sync invocations; dependency synchronization used approved access to the existing uv cache.

| Command | Actual result |
| --- | --- |
| `uv sync --group dev` |86 resolved22ms;83 checked16ms |
| `uv run --no-sync ruff check src tests scripts` |All checks passed! |
| `uv run --no-sync ruff format --check src tests scripts` |47 files already formatted |
| `uv run --no-sync mypy --strict src scripts` |Success: no issues found in28 source files |
| `uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests/test_api.py tests/test_auth.py tests/test_cli.py tests/test_citations.py` |**278 passed in11.24s**; API101/auth77/CLI40/citations60; no skips/deselections |
| `uv run --no-sync python scripts/export_openapi.py --check` |Exact SHA256 **d13825dc03d34640cc4c76c0dbae24a008f292b6cf3ef3d86566553f76d40479** |
| `git diff --check` |Clean; direct untracked scope/hash/whitespace checks supplement |

Because conftest and shared models changed, also ran the full available ordinary suite: `uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests --ignore=tests/integration` → **1082 passed in28.32s**, no skips/deselections/warnings. Mandatory real local gate: `uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests/integration/test_local_embeddings.py` → **2 passed in2.71s**, actual cached CPU weights/CLI/PDF/cache replacement/deletion, no skips/deselections. Those real integrations are separate from101 API tests, which use explicit fixed-vector injection but real SQLite, signed auth, Argon2, actual PDFs/subprocess extraction and independent ICS parsing; no application HTTP route is stubbed.

API tests cover every protected method, guest-role header rejection, wrong/disabled staff credentials, role/owner/filter/body/query forgery, signed claim/session mismatch/unsigned/tampered/expired/revoked tokens, create/update/restart/owner isolation, atomic competing attendance writes, faculty-only visibility, stale update/delete and no-op failure guards, source ACL narrowing and cross-cohort/role denial, actual private PDF bytes/path/hash guards, physical source pages/overlap, ICS UTC parseback/hidden event exclusion, shared math/RAG cache behavior, uncited generated candidate discard with no cache write, local-only readiness including missing models/future schema,503/500 sanitized canaries, event-loop responsiveness, lifecycle drain and deterministic OpenAPI. No static fixture success is promoted to live provider/native bridge/remote CI proof.

No required Prompt3.2 gap remains. Azure/Gemini/Groq account/free eligibility and native TraceGuard remain UNVERIFIED; readiness never calls them. Default API provider adapters have no independent eligibility/capability evidence, so live generation remains gated, and capabilities explicitly says unverified. Approved provider/service injection can be configured by trusted code; no HTTP provider/evidence/role selector exists. L1 establishes citation coverage/membership, not semantic truth. Model fingerprint/schema3/prompt1/citation2 and one-worker persistent-volume limits remain unchanged. **Prompt3.2 Gate: PASS. Next: Prompt3.3 only. Stop before ingress/MCP/Telegram/UI/commit/push/deployment.**


## Phase 3 ingress and rate limiting — Prompt 3.3

Date: **2026-12-06 (Asia/Kolkata)**. Prerequisite Prompt3.2 PASS was read against current app/dependencies/routes/config/auth/DB/telemetry/tests/OpenAPI. This prompt implements only ingress and rate controls. The user explicitly authorized **migration-only changes to `src/unipulse/cli.py`, `tests/test_db.py`, and `tests/test_cli.py`** beyond the original allowlist. Those changes replace stale current/future schema numbers and table counts, and make CLI schema messages use SCHEMA_VERSION. No test assertion was removed or weakened. No production MCP/Telegram route, SDK installation, Caddy deployment, provider call, staging, commit or push.

### Durable schema and limiter contract

`src/unipulse/db.py` now migrates **0/1/2/3→4** transactionally. Version4 adds only `rate_events(id,key_hash,timestamp_us)` with key/time and cleanup indexes, plus singleton `rate_clock(last_tick_us)`. Existing auth/attendance/events/documents/chunks/FTS/cache/spans are preserved. There are16 SQLite tables including FTS/shadows. Repeated migration is idempotent; an injected failure in the version4 DDL rolls back to schema3 with no partial rate tables. Unknown future5 and negative versions are rejected without modifying the database. WAL/foreign_keys/busy_timeout5000/synchronousNORMAL/short connection ownership are unchanged. CLI `db init`/`doctor` report the actual current schema4 rather than the former hard-coded3.

`src/unipulse/api/rate_limit.py:119`: `RateLimiter(database,*,clock=None).charge(Sequence[Bucket])->RateDecision(allowed,retry_after)`. Every applicable bucket is read and charged in **one BEGIN IMMEDIATE transaction**, with parameterized SQL. The limiter uses the same canonical SQLite file, not an in-memory dictionary or extra service. Separate limiter/database instances share quota. Production support remains one worker/replica/persistent volume; the independent-instance concurrent test is not a multi-host deployment claim.

| Scope | Exact capacity / window | Applicability |
| --- | --- | --- |
| auth_ip | **5 /60 seconds/IP** | POST issuance attempts across student/CR/faculty routes combined, including rejected payloads/credentials; no separate per-role escape |
| request_subject | **60 /60 seconds/verified subject** | Authenticated business/ordinary requests; UUID subject, not token/jti/role-selected input |
| request_ip | **120 /60 seconds/IP** | Ordinary requests including missing/invalid bearer and unsupported operations; combines with subject when verified; also CORS preflights |
| chat_subject | **10 /60 seconds/verified subject** | POST chat, in addition to both ordinary buckets |
| chat_ip | **30 /60 seconds/IP** | POST chat, including unauthenticated attempts; added to ordinary buckets |
| health_ip | **120 /60 seconds/IP**, combined health routes | GET live/ready; independent of authentication/business capacity |
| telegram_sender | **10 /60 seconds/trusted verified sender** | Future trusted Telegram dispatch admission, together with ordinary IP and optional internally verified subject buckets |

The maximum includes exactly the limit-th attempt; limit+1 is denied. For each bucket, an attempt inserts its cost only if capacity remains. If any bucket is full, the request is denied **but still consumes every other applicable bucket with available capacity**. Full buckets receive no additional rows, keeping active storage per key bounded by the named capacity. All these updates commit together even on a quota denial; storage failure rolls back the entire transaction. Thus subject/chat denials cannot preserve another IP/general allowance for repeated attacks. New guest subjects and forged untrusted forwarded-IP values cannot bypass the shared IP budgets; auth issuance also retains its own5-attempt gate.

Window membership is `timestamp_us > logical_now_us - 60_000_000`: an event expires **at exactly60 seconds**. Retry-After is the integer ceiling to the needed expiration; multiple exhausted buckets return the maximum required delay. Computation uses integer microseconds, not rounded floating-point expiry. An injected aware UTC clock drives tests. A backwards wall clock is conservatively clamped to the persisted high-water tick, across instances, until real time catches up; it never reopens quota. Naive/pre-epoch/invalid clocks fail before mutation and yield sanitized503 for business traffic. Each charge deletes at most**1000 expired rows** using indexed, bounded cleanup; remaining stale rows do not count toward active capacity. Keys are SHA256 over bucket namespace and identity; no raw IP, token, question or subject is stored in rate_events. Bucket repr hides its identity.

Header/Host/Origin/peer structural validation precedes authentication/accounting. Such early structural rejections perform no auth/business/provider work. Once a request reaches admission, valid-subject and IP buckets apply before body/DTO/role/business errors, so those denied attempts remain charged. This ordering and the distinct auth/health scopes are deliberate.

### Reserved transport admission seams — no gateway implementation

`ApiServices` owns the shared RateLimiter and exposes **async `admit_mcp(request,*,method,name=None)->None`** and **`admit_telegram(request,*,verified_sender,principal=None)->None`**. They require the middleware-created DeferredAdmission associated with that same service/limiter; denial raises RateLimitExceeded before caller work. A ticket can finalize only once.

Only POST `/mcp` and POST `/webhooks/telegram` defer admission until a future dispatcher has verified its protocol/identity. `mcp_buckets` accepts the declared method/tool literals only after the gateway has validated the request: initialize/initialized/discover/list and deterministic tool calls cost one ordinary request; tools/call campus_ask additionally charges both chat buckets in the **same** transaction. Header values never select cost. Telegram's verified-sender admission includes its10/minute sender bucket and ordinary IP/optional subject buckets. A handler must call its admission seam after validation and **before** tool/provider/queue work. If no dispatcher admits the request, middleware charges ordinary fallback before sending the404/denial response; already admitted requests are not charged again.

Production still has **no MCP/Telegram endpoints**. Two narrowly labeled **test-only ASGI dispatch fixtures** prove that trusted admission blocks side effects, shares REST chat quota, cannot be changed by a spoofed Mcp-Name header, charges once, and preserves sender quota. They do not implement JSON-RPC, webhook secret/identity verification, durable Telegram delivery or official-client interoperability. These remain Prompts3.4/3.5. The cost policy is ready for those phases; protocol conformance is UNVERIFIED.

### Pure ASGI body, header, Host and proxy controls

`src/unipulse/api/middleware.py:216` owns SecurityMiddleware; app factory installs it without adding an import-time DB/client/model. The middleware uses the raw ASGI header list and receive stream, preserving duplicate detection and cancellation/contextvars rather than a BaseHTTPMiddleware boundary. The [ASGI HTTP specification](https://asgi.readthedocs.io/en/latest/specs/www.html) was inspected for raw headers, streamed messages and disconnect behavior.

- Maximum accepted body is **65,536 bytes**, accumulated over all chunks, even without Content-Length.65,537 returns413 before dispatch; no truncation and no auth/document/provider side effect. Valid preflights are also read through this cap before their204 response. A declared oversized length is rejected early; false length, malformed/duplicate Content-Length, unsupported Transfer-Encoding, or Content-Length plus Transfer-Encoding returns400. A disconnected/incomplete body returns400.
- Nonempty request bodies require exactly application/json, optionally UTF-8 charset; an explicitly supplied Content-Type is validated even when the body is empty. Unsupported encodings/media, form/text bodies and undeclared +json types return415. Empty logout/native requests without a Content-Type remain valid; required-but-missing DTOs with supported or absent media still return422. Malformed JSON is400 through the existing sanitized handler. Source PDF ingestion remains operator CLI-only.
- Security-significant duplicate headers are rejected with400, including identical duplicates, preventing ambiguity between components. Names are ASCII/case-insensitive; invalid header names/control/non-ASCII values are400. No rejected value is echoed. Routing/version headers are checked for structural ambiguity here; their protocol/body agreement belongs to3.4.
- Host must match an explicitly configured hostname, case-insensitively, with only an optional valid1..65535 port. Wildcards/suffix matches, userinfo, path/query/fragment, whitespace/comma ambiguity and trailing-dot variations are rejected400. Invalid/missing socket peer addresses are400; tests explicitly supply real IP peers rather than TestClient's synthetic hostname.
- Client identity comes from the socket peer. **Untrusted X-Forwarded-For is ignored**. Only a peer within configured trusted_proxy_cidrs may supply one bare valid X-Forwarded-For IP. Chains/commas/ports/zone IDs/unknown/obfuscated/whitespace forms and duplicates are rejected400. Trusted forwarded proto must be lowercase http/https; forwarded Host, if supplied, must agree with actual Host; forwarded companion fields without XFF are rejected. The standardized Forwarded format is deliberately unsupported and returns400, avoiding mixed representations. Unknown proxy identity headers never select an identity. IPv4-mapped IPv6 peers, forwarded addresses and configured proxy CIDRs are canonicalized to IPv4 before privacy/trust checks, so equivalent addresses share trust and quota. A configured ::ffff:10.0.0.0/120 becomes10.0.0.0/24 and accepts either peer spelling; mapped public8.8.8.0/24 is rejected even where Python3.12 classifies its IPv6 representation as private.
- No trust-all default, proxy network auto-discovery, body role override, arbitrary filter/provider input or configurable permissive fallback was introduced. Existing validated Settings still supply exact origins/hosts/private proxy networks; no new env variables or dependency changes.

### Origin and CORS policy

Origin is checked on **every** request, including simple POSTs and unknown routes; absent Origin remains valid for native clients. Only exact configured origins are accepted. `null`, empty, suffix/path variants and disallowed origins return403 before auth/business effects. Allowed-origin errors retain safe CORS headers so clients can read the rejection; denied origins receive no allow-origin header. Vary: Origin is maintained.

Allowed methods are GET/POST/PUT/PATCH/DELETE/OPTIONS. Allowed application request headers are **Authorization, Content-Type, traceparent, MCP-Protocol-Version, Mcp-Method, Mcp-Name**; preflight validates the requested method/header set and returns204 with explicit values and max-age300. Unsupported methods/headers return403. Actual cross-origin requests also reject unapproved custom headers, while allowing an explicit set of ordinary browser/transport headers and the independently validated proxy headers. Neither wildcards nor Access-Control-Allow-Credentials are emitted; cookies grant no identity. Exposed response headers are exactly **Retry-After, traceparent, Content-Disposition**. The current [Fetch CORS standard](https://fetch.spec.whatwg.org/#http-cors-protocol) was consulted; this is an explicit application policy, not a claim that Origin provides authentication.

All backend responses, including failures, preflights, health and schema responses, carry **Cache-Control: private, no-store**. A normal quota rejection is429 with positive integer Retry-After; unsafe authority/forwarding/body syntax400, disallowed origin/CORS403, oversized413, unsupported media415, missing/invalid bearer401 with Bearer challenge, forbidden role403 and dependency/limiter failure503. Existing hidden404/stale409/validation422/sanitized500 remain. Response/error schemas still use `{error:{code,message,trace_id}}`, never raw validation input, credentials or exception text.

**Health-outage behavior:** with healthy storage both health paths share the strict120/IP window. When limiter storage/clock is unavailable, ordinary/auth/chat/protocol admission and readiness fail closed503 with the safe limiter_unavailable error envelope. Only liveness proceeds, preserving process-only200. A missing local model after successful limiter admission still returns the existing503 Readiness booleans. The readiness503 schema therefore explicitly permits either Readiness or ApiErrorResponse; a failed limiter can never produce a misleading successful readiness response. Exact quota enforcement during a limiter storage outage is not claimed for liveness. This exception does not admit business/provider work.

### W3C request boundaries and privacy

Each request gets a Telemetry server span with a new nonzero span ID and a response traceparent. Valid incoming traceparent preserves trace ID/parent ID; missing headers force a fresh server root even inside an ambient service span. Invalid/all-zero context starts a fresh root with one sanitized diagnostic. Error trace_id and response traceparent refer to the same trace. Existing AnswerService and ProviderChain create nested RAG/provider child spans and forward the active provider child traceparent at their supported boundary; a labeled provider double verifies the exact IDs/nesting, not a live SDK/account call. The linked [W3C Trace Context recommendation](https://www.w3.org/TR/trace-context/) was inspected.

The middleware catches ordinary operational exceptions into safe errors without replacing cancellation/SystemExit/KeyboardInterrupt. Cancellation propagates, records the interrupted request as error and restores context; subsequent requests do not inherit it. All request span names/attributes are fixed safe names/component/count metadata, never full URL/query/body/PDF/passcode/token/identity payloads. Global Uvicorn access logging is disabled during lifespan **after** server logging setup so URL/query strings cannot enter access logs. Error handlers do not log underlying exceptions. Existing telemetry-failure isolation/native bridge boundaries remain unchanged.

Security canaries prove that wrong-passcode and extra-field validation errors, question input, bearer tokens and internal error values do not enter response errors, application logs, persisted span attributes or response-cache keys/payloads. Authorized answer evidence is still intentionally present in the role/subject-scoped answer cache; this is not a claim that cache payloads contain no source text. No global request log or secret-bearing span attribute was added.

### Fresh verification and limits

All exact required commands ran successfully. Earlier no-sync invocations used writable UV_CACHE_DIR=/tmp/unipulse-uv-phase3; final strict/broad checks also ran with the normal cache after permissions changed. No dependency installation, provider credential read, network-enabled test, or paid call was needed.

| Exact command | Actual result |
| --- | --- |
| uv run --no-sync ruff check src tests scripts |All checks passed! |
| uv run --no-sync ruff format --check src tests scripts |51 files already formatted |
| uv run --no-sync mypy --strict src scripts |Success: no issues found in30 source files |
| uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests/test_rate_limit.py tests/test_security.py tests/test_api.py |**194 passed in19.94s**, no skips/deselections; rate25/security68/API101 |
| uv run --no-sync python scripts/export_openapi.py --check |Exact SHA256 below, exit0 |
| git diff --check |Clean; direct untracked-file scope/SHA/whitespace checks supplement |

Full ordinary suite after migration/ingress changes: `uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests --ignore=tests/integration` → **1175 passed in40.44s**, no skips/deselections/warnings. Mandatory real local integration: `uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests/integration/test_local_embeddings.py` → **2 passed in3.05s**, real CPU weights/PDF/CLI/cache replacement/deletion, no skips/deselections. The earlier migration/API/CLI-focused run also returned220 passed14.36s. Selections overlap; they are not extra distinct cases beyond the full suite. An additional installed CLI doctor invocation used an isolated temporary cwd/DB, ephemeral signing secret, actual cached model and disabled sockets: exit0, explicitly reported Database schema4 and fingerprint c496b8969915c68d5a11c1baac1f0e9fb894878ccd4963d30d6e9b6b199228aa; scratch files were removed.

Updated deterministic OpenAPI remains **3.1.0 /18 paths /20 REST operations**. Added ingress400/403/413/415/429/503 schemas, preserving Readiness while explicitly allowing a limiter-failure ApiErrorResponse at readiness503; declared Retry-After plus traceparent and private Cache-Control response headers. `docs/openapi.json` is **197,402 bytes**, SHA256 **70dade44e6a2b21b0cf737f7f13c57a530d2b905ea74a01a7bdc997b2eb3c5d8**. The existing isolated exporter remains unchanged and verifies exact bytes/runtime route parity; no fake future routes enter the artifact.

Current local acceptance: exact bucket boundaries/ceil/clock rollback,16-way concurrent admission across independent connections, atomic storage rollback, bounded cleanup, migration3→4/failure preservation, subject/IP/auth/chat/health isolation, token churn/spoofing, valid/invalid CORS and Host, trusted/untrusted/ambiguous/mapped proxy identities, declared/streamed/preflight body caps, malformed JSON/media/duplicate headers, real source/auth/citation regressions, request/RAG/provider trace ancestry, cancelled-context cleanup and canary exclusion all pass. No real sleep is used by the new tests. ASGI fixtures use actual application routes/SQLite; synthetic dispatch fixtures and provider/vector doubles are explicitly bounded evidence.

Final closure independently reproduced two prerequisite defects before repair: two empty-body unsupported-media cases returned422 instead of415, and mapped proxy CIDRs did not match either equivalent peer spelling while a mapped public CIDR was incorrectly accepted. The first four probes failed (4 failed,63 deselected in0.42s); the public-CIDR probe failed separately (1 failed,67 deselected in0.25s). Owning fixes validate explicit media regardless of body length and normalize proxy networks before privacy/trust checks. All five regression cases then passed (5 passed,63 deselected in0.31s); the final exact and broad gates above include them. These final closure edits affect only config.py, api/middleware.py, test_security.py and the two owning Markdown docs; deterministic OpenAPI bytes remain unchanged. Direct SHA256 comparison against the pre-closure public-file baseline and a separate trailing-whitespace check supplement Git because the implementation is untracked.

No required Prompt3.3 gap remains. Manifests/dependencies/lock/auth/repositories/domain/RAG/telemetry/models/CLI business behavior/old phase evidence remain unchanged except the explicitly approved migration labels/tests. Native TraceGuard, live cloud/free eligibility, official MCP client interoperability, actual Telegram dispatch, hosted proxy/browser/Caddy/container deployment and remote CI remain UNVERIFIED or NOT IMPLEMENTED. One worker/replica/local persistent volume remains the supported topology. **Prompt3.3 Gate: PASS. Next: Prompt3.4 only. Stop.**


## Phase 3 MCP gateway — Prompt 3.4

Date: **2026-12-06 (Asia/Kolkata)**. Prerequisite: Prompt 3.3 PASS, grounded in the actual app/dependencies/middleware/limiter, domain models, auth, RAG, telemetry, tests and OpenAPI. The C8 links were read again before implementation. XERJ definition lookup was attempted with feedback disabled; localhost:9200 was unavailable, so targeted source reads were used. The original implementation remains untracked; direct file-hash scope checks supplement Git. The user explicitly authorized narrow updates to **tests/test_security.py and tests/test_api.py** to replace superseded MCP-absent/temporary-dispatch assertions and update runtime OpenAPI coverage. No other scope extension.

### Pinned protocol, SDK and schema evidence

The supported protocol versions are exactly **2025-11-25** and **2026-07-28**. Runtime **mcp-types 2.3.0** validates method/notification params and outgoing results against version-specific generated models. Dev **mcp 2.3.0** is the real official interoperability client; dev **jsonschema 4.26.0** independently checks JSON Schema 2020-12 conformance. These are actually used dependencies, not speculative SDK installs. Lock: **96 records**, synchronized environment **92 packages**; existing provider httpx 0.28.1 and browser-test/SDK httpx2 2.18.0 coexist. Python 3.12.13, FastAPI 0.165.2, Starlette 1.10.0 and uvicorn 0.55.0 are unchanged.

- [Official SDK v2.3.0 client source](https://raw.githubusercontent.com/modelcontextprotocol/python-sdk/v2.3.0/src/mcp/client/client.py) was inspected before selecting it. Its explicit legacy/auto/modern modes and [version-specific wire validators](https://raw.githubusercontent.com/modelcontextprotocol/python-sdk/v2.3.0/src/mcp-types/mcp_types/methods.py) cover both eras. No legacy-only SDK is described as handling modern metadata.
- `tests/fixtures/mcp_legacy.json` is the exact [SDK v2.3.0 legacy JSON Schema snapshot](https://raw.githubusercontent.com/modelcontextprotocol/python-sdk/v2.3.0/schema/2025-11-25.json): **174325 bytes**, SHA256 **4e01628360a2149892eab8f298ceee626d24a58862184eb8ec85d95b8f353e31**.
- `tests/fixtures/mcp_modern.json` is the exact [official modern schema at commit 2bbace557bbf2cb5d03d6f9b48905415cd7607b0](https://raw.githubusercontent.com/modelcontextprotocol/modelcontextprotocol/2bbace557bbf2cb5d03d6f9b48905415cd7607b0/schema/2026-07-28/schema.json): **182025 bytes**, SHA256 **2e3a8972df2154523045cd33e388f8856b3505cbcd7d38d048f3cd3cf6c5d937**. Tests assert both fixture hashes and validate real results against these local snapshots without network access.
- The SDK's tagged modern schema is a separate snapshot: **180694 bytes**, SHA256 **6293cdfe015c14bd36eda4b1331ce37bda377609e58ed6d09d16f28e7d3c7ad4**. Comparison found seven differing definitions (Tool, PrimitiveSchemaDefinition, InvalidParamsError and four subscription-related definitions). No subscription/custom-header feature is advertised. Emitted tools, results, discovery and errors are independently checked against the pinned official fixture; SDK validation alone is not represented as proof of that newer snapshot.
- C8 deliberately requires clientInfo on modern requests although the upstream specification makes it SHOULD/optional. Unknown envelope-field rejection is also a stricter local profile than the generic upstream envelope schema. Neither is presented as a universal MCP MUST.

### Exact transport and lifecycle

`src/unipulse/api/mcp.py:504` registers only **POST /mcp**. GET/DELETE return **405, Allow: POST**; no SSE stream, session endpoint or session ID is required or minted. POST success is ordinary application/json, and accepted legacy notifications return **empty 202**. Browser/native bearer authentication uses the same verified JWT plus active server-session row as REST; initialize never creates privileges or an identity.

Legacy initialize accepts its protocolVersion in params and may omit the protocol header. It returns only legacy protocolVersion/capabilities/serverInfo. Subsequent legacy messages require the negotiated version header. The initialized notification, list and call path works with the real client. This legacy transport retains no initialization or identity state; correctly versioned requests are independently authenticated. Optional routing headers must agree with body method/name. Modern requests need no prior initialize/discover: params._meta declares io.modelcontextprotocol/protocolVersion, clientInfo and clientCapabilities; required MCP-Protocol-Version/Mcp-Method/Mcp-Name headers agree with body values before admission. Header names ignore case; values are case-sensitive. Only Mcp-Name uses the documented UTF-8 `=?base64?...?=` decoding; malformed encodings fail safely.

Modern discovery returns supportedVersions, tools-only capabilities and namespaced **_meta["io.modelcontextprotocol/serverInfo"]**. Modern results carry **resultType:"complete"**. tools/list and server/discover carry **ttlMs:300000, cacheScope:"private"**; tool calls carry no cache TTL fields. Legacy envelopes omit modern fields. Five-minute TTL is a protocol hint per authorization context/method/params/version, never an authorization grant or shared HTTP cache permission. Every response remains **Cache-Control: private, no-store**. No sampling, subscriptions, prompts, resources, tasks, elicitation or OAuth discovery is advertised.

Use the existing REST token route to obtain a bearer token, then configure the client transport's Authorization header. This is UniPulse's supported **custom bearer-token auth path**, not MCP OAuth discovery/registration. For SDK 2.3.0, pass an httpx2.AsyncClient with `headers={"Authorization": "Bearer " + token}` into streamable_http_client, then pass that context manager to `Client(..., mode="legacy")` (or the explicit modern revision). Keep tokens out of URLs/logs/source files; expiry/revocation still applies on every request. No production credentials or provider calls were used in interoperability tests.

### Validation, errors, admission and tracing

The shared streamed cap remains **65536 bytes**, including chunked requests without Content-Length. MCP JSON is decoded once from those bounded bytes: UTF-8, no batches/nonfinite constants/duplicate keys, maximum nesting 32 and maximum 8192 visited values. String and integer IDs are preserved; null, fractional, boolean, object and array IDs are rejected. Readable IDs survive errors. Unreadable IDs are omitted for modern errors and null for legacy parse/request errors, as required by C8. Unknown envelope/params fields, invalid tool args, unauthorized identity selectors and unsupported operations produce safe protocol errors before tool work.

| Rejection | HTTP / MCP encoding |
| --- | --- |
| Malformed JSON | 400 / -32700 |
| Invalid envelope, batch, ID or structural bound | 400 / -32600 |
| Invalid params/metadata/tool/arguments | 400 / -32602 |
| Missing/mismatched/ambiguous routing headers | 400 / -32020 |
| Unsupported version | 400 / -32022, data.supported and data.requested |
| Unknown/unsupported method | 404 / -32601 |
| Unexpected internal failure/output-schema failure | 500 / -32603, sanitized |
| Auth/origin/method/body/media/quota/storage denial | HTTP 401/403/405/413/415/429/503; application code **1000 + HTTP status**, outside reserved protocol range; 401 has Bearer challenge, 429 has integer Retry-After |
| Valid tool business failure | 200 result with isError:true, text plus structuredContent matching the declared failure alternative; safe forbidden/not_found/conflict/service_unavailable codes |

The middleware reads MCP metadata before selecting the HTTP server-span parent, then reuses the buffered body. Matching valid HTTP/metadata traceparent values are accepted; conflicting valid contexts return 400 before tool/provider work. Metadata-only parents preserve trace ID and parent ID; invalid context starts a fresh root with a sanitized diagnostic. Actual RAG child spans descend from the HTTP server span, and shared provider propagation is retained. No payload, bearer, clientInfo, question, tool args or raw exception enters span attributes/logs. Error codes/messages do not reflect rejected body/header values or internal exceptions.

Authentication and profile/header/protocol-envelope/tool-name validation precede **ApiServices.admit_mcp**. Shared business DTO validation follows atomic admission and precedes all tool/provider work, matching REST quota ordering even for invalid question arguments. Only validated tools/call campus_ask adds the chat buckets atomically to ordinary IP/subject scopes. Other supported methods cost one ordinary request. Malformed protocol envelopes, unknown tools and header disagreements use ordinary fallback; fake routing headers cannot select a cost or privilege. Recognized campus_ask requests with invalid business DTOs still charge every ordinary/chat bucket. Quota denial occurs before any tool/provider work. All existing SQLite cross-instance simultaneous-window/expiry/rollback/ceil/cleanup rules remain unchanged. Tests prove REST chat and both MCP profiles share budgets, and that rejected header/body disagreements do not consume a fabricated chat cost.

### Shared tools and output schemas

All four tools are read-only/idempotent; campus_ask alone has openWorldHint true. Each authenticated role sees the four supported read tools with a description bound to its verified role, strict transport-neutral input schemas and object output schemas. There are no role/owner/subject/filter/provider inputs. Optional methods/capabilities are absent. Serialized output schemas contain a success model or safe ToolFailure alternative; text content is JSON encoding of exactly the structuredContent. MCP projects the shared Decimal attendance default as numeric 75.0, matching accepted wire types, without changing domain arithmetic or REST behavior.

| Tool | Direct shared call / result |
| --- | --- |
| attendance_calculate | AttendanceInput -> calculate_attendance -> AttendanceResult; golden 40/29 gives recovery4/margin-1; 1/0 at99.9 gives999; no writes |
| schedule_conflicts | ScheduleQuery -> ApiServices.occurrences(principal,query) -> detect_conflicts; `{conflicts:[Conflict...]}` |
| calendar_export | Same ACL/window/occurrences -> export_ics; `{filename:"unipulse.ics",media_type:"text/calendar; charset=utf-8",content:string}`; content bounded at2 MiB; exact CRLF bytes parse independently |
| campus_ask | ChatQuestion -> AnswerService.answer_question(question,principal); exact Answer output, shared ACL/citation gate/scoped cache/provider failure behavior |

Blocking domain/SQLite/calendar operations use the existing bounded service runner and request lifespan; no HTTP loopback calls or duplicate attendance/RAG logic. Faculty-only events/documents stay hidden from students. Real SQLite/PDF-ingest fixtures verify calendar/conflict parity, cache hits across profiles for one subject, cache misses for another, and source ACL isolation. A labeled provider double emits an uncited99% claim; the shared citation gate discards it, returns cited extractive evidence and writes no invalid response cache. These are local fixtures, not live-provider evidence.

### Exact final verification and boundary

| Command | Actual result |
| --- | --- |
| uv sync --group dev | 96 packages resolved /92 installed packages checked; exit0 |
| uv run --no-sync ruff check src tests scripts | All checks passed |
| uv run --no-sync ruff format --check src tests scripts | 53 files already formatted |
| uv run --no-sync mypy --strict src scripts | 31 source files clean |
| uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests/test_mcp.py tests/test_security.py tests/test_rate_limit.py tests/test_telemetry.py | **229 passed,1 deselected in26.05s**; MCP81/security68/rate25/telemetry55; the loopback case is intentionally selected separately |
| uv run --no-sync pytest --disable-socket --allow-unix-socket --allow-hosts=127.0.0.1,localhost -q tests/test_mcp.py -m loopback | **1 passed,81 deselected in0.98s**; real uvicorn server, real official SDK legacy mode; observed initialize→notifications/initialized→tools/list→tools/call; no remote provider |
| uv run --no-sync python scripts/export_openapi.py --check | Exact bytes/runtime parity PASS; SHA256 below |
| git diff --check | Clean; direct untracked-file scope/hash/whitespace checks supplement |

Additional full regression: `uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests --ignore=tests/integration` → **1256 passed,1 deselected in64.85s**. Mandatory real local-embedding integration → **2 passed in3.10s**, no skips. No real sleeps in new tests. The official-client test owns a prebound ephemeral127.0.0.1 listener, observes actual lifecycle methods, closes client/server and never kills unrelated processes.

The exporter uses the isolated test-settings app and versioned MCP model schemas. OpenAPI **3.1.0,19 paths/21 operations**, only one new POST /mcp operation; GET/DELETE405 are transport rejections. Artifact **322738 bytes**, SHA256 **8fb289b962f3f4c5ab4139f93de37aa8498b6797071c0516fc6952bea32edb89**. MCP responses have protocol schemas rather than REST error envelopes, alongside private Cache-Control/traceparent/Retry-After declarations. A real route-coverage test verifies the new operation; Telegram stays absent.

Final audit reproduced a chat-quota ordering defect in both profiles: oversized question DTOs kept returning400 after the tenth request instead of reaching429. Both regression cases failed before repair (2 failed,80 deselected in0.78s), then passed after moving business DTO validation behind validated tool admission (2 passed,80 deselected in0.54s). All four applicable scopes now charge atomically even on these DTO denials, with no RAG/provider span. Header/protocol mismatches still cannot select chat cost.

No schema migration, business/repository/config/auth/telemetry/RAG/model/CLI/manifest/old-evidence changes. Approved legacy-test updates preserve quota/no-side-effect checks and now verify real MCP dispatch rather than appending a competing fake route. Native TraceGuard, live cloud/free eligibility, hosted official-client infrastructure, Telegram delivery, remote CI/browser/Caddy/container/public deployment remain UNVERIFIED or NOT IMPLEMENTED. Supported topology remains one worker/replica/local persistent volume. **Prompt3.4 Gate: PASS; required checks omitted: none. Phase3 remains IN PROGRESS. Next: Prompt3.5 only. Stop.**


## Phase 3 Telegram webhook and durable dispatcher — Prompt 3.5

Date: **2026-12-06 (Asia/Kolkata)**. Prompt 3.4 prerequisite PASS was checked against the actual API/service/auth/RAG/storage/telemetry contracts, protocol fixtures and installed dependencies. C3/C5–C9/C10 and the handoff were read. XERJ lookup was attempted with feedback disabled; localhost:9200 was unavailable, so targeted source reads were used. The user explicitly approved narrow **tests/test_db.py and tests/test_api.py** migration/route-parity updates and the single stale schema4 assertion in **tests/test_rate_limit.py**. Other edits stay within the original 3.5 allowlist. Prior phase evidence, MCP implementation/fixtures, dependency manifests/lock, configuration, shared repositories/RAG/domain/telemetry and frontend/deployment files are unchanged.

### Telegram API and authenticated channel boundary

The current [Telegram Bot API 10.5 reference](https://core.telegram.org/bots/api) (November22,2026) was inspected for [setWebhook/deleteWebhook](https://core.telegram.org/bots/api#setwebhook), [sendMessage](https://core.telegram.org/bots/api#sendmessage) and [ResponseParameters.retry_after](https://core.telegram.org/bots/api#responseparameters). No Telegram SDK or new dependency was needed: existing async httpx0.28.1 implements the fixed HTTPS Bot API boundary. SDK interoperability remains the previously implemented MCP2.3.0 path; it is not used for Telegram.

New **POST /webhooks/telegram** accepts a Telegram Update and returns `{ok:true}` only after a short SQLite transaction commits acceptance and, for a reply, its outbox row. A dedicated outer ASGI gate checks exactly one X-Telegram-Bot-Api-Secret-Token with constant-time comparison **before reading/parsing/capping the body or queuing work**. Missing/wrong/repeated secrets are403 when enabled; absent channel configuration is503. These early denials precede ordinary ingress admission and contain only a safe REST error envelope, private/no-store and response traceparent. Valid secret requests still pass the existing Host/Origin/proxy/media/streamed65536-byte controls. Secret validation never authenticates REST/MCP, accepts a business-body role or grants a bearer principal.

`auth.verify_telegram_channel(values,*,settings)->VerifiedTelegramChannel` issues an in-process proof bound to the configured bot/secret after validation. `auth.telegram_principal(channel,sender_id,*,settings,now)->Principal` requires that proof, derives an opaque HMAC UUID subject from bot ID/sender ID and the signing secret, and fixes student/CSE_AIML/3. Username, commands, roles in JSON and incoming bearer claims never choose that principal. Bot tokens must have an ASCII bot-ID/token shape, preventing token URL encoding/injection ambiguities. Same sender/bot/signing key yields the same subject across updates/restarts, with a fresh jti; different senders get distinct cache scope. One configured bot per canonical DB is supported.

The shared AnswerService still requires an active SessionRepository row. Only while generating an accepted private question does the worker create a short-lived student session through the existing repository; it revokes that session afterward, with ordinary expiry/maintenance retained for interrupted processes. It issues no JWT or user-visible token and introduces no HTTP/MCP verification bypass. Telegram's server-verified channel identity is a deliberate transport-specific exception to the original JWT-only transport rule, not an enrollment/SSO claim.

### Input, statuses and admission ordering

Only private human text is processed. A strict integer update_id and exactly one known update kind are required; private sender/chat IDs are positive bounded integers and must agree. Duplicate JSON keys, nonfinite JSON, malformed encoding and malformed envelopes are rejected safely. Known group/channel/nontext/bot/via-bot/edited/other ignored updates commit a minimal ignored tombstone and200; no reply, provider call or raw sender/chat/question payload is stored for those ignored records. Unknown future update kinds are not silently advertised as supported.

Plain text or `/ask` is stripped/normalized to the shared **500-code-point** question bound. Unsupported commands (including `/role faculty`, `/role cr`), help/start or empty `/ask` enqueue fixed help; they cannot change role and invoke no RAG/provider. A501-code-point question commits a bounded **user-facing rejection reply**, with empty stored question and no RAG/provider call. Its webhook acknowledgement is200 after durable acceptance; HTTP422 would cause Telegram to retry the invalid question rather than notify its user.

| Condition | Status / effect |
| --- | --- |
| Disabled channel / unavailable service / full1000-job queue |503 safe error; no new acceptance |
| Enabled channel missing/wrong/repeated secret |403 before body reading; no queued work |
| Valid secret with malformed JSON/duplicate keys/nonfinite constants |400 |
| Valid JSON but malformed update/identity/text/Unicode |422 |
| Host/proxy/length ambiguity or disallowed Origin |Existing400/403 |
| Streamed/declared body over65536 bytes or unsupported media |413/415 after secret validation |
| Verified sender/ordinary IP/subject quota denial |429, positive integer-ceil Retry-After, before acceptance |
| Accepted private work, known ignored update, or already retained update ID |200 `{ok:true}`; duplicate remains subject to ingress quotas |
| Storage commit failure |503; update/outbox transaction rolls back |

After secret and update/sender validation, the route uses **ApiServices.admit_telegram** with the derived student principal: sender10/60s plus ordinary subject60/60s and IP120/60s, atomically using the shared SQLite limiter. Invalid/ignored envelopes use ordinary fallback as applicable; ignored updates finalize ordinary admission **before** recording their tombstone. No routing or role header selects cost/identity. The separate Telegram sender policy does not claim its identity is linked to an unrelated REST guest token. Shared exact60-second expiry, denial charging, IP/proxy safeguards and clock handling are unchanged.

### Schema5 acceptance, leases, retries and shutdown

`db.py` migrates **0/1/2/3/4→5** transactionally; there are **18 tables including FTS shadows**. Version5 adds only telegram_updates and telegram_outbox plus pending/due/retention indexes. The former stores unique update_id, projected payload, student subject, pending/leased/terminal state, traceparent, lease owner/expiry, bounded generation attempts and terminal retention metadata. The latter has one FK/PK row per accepted reply, bounded JSON parts, confirmed-part cursor, per-part/total attempt counters, next-attempt time, deadline and outcome. Existing schema/data/PRAGMAs stay intact. An injected migration failure restores schema4 without partial Telegram tables; rerun is idempotent. Unknown future6 remains rejected without mutation.

Acceptance checks retained IDs before capacity, then inserts both rows in one BEGIN IMMEDIATE transaction. **At most1000 pending/leased jobs** exist; capacity and concurrent duplicate decisions are cross-instance SQLite state, not an in-memory queue. Duplicates never generate a second job; ignored IDs also deduplicate. A failed outbox insert rolls back the update row before503. The in-memory event merely wakes the DB scanner; a lost wakeup or process restart cannot lose committed acceptance.

The lifespan owns one bounded dispatcher task, starts it only for a configured channel with initialized storage, and closes it **before** ApiServices. It leases one due job/part at a time for60 seconds with a fresh owner nonce; every progress commit checks that owner/lease. Expired leases recover across instances/restarts; stale workers cannot overwrite replacement progress. Generation is at most25 seconds and at most3 crash/interruption attempts before a fixed unavailable reply. Successful output is persisted before the first send, so retries do not regenerate it. The shared RAG still performs its own active-session/ACL/cache/citation/provider checks and budgets.

Each part reserves an attempt durably **before** the remote call. At most **3 total attempts per part, including the first** (maximum8 parts/24 sends per reply).429 uses Telegram retry_after seconds, or an integer Retry-After fallback;5xx/network timeouts use a bounded retry. Permanent4xx or exhausted attempts become dead/send_failed. Replies have a **300-second delivery deadline from acceptance**: expired jobs become dead/deadline without provider/send work; too-large retry_after is terminal rather than retried early. Generation/send timeouts are capped to the remaining deadline, and no send starts at/after expiry. Sending is bounded by10 seconds overall/8-second HTTP timeouts, response bytes capped at65536, redirects/env proxies disabled. The dispatcher waits for due work through an event/timer; tests advance injected clocks rather than sleep.

Shutdown wakes the scanner, allows a bounded2-second drain, then cancels/awaits the owned task. Cancellation revokes its internal session, releases the lease when storage permits, and preserves recovery by expiry if release storage is unavailable. No request launches a detached task. Tests also cover normal background completion, fresh-service restart after ACK, stale lease fencing, cancellation/recovery and bounded interrupted generation.

### Delivery and privacy guarantees

This is **durable, at-least-once attempt semantics with bounded retries/dead letters**, not guaranteed or exactly-once delivery.200 means persisted acceptance; terminal delivered means all parts were acknowledged by the Bot API, not a user read receipt. A timeout or crash after remote acceptance but before the local part commit may duplicate that unconfirmed part. Tests demonstrate both ambiguity windows; confirmed earlier parts remain recorded. Queue saturation/deadline/permanent failure can leave a terminal dead job without successful delivery. No live delivery is inferred from a mock response.

Reply splitting preserves **every character and complete citation tag**; concatenating parts reconstructs the validated text exactly. Parts stay strictly below4096 UTF-16 units, with at most8 bounded parts. They are sent with no parse_mode/entities, link_preview_options.is_disabled=true, protect_content=true and allow_paid_broadcast=false. Provider/source markup stays literal text; no citation is stripped or manufactured. Static help/length/unavailable messages are operational notices, not uncited policy claims. Faculty-only corpus evidence remains hidden from Telegram students; source/cache/citation logic is the actual shared service.

Accepted HTTP W3C context is persisted as a validated traceparent. Worker telegram.delivery is a child of the acceptance HTTP span; rag.answer/provider descendants retain that ancestry. Invalid context starts a safe fresh root; cancellation resets context. Span attributes contain only safe component/outcome/count metadata, never sender IDs, question, webhook secret or token. A narrowly scoped logging filter redacts the validated bot token from HTTPX/httpcore URL logging while each call is active; application/CLI failures never print remote descriptions or raw HTTP exceptions. The webhook secret is a header, not a path. Canonical DB/sidecar permission rules remain the existing private-file boundary; raw accepted sender/chat/question data is intentionally in the durable queue until retention.

`unipulse maintenance --limit N` now reports expired_telegram_payloads and clears terminal payloads **at exactly terminal_at+24 hours**, in bounded batches1..1000. It removes the outbox payload and clears sender/chat/subject/question/traceparent fields while retaining compact update-ID/state tombstones, so a replay does not regenerate even after payload cleanup. Pending work is not purged. This is logical retention, not a secure disk/WAL-erasure claim. Existing cache/session/span cleanup is unchanged.

### Operator commands, OpenAPI and evidence boundary

`unipulse webhook-register` and `webhook-remove` are **disabled by default** and make no HTTP request without explicit `--live`. Registration uses configured public_api_url plus /webhooks/telegram, requires a configured HTTPS origin and both secrets, sets allowed_updates=[message]/max_connections=1, and never drops pending updates. Removal also preserves pending updates. The implementation/tests performed neither live registration nor real sends; CLI --live tests use only a mocked Telegram HTTP transport with fake configuration. These commands are for an explicitly authorized future deployment action, not automatic serve/startup behavior.

OpenAPI is still generated deterministically by the isolated test-settings app: **20 paths/22 operations**, including the actual Telegram route, raw Update envelope, WebhookAccepted and ApiErrorResponse schemas, and an explicit header apiKey security scheme. Existing REST/MCP operations and schemas remain represented; MCP continues to use its protocol envelopes. Artifact size/hash and exact final test results are recorded below after the final gates. Official MCP legacy loopback and real offline embeddings were rerun; Telegram/provider HTTP fixtures are not production interoperability/account evidence.

### Final exact checks and completed repairs

| Exact command | Actual result |
| --- | --- |
| uv run --no-sync ruff check src tests scripts |All checks passed |
| uv run --no-sync ruff format --check src tests scripts |55 files already formatted |
| uv run --no-sync mypy --strict src scripts |32 source files clean |
| uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests/test_telegram.py tests/test_security.py tests/test_cli.py tests/test_citations.py |**239 passed in17.77s**, no skips/deselections; Telegram66/security68/CLI45/citations60 |
| uv run --no-sync python scripts/export_openapi.py --check |Exact bytes/runtime route parity PASS |
| git diff --check |Clean; direct scope/hash/whitespace proof supplements untracked files |

Broad regression: `uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests --ignore=tests/integration` → **1327 passed,1 deselected in60.15s**. Official legacy MCP loopback command from3.4 rerun → **1 passed,81 deselected in0.84s**. Mandatory real local-embedding integration command → **2 passed in2.80s**, no skips/deselections. Counts overlap, and the one loopback case is deliberately selected separately. All ordinary/integration runtime tests deny network; the official-client run permits only the named loopback hosts. No real sleeps in new tests.

OpenAPI **3.1.0 /20 paths /22 operations /338079 bytes**; SHA256 **a6f643365e469b051f6f65e4dcb8850cf96c003bee0a791a985de83e7b7482ed**. Existing exporter remains unchanged and checks isolated construction with no runtime DB/model files. Three additional test files changed only within the user's explicit migration/route-parity approvals. Direct SHA256 comparison against the public-file pre-3.5 baseline confirms exactly14 allowed files changed, no missing files and no dependency/lock/MCP/shared-business/old-evidence drift. Owned audit scratch is removed at closure.

Completed repairs were independently reproduced before fixing owning code: (1) storage-startup503 lacked response traceparent; the Telegram gate now fails closed with a safe traced503 before inner admission; (2) a question finishing at its deadline could start a send; generation/send budgets and pre-send expiry now enforce the remaining deadline; (3) a valid escaped-Unicode Bot API acknowledgement exceeded the original16KiB response bound and was mistaken for a transient failure; the bounded64KiB reader accepts it and stops oversized streams. Focused regressions passed after repair; all final gates above include them. The stale schema4 rate-migration assertion was updated only after explicit user approval, retaining current-version/data-preservation assertions. No test was skipped or weakened to hide a functional failure.

Live Telegram/webhooks/providers/free eligibility/native TraceGuard/hosted clients/browser/proxy/container/remote CI remain UNVERIFIED or NOT IMPLEMENTED. These fixture/loopback/local gates establish no public production-readiness or institutional-policy guarantee. **Prompt3.5 Gate: PASS; required checks omitted: none. Phase3 remains IN PROGRESS. Next: Prompt3.6 final audit only. Stop before Phase4/deployment.**

## Phase 3 final audit — Prompt 3.6

Authoritative evidence: [P3-A–P3-F requirement/implementation/command/result matrix](evidence/phase-3.md#prompt-36--final-audit-and-gap-closure), including the full REST inventory and exact final commands. Initial 1327 ordinary tests passed; independent probes nevertheless reproduced four defects. All were repaired, eight permanent regression cases were added, and affected/full gates passed without skips or weakened checks.

- **Queued-answer authorization:** `TelegramStore.save_parts(delivery,parts,*,corpus_generation:int|None=None)` persists the exact shared Answer generation. `sending(delivery,*,corpus_generation=...)` checks canonical corpus generation inside the same short write transaction as durable send-attempt reservation. Any ACL/PDF replacement/delete generation change invalidates pending RAG output. Before any confirmed part, clear/requeue and regenerate using the shared bounded RAG path; after confirmed parts, stop the remainder with `dead/generation_failed`. No stale remainder is sent across dispatcher restart. Static operational messages have no generation dependency. A change after reservation cannot recall an already in-flight HTTP send; no DB lock is held over network.
- **Schema 6:** atomic 5→6 adds nullable, nonnegative `telegram_outbox.corpus_generation`; eighteen tables remain. Preexisting pending/leased generated replies without generation proof become dead/generation_failed, clearing leases and recording terminal time. Ungenerated work, static notices and completed records are preserved. Failure after ALTER rolls back column, state and user_version; retry is idempotent. Initialization supports 0–6, rejects future 7+, and CLI labels derive SCHEMA_VERSION. No unrelated migration/data rewrite.
- **MCP failure decoration:** fallback admission that fails before executing its reservation is finalized once, then returns safe 503 with private/no-store and traceparent. Error generation cannot repeat the same failed admission and bypass response decoration.
- **Ingress precedence:** validate Host and disallowed Origin before reading MCP metadata/resolving its parent. Bad Origin therefore remains 403 even with conflicting valid trace contexts; no tool/provider work occurs.
- **Attendance schema defaults:** numeric percentage defaults now publish numeric 75.0 for AttendanceInput/AttendanceUpdate; exact Decimal/rational business math is unchanged. All 109 OpenAPI component schemas and 206 defaults were independently validated with root-resolved references.

REST remains twenty operations/eighteen paths from C7, plus POST /mcp and POST /webhooks/telegram. Ordinary success is 200; event creation 201; logout/event deletion empty 204; legacy initialized empty 202. REST errors remain `{error:{code,message,trace_id}}`: 400 malformed JSON/header/proxy/Host, 401 Bearer challenge, 403 role/Origin/CORS, hidden 404, unsupported method 405, stale version 409, body 413, media 415, schema 422, throttled 429 with integer ceil Retry-After, configured dependency 503, sanitized internal 500. Ready 503 declares either local Readiness or safe ingress error. All responses, including auth/restricted PDFs/MCP errors, remain private/no-store; CORS exposes only Retry-After, traceparent and Content-Disposition.

No route, tool, capability, SDK or protocol revision was added in this audit. Both immutable MCP fixtures were re-downloaded and matched byte-for-byte. mcp/mcp-types 2.3.0, legacy 2025-11-25, modern 2026-07-28 and fixture hashes remain those in 3.4. The official client explicitly used legacy mode against a real Uvicorn loopback listener and observed initialize→initialized→list→call. Modern stateless requests/results/errors independently pass pinned schema tests; SDK modern snapshot differences and stricter C8 clientInfo/envelope rules remain documented. Modern official-client TCP compatibility is not claimed. Only tools are advertised; bearer-header configuration is supported custom auth, not OAuth discovery. Protocol private ttlMs=300000 never authorizes shared HTTP caching.

SQLite sliding windows remain exactly 60s: auth5/IP; ordinary60/subject AND120/IP; chat additionally10/subject AND30/IP; health120/IP; Telegram additionally10/verified sender. All applicable counters share one transaction, including charging other available buckets when one denies. Clock rollback clamp, longest ceil retry, bounded cleanup, mapped-IP normalization, peer-first proxy trust, token-churn IP ceiling, exact Origin/Host/CORS and streamed65536-byte body guards pass adversarial tests. W3C ancestry/conflict rejection/cancellation/context reset and cache/span/log canaries pass. A live-enabled typed provider spy records zero generation calls for unauthenticated, invalid or empty-evidence requests across all three transports; SQL/OData/prompt/role injections cannot manufacture evidence/privileges.

Telegram retains secret-before-body 403/disabled503, durable unique acceptance before200, private text-only student scope, 500-code-point bound and fixed 501 notice, queue1000, 60s fenced leases, generation<=3, per-part sends<=3, max8 parts/24 calls and total300s deadline. Citation-preserving plain text/previews disabled, ACK/retry/dead-letter/ambiguous duplicate limits and terminal+24h logical payload purge remain. Outgoing HTTP alone is mocked in dispatcher tests; no live message/registration occurred. At-least-once attempts with bounded dead letters are not guaranteed/exactly-once user delivery.

Final verification: frozen sync92 packages/lock96 unchanged; Ruff PASS; format55; strict mypy32; **1335 ordinary passed,1 deselected in60.29s**; official legacy TCP **1 passed,83 deselected in0.63s**; real offline embeddings/CLI **2 passed in2.79s**; mandatory citations **52 passed,8 deselected in0.07s**; affected API/security/DB suite **403 passed,1 deselected in38.21s**. Selections overlap. No required check omitted. Deterministic OpenAPI3.1.0: **20 paths /22 operations /109 schemas /338104 bytes**, SHA256 **39b0e00b17a555d8379418b975c239c02fdf76e176be92e3b48d85533c9d3d2d**. Exporter exact-byte/runtime parity and Git/direct untracked-file scope/whitespace checks pass.

Live Azure/Gemini/Groq/free eligibility, native TraceGuard, live Telegram webhook/delivery, hosted HTTPS/proxy/browser/container and remote CI remain **UNVERIFIED / NOT IMPLEMENTED**. Real local SQLite/model/CLI/W3C and official legacy TCP interoperability are VERIFIED within their stated local scope. Official manifest is empty; synthetic tests/L1 membership are not institutional truth. **Phase3 local Gate: PASS. Next: fresh chat Prompt4.1 only; stop.**

## Phase 4 frontend foundation — Prompt 4.2

Date: **2026-12-06 (Asia/Kolkata)**. Prerequisite: [Prompt 4.1 PASS](evidence/phase-4.md). Implemented only typed API/auth/capability status and the accessible shell. Attendance, schedule, chat, source drawer, Playwright, deployment and full P4-A–P4-F completion remain later prompts. Backend source/tests/OpenAPI and prior evidence are unchanged.

### Toolchain, configuration and approved scope amendment

Pinned installed **Node24.19.0 / pnpm11.24.0**, **React/react-dom19.3.1**, **Vite8.4.1**, **@vitejs/plugin-react6.3.1**, **tailwindcss/@tailwindcss/vite4.3.5**. Followed the current [Tailwind Vite plugin/CSS import instructions](https://tailwindcss.com/docs/installation/using-vite); no v3 configuration, CDN or remote font. Exact runtime selections/engine ranges were established in4.1 and retained.

Pinned used dev dependencies: TypeScript**6.0.3**, ESLint**10.16.0**/@eslint/js**10.0.1**, typescript-eslint**8.74.0**, eslint-plugin-react-hooks**7.1.1**, globals**17.15.0**, Vitest**5.1.2**, jsdom**31.0.1**, Testing Library react**16.3.3**/dom**10.4.2**/user-event**14.6.14**/jest-dom**8.0.0**, @types node**24.19.4**/react**19.3.3**/react-dom**19.3.0**. Registry peer checks found latest TypeScript7.0.2 outside typescript-eslint's `>=4.8.4 <6.1.0` range;6.0.3 satisfies it. Vitest5.1.2 accepts Vite8 and Node24; jsdom31.0.1 accepts Node>=24.15. No compiler/library fallback or second package manager.

**Explicit user-approved exception:** add `web/pnpm-workspace.yaml` to the Prompt4.2 file allowlist. [pnpm11 settings](https://pnpm.io/settings) no longer reads engine/peer/workspace options from `.npmrc`. An existing ancestor workspace caused the bare install to skip this project: a reversible React manifest/lock mismatch incorrectly returned0. With the approved local workspace boundary/root inclusion, the **exact** `pnpm --dir web install --frozen-lockfile` rejects that same mismatch with **ERR_PNPM_OUTDATED_LOCKFILE / exit1**. Manifest was restored in `finally`; final valid frozen install passes. Earlier successful-looking no-op installs are not counted as installation proof.

Workspace settings enforce `engineStrict:true`, `pmOnFail:error`, `saveExact:true`, `strictPeerDependencies:true`, `autoInstallPeers:false`, `includeWorkspaceRoot:true`, `strictDepBuilds:true`, and empty `allowBuilds`. No dependency lifecycle script is approved. `.npmrc` contains only registry HTTPS/TLS settings that pnpm11 reads. A clean rebuild of this task's generated `web/node_modules` from the local frozen lock installed **236 packages**, reused236/downloaded0, in**1.1s**. The local lock has `autoInstallPeers:false`; SHA256 **eef2e0672958451c532957a371013ddcf8106d76547d187407579479d344ca08**. No changes to the ancestor workspace or global package manager.

`web/package.json` has only used scripts: `dev`=`vite --host localhost`; `lint`=`eslint . --max-warnings 0`; `typecheck`=`tsc --noEmit -p tsconfig.json && tsc --noEmit -p tsconfig.node.json`; `test`=`vitest run`; `build`=`pnpm typecheck && vite build`; `preview`=`vite preview --host localhost`. Browser and config TS projects explicitly typecheck without emitting; strict/noUncheckedIndexedAccess/exactOptionalPropertyTypes/noUnused checks apply. Typed lint rejects unsafe access/casts/any and hook misuse. Tests use jest-dom's **vitest** types, without adding unused Jest dependencies.

`VITE_API_BASE_URL` is the sole custom browser environment input. `vite.config.ts` sets `envDir:false` and `envPrefix:[]`, explicitly selects just that value from the web environment, and defines only its validated origin. Root backend `.env` is never loaded. Development defaults to `http://localhost:8000`; set an override in ignored `web/.env.local` or the process environment. Production build, including `--mode development`, requires an explicit HTTPS origin. Credentials, paths, query/hash, malformed/noncanonical URLs and remote plaintext origins are rejected without echoing input. `main.tsx` validates again and renders a safe configuration error on failure. Builds below use the reserved **https://api.unipulse.invalid** validation origin, not an existing/hosted API. Supply the real HTTPS origin before deployment. Built-in Vite PROD metadata is not a custom secret/config input.

### Actual API guard and session contracts

`web/src/types.ts:1` mirrors only DTOs used now: Role(student/cr/faculty), Semester1–8, StudentTokenRequest, StaffTokenRequest, role-discriminated LoginInput, PublicPrincipal, ApiTokenResponse, ApiErrorResponse and Capabilities. Checked JSON begins as **unknown**. Closed-key runtime guards validate nested shapes, UUID/date-time/role/cohort fields, bearer token structure, integer expiry, protocol/calculation/citation literal versions, finite date parsing, exact booleans/unions and arrays. Actual server serializers include the response defaults, so missing/default-only, extra or malformed response fields fail closed. No browser JWT decode establishes identity.

`web/src/api.ts:31` owns origin validation; `:83` owns ApiClient. It calls only the six actual `/api/v1/auth/student|cr|faculty|me|logout` and `/api/v1/capabilities` paths. Role selection chooses the real issuer route; no role/owner/filter/provider body override. Student payload is `{branch:"CSE_AIML",semester:3}`; staff adds bounded passcode. All methods take AbortSignal; check cancellation before fetch and after response, even if transport ignores abort. Requests use Authorization header only, JSON content type when applicable, credentials omit, cache no-store, redirects error and no-referrer. Never put credentials in URLs.

Success requires exact200/JSON/guard or logout's empty204; malformed JSON/media/shape/oversized text fails safely. `ApiError` exposes only typed failure kind, bounded status-derived local message, allowlisted auth/rate code, validated32-hex trace ID and bounded positive integer Retry-After. Raw backend messages, unknown codes, provider stacks, tokens/passcodes/network exception text are never reflected or logged. 401,403,409,422,429,500,503 and malformed error envelopes are tested. The wrapper does not pretend to provide unimplemented attendance/chat/download methods.

`web/src/auth.tsx:45` owns AuthProvider and `:182` useAuth. Initial state is checking; **no stored token → zero protected calls**. Restored token → real `/auth/me` before any principal/services display. Login → real role issuance → `/auth/me` → compare subject/role/semester/expiry against issuance → verify future expiry → persist **token only** at sessionStorage key `unipulse.access-token` → fetch capabilities. The server-confirmed role drives the UI, not the selected label. Failed/malformed/mismatched/expired verification clears local auth; an issued candidate is revoked when possible. Session storage denial is visible and candidate issuance is revoked, not silently retained in another store.

One session scope owns the AbortController/token reference. Logout/role change abort old work, null memory token, remove sessionStorage and clear principal/capability/disabled-role state immediately, then revoke the captured token via real logout. Stale completions cannot restore session state. Revoke failure leaves local state cleared and explicitly says server revocation could not be confirmed until expiry;401 is already invalid. Expiry timer and focus/visibility checks clear/abort the session, with old-scope callbacks fenced. Capabilities401 also clears authentication; other capability failures show a retry action without inventing readiness. Unmount aborts owned work; page reload can revalidate the sessionStorage token. No localStorage credentials, cookies, passcode state/persistence, alternate auth authority or token logs.

### Accessible shell and verification

AuthPanel uses native labeled keyboard radios selecting issuer routes; passcode input exists only for staff and resets immediately on submission or staff-role change. Wrong credentials stay retryable; role_disabled503 visibly marks/disables the selected login. Enabled-role flags appear only from authenticated capabilities; no fabricated public availability endpoint. Guest text explains loss/expiry creates a new identity and cannot recover earlier attendance. Signed-in view shows only server-confirmed role/cohort/expiry.

StatusPanel implements loading/empty/info/error primitives, aria-live messages, error focus and actual retry controls. Shell uses system fonts, restrained responsive CSS,320px minimum layout,44px controls, visible focus, skip link, semantic headings/form/fieldset and reduced-motion rules. Service status distinguishes local-model readiness from remote configuration; `remote_capability_verified:false` never becomes a provider-ready claim. Sources remain explicitly potentially synthetic/manual. No unused feature controls or future view scaffolding. An independent sRGB/WCAG calculation caught a small status label at4.48:1; darkening it to#596e55 gives5.03:1. All11 sampled normal-text foreground/background pairs pass>=4.5:1. Browser viewport/axe/E2E proof is deferred to4.5; jsdom tests do not prove rendered layout/contrast.

| Exact verification command | Actual result |
| --- | --- |
| `pnpm --dir web install` | PASS after approved local workspace settings; resolution272/reused235/downloaded0 |
| `pnpm --dir web install --frozen-lockfile` | PASS; clean dependency reconstruction236/reused236/downloaded0 in1.1s; stale-lock negative control exit1 |
| `pnpm --dir web lint` | PASS,0 warnings |
| `pnpm --dir web typecheck` | PASS, both strict no-emit projects |
| `pnpm --dir web test` | **2 files /65 tests passed**, **1.32s** on the clean frozen install |
| `pnpm --dir web build` | PASS with explicit HTTPS validation origin;21 modules,87ms Vite build; initial JS236.52kB/gzip74.27kB, CSS9.86kB/gzip3.15kB |
| `uv run --no-sync python scripts/export_openapi.py --check` | PASS; unchanged SHA256 **39b0e00b17a555d8379418b975c239c02fdf76e176be92e3b48d85533c9d3d2d** |
| `git diff --check` | PASS, plus direct untracked-file allowlist/hash/whitespace check |

The65 Vitest cases cover config/secret exclusion, invalid response shapes, closed DTOs, correct issuer payload/header security, 401 expiry, missing token, failed/mismatched me, role changes during issuance/me/capabilities, late replies despite abort, disabled/wrong staff login,429 retry, server/network errors, storage-read/write denial, revocation failure, capability retry and keyboard labels/passcode clearing. HTTP is mocked at the fetch boundary in these unit tests; synthetic token strings are test fixtures only.

Additional **real contract probe**: temporary Python Settings/SQLite and an owned loopback Uvicorn listener; Node24 imported the actual TypeScript ApiClient using `--experimental-transform-types`. For **student, CR and faculty**, actual Argon2id/JWT/session-backed login→me→capabilities→logout→revoked401 all passed through unmocked application routes. No remote generation/provider call was invoked; HTTP tests do not certify real cloud access. Ephemeral secrets stayed in process memory/environment, never CLI arguments/log output; server/DB/temp directory were removed. Built production assets were independently inspected for deliberately injected `VITE_UNUSED_SECRET` and `JWT_SECRET` canaries: both absent; sole configured HTTPS API origin present. Independent gzip level9 measurements: JS236526 raw/73281 compressed bytes, CSS9863 raw/3148 compressed bytes; Vite's displayed gzip values use its own compression settings. This is client/server contract proof, not a hosted-browser session test.

Only the25 original allowlisted paths plus the explicitly approved workspace file changed/appeared; ignored build/dependency artifacts are generated locally. Backend source/tests/OpenAPI/old evidence/Python dependency files are unchanged. No staging, commit, push, deployment or live Telegram action. XERJ definition lookup could not reach localhost:9200; targeted named source reads used, no index/submission. Initial typed-lint/Jest-type/config-loader issues were fixed without disabling checks; native-loader warning was removed by explicit `.ts` imports. **Prompt4.2 local Gate: PASS; no required checks omitted. Next: Prompt4.3 only. Stop.**

## Attendance, schedule and calendar dashboard — Prompt 4.3

Completed **2026-12-07 (Asia/Kolkata)**; work began2026-12-06. Prerequisite4.2 PASS. Implemented only the thirteen Prompt4.3 owning files; no new dependency, auth system, backend DTO/route, fixture/formula change, cited-chat/source UI or deployment work. Evidence for this implementation lives in this section and the compact handoff because `docs/evidence/phase-4.md` is outside this prompt's exact modification list.

### Implementation and authorization boundary

| Requirement | Owning implementation / durable verification | Result |
| --- | --- | --- |
| P4-A continued typed/auth integration | `web/src/types.ts:65`, `web/src/api.ts:101`, `:162`; unchanged `web/src/auth.tsx`; `web/src/tests/dashboard.test.tsx` session/guard/401 cases | Closed runtime-checked attendance/event/conflict DTOs; timed/all-day discriminated unions; same verified principal and original auth AbortSignal; no caller identity/role override. Existing65 auth/API tests remain green. |
| P4-B exact attendance/radar/simulator | `web/src/attendance.ts:21`, `:46`, `:60`; `components/AttendanceRadar.tsx:6`, `AttendanceSimulator.tsx:17`; `tests/attendance.test.ts`, attendance dashboard cases | All21 shared goldens match full objects locally and through actual REST;9450 independent integer-inequality cases; explicit versioned saves,409 reload/reapply, immediate scenarios/250ms server checks, cancellation/stale-result fencing. |
| P4-C actual schedule/conflicts/ICS | `web/src/components/SchedulePanel.tsx:50`, `ConflictBanner.tsx:14`; `web/src/api.ts:218`; schedule/calendar dashboard cases and real probe below | Visible IST occurrences/all five conflict types, real event-detail anchors, provenance, bounded exclusive windows, authorized staff mutations, authenticated validated ICS with filename preservation/Blob cleanup. |
| P4-F states/security evidence for this slice | `web/src/tests/dashboard.test.tsx`; exact gate ledger and two-start real client/backend probe | Logout during save/export, business401, server denials, malformed/coerced/extra fields, invalid values, no slider persistence/optimistic success, safe filenames and failure cleanup verified. Full Phase4 audit, hosted/browser/axe evidence and P4-D/P4-E completion remain later prompts. |

**Session reuse without changing auth.tsx:** successful `ApiClient.me` associates the exact returned Principal object with a narrow DashboardSession in a WeakMap. That handle captures the already verified bearer and auth lifetime signal, never exposes the token, and combines that signal with each operation's AbortSignal. Abort nulls the captured token and removes the association; expired principals fail before request dispatch. A structurally identical unverified principal copy cannot create a handle. AuthProvider still owns issuance, `/me` verification, sessionStorage, expiry/logout/revocation; dashboard401 calls its existing logout. This association supplies request authorization/cancellation, not a second identity/session store.

`App.tsx` offers **Open attendance & schedule** only after sign-in. Opening loads attendance/schedule/conflicts; closing unmounts/aborts the views. Principal-keyed mounting resets every dashboard field and snapshot on logout/role change. Signed-out and unopened shells make no business requests; no sessionStorage read or fabricated bearer was added. Dashboard content is inside the main landmark.

### Exact arithmetic and explicit persistence

Target percentage is parsed from its decimal spelling to BigInt thousandths; target fraction denominator is100000. Recovery uses the unchanged C4 denominator **1-target** via exact positive ceil division; safe absences use integer floor and margin exact ceiling. Current percentage alone rounds half-up to two display decimals. No binary float comparison controls a threshold. Reject nonfinite/negative/fractional/bool/over100000 counts, attended>held, target outside1–99.9 or precision>3; future attended increases both totals, future missed only held, with projected total<=100000. Zero held has null current percentage and zero integer outputs. `parseCounts` rejects blank/coerced editor input before any save.

Saved course rows show actual held/attended/current/configured target/recovery/safe absences/margin and edit actions in an accessible table. The SVG uses only returned, measured courses and no polygon below three measured courses. Zero-held courses stay in the table. Numbered axes map to full course IDs in table order, avoiding clipped32-character labels; target/current polygons are distinguished by dashed/solid strokes. The table owns horizontal scrolling; no page overflow-hidden concealment or fake radar data. Attendance DTOs have no provenance/display-name field: counts are identified as entered by the user, while synthetic labels are reserved for server-provided event provenance.75% is labeled a configured starting target, never official eligibility policy.

Save sends only base `{classes_held,classes_attended,min_required_pct,expected_version}` to the safe course-ID route;0 creates, returned version confirms success. Existing rows require explicit Edit. No optimistic success/table mutation occurs before a valid matching server response. A409 preserves the draft, disables save, fetches latest rows only when **Reload latest counts** is pressed, then requires **Reapply my edits**, review and another explicit Save. Reload/reapply never writes. Slider changes never enter the saved payload, including when Save is pressed while a future scenario is active. A mismatch in returned saved counts/calculation is visible and requires reload; no manufactured success.

Scenario sliders cover0–100 future attended/missed classes, immediately apply the same exact pure calculator and never persist hypothetical totals. Every valid change cancels the previous250ms timer/request; an incrementing sequence plus session/request abort checks discard late responses even if transport ignores cancellation. Only combined base totals go to the existing `/attendance/calculate`; there is no invented scenario endpoint. Full returned results are compared to local results. A discrepancy remains visible without replacing the newer local preview or labeling it verified. Invalid/overbound scenarios are shown and do not dispatch validation.

### Shared golden expected/actual parity

`web/src/tests/attendance.test.ts` reads the **original shared JSON as raw text**, checks its shape, and executes all16 base +5 future cases. No fixture was copied or edited. The full eight-field objects (including target/status/version) are compared, not just rounded percentages. A separate real REST probe compared these same21 expected objects to both TypeScript and actual backend results. A read-only Node rerun after resume again matched all21.

In the table, tuples are **(current %, status, recovery, safe absences, margin)**; `null` means no held classes. Actual column is the observed TypeScript result, also matched by the real REST result. Target/version remain exactly the fixture values and calculation_version1.

| Shared case | Expected | Actual TypeScript / REST |
| --- | --- | --- |
| no_classes | null,no_classes,0,0,0 | null,no_classes,0,0,0 |
| exact_75 | 75,met,0,0,0 | 75,met,0,0,0 |
| below_75 | 72.5,below,4,0,-1 | 72.5,below,4,0,-1 |
| above_75 | 80,met,0,2,2 | 80,met,0,2,2 |
| zero_attended | 0,below,30,0,-8 | 0,below,30,0,-8 |
| high_target_recovery | 0,below,999,0,-1 | 0,below,999,0,-1 |
| minimum_target_met | 1,met,0,0,0 | 1,met,0,0,0 |
| minimum_target_below | 0,below,1,0,-1 | 0,below,1,0,-1 |
| maximum_target_met | 99.9,met,0,0,0 | 99.9,met,0,0,0 |
| three_decimal_met | 33.33,met,0,0,0 | 33.33,met,0,0,0 |
| three_decimal_below | 33.33,below,1,0,-1 | 33.33,below,1,0,-1 |
| float_recovery_drift | 0,below,7,0,-6 | 0,below,7,0,-6 |
| float_margin_drift | 28,met,0,0,0 | 28,met,0,0,0 |
| float_absence_drift | 29.17,met,0,1,0 | 29.17,met,0,1,0 |
| rounded_display_below | 75,below,4,0,-1 | 75,below,4,0,-1 |
| maximum_recovery | 0,below,99900000,0,-99900 | 0,below,99900000,0,-99900 |
| recovery_scenario | 75,met,0,0,0 | 75,met,0,0,0 |
| mixed_future | 72.73,below,4,0,-1 | 72.73,below,4,0,-1 |
| future_from_zero | 50,below,2,0,-1 | 50,below,2,0,-1 |
| safe_missed_scenario | 76.19,met,0,0,0 | 76.19,met,0,0,0 |
| excess_missed_scenario | 74.42,below,1,0,-1 | 74.42,below,1,0,-1 |

An independent integer-inequality oracle covers held1–60, all attended0–held, and targets1/28/33.333/75/99.9 (**9450 combinations**). It proves recovery reaches target and one fewer fails; safe absences meet target and one more fails when currently met; status follows the unrounded inequality; required margin classes are independently counted. Additional invalid/huge inputs and mixed-future nonmutation checks pass.

### Actual schedule, staff gates and calendar lifetime

Schedule starts at today's **IST** calendar date with a seven-day exclusive end, not a hardcoded demo window. From/to/kind controls apply only on submit; calendar dates must be real and window1–366 days. Old window reads/exports are aborted; old completions cannot replace a new snapshot. All five conflict types are shown from backend data, with severity, IST overlap and provenance. Links target returned occurrence articles, scroll/focus those details, and expose the real description/source reference. Missing/changing targets explicitly request reload instead of inventing an event-detail GET route. All-day labels preserve start/exclusive end; holidays warn without changing counts or cancelling events. Synthetic seed dates remain2030 and visibly synthetic; an empty current-date schedule is valid.

CR/faculty controls derive only from the verified principal. They create a manual timed event (explicit offset) or all-day event, rename an existing event with expected_version, or delete it after explicit confirmation/version check. Rename/delete identify that the whole recurring event is affected. The basic composer sends no owner/role/branch/semester/allowed_roles and cannot mark a new event official or choose a source audience. Existing recurrence/source/ACL metadata is preserved by the server when a title is edited. Student controls are absent; real server403/409/validation errors remain handled even when the UI offers a staff action. No UI-only authorization.

One-click ICS fetch uses the verified bearer, no cookies/cache/redirects and the applied window. It requires200, `text/calendar` with optional UTF-8 charset, a safe supplied `.ics` filename (quoted/plain or UTF-8 filename*), valid UTF-8 VCALENDAR framing and a bounded body. Error JSON is parsed through the same sanitized HTTP-error mapping, never downloaded as a file. JSON schedule/conflict responses have an8MiB client cap; other JSON responses retain64KiB; ICS cap is8MiB. These are client safety limits, not new backend DTO limits. Version guards require JS-safe integers instead of silently rounding an unrepresentable server version.

Blob URLs are created only after validation and active-session checks, used by a temporary download anchor, and revoked on the next task or immediately on session/unmount cleanup. If browser click fails, the anchor is removed and its Blob URL revoked in the failure path. Logout/window changes while export is pending suppress late file creation; save cancellation suppresses late UI success. Cancellation cannot recall an HTTP write already accepted by the server; reload is authoritative after ambiguous network completion.

### Real client → server → SQLite / ICS evidence

Executed a temporary **`uv run --no-sync python -`** harness, which started/stopped two owned loopback Uvicorn instances against one temporary SQLite DB and invoked Node24 with **`node --experimental-transform-types --disable-warning=ExperimentalWarning --input-type=module`**. Node imported actual `ApiClient`, `dashboardSession`, exact attendance functions and shared fixtures; application HTTP/DB/serializer/domain routes were **unmocked**. Private ephemeral JWT/passcode/session files stayed in the temporary process/directory; no secret CLI argument/log output, provider call or real user data. It used actual Argon2id faculty authorization and5 synthetic seeded events, then removed all owned server/DB/session/ICS artifacts.

| Observed step | Expected and actual |
| --- | --- |
| First student saves PROBE_MATH | Actual SQLite **(held40,attended29,target"75",version1)**; returned recovery4 |
| Repeat create with version0 | **409**, original row retained |
| Independent second signed student lists attendance | **[]**, no cross-owner record |
| All21 shared base/scenario checks | Entire TS result **and real REST result** equal each expected object |
| Student event create | **403**; no event side effect |
| Passcode-authorized faculty create→rename→delete | **201/version1 →200/version2 →204**; temporary event removed |
| Actual schedule/conflicts2030-01-07→12 exclusive | **6 occurrences /3 conflicts**, including exam_lab and holiday_overlap |
| Stop server; start fresh app/services on same DB | Same signed session verifies and reads **40/29/version1** |
| Explicit edit after restart | Actual SQLite **(40,30,"75",2)**; current75/statusmet; stale version1 write **409** |
| Two authorized downloads across restart | Filename **unipulse.ics**; independent Python **icalendar** parser reads **6 VEVENTs**, identical stable UID sets |
| Timed/all-day parse-back | Timed DTSTART/DTEND UTC; example **2030-01-07T04:30:00+00:00**; exactly one all-day **2030-01-10 →2030-01-11 exclusive** |
| Logout then reuse token | **204 then401** |

Vitest's mocked-fetch cases separately prove UI states, save payloads, no optimistic update, explicit reload/reapply, new scenario result before a late old reply, abort-on-logout, protected401 cleanup, staff denial, anchor navigation, downloaded Blob contents/filename and successful/failing URL cleanup. Those fixture tokens are unit-test artifacts, not production fake auth. No hosted/real-browser screenshot, download-manager or axe claim is made; production browser journeys remain Prompt4.5.

### Final gates, scope and stop

All following successful commands exited0 after final source changes; no skip/xfail or disabled rule. Backend was unchanged; its required suite was rerun on resume. Production build uses explicit reserved HTTPS validation origin **https://api.unipulse.invalid**, not a deployed API; set the real HTTPS origin before publishing. Dependencies/versions/lock remain exactly the4.2 pins.

| Exact command | Actual final result |
| --- | --- |
| `pnpm --dir web lint` | PASS,0 warnings |
| `pnpm --dir web typecheck` | PASS, both strict no-emit projects |
| `pnpm --dir web test` | **4 files /153 passed in2.79s**, including47 attendance and41 dashboard cases plus65 unchanged API/auth cases |
| `pnpm --dir web build` | PASS; **26 modules**, **123ms** Vite build; JS270.52kB/gzip82.99kB; CSS15.52kB/gzip4.48kB |
| `uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests/test_attendance.py tests/test_schedule.py tests/test_calendar.py tests/test_api.py` | **357 passed in14.09s**, no skips |
| `git diff --check` | PASS; direct13-path original-baseline content/allowlist/whitespace check also PASS |

Independent gzip level9 measurements: JS **270522 raw /81983 compressed bytes**, CSS **15529 raw /4468 compressed bytes**. These are current bundle measurements, not the later full browser/performance/bundle-script gate. No network-speed or overall Phase4 production-readiness claim.

The final verification command was initially not executed because automatic approval review reported the workspace was out of credits. After the user's continue instruction, the same approved checks executed and passed; no approval bypass or omitted gate. During the pause, a checkpoint observed on resume moved main/local origin/main to **1ecc64d29793ce7b661aeaff413d4e28c2547652**, divergence0/0, containing the eleven source/test files already implemented. No commit/push was performed by this agent. Against the original start inventory, exactly **6 existing files changed +7 files added =13 allowed paths**; backend/tests/OpenAPI/old evidence/auth.tsx/package/lock/workspace/env files remained byte-identical. The resumed final Git diff contains only the two documentation updates because source/test work is already in that checkpoint. Temporary inventory removed; handoff<=120 lines. XERJ lookup remained unavailable; targeted named dependencies were read without indexing/submission.

**Prompt4.3 Gate: PASS. Required checks not executed: none. P4-B/P4-C behavior verified within local unit and real client/server scope; full Phase4 completion/P4-D/P4-E browser audit pending. Next: Prompt4.4 only. Stop.**

## Cited chat and authorized source drawer — Prompt 4.4

Date: **2026-12-07 (Asia/Kolkata)**. Prerequisite4.3 PASS. Implemented only the eleven4.4 owning files. The earlier interrupted4.5 request produced no scaffold; Playwright/bundle-checker/deployment work remains4.5 onward. `docs/evidence/phase-4.md` is unchanged because this prompt permits evidence updates only here and in the handoff. Existing uncommitted4.3 documentation was preserved.

### Actual DTOs, error and session contracts

`web/src/types.ts` mirrors the actual OpenAPI/RAG Answer/Citation/DocumentPage shapes with closed-key runtime guards. Answer keeps text/citations/mode/provider/model/cache_hit/corpus_generation/degraded_reason/trace_id; mode is generated/extractive/abstained. Generated output uses the shared service's Gemini/Groq provider union and a model string; extractive/abstained require null provider/model. Citation carries safe doc/chunk IDs, physical page1–300, positive document_version, title and bounded excerpt. All seventeen backend DegradedReason values are recognized; unknown values/extra fields/coercion/unsafe integers fail closed.

The only abstained text is the complete exact `Not specified in indexed circulars.` with no citations. Other modes require typed citations and exact literal tags that match doc/page objects; duplicate chunk IDs, mixed versions of one document, wrong/unmatched/malformed tags, missing citation tags and partial abstention fail the wire guard. This is a defensive membership/shape check, **not a duplicate L1 sentence grammar or semantic truth checker**. The authoritative backend checker and active-role/version authorization remain unchanged. Hostile provider/source text in rendering tests is text-only evidence, not a claim that the backend L1 accepts HTML grammar.

DocumentPage remains `{doc_id,page,document_version,title,text,provenance,source_url,pdf_endpoint}`. Guarded identity must equal the requested doc/page; `pdf_endpoint` must equal the canonical private route for that safe ID. `source_url` is metadata only and is never followed or used as a fallback. The authenticated DashboardSession now exposes `chat(question,signal)`, `page(docId,page,signal)` and `pdf(docId,signal)` using the same verified bearer/auth lifetime signal. AuthProvider/auth.tsx is unchanged. No second credential/session store, token URL, client-selected role or unverified owner/filter/provider input.

API requests use actual POST `/api/v1/chat` with `{question}` only, GET `/api/v1/documents/{doc_id}/pages/{page}`, and GET `/api/v1/documents/{doc_id}/file`. JSON starts unknown and is checked; success requires the actual200 schema/media. Chat JSON has a1MiB client text limit; page JSON8MiB; private PDF20MiB with `application/pdf` and `%PDF-` signature. PDF bytes are returned as a Blob only after abort checks. Credentials remain headers-only, cookies omitted, private cache disabled, redirects refused. Error responses remain sanitized `{error:{code,message,trace_id}}`; HTTP503 `PROVIDER_UNAVAILABLE` is now an allowlisted code with a distinct local message, never raw provider exception text. Other503/network/429/401/source404 failures stay explicit and never create local answers.

Question trimming matches Python `str.strip` whitespace, including NEL/U+001C–001F and excluding BOM. The trimmed count uses Unicode code points;500 emoji are500, not1000 UTF-16 code units. Blank,501-point and malformed-surrogate input is rejected before POST; textarea has no misleading UTF-16 maxlength. The server independently validates the same1–500 boundary.

### Chat state, lazy views and safe citation rendering

`web/src/App.tsx` adds **Open cited chat** only for a verified session, with no default `/chat` call. Opening the view still sends no question. React.lazy/Suspense dynamically imports ChatPanel; ChatPanel lazily imports CitationDrawer only after a source action. `StatusPanel.tsx` adds a safe ViewBoundary with an explicit retry factory and disabled action support, without exposing chunk/exception payloads. Closing the chat unmounts its private state. Principal-keyed mounting and the original session signal clear/abort on auth changes.

`web/src/components/ChatPanel.tsx` owns a maximum of **ten successful question/answer turns in memory**, one editable draft, one in-flight request and one retry question. Nothing is saved to localStorage/sessionStorage beyond the preexisting auth token. Submit trims/checks input and performs the real API call; pending state exposes Cancel. Cancellation invalidates its sequence and keeps the draft; late replies cannot add history. Errors add no answer and do not fake an abstention/extractive result. Retry is explicit. A valid Retry-After429 produces a clock-based countdown, disables sending/retry until expiry and **never auto-resends**. Missing/invalid Retry-After does not invent a delay. Chat401 clears history and uses existing logout.

Mode copy distinguishes exact abstention, source excerpts, generated provider, degraded service and provider-unavailable errors. Cache-hit copy explicitly says the reused result is **not fresh official verification**. Answer/question/source/title strings are ordinary React text; no HTML/Markdown renderer or dangerouslySetInnerHTML. Literal `[DOC:p.X]` tags remain text, with separate keyboard buttons linked only to matching typed citation objects. Multiple tags get separate actions. No uncited campus-policy helper claims are supplied by the client.

### Drawer authorization, focus and Blob lifetime

`web/src/components/CitationDrawer.tsx` portals one aria-modal dialog outside the app root, marks existing body siblings inert, focuses its close control and traps Tab/ShiftTab. Escape closes; cleanup restores the opener when it still exists, otherwise safely focuses main. Inert attributes are restored to their original values. Focus moved outside is recaptured. A reproduced regression initially left focus on body when Recheck removed its focused button: the source/PDF recheck now focuses the persistent close control **before** replacing content, with aria-busy. Its permanent test failed before repair, then passed. Source/PDF errors remain focused inside the dialog.

Opening/rechecking a citation fetches a newly authorized page and requires its document_version to equal the answer's typed citation. A404 reports source unavailable without differentiating hidden from deleted; a changed version requests a new answer instead of presenting a replacement as support for old text. Both invalidate complete history answers referencing that document, preventing observed stale private excerpts from continuing to render. The viewer never presents citation excerpt/title as a substitute for a failed authorized page. Visibility return rechecks the current source; selecting a different doc/page/version mounts a fresh drawer.

Open private PDF rechecks page identity/version, fetches the private PDF with bearer, and rechecks metadata **again after bytes arrive** before creating a Blob URL. MIME/signature/status errors, ACL404 and replacement races create no viewer or public fallback. The controlled iframe uses only `blob:…#page=X`, not an API/remote URL or bearer query. PDF Blob URLs are revoked on close, recheck/replacement, auth abort and unmount; pending requests cannot create a late private frame. Source revalidation clears an old frame before requesting new data. The latest page text/title/provenance/version is shown only after fresh checks.

CSS retains system fonts, visible44px controls, prewrapped inert text, responsive source panel width<=viewport,100dvh height/internal scrolling, a bounded PDF frame and reduced-motion behavior. No overflow-hidden concealment. Unit keyboard/focus/inert tests are not full rendered-browser/assistive-technology/PDF-viewer proof; those journeys remain4.5. No push-revocation or ability to recall already viewed/exported bytes is claimed; checks occur on open/recheck/visibility/PDF access, using the server's actual APIs.

### Durable tests and exact final gates

Added **24 API contract cases +39 chat/drawer/boundary cases**; all153 earlier API/auth/attendance/dashboard cases still execute. Cases include exact abstention, invalid/unmatched/multiple tags, wrong versions, hostile text,500/501 emoji, Python whitespace/surrogates, bounded memory history, no mount-time requests, cancel/late replies, explicit retry,503/provider unavailable/network/429 countdown,401 cleanup, hidden/deleted/reingested source, public URL rejection, real role transitions during fetch, safe PDF MIME/signature and Blob ownership, focus trap/restore/lost-trigger/recheck and lazy-view failure.

| Exact command | Actual final result |
| --- | --- |
| `pnpm --dir web lint` | PASS,0 warnings |
| `pnpm --dir web typecheck` | PASS, both strict no-emit projects |
| `pnpm --dir web test` | **5 files /216 passed in18.81s**, no full-suite skips |
| `pnpm --dir web build` | PASS with explicit HTTPS validation origin; **29 modules /99ms** Vite build; actual split chunks below |
| `uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests/test_citations.py tests/test_rag.py tests/test_api.py` | **216 passed in15.68s**, unchanged backend, no skips |
| `git diff --check` | PASS, plus original4.4-baseline eleven-path hash/whitespace check |

Focused reproduction command: `pnpm --dir web test src/tests/chat.test.tsx -t 'keeps focus inside'` initially **1 failed /38 selector-skipped** (focus on body); after repair **1 passed /38 selector-skipped in1.36s**. Every selected-out case ran in the unfiltered final216-case suite. No test/rule/contract was weakened.

Production build uses the established reserved **https://api.unipulse.invalid** origin only for build validation, not an existing hosted API; deployment must provide its real HTTPS origin. Manifest verifies **entry → dynamic ChatPanel → dynamic CitationDrawer**, with neither lazy view in the entry's static imports. Vite reports entry278.44kB/gzip85.52kB, chat6.15kB/gzip2.60kB, drawer5.82kB/gzip2.19kB, CSS17.32kB/gzip4.86kB. Independent gzip level9 raw/compressed bytes: entry278445/84449, chat6156/2605, drawer5828/2195, CSS17322/4849. This proves actual lazy code splitting and current local sizes, not the later4.5 formal budget/browser/speed gate. No package, lock or Vite configuration changed.

### Real local citation/auth/cache/document proof

Exact temporary harness command: **`uv run --no-sync python /tmp/unipulse-p44-real-probe.py`**. It started one owned loopback Uvicorn application with actual ApiServices/SQLite, pinned real cached local embeddings, real ReportLab PDFs and trusted local ingestion; Node24 imported the actual TypeScript ApiClient/DashboardSession with `--experimental-transform-types --input-type=module`. Application routes/domain/storage were unmocked. Three actual signed identities were issued: two independent students and one Argon2id-authorized faculty. Remote AI/Telegram were disabled; no live provider/free-tier claim.

| Stage | Actual assertions/readback |
| --- | --- |
| Initial public two-page/private faculty-only corpus | Real extractive **73%**, student miss→hit, authorized physical page2/PDF; faculty-only page/PDF **404** for student; faculty sees **91-day** private source; second student misses its own cache and sees no private91-day evidence |
| Unicode boundary | Actual frontend client sends **500 emoji** after server-compatible trimming and receives200; independent direct **501-emoji HTTP request gets422** |
| Independent PDF parse | Actual authenticated downloaded PDF has **2 physical pages**,73% on page2, verified by pypdf |
| ACL-only replacement | Public doc becomes faculty-only **version2**; old student page/PDF404, old cache invalidated, exact whole-answer abstention/no citations; faculty can read version2 |
| Content+ACL replacement | Public **version3**, physical page2 now **83%**; real answer cache miss,83% present/old73% absent, citations only current version3 |
| Delete | Student page/PDF404, exact abstention; real logout204 then token reuse401 |

Actual `(corpus generation,documents,chunks,response_cache)` SQLite snapshots after those stages: **initial(2,2,3,4)** (includes the successful emoji query), **hidden(3,2,3,0)**, **replaced(4,2,3,1)**, **deleted(5,1,1,0)**. These are observed database rows, not fixture-only cache flags. Before the final successful run, temporary harness-only synthetic-label and injected-stage variable errors were corrected; no application/backend requirement was bypassed or altered. The final four-stage/Unicode probe passed. Its server, DB, synthetic corpus, private ephemeral token/PDF files and harness were removed; no real operator secrets were printed or used for live provider calls.

### Scope and stop

Baseline main/local origin/main remains **1ecc64d29793ce7b661aeaff413d4e28c2547652**; no fetch/staging/commit/push/deployment. Direct comparison against the start inventory confirms exactly **8 existing files changed +3 new files =11 allowed paths**. Auth, attendance/schedule implementation/tests, backend/OpenAPI/old phase evidence, packages/locks/workspace/env files remain byte-identical. The prior4.3 uncommitted docs were retained. Handoff<=120 lines; temporary inventory removed. XERJ was unavailable, so only named direct dependencies were read without indexing/submission.

**Prompt4.4 local Gate: PASS. P4-D typed cited chat/source behavior verified in unit and real client/server scope. Required checks not executed: none. Full Phase4 completion, hosted/browser/axe/native-PDF journeys and production readiness remain unverified. Next: Prompt4.5 only. Stop.**

## Audited Phase 4 browser boundary — Prompt 4.6

**Local Phase4 PASS** is grounded in [the final evidence matrix, commands,21-row parity and artifacts](evidence/phase-4.md#phase-4-final-audit--prompt-46-2026-12-07-asiakolkata). Historical4.4 unit/Node probes missed Chromium's native-fetch receiver rule; `ApiClient` now binds its default transport to globalThis. The existing issuer→/auth/me→capabilities/sessionStorage/auth-signal authority is unchanged. No API schema, backend field, endpoint, formula, synthetic golden fixture or policy meaning was amended. Numeric attendance targets remain numeric JSON, even though SQLite stores decimal text internally.

The production SPA has one `/` entry, with explicit attendance/schedule and lazy cited-chat sections; sources are a second lazy portal view, conflict links focus actual occurrence anchors, and private PDFs use only authorized Blob URLs with physical-page fragments. No React Router, chart/icon/design/font dependency or placeholder role/provider integration was added. All23 direct package declarations have actual runtime/import/tool/type/required-peer consumers; existing package versions/lockfiles are unchanged during the final audit. Strict frontend lint/typecheck covers all application/test/config/E2E sources; there are no explicit/implicit TypeScript any escape hatches, debug logs, TODO controls, raw HTML rendering or persisted passcodes. localStorage appears only in test cleanup/negative assertions; `AbortSignal.any` is cancellation composition, not a type escape.

Playwright owns a temporary random-secret/Argon2id/SQLite/synthetic-corpus harness in tests/conftest.py, actual local weights, a real loopback Uvicorn backend and a production TLS Vite preview; remoteAI/Telegram are disabled. Reset/inspection/expired-token/ACL-ingest/independent download parsers operate out of band for test setup/evidence, never as product REST replacements. No application route is stubbed. Test metadata records actual browser/hardware/network configuration and safe business-state rows; generated credentials never enter report attachments or built assets. Blob-viewer cancellation and intentional logout cancellation require explicitly registered exact paths; unexpected HTTP/page/console/network/external traffic fails the suite.

Current evidence: **1335 Python ordinary +1 official MCP TCP +2 real offline-model integration;217 frontend unit;14 real-browser journeys**, all passing. The browser verifies native signed student/staff flows, protected owner/role isolation, persisted versioned saves with409/reload/reapply, exact local sliders checked against REST, both radar fallback and3-course SVG, IST synthetic conflicts, parsed actual ICS/PDF bytes, public/faculty source/cache isolation, ACL narrowing/invalidation/abstention, inert hostile strings, role/logout cancellation and revoked/expired/forged tokens. All21 shared full golden objects match TypeScript and real REST; Python independent integer/Decimal oracles pass. Provider/degradation/503/network/429/code-point/MIME/stale-request edge cases additionally retain component and real backend-service/API unit evidence; those fixtures are not described as live cloud or browser provider verification.

At320/375/768/1440 widths, native keyboard/44px controls/inert dialog/focus restoration/reduced motion/no page horizontal overflow and13 axe analyses pass;12 actual dashboard/radar/source screenshots were inspected. A wide data table scrolls inside its labeled keyboard-focusable region. This is focused local review plus automation, not complete assistive-technology/cross-browser certification. Preview HTML revalidates; real hashed assets are immutable; private API/PDF responses retain backend private,no-store. Production deployment/headers/CSP/hosted HTTPS/CDN/persistence remain Phase5 work; no deployment files were created.

Final emitted raw/gzip9 bytes: **initial JS278468/84518; chat6156/2601; source drawer5828/2194; CSS17337/4832**. The manifest contains genuine entry→chat→drawer dynamic edges; C9 limits remain184320 combined initial JS,163840 each lazy chunk,40960 combined CSS. Actual local restored-session production navigation→usable dashboard measured **91.157ms** (one observation, limit3000ms) and open-dashboard click→usable **70.777ms** on AppleM2/8cores/16GiB/macOSDarwin25.6.0/headlessChromium159.0.8154.6, serial worker/unthrottled loopbackTLS/warmed local weights. The default current-IST window has no2030 demo events; the later explicit demo window is independently verified. No cold/remote/percentile/global-speed claim.

Final artifacts are ignored: web/playwright-report/{index.html,results.json,phase-4-audit.json}; web/test-results contains the12 width-specific PNGs and actual parsed .ics/.pdf files. All owned servers/tempDBs/secrets/certificates/corpus originals are cleaned up. Live cloud/free eligibility/native TraceGuard/modern official-client TCP/hosted/container/remoteCI remain unverified; official corpus remains empty. This local phase gate permits **fresh-chat Prompt5.1 only**, not a public release or deployment.
