# Phase 4 evidence

## Prompt 4.1 — prior-phase audit

Date: **2026-12-06 (Asia/Kolkata)**. **Prerequisite gate: PASS. Next: Prompt 4.2 only.** Phase 4 implementation is pending. This audit creates this file and updates `docs/PHASE_HANDOFF.md`; no frontend or prerequisite source repair was needed.

Read `prompts.md` C3/C4/C6–C10 and P3-A–P3-F, current handoff, final Phase 3 evidence/contracts, exported OpenAPI, actual REST routes/models/auth/errors/dependencies, MCP/Telegram/ingress/citation implementations and their named tests, and shared attendance fixtures. Context reads stayed within these direct dependencies. Previous evidence was treated as a claim and the required gates were rerun.

Baseline: `main`, HEAD and local `origin/main` **1bad43ccb3a2a70f9356a454a8e9a7cf6b784a73**, divergence **0/0**, no fetch. Existing twelve untracked roots contain the implementation; only README is tracked. A SHA256 inventory of **78 public files** supplements Git scope checks. Private environment/runtime/model files were excluded. No staging, commit, push, deployment, webhook registration or live message.

### Exact prerequisite verification

Every successful command below exited 0. Test selections overlap; counts must not be added together. The ordinary suite's one deselected loopback case ran separately. No skips/xfails or omitted applicable gates.

| Command | Fresh actual result |
| --- | --- |
| `git status --short --branch` | `main...origin/main`; existing twelve untracked roots retained |
| `uv sync --frozen --group dev` | **Checked 92 packages in 21ms**; lock/dependencies unchanged |
| `uv run --no-sync ruff check src tests scripts` | **All checks passed!** |
| `uv run --no-sync ruff format --check src tests scripts` | **55 files already formatted** |
| `uv run --no-sync mypy --strict src scripts` | **Success: no issues found in 32 source files** |
| `uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests --ignore=tests/integration` | **1335 passed, 1 deselected in 51.55s** |
| `uv run --no-sync pytest --disable-socket --allow-unix-socket --allow-hosts=127.0.0.1,localhost -q tests/test_mcp.py -m loopback` | **1 passed, 83 deselected in 0.60s**; official legacy SDK against real owned Uvicorn TCP |
| `uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests/integration/test_local_embeddings.py` | **2 passed in 2.41s**; real cached CPU weights, PDF/CLI/SQLite |
| `uv run --no-sync python scripts/export_openapi.py --check` | Exact bytes/runtime parity PASS; hash below |
| `uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests/test_citations.py -k noUncitedPolicyClaim` | **52 passed, 8 deselected in 0.06s**; other eight included in full suite |
| `node --version` | **v24.19.0** |
| `pnpm --version` | **11.24.0** |
| `git diff --check` | Clean; direct public-file hash and changed-document whitespace checks also PASS |

Initial sandboxed uv commands could not open the existing `/Users/apple/.cache/uv/sdists-v9/.git`. Approved cache access allowed the exact commands above to pass; no alternate dependency resolution or package manager was used. An initial sandboxed `pnpm view react version engines --json` failed with `ERR_PNPM_META_FETCH_FAIL`; approved read-only registry queries below succeeded. These were environment-access failures, not suppressed application failures.

`web/package.json` and the `web` directory are absent. Conditional frontend frozen-install/lint/typecheck/test/build gates are **NOT APPLICABLE** for this kickoff; no web scaffold, installation or browser/build claim was made.

Current environment: Python **3.12.13**, Darwin arm64, SQLite **3.53.1**, uv **0.12.4**, Ruff **0.17.6**, mypy **2.4.1**, pytest **9.2.0**; FastAPI **0.165.2**, Starlette **1.10.0**, Uvicorn **0.55.0**, mcp/mcp-types **2.3.0**, jsonschema **4.26.0**. Schema **6** retained; no migration or lock change.

### P3 prerequisite matrix

The full ordinary command above executes the named cases below; loopback and embeddings use their separate exact ledger commands.

| Requirement | Actual implementation and executed evidence | Verdict and boundary |
| --- | --- | --- |
| **P3-A** typed REST/OpenAPI and roles | `src/unipulse/api/routes.py:89`, `:128`, `:172`, `:216`, `:303`; `src/unipulse/models.py:593`; `src/unipulse/auth.py:194`, `:205`, `:239`; `tests/test_api.py:133`, `:232`, `:264`, `:344`, `:422`, `:479`, `:941` | PASS: real signed student/CR/faculty login→me→logout/revoked401; signature/expiry attacks; owner persistence/isolation/stale409; student mutation403; closed DTO422; cohort-hidden PDF/page404 and chat abstention; real authorized PDF bytes and independently parsed ICS. Ordinary API fixtures use fixed embeddings; separate integration uses real weights. |
| **P3-B** ingress/rate limits | `src/unipulse/api/app.py:53`; `src/unipulse/api/middleware.py:385`; `src/unipulse/api/rate_limit.py`; `tests/test_security.py:109`, `:127`, `:155`, `:225`, `:320`, `:473`; `tests/test_rate_limit.py:42`, `:91` | PASS: 401/403/409/422/429/error shape/Retry-After, simultaneous persisted buckets, exact60s expiry/concurrency, token-churn/proxy defenses, Host/Origin/CORS, streamed cap and secret canaries. No deployed proxy claim. |
| **P3-C** both MCP profiles | `src/unipulse/api/mcp.py:171`, `:287`, `:504`; `tests/test_mcp.py:127`, `:134`, `:435`, `:470`, `:569`, `:753`, `:859`; pinned legacy/modern fixtures | PASS: legacy **2025-11-25** and stateless modern **2026-07-28**, exact routing/metadata/error/output-schema checks and shared ACL/citation services. Official SDK2.3.0 explicitly runs legacy initialize→initialized→list→call over TCP. Modern pinned-schema ASGI conformance passes; modern official-client TCP interoperability remains unclaimed. |
| **P3-D** secure durable Telegram | `src/unipulse/auth.py:67`; `src/unipulse/api/telegram.py:333`, `:365`, `:735`, `:856`; `tests/test_telegram.py:157`, `:185`, `:268`, `:352`, `:445`, `:874`, `:916` | PASS: wrong/missing/repeated secret403 before body/queue, disabled503, durable acceptance/dedup/restart/retries, student-only scope, ACL-generation-fenced send attempts and migration rollback. Real SQLite/dispatcher; outgoing Telegram HTTP is mocked. At-least-once attempts can duplicate an ambiguous send; no live delivery/registration claim. |
| **P3-E** shared services/citations/traces | `src/unipulse/api/dependencies.py:57`, `:276`; `src/unipulse/rag/citations.py:65`; `tests/test_api.py:310`, `:508`, `:551`, `:596`; `tests/test_mcp.py:569`, `:601`; `tests/test_telegram.py:541`, `:970`; `tests/test_citations.py`; real embedding integration | PASS: exact math, scoped cache/source invalidation, generated-output rejection/extractive fallback/abstention, W3C ancestry and no-work provider spies. L1 checks sentence coverage and retrieved membership, not semantic truth. |
| **P3-F** security and evidence | `tests/test_auth.py`, `tests/test_security.py`, `tests/test_api.py:740`, current exact verification ledger and handoff | PASS: full current gates and deterministic OpenAPI, no required checks missing; direct scope proof covers untracked files. No frontend or production-release verdict. |

### Verified frontend boundary for Prompt 4.2

OpenAPI **3.1.0**, **20 paths / 22 operations / 109 component schemas / 338104 bytes**, SHA256 **39b0e00b17a555d8379418b975c239c02fdf76e176be92e3b48d85533c9d3d2d**. The runtime/export parity test confirms twenty REST operations/eighteen paths plus MCP and Telegram. `docs/contracts.md` final Phase 3 section remains authoritative with this unchanged artifact.

- Login routes accept `{branch,semester}` or staff `{passcode,branch,semester}`, with **CSE_AIML/3** as the initial issued cohort. They return `{access_token,token_type,expires_in,principal}`; public principal has exactly `{subject,role,branch,semester,expires_at}`. Roles are selected and verified by the server; active-session lookup supplements HS256 claim verification. Authenticated `/capabilities` exposes enabled staff logins; it is not a public pre-login endpoint. Wrong staff passcode401, disabled role503, logout empty204 then401. A guest session establishes neither enrollment nor recoverable university identity. C3 requires future browser sessionStorage and expiry/logout clearing.
- Attendance list is an array of `{course_id,classes_held,classes_attended,min_required_pct,version,calculation}`. No course display-name/catalog DTO is exposed by that route. PUT uses those counts/target plus `expected_version`; **0 creates**, stale409, owner supplied by bearer. Calculation has `{current_pct,target_pct,status,recovery_classes,safe_absences,margin_classes,calculation_version}`; `current_pct` is nullable and version is1. `/attendance/calculate` accepts base counts/target only: future scenarios must add attended/missed counts to the proper totals before calling it. There is no scenario-specific REST route or implicit save.
- Schedule/conflicts/ICS use `from`/exclusive `to` dates and optional kind with shared bounded IST semantics. GET schedule supplies actual visible occurrences; no GET event-detail route exists. POST/PATCH/DELETE mutate events under verified CR/faculty gates, with faculty-only visibility edits and optimistic versions. No implicit staff visibility hierarchy. Source ACLs are checked again after changes.
- Authorized source page returns exactly `{doc_id,page,document_version,title,text,provenance,source_url,pdf_endpoint}`; physical page is1-based. Fetch `pdf_endpoint` with bearer for PDF bytes; hidden/other-cohort sources404. ICS returns `text/calendar; charset=utf-8`, attachment `unipulse.ics`; tests parse actual downloaded bytes. All authenticated/file responses remain `private, no-store`; no permanent public file URL.
- Chat accepts only `{question}` (trimmed1–500 code points) and returns `{text,citations,mode,provider,model,cache_hit,corpus_generation,degraded_reason,trace_id}`. Preserve literal citation tags and use authorized page/file endpoints. Shared checker rejects uncited, malformed, unretrieved, wrong-page and partial-abstention candidates; exact whole-answer abstention remains `Not specified in indexed circulars.`. Wrong-but-cited claims illustrate its semantic limit.
- REST error is `{error:{code,message,trace_id}}`; 401 includes Bearer challenge, 403 denotes role/origin denial, hidden404, stale409, invalid-schema422 and throttle429 with integer `Retry-After`. Malformed400, oversized413, media415 and configured-service503 also pass. CORS exposes `Retry-After`, `traceparent`, `Content-Disposition`; no second auth system or caller-selected owner/role/filter/provider.

### Shared attendance expected/actual verification

Additional read-only `uv run --no-sync python -` probe loaded `tests/fixtures/attendance.json`, validated every input with `AttendanceInput`/`AttendanceScenarioInput`, called the actual two calculator functions and compared the **entire** serialized output to each expected object. **16 base + 5 scenario = 21 matched**. Independent `Fraction` inequalities checked recovery meets target and one fewer recovery class fails, plus safe-absence maximality when the current target is met. No fixture/formula changes.

| Case | Expected recovery / safe absences / margin | Actual |
| --- | --- | --- |
| no_classes | 0 / 0 / 0 | 0 / 0 / 0 |
| exact_75 | 0 / 0 / 0 | 0 / 0 / 0 |
| below_75 | 4 / 0 / -1 | 4 / 0 / -1 |
| above_75 | 0 / 2 / 2 | 0 / 2 / 2 |
| zero_attended | 30 / 0 / -8 | 30 / 0 / -8 |
| high_target_recovery | 999 / 0 / -1 | 999 / 0 / -1 |
| minimum_target_met | 0 / 0 / 0 | 0 / 0 / 0 |
| minimum_target_below | 1 / 0 / -1 | 1 / 0 / -1 |
| maximum_target_met | 0 / 0 / 0 | 0 / 0 / 0 |
| three_decimal_met | 0 / 0 / 0 | 0 / 0 / 0 |
| three_decimal_below | 1 / 0 / -1 | 1 / 0 / -1 |
| float_recovery_drift | 7 / 0 / -6 | 7 / 0 / -6 |
| float_margin_drift | 0 / 0 / 0 | 0 / 0 / 0 |
| float_absence_drift | 0 / 1 / 0 | 0 / 1 / 0 |
| rounded_display_below | 4 / 0 / -1 | 4 / 0 / -1 |
| maximum_recovery | 99900000 / 0 / -99900 | 99900000 / 0 / -99900 |
| recovery_scenario | 0 / 0 / 0 | 0 / 0 / 0 |
| mixed_future | 4 / 0 / -1 | 4 / 0 / -1 |
| future_from_zero | 2 / 0 / -1 | 2 / 0 / -1 |
| safe_missed_scenario | 0 / 0 / 0 | 0 / 0 / 0 |
| excess_missed_scenario | 1 / 0 / -1 | 1 / 0 / -1 |

### Exact selected frontend versions and compatibility

Read current primary documentation and registry metadata on **2026-12-06**. These are selected versions for the next prompt, **not installed/built frontend dependencies**. Retain the installed supported LTS runtime and pnpm; no package manager replacement.

| Component | Exact selection | Verified compatibility |
| --- | --- | --- |
| Node.js | **24.19.0** | Node24 is Maintenance LTS, supported through2028-04-30 per [official release schedule](https://raw.githubusercontent.com/nodejs/Release/main/schedule.json). This is the installed patch, not a claim of newest patch. |
| pnpm | **11.24.0** | Exact registry engines `node >=22.13`; Node24 supported by [pnpm compatibility table](https://pnpm.io/installation#compatibility). |
| React / react-dom | **19.3.1 / 19.3.1** | Registry latest; react-dom peer `react ^19.3.1`; [React versions](https://react.dev/versions) documents current19.3 series. React engines `node >=0.10.0`. |
| Vite | **8.4.1** | Registry latest, engines `^20.19.0 || >=22.12.0`; Node24.19.0 satisfies it. [Vite guide](https://vite.dev/guide/) confirms runtime minimums. |
| @vitejs/plugin-react | **6.3.1** | Registry latest; same Node engines; required Vite peer `^8.0.0` matches8.4.1. OXC/Babel/compiler peers are explicitly optional. |
| tailwindcss / @tailwindcss/vite | **4.3.5 / 4.3.5** | Both registry latest within required v4; plugin peer `vite ^5.2.0 || ^6 || ^7 || ^8` matches8.4.1; its Tailwind/node/oxide dependencies align exactly4.3.5. [Official Vite setup](https://tailwindcss.com/docs/installation/using-vite) uses the Vite plugin and CSS `@import "tailwindcss"`. |

Exact successful read-only registry commands:

```sh
pnpm view react version engines --json
pnpm view react-dom version peerDependencies --json
pnpm view vite version engines --json
pnpm view @vitejs/plugin-react version engines peerDependencies --json
pnpm view tailwindcss dist-tags --json
pnpm view @tailwindcss/vite dist-tags --json
pnpm view @tailwindcss/vite@4.3.5 version engines peerDependencies dependencies --json
pnpm view tailwindcss@4.3.5 version engines --json
pnpm view @vitejs/plugin-react@6.3.1 peerDependenciesMeta dependencies --json
pnpm view pnpm@11.24.0 engines --json
pnpm view vite@8.4.1 peerDependencies peerDependenciesMeta --json
```

Registry endpoints are [React](https://registry.npmjs.org/react/latest), [react-dom](https://registry.npmjs.org/react-dom/latest), [Vite](https://registry.npmjs.org/vite/latest), [React plugin](https://registry.npmjs.org/@vitejs%2Fplugin-react/latest), [Tailwind](https://registry.npmjs.org/tailwindcss/latest), [Tailwind Vite plugin](https://registry.npmjs.org/@tailwindcss%2Fvite/latest), and [pnpm11.24.0](https://registry.npmjs.org/pnpm/11.24.0). Metadata compatibility passes; actual frozen frontend installation/build/type/test proof belongs to4.2 onward. No v3 Tailwind scaffolding or latest-tag install was performed.

### Closure and capability boundaries

No reproduced prerequisite application defect remains. Direct SHA256 comparison confirms only `docs/PHASE_HANDOFF.md` changed among the78 baseline public files and only this evidence file was added. Dependency/lock/source/test/fixture/contract/OpenAPI files are unchanged. Direct changed-document whitespace, <=120-line handoff, final Git status/diff checks pass; temporary audit inventory was removed.

VERIFIED: local SQLite/auth/domain/citation/W3C behavior, real cached embeddings/CLI, official legacy MCP TCP and modern pinned-schema ASGI behavior within the boundaries above. UNVERIFIED: live provider/free eligibility, native TraceGuard, live Telegram delivery/webhook, modern official-client TCP, hosted HTTPS/proxy/container/browser and remote CI. Official corpus remains empty; synthetic/manual evidence is not institutional-policy proof. No frontend/P4-A–P4-F completion or public release claim.

```text
PASS / FAIL Gate Summary
Phase: 4 — Prompt 4.1 kickoff only
Prerequisite audit: PASS
Requirements: PASS — P3-A/P3-B/P3-C/P3-D/P3-E/P3-F reverified; frontend implementation pending
Lint / types / unit / integration / security / UI: Ruff/format/mypy PASS; 1335 ordinary PASS; 1 official legacy loopback PASS; 2 real offline integration PASS; 52 citation PASS; 21 shared goldens match; security included in full suite; UI NOT APPLICABLE
Required checks not executed: none; conditional WEB gates NOT APPLICABLE (no web/package.json)
Optional live capabilities: local DB/model/CLI/W3C and legacy TCP VERIFIED; live cloud/Telegram/native TraceGuard/hosting/remote CI UNVERIFIED
Gaps and completed repairs: no prerequisite application defects; environment cache/registry access resolved; no code/dependency changes
Handoff: docs/PHASE_HANDOFF.md
Gate: PASS — local prerequisites only
Next: Prompt 4.2 only. STOP.
```
