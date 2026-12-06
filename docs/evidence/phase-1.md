# Phase 1 evidence

Current status: **Phase 1 PASS / COMPLETE; Prompt 1.5 PASS**. The final P1-A–P1-F evidence and547-test gate are appended below. Kickoff/plan sections are historical; every demonstrated required gap is closed. Next: **fresh chat Prompt 2.1**, only when requested.

## Archived Prompt 1.1 — prerequisite audit

Date: 2026-12-06 (Asia/Kolkata). **Prerequisite verdict: PASS.** Phase 1 is IN PROGRESS; only Prompt 1.1 is complete. P0-A through P0-F were checked against current source, actual tests, metadata and fresh local probes. No prerequisite defect was reproduced: **0 code repairs, 0 new tests**. Phase 1 engines and P1 exit criteria are not implemented or claimed passed. Next: **Prompt 1.2 in this chat, when requested**.

## Instructions, scope and revision

Read prompts.md C0–C4/C8/C10 and P0-A–P0-F; docs/PHASE_HANDOFF.md, docs/contracts.md and docs/evidence/phase-0.md. Reviewed the exact current Phase 0 files: .gitignore, .env.example, .python-version, pyproject.toml, uv.lock; src/unipulse/{__init__,config,models,errors,db,repositories,seed,auth,telemetry}.py; tests/{conftest,test_config,test_db,test_seed,test_auth,test_telemetry}.py; data/seed.json and data/official/manifest.json. Test review focused on the assertions behind configuration isolation, role signing/forgery, scoped repositories, migration/concurrency/durability and telemetry fallback; all 291 tests executed.

Applicable ancestor instructions: /Users/apple/Desktop/AGENTS.md and the user-supplied instructions. No additional AGENTS.md exists in the exact owning directories checked. No recursive source indexing/search was performed. No unfamiliar code was written, so no XERJ lookup or feedback was needed.

Branch main; HEAD/base `1bad43ccb3a2a70f9356a454a8e9a7cf6b784a73` (`first commit`), upstream origin/main, divergence 0/0 against local refs. No fetch. `git diff --stat` and `git diff HEAD --` were empty; the implementation is untracked, so those results alone do not establish its correctness. Reviewed the 25 public Phase 0 files as additions and recorded SHA256 values before documentation edits. Final comparison preserves every protected file, including prompts.md and historical phase-0 evidence.

Only docs/evidence/phase-1.md was created and docs/PHASE_HANDOFF.md updated. No application/test/config/lockfile changes, feature files, staging, commits, pushes, provider calls or deployment. Existing ignored .env was checked only for ignore status and mode 0600; its contents were not read. Probes and the fresh virtual environment used owned TemporaryDirectory paths and were removed.

Initial `git status --short --branch`, exit 0:

```text
## main...origin/main
?? .env.example
?? .gitignore
?? .python-version
?? data/
?? docs/
?? prompts.md
?? pyproject.toml
?? src/
?? tests/
?? uv.lock
```

Final grouped status is the same; expanded untracked inventory increases from 26 to 27 paths because docs/evidence/phase-1.md is new.

## Exact required gates

All commands ran from the repository root before writing the kickoff documents. No code changes followed, so their results remain applicable.

| Exact command | Exit | Actual result |
| --- | --- | --- |
| `git status --short --branch` | 0 | Branch/untracked status above |
| `uv sync --frozen --group dev` | 0 | Checked 26 packages in 4ms |
| `uv run --no-sync ruff check src tests` | 0 | All checks passed! |
| `uv run --no-sync ruff format --check src tests` | 0 | 15 files already formatted |
| `uv run --no-sync mypy --strict src` | 0 | Success: no issues found in 9 source files |
| `uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests --ignore=tests/integration` | 0 | 291 passed in 1.68s |
| `git diff --check` | 0 | No output; repeated after documentation edits |

Full pytest: **291 passed, 0 failed, 0 skipped, 0 deselected, no warnings**. These include real local SQLite, cryptographic and concurrency checks as well as unit fixtures; they are one suite, not separate additive totals. No scripts directory exists, so the exact Prompt 1.1 Ruff arguments apply. HTTP/browser/provider/container/remote CI checks are not applicable at this stage.

## P0 criterion verification

For each row the exact executable verification is the full pytest command above plus the stated strict/setup gates. Paths below refer to the unchanged files reviewed in this kickoff.

| Requirement / verdict | Implementation path:line and regression evidence | Actual result | Limitation |
| --- | --- | --- | --- |
| **P0-A PASS** — reproducible setup and config | pyproject.toml:1/:24/:27; uv.lock:1; .python-version:1; .env.example:1; src/unipulse/config.py:111/:156/:189/:231; tests/test_config.py:36/:52/:126/:133/:158/:291/:315 | Frozen sync, lint, format, strict types and all config cases PASS. Separate fresh frozen environment installed 26 packages; nine isolated imports created no application files. 44 example names, empty secret placeholders, 27 lock records and 171 HTTPS/SHA256 artifact records verified | Current Darwin arm64/Python 3.12 only; secret validation rejects weak values but cannot prove random generation |
| **P0-B PASS** — transactional WAL and deterministic seeds | src/unipulse/db.py:15/:161/:173/:181/:212; repositories.py:113/:186/:276/:368; seed.py:51/:55/:67; data/seed.json:1; data/official/manifest.json:1; tests/test_db.py:50/:85/:99/:116/:138/:157/:179/:226/:294/:470/:481; tests/test_seed.py:18/:33/:60/:75/:98/:160 | Real WAL/FK/busy/sync values verified; FTS5 query returned 1; integrity=ok. Rollback, schema rerun/unknown-version byte preservation, two reader snapshots with writer, competing versioned writers, SQL/model constraints, owner/role/cohort scope and 409 stale writes PASS. Seed inserts 5 then 0, personal initialization 3 then 0, preserves edits; separate process reads attendance/version and 5 events after restart | Four schema-v1 tables only; FTS5 capability verified without creating the future chunks index. Single persistent local filesystem/worker contract |
| **P0-C PASS** — signed server roles | src/unipulse/auth.py:59/:95/:128/:139/:173/:223; models.py:40/:253/:258/:271/:305; repositories.py:138/:157; tests/test_auth.py:69/:94/:111/:130/:197/:205/:218/:251/:265/:286/:311/:323/:339/:375/:416/:451/:481 | Real PyJWT HS256 and Argon2id student/CR/faculty round trips PASS. Issuer assigns role, UUID subject/jti and one-hour claims; verification requires signature/issuer/audience/all claims and exact active session. Forgery, wrong algorithm, client role/identity injection, cohort, expiry/revocation/deletion/session mismatch, wrong/disabled/role-specific passcodes rejected. Bearer/passcode repr/default serialization and errors redacted | Principal is a trusted internal value, not independent proof; future transports must use verify_token. No HTTP/CLI/SSO yet. Session expiry is stricter than JWT's 30-second tolerance |
| **P0-D PASS, local-only** — W3C telemetry and optional bridge | src/unipulse/telemetry.py:63/:80/:126/:203/:308/:427/:446/:464/:467/:491; models.py:208; repositories.py:422; tests/test_telemetry.py:127/:155/:191/:238/:257/:278/:311/:371/:383/:424/:468/:584/:613/:667/:717 | Nested/concurrent context cleanup, parent/child IDs, conflicts/malformed IDs, cancellation/BaseException, failing DB/logger, secret canaries, retention and four-worker bound PASS. Isolated subprocess proves sibling-free local capture. Fresh actual configured-sibling probe read 1 local span/input_tokens=2, bridge_available=False and one bridge_unavailable diagnostic | Native SDK UNVERIFIED; installed distribution/import spec absent. Sibling now has storage.py but no collector/declared adapter. Injected compatible bridge and discovery tests prove only the UniPulse adapter contract |
| **P0-E PASS** — strict/security/concurrency suite | pyproject.toml:38/:41/:45; tests/conftest.py:15/:26/:79; all five Phase 0 test modules | Ruff PASS, 15 formatted files, strict mypy 9 source files, 291 tests PASS; no required tests skipped. Fixtures remove application env names, use temp cwd and ephemeral in-memory secrets; network sockets denied, Unix event-loop sockets allowed | Local evidence only; no separate fabricated provider/UI/CI evidence |
| **P0-F PASS** — scope and handoff | docs/contracts.md:1; historical docs/evidence/phase-0.md:296; this evidence and docs/PHASE_HANDOFF.md:1; .gitignore:1 | Direct untracked-file review, final protected hash comparison, handoff <=120 lines, tracked/staged diff empty, supplemental untracked whitespace check PASS. No later-phase modules, routes, UI, workflows, weights or golden fixture added | Uncommitted/untracked baseline retained; Phase 1 final acceptance is pending its implementation prompts |

## Fresh local probes and metadata

Executed `uv run --no-sync python -` with a stdlib harness creating a TemporaryDirectory, explicitly initializing Database, querying its PRAGMAs and a temporary FTS5 virtual table, capturing Telemetry against the actual operator-default sibling path and reading through SpanRepository. Exit 0; actual results:

```json
{"pragmas":{"user_version":1,"journal_mode":"wal","foreign_keys":1,"busy_timeout":5000,"synchronous":1,"integrity_check":"ok"},"fts5_matches":1,"timezone":"Asia/Kolkata","local_span_rows":1,"input_tokens_readback":2,"bridge_available":false,"diagnostics":["bridge_unavailable"]}
{"temporary_probe_removed":true}
```

One safe stderr diagnostic: `UniPulse telemetry: bridge_unavailable`. No real operator database was opened. The suite's independently reproducible probe and durability commands are the full pytest command above, specifically tests/test_db.py::test_fts5_on_file_backed_wal_connection, tests/test_seed.py::test_restart_durability_in_another_process and tests/test_telemetry.py::test_absent_sibling_in_isolated_subprocess.

Sibling direct inventory now includes __init__.py, config.py, models.py, scrubber.py and **storage.py**, plus cache. Read only __init__.py/pyproject.toml and bounded storage/model public declarations. `storage.py` supplies Storage initialization/connection/close infrastructure, not a compatible collector or registered UniPulse bridge. **Historical claims that storage.py is absent are stale.** No installed traceguard distribution or import spec, public collector exports or declared unipulse.telemetry entry point were found. No sibling code was imported/executed/modified. Native capture/readback remains UNVERIFIED; no guessed integration was added.

A second `uv run --no-sync python -` harness selected a new temporary UV_PROJECT_ENVIRONMENT, removed inherited VIRTUAL_ENV and set UV_PYTHON_DOWNLOADS=never, then ran **`uv sync --frozen --group dev`**: exit 0, **26 packages installed in 90ms**. Its environment's `bin/python -I -B -c <explicit nine-module import assertions>` ran from the temp directory, exit 0:

```json
{"imported_modules":9,"import_side_effect_files":0,"traceguard_imported":false}
{"temporary_environment_removed":true}
```

Metadata harness (`uv run --no-sync python -`, exit 0) parsed lock/example files and checked credential patterns without printing matched values: 25 public Phase 0 files, 26 initial untracked paths, 44 C2 example names, 27 locked package records, 171 artifact hashes, 0 credential-pattern findings, .env mode 0600. This pattern scan supplements secret-field/test review; it is not a universal secret-detector claim. Lock artifact URLs use HTTPS without credentials/query/fragment and hashes match SHA256 syntax. No real .env values were read.

Final verification (`uv run --no-sync python -`, exit 0) compared SHA256 for all 25 protected original paths, checked every untracked path using `git diff --no-index --check -- /dev/null <path>`, counted handoff lines and inspected tracked/staged diffs: **25 protected files unchanged, 27 untracked paths, 0 whitespace findings, 92 handoff lines, 0 tracked/staged diff paths**. `git diff --check` and `git status --short --branch` also exited 0 after documentation edits.

Current versions, freshly queried: Darwin arm64; Python 3.12.13; SQLite 3.53.1; uv 0.12.4; Git 2.50.1 (Apple Git-155); unipulse 0.1.0; Pydantic 2.14.4; pydantic-settings 2.16.4; argon2-cffi 25.1.0; PyJWT 2.15.1; Ruff 0.17.6; mypy 2.4.1; pytest 9.2.0; pytest-asyncio 1.5.0; pytest-socket 0.8.1. Build remains Hatchling 1.33.0 with six pinned build constraints. Schema remains user_version=1; no transport/model/protocol implementation version was introduced.

## Interfaces carried into Prompt 1.2

No exported signature changed. Settings/strict numeric aliases/Principal and sanitized errors retain their contracts. Database.initialize/connect/transaction retain explicit lifetime/atomicity. SessionRepository, AttendanceRepository, EventRepository and SpanRepository retain the exact interfaces in docs/contracts.md and the compact handoff. AttendanceValues has strict counts 0–100000, attended<=held and finite Decimal target 1.0–99.9 with <=3 places; it is storage validation, not a calculator. Auth services remain issue_student_token, server-only-role issue_staff_token, verify_token and revoke_token; TokenResponse.to_payload is the explicit bearer-disclosure boundary. Telemetry retains sync start_span, async astart_span, typed trace_call, resolve_parent and record_usage.

Prompt 1.2 must introduce its own AttendanceInput/AttendanceResult and pure calculation/scenario APIs, retain C4's exact recovery denominator `(1-target)` with rational/decimal boundary arithmetic, and create the shared golden fixture then. None of those files/APIs was created during this kickoff.

## PASS / FAIL Gate Summary

- Phase: 1, Prompt 1.1 only; phase implementation IN PROGRESS.
- Prerequisite audit: PASS.
- Requirements: P0-A/P0-B/P0-C/P0-D/P0-E/P0-F PASS with current evidence above; P1 exit criteria pending.
- Lint/types: PASS; unit/local integration/security/concurrency: 291 passed in one suite; UI: NOT APPLICABLE.
- Required checks not executed: none.
- Optional live capabilities: local telemetry VERIFIED; native TraceGuard UNVERIFIED (no compatible installed adapter); providers/Telegram DISABLED by default and unverified.
- Gaps and completed repairs: no required prerequisite gaps reproduced; 0 code repairs; corrected stale sibling inventory in current documentation.
- Handoff: docs/PHASE_HANDOFF.md, <=120 lines.
- Gate: PASS for Prompt 1.1 prerequisites only.
- Next: Prompt 1.2 in this chat, only when requested. Stop; no commit.

## Prompt 1.5 — demonstrated gaps and targeted completion plan (executed)

Date: 2026-12-06 (Asia/Kolkata). Baseline exact frozen sync: 29 packages checked in11ms; Ruff check PASS, 21 formatted files, strict mypy12 source files PASS, full socket-denied suite **499 passed in2.16s**; diff/status exit0. A green prior suite did not prove all P1 requirements.

Fresh `uv run --no-sync python -` probes reproduced these defects without touching an operator database:

1. P1-B/P1-C: Asia/Kolkata's historical 1945 fold breaks wall-time comparisons. A valid UTC interval 1945-10-14T17:15Z–18:00Z (45min) expands with DomainError because its IST wall end23:30/fold1 precedes wall start23:45/fold0. Two disjoint UTC records16:30–16:50Z and17:40–18:00Z produce **1 false conflict**. Replace interval validation, window duration/intersection, sorting and overlap decisions with UTC-instant comparisons while retaining IST output/campus recurrence dates.
2. P1-B: finite daily recurrence crossing the 1942-09-01 IST clock gap emits **1 nonexistent local occurrence**. Reject nonexistent local recurrence times rather than silently inventing a shifted class; test explicit fold instants and gap rejection.
3. P1-B/P1-E: ScheduleWindow accepts both numeric0/3600 and strings'0'/'3600' as epoch timestamps, despite its explicit datetime contract. Require aware datetime objects or ISO datetime strings for business timestamps, rejecting numeric/bool/date inputs and naive/imaginary local values.
4. P1-A/P1-E: AttendanceResult accepts calculation_version=True and returns1 through literal equality coercion. Add strict integer validation for the fixed version and negative cases for bool/float/string versions. Preserve the formula and every shared golden value.
5. P1-D/P1-F: export_ics([]) returns the acknowledged88-byte zero-component VCALENDAR, contrary to RFC5545 section3.6. Replace the exception with a minimal RFC3.6.4 VFREEBUSY container containing only deterministic UID and injected UTC DTSTAMP, **zero VEVENTs, no FREEBUSY periods, attendee, organizer or availability assertion**. Document the exact empty-component allowlist and independently parse it; no dummy event or arbitrary user property is added. This closes the previous convention instead of treating parser acceptance as RFC validity.

Additional probes within the same timestamp/precision audit: an explicit recurrence time fold=1 is accepted then silently becomes fold=0 after JSON storage; reject that unrepresentable selector and document canonical earlier-fold recurrence. export_ics([],0) raises AttributeError instead of a sanitized validation error, and a nonexistent IST generation clock is accepted; enforce a real aware datetime clock with the same local-time validation. Year0009 UTC persistence already emits the correct27-character value and needs no repair.

Execution plan: repair only models.py/schedule.py/calendar_export.py and their existing tests for these reproduced defects; independently recompute all21 golden records and compare the fixture with production output; compare conflict pairs with a UTC inequality oracle; parse real export bytes and verify authorization/field/folding boundaries; then run targeted tests and every exact full gate. Refresh current contracts, append P1-A–P1-F path/command/result/limitation evidence and actual counts, and compact the handoff to <=120 lines. No RAG, API, frontend, future tables, provider calls or commit.

## Final Phase 1 audit — P1-A through P1-F

**Phase 1 PASS / COMPLETE. Prompt 1.5 PASS.** Date: 2026-12-06 (Asia/Kolkata). Every reproduced gap above is repaired and verified. Next: **fresh chat Prompt 2.1**, only when requested. No Phase 2 work, staging, commit, push or deployment.

### Scope, prerequisite review and completed repairs

Read prompts.md C3/C4/C10 and P1-A–P1-F, actual attendance/schedule/calendar code, owning models/repository/seed code/data, shared JSON and Phase 1/prior foundation tests. The earlier kickoff/handoff PASS labels were not substituted for current gates. Applicable ancestor instructions and scoped instructions were rechecked; no recursive source indexing or unrelated repository scan was performed. Existing code was familiar from the scoped implementation reviews, so no additional XERJ index/server/lookup was needed.

All five planned defect groups and additional clock/fold serialization cases are closed:
1. AttendanceResult now rejects bool/float/string/Decimal calculation versions rather than coercing them to1; the supported value remains strict integer1.
2. AwareTimestamp rejects epoch numbers/numeric strings/bools/dates/naive/imaginary values. The calendar clock similarly rejects invalid types and nonexistent local times with sanitized errors.
3. Window order/duration/intersections, occurrence/conflict validation, sorting and overlaps compare UTC instants. The45-minute 1945 IST fold interval now expands; disjoint fold intervals produce0 conflicts; the true fold overlap is exactly15 minutes.
4. Nonexistent recurrence local times fail validation without an invented shift or cancellation. Explicit exclusions still work. Ambiguous recurrence uses earlier fold0; explicit time.fold1 is rejected instead of being lost in JSON storage.
5. Empty ICS now contains one standards-defined minimal VFREEBUSY with UID/DTSTAMP, zero VEVENTs and no FREEBUSY periods/availability assertion. Its197 bytes replace the former88-byte invalid empty wrapper. Invalid clocks and historical fold exports are covered.

Only models.py, schedule.py, calendar_export.py and their three Phase 1 test files changed, plus this evidence, contracts and handoff. **No attendance formula, golden fixture, repository/seed/data, DB schema, dependency/lock, configuration/auth/telemetry or prompt edits.** One original invalid-UTC-window test now asserts both constructor rejection and service revalidation of an unsafe model, preserving its sanitized-error assertion. All original499 tests remain;48 new tests add26 attendance (including21 oracle goldens),17 schedule and5 calendar. No assertions were weakened or expected golden values changed.

### P1 requirement map

For every row, the exact test command is **uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests --ignore=tests/integration**, exit0,547 passed in2.26s. Additional exact commands/results are listed below; named node IDs make the focused assertions reproducible.

| ID / verdict | Current implementation path:line / tests | Actual result | Limitation |
| --- | --- | --- | --- |
| **P1-A PASS** exact attendance/recovery/margin | src/unipulse/attendance.py:13/:42; models.py:62/:80/:98/:109/:115; tests/fixtures/attendance.json:1; tests/test_attendance.py:49/:113/:139/:341/:352 | Fraction formula uses denominator1-target; strict finite inputs/three-place targets/count guards;21 expected/oracle/actual full records match. Recovery minimality/safe-absence maximality verified.0/0 null/zero convention, min1.0/max99.9, float-ceil drift and display-only rounding covered |75% is configured math, not official policy; mathematical output counts may exceed input cap. Scenario totals remain capped100000 |
| **P1-B PASS** IST intervals/bounded recurrence | models.py:163/:185/:260/:325/:340/:368; schedule.py:24/:49; tests/test_schedule.py:205/:430/:641/:648/:681/:699/:758/:766/:784 | Explicit aware inputs, UTC storage/instant comparisons, IST dates, leap/overnight/exclusive ends, inclusive finite until/exclusions pass.366-day and1000 limits reject overflow. Historical fold/gap/selector regressions pass | No unbounded RRULE or invented DST rescheduling. Nonexistent local times are rejected; ambiguous recurrence chooses earlier fold |
| **P1-C PASS** complete deterministic scoped pairs | schedule.py:129; models.py:412; tests/test_schedule.py:85/:103/:257/:660/:669/:707 | All ten unordered kind combinations, every defined type/severity, no self/duplicate/holiday-holiday/cross-cohort pairs; stable IDs/order and provenance/source alignment pass. Independent UTC oracle compares all pairs of25 unique occurrences plus duplicate input | Pure function consumes already-authorized occurrence lists; actual JWT/session and source authorization belong at their documented boundaries. No latency/SLO claim for maximum pair density |
| **P1-D PASS** valid secure ICS | calendar_export.py:12/:53; tests/test_calendar.py:98/:114/:129/:153/:194/:210/:336/:356/:395/:401 | Exact UTC timestamps, exclusive DATE ends, stable UID, literal escaped TEXT, Unicode75-octet folding, duplicate/overflow/error guards and injection containment pass.197-byte empty object has required component, no invented VEVENT. Real1784-byte six-event export independently parsed with all UID/time/date values equal | Clock microseconds normalize to seconds; timed occurrence fractions are rejected at export. No HTTP/client/HTML rendering or external source integration claim |
| **P1-E PASS** goldens/boundaries/properties/prior gates | pyproject.toml strict/test settings; all eight test modules + conftest; independent readbacks below | All required gates exit0;547 passed,0 failed/skipped/deselected/warnings. Previous tests retained;255 targeted domain cases pass.3968 base +3168 scenario integer-oracle combinations remain covered within parameter tests; no inflated case counts | Unit/security/local integration evidence is one suite total. Provider, browser, container and remote CI gates are not applicable to Phase 1 |
| **P1-F PASS** exact interfaces/evidence/handoff | docs/contracts.md final audit; this evidence; docs/PHASE_HANDOFF.md; complete public-path/hash/whitespace inventory | Service signatures and calculation/schema/UID/ICS versions retained, repaired timestamp/empty semantics documented, <=120-line compact handoff points to fresh Prompt2.1. Scope and secret checks pass | Canonical document tables/resolver binding awaits Phase2; default source-backed schedules fail closed. Native TraceGuard unavailable; local tracing verified |

### Exact final full gates and test counts

All commands ran from the repository root after the source repairs. Subsequent edits are documentation only.

| Exact command | Exit | Actual final result |
| --- | --- | --- |
| `uv sync --frozen --group dev` |0|Checked29 packages in13ms|
| `uv run --no-sync ruff check src tests` |0|All checks passed!|
| `uv run --no-sync ruff format --check src tests` |0|21 files already formatted|
| `uv run --no-sync mypy --strict src` |0|Success: no issues found in12 source files|
| `uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests --ignore=tests/integration` |0|547 passed in2.26s|
| `git diff --check` |0|No output; repeated after docs; untracked files checked separately|
| `git status --short` |0|Intended untracked files/groups only, as listed below|

Targeted closure command: **uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests/test_attendance.py tests/test_schedule.py tests/test_calendar.py**, exit0, **255 passed in0.84s**. An intermediate run had222 passing and one pre-existing fixture failure because strict construction now rejected its invalid window before reaching the service; it was strengthened to test both boundaries, then all targeted/full gates passed. No required checks skipped.

Collect-only verification independently reported:

| Test module | Collected and passed |
| --- | ---: |
| test_attendance.py |130|
| test_auth.py |77|
| test_calendar.py |43|
| test_config.py |100|
| test_db.py |50|
| test_schedule.py |82|
| test_seed.py |10|
| test_telemetry.py |55|
| **Total** |**547**|

### Independent golden expected/oracle/actual values

Executed **uv run --no-sync python -** with a separate integer-inequality binary-search oracle and50-digit Decimal/ROUND_HALF_UP display arithmetic. It reads the shared file from disk and compares every output field against both unchanged expected JSON and production calculation/scenario output. It never calls the production division formula for its expected thresholds. R/A/M means recovery/safe absences/margin; None means JSON null. All records retain target_pct and strict calculation_version1.

| Golden input / scenario | Target | Current / status | Expected (R,A,M) | Oracle (R,A,M) | Actual (R,A,M) |
| --- | --- | --- | --- | --- | --- |
| 0/0 (no_classes) | 75.0 | None / no_classes | (0, 0, 0) | (0, 0, 0) | (0, 0, 0) |
| 40/30 (exact_75) | 75.0 | 75.0 / met | (0, 0, 0) | (0, 0, 0) | (0, 0, 0) |
| 40/29 (below_75) | 75.0 | 72.5 / below | (4, 0, -1) | (4, 0, -1) | (4, 0, -1) |
| 40/32 (above_75) | 75.0 | 80.0 / met | (0, 2, 2) | (0, 2, 2) | (0, 2, 2) |
| 10/0 (zero_attended) | 75.0 | 0.0 / below | (30, 0, -8) | (30, 0, -8) | (30, 0, -8) |
| 1/0 (high_target_recovery) | 99.9 | 0.0 / below | (999, 0, -1) | (999, 0, -1) | (999, 0, -1) |
| 100/1 (minimum_target_met) | 1.0 | 1.0 / met | (0, 0, 0) | (0, 0, 0) | (0, 0, 0) |
| 1/0 (minimum_target_below) | 1.0 | 0.0 / below | (1, 0, -1) | (1, 0, -1) | (1, 0, -1) |
| 1000/999 (maximum_target_met) | 99.9 | 99.9 / met | (0, 0, 0) | (0, 0, 0) | (0, 0, 0) |
| 3/1 (three_decimal_met) | 33.333 | 33.33 / met | (0, 0, 0) | (0, 0, 0) | (0, 0, 0) |
| 3/1 (three_decimal_below) | 33.334 | 33.33 / below | (1, 0, -1) | (1, 0, -1) | (1, 0, -1) |
| 18/0 (float_recovery_drift) | 28.0 | 0.0 / below | (7, 0, -6) | (7, 0, -6) | (7, 0, -6) |
| 25/7 (float_margin_drift) | 28.0 | 28.0 / met | (0, 0, 0) | (0, 0, 0) | (0, 0, 0) |
| 24/7 (float_absence_drift) | 28.0 | 29.17 / met | (0, 1, 0) | (0, 1, 0) | (0, 1, 0) |
| 100000/74999 (rounded_display_below) | 75.0 | 75.0 / below | (4, 0, -1) | (4, 0, -1) | (4, 0, -1) |
| 100000/0 (maximum_recovery) | 99.9 | 0.0 / below | (99900000, 0, -99900) | (99900000, 0, -99900) | (99900000, 0, -99900) |
| 40/29 +4/0 (recovery_scenario) | 75.0 | 75.0 / met | (0, 0, 0) | (0, 0, 0) | (0, 0, 0) |
| 40/30 +2/2 (mixed_future) | 75.0 | 72.73 / below | (4, 0, -1) | (4, 0, -1) | (4, 0, -1) |
| 0/0 +1/1 (future_from_zero) | 75.0 | 50.0 / below | (2, 0, -1) | (2, 0, -1) | (2, 0, -1) |
| 40/32 +0/2 (safe_missed_scenario) | 75.0 | 76.19 / met | (0, 0, 0) | (0, 0, 0) | (0, 0, 0) |
| 40/32 +0/3 (excess_missed_scenario) | 75.0 | 74.42 / below | (1, 0, -1) | (1, 0, -1) | (1, 0, -1) |

Verified 21 full golden records; fixture expectations and production output equal the independent integer/Decimal oracle.

The durable regression tests independently recompute the same21 fixture expectations in test_golden_fixture_independent_integer_decimal_oracle. The original fixture SHA256 is unchanged. No institutional attendance/date policy is inferred.

### Real local identity/storage/ICS/telemetry readback

A disposable **uv run --no-sync python -** harness removed application env names in its own process, generated ephemeral signing/passcode secrets in memory, used real Argon2id/PyJWT signing plus active SQLite sessions for all three roles, and called the actual repositories/seed/engines/exporter. No crypto check was mocked. A faculty-only record was created via the verified faculty Principal and excluded from the student's query/export. The synthetic five-event seed and three personal courses remained unchanged by expansion/conflict/export.

An independent icalendar parser compared every exported UID, UTC timed boundary, all-day date and injected DTSTAMP against the actual occurrences. Physical lines were measured, not estimated. Actual output:

    {
      "verified_signed_roles": [
        "student",
        "cr",
        "faculty"
      ],
      "seed_inserted": 5,
      "seed_rerun_inserted": 0,
      "personal_courses": 3,
      "student_visible_events": 5,
      "expanded_occurrences": 6,
      "conflict_types": [
        "class_overlap",
        "exam_lab",
        "holiday_overlap"
      ],
      "parsed_events": 6,
      "parsed_unique_uids": 6,
      "ics_bytes": 1784,
      "max_physical_line_octets": 75,
      "empty_ics_bytes": 197,
      "empty_components": [
        "VFREEBUSY"
      ],
      "empty_events": 0,
      "attendance_unchanged": true,
      "pragmas": {
        "user_version": 1,
        "journal_mode": "wal",
        "foreign_keys": 1,
        "busy_timeout": 5000,
        "synchronous": 1,
        "integrity_check": "ok"
      },
      "fts5_matches": 1,
      "local_spans": 1,
      "native_bridge_available": false,
      "telemetry_diagnostics": [
        "bridge_unavailable"
      ],
      "traceguard_import_spec": false
    }

After context exit the harness reported temporary_probe_removed=true. Every SQLite connection was owned/closed by its API. No operator DB or real credential was read or modified, and no secret value/token/hash was printed. Source ACL resolver tests use explicit metadata doubles with real transactions, separately from this actual signed-role/local integration proof. They do not imply that future canonical document tables exist.

A separate fresh runtime-only harness selected an owned temporary UV_PROJECT_ENVIRONMENT, removed inherited VIRTUAL_ENV, set UV_PYTHON_DOWNLOADS=never and ran **uv sync --frozen --no-dev**. Exit0; **13 packages installed in29ms**. Its bin/python -I -B process outside repository cwd imported all12 current modules, confirmed icalendar absent, exported the197-byte empty ICS and created0 application files. It reported temporary_environment_removed=true. This proves the production serializer does not depend on its development parser; no wheel/container/other-OS claim is made.

### Versions, metadata, remaining limits and final hygiene

Fresh versions: Darwin arm64, Python3.12.13, SQLite3.53.1, uv0.12.4, Git2.50.1 (Apple Git-155), unipulse0.1.0; Pydantic2.14.4, pydantic-settings2.16.4, argon2-cffi25.1.0, PyJWT2.15.1; dev Ruff0.17.6, mypy2.4.1, pytest9.2.0, pytest-asyncio1.5.0, pytest-socket0.8.1, icalendar7.3.2/python-dateutil4.0.0/tzdata2026.6. Existing Hatchling1.33.0/build constraints and lock graph are unchanged:30 package records,177 SHA256/HTTPS artifact metadata records checked syntactically, no credential-bearing artifact URL.

Configuration metadata: all44 C2 example names present, secret placeholders empty; existing .env ignored/mode0600, values unread. Credential-pattern scan over all35 public paths found0 matches; no source Any/type-ignore/TODO/debug print matches. These are supplemental checks, not a universal credential-detector claim. Official manifest remains exactly[] and all seed provenance/visible synthetic labels are unchanged. Metadata probes and parsers use no providers or model weights.

Branch main, HEAD/base1bad43ccb3a2a70f9356a454a8e9a7cf6b784a73, origin/main divergence0/0 against existing local refs, no fetch. All implementation remains untracked:34 paths plus tracked README. Tracked/staged diffs are empty, so each public addition was inspected directly rather than inferred from an empty tracked diff. Final SHA256 comparison preserves26 of35 original paths; exactly the six repaired owning files plus three authorized docs changed. No new public file or later-phase scaffold was added. Handoff line count/status/whitespace are checked after final documentation updates.

Required Phase1 gaps remaining: **none**. Remaining boundaries are explicit: whole-second timed ICS inputs; source resolver/canonical document binding awaits Phase2 and fails closed by default; native TraceGuard unavailable in this environment with safe local fallback; HTTP/UI/provider/browser/container/remote CI and other OSes unverified/not applicable. No public-launch or perpetual-free-hosting claim.

### PASS / FAIL Gate Summary

```text
Phase: 1 — COMPLETE
Prerequisite audit: PASS
Requirements: PASS — P1-A, P1-B, P1-C, P1-D, P1-E, P1-F; evidence above
Lint / types / unit / integration / security / UI: Ruff+mypy PASS; 547 combined tests passed; UI NOT APPLICABLE
Required checks not executed: none
Optional live capabilities: local telemetry VERIFIED; native TraceGuard UNVERIFIED/unavailable; cloud/Telegram/providers DISABLED by default
Gaps and completed repairs: strict version/timestamps/clocks; UTC fold/gap handling; recurrence storage; valid empty ICS; 48 tests added; formulas/fixtures unchanged
Handoff: docs/PHASE_HANDOFF.md — 98 lines
Gate: PASS
Next: fresh chat Prompt 2.1 only when requested. Stop; no commit.
```
