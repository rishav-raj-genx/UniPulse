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

## Historical Prompt 4.5 attempt — production browser harness (2026-12-07, Asia/Kolkata)

**Historical Gate: FAIL / awaiting file-scope approval. Superseded by the completed Prompt4.6 audit below; the user authorized Phase0–4 owning-file repairs.** Prompt4.4's unit/client evidence was a prerequisite claim, not proof of native browser behavior. The first real Chromium login reproduced a prerequisite defect in `web/src/api.ts:128`: the default native `fetch` is stored on ApiClient, then invoked as `this.transport(...)`. Chromium throws `TypeError: Failed to execute 'fetch' on 'Window': Illegal invocation` before issuing HTTP. Existing injected-fetch unit tests and Node probes did not expose the receiver requirement. The current Prompt4.5 allowlist excludes api.ts; an asynchronous approval request explicitly names the one-file expansion. **No answer/approval received; api.ts is unchanged from the Prompt4.4 baseline.** The concrete proposed repair is `transport: typeof fetch = fetch.bind(globalThis)`; an isolated actual Chromium before/after probe fails with the original receiver and returns the requested data with the bound default. `/tmp/unipulse-p45-transport.patch` contains only that proposed one-line diff, for review. No global fetch shim, REST interception, test weakening or fake login was used.

### Requirement → implementation → evidence → limitation

| Requirement | Implementation | Actual evidence | Boundary |
| --- | --- | --- | --- |
| P4-A/P4-F native auth prerequisite | `web/src/api.ts:128` (prior owner; repair pending); `web/playwright.config.ts` signIn/monitor | First native login fails without an HTTP request; full gate repeats this failure | Prior4.4 PASS remains historical unit/Node proof; authenticated browser readiness is FAIL |
| P4-E owned real harness | `tests/conftest.py` e2e_server/e2e_control; `web/playwright.config.ts` | Temporary SQLite, random JWT/Argon2id staff secret, modified synthetic seed, two two-page ReportLab PDFs ingested through actual IngestService; actual cached checksummed BGE CPU weights; real Uvicorn127.0.0.1:4174 + production Vite TLS preview127.0.0.1:4173 | RemoteAI/free-tier/Telegram disabled, no mocked application routes; auth defect prevents positive authenticated journeys |
| P4-E isolated setup/inspection | same harness; snapshot/reset/expired/hide-public/parse-ics/parse-pdf commands | Test-local SQLite backup resets rate/session/attendance/cache/corpus state; out-of-band snapshot excludes tokens; real signed expired session setup exercised; all13 fixtures ran | Inspection/setup is not an HTTP bypass used by the product. Positive save/ICS/PDF parse and ACL-narrowing steps are implemented but were not reached |
| P4-B/P4-C/P4-D browser journeys | `web/e2e/dashboard.spec.ts`, `security.spec.ts` | Real-route cases cover save/reload/DB read, two-owner isolation, shared below/exact75 golden scenario,250ms check, stale409/no-op/reapply,2030 synthetic conflict window, download-manager ICS + independent icalendar parsing, actual authenticated PDF + pypdf/page2/Blob iframe, staff denial/valid mutation, cache role isolation, ACL narrowing/invalidation, hostile text, logout during real throttled chat | All12 authenticated cases failed at the transport prerequisite. **No durable positive mutation/download/citation/timing success is claimed.** |
| P4-E keyboard/focus | `web/src/App.tsx` main target; `accessibility.spec.ts` | Reproduced skip link left focus on body; added tabIndex=-1 to main. Focused native keyboard + signed-out axe/no-protected-request check passes | Authenticated drawer/focus checks remain blocked |
| P4-E44px controls | `web/src/styles.css` .text-button; `accessibility.spec.ts` | Actual existing stylesheet in Chromium produced Edit29.34375×44px; repaired min-width44px; isolated rerun44×44px. Browser checks assert both dimensions | No component source edits; full authenticated target/layout review remains blocked |
| P4-E cache policy | `web/vite.config.ts` configurePreviewServer | Focused browser check proves actual emitted JS/CSS public,max-age=31536000,immutable and HTML no-cache | API/health left to backend private,no-store; preview cache policy is not hosted/CDN/deployment evidence |
| P4-E budgets/splitting | `scripts/check_bundle.mjs`; existing actual App→ChatPanel→CitationDrawer dynamic imports | Reads actual Vite manifest and emitted assets, sums static entry closure/all CSS, gzip level9; verifies two separate dynamic edges/chunks. All three budget negative controls fail as required | No limits amended. Formal local bundle evidence, not global network speed |
| P4-F credential isolation | server configuration whitelist clearing/explicit extractive mode; build canary scanner; browser monitor | Real generated JWT/passcode canaries passed as server-only/unused VITE environment values; absent from .js/.css/.html/.json assets. trace/video off; reports carry only safe DB/profile metadata | Synthetic passcode enters only the real staff input in the implemented journey, which is blocked before that step; no operator environment/credentials copied |

### Exact commands and actual results

| Command | Result |
| --- | --- |
| `pnpm --dir web install --frozen-lockfile` | PASS, Already up to date,214ms; pinned Node24.19.0/pnpm11.24.0 unchanged |
| `pnpm --dir web lint` | PASS,0 warnings; strict type-aware source/Vite/config/e2e lint |
| `pnpm --dir web typecheck` | PASS; prior two projects plus explicit strict no-emit Playwright/e2e target (Node types; TS6 --ignoreConfig for explicit file list) |
| `pnpm --dir web test` | PASS,216 tests/5 files in19.05s, no skips; Vite include selects actual src/tests only, separate browser gate remains mandatory |
| `pnpm --dir web build` | PASS, exported VITE_API_BASE_URL=https://127.0.0.1:4173;29 modules/105ms. Exact same production mode enforced; local self-signed certificate accepted only by test browser |
| `node scripts/check_bundle.mjs` | PASS; exact raw/gzip9 table below; independent initialJS/lazy/CSS oversize negative controls each exit1 |
| `pnpm --dir web exec playwright install chromium` | PASS, selected cached Chromium159.0.8154.6; no surprise test-time install |
| `pnpm --dir web e2e` | **FAIL:13 attempted,1 passed,12 failed,0 skipped,0 flaky;123905.278ms (~2.1min).** One Chromium project,serial worker. Positive authenticated cases blocked by native fetch; expired/forged restore cases also cannot send their expected /auth/me401 |
| `uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests/test_citations.py -k noUncitedPolicyClaim` | PASS,52 passed/8 selector-deselected in0.09s; no global skip |
| `git diff --check` | PASS |

Final strict scripts remain pnpm-only. New exact used dev dependencies: **@playwright/test1.65.2 and @axe-core/playwright4.14.1**, verified with pnpm registry metadata; existing React19.3.1/Vite8.4.1/Tailwind4.3.5/TS6.0.3 unchanged. New `e2e` script is `playwright test`; lint and typecheck explicitly include all three specs and config; unit script remains nonwatch `vitest run`. [Playwright managed server/shutdown contract](https://playwright.dev/docs/test-webserver), [axe integration package](https://www.npmjs.com/package/@axe-core/playwright).

| Actual emitted asset | Raw bytes | gzip9 bytes | C9 budget |
| --- | ---: | ---: | --- |
| assets/index-DAH561He.js / initial static JS closure |278451|84509|184320 combined |
| assets/ChatPanel-BGfk6Jz0.js |6156|2599|163840 each lazy chunk |
| assets/CitationDrawer-BA-zE9hh.js |5828|2194|163840 each lazy chunk |
| assets/index-DEl1yecK.css / all CSS |17913|5003|40960 combined |

Additional affected-fixture check: `uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests/test_api.py` **102 passed in12.71s**. Ruff check/format on changed tests/conftest.py pass. An exploratory `mypy --strict tests/conftest.py` (outside configured src/scripts mypy targets) failed on existing untyped editable-package imports, fixture datetime override and absent ReportLab stubs; no source/stub/config/test suppression was added. It is not represented as a passing gate. A focused latest shell/cache/focus browser rerun passes **1 selected test in12.5s**; it does not replace the failed full13-case gate.

### Artifacts, machine, speed and cleanup

- Full failed gate preserved at ignored **web/screenshots/phase-4.5-blocked/report/index.html** and **report/results.json**, with **results/** containing12 failure PNGs/error contexts and safe DB/profile attachments in report JSON. Viewport failure screenshots exist at `results/accessibility-keyboard-axe-and-viewport-at-{320,375,768,1440}px/test-failed-1.png`; they show the blocked sign-in shell, **not completed dashboard/source screenshots**.
- Latest focused independent shell report: ignored **web/playwright-report/index.html**, **web/playwright-report/results.json**, **web/test-results/**. Full authenticated screenshot/parsed-download/durable-state/timing success artifacts are pending; implemented paths use Playwright testInfo.outputPath, never source-controlled PDFs/screenshots.
- Machine: macOS Darwin25.6.0/arm64, AppleM2/8cores/16GiB; Node24.19.0, Chromium159.0.8154.6 headless; one worker, fresh browser context per case, loopback TLS, no bandwidth/CPU throttle. Security cancellation case explicitly configures200ms CDP latency after login; that stage was not reached. BGE weights reused locally; no network model download, cloudAI or Telegram.
-13 browser profile attachments/57 observed browser requests in full failed run; no unexpected nonloopback traffic/page errors/uncaught console errors observed. This cannot compensate for12 functional failures or absent required auth requests. Expected native-request denials are individually asserted; only registered browser negative responses/cancellation paths are accepted by monitor.
- Navigation→dashboard and click→usable timers assert <=3000ms in the real production journey. **No dashboard timing was obtained** because login fails. No global client speed claim. Automated axe is a partial accessibility check, not a complete accessibility review; only signed-out shell audit actually completed.
- All owned preview/backend processes exited; ports4173/4174 have no listeners. Managed signal/finally teardown deleted each temporary DB/WAL, PDFs/corpus, certificate and secret file; descriptorweb/playwright-report/harness.json absent. Temporary oversize-build controls removed. No unrelated processes killed, no operator DB/.env/source model files modified. No commit/push.

**Next: obtain the explicit api.ts scope approval, apply the reviewed one-line default transport binding, then rerun all affected/full Prompt4.5 gates and finish the authenticated evidence. Prompt4.6 is not authorized or ready. STOP at the approval boundary.**

## Phase 4 final audit — Prompt 4.6 (2026-12-07, Asia/Kolkata)

**LOCAL PHASE 4 GATE: PASS.** The user's final-audit scope explicitly authorizes Phase0–4 owning files for demonstrated gaps, including the previously blocked api.ts repair. This section supersedes the historical4.5 failure above. No deployment scaffold, commit, push, hosted-provider or public-launch action was performed.

Closeout hygiene and scope rechecked on **2026-12-08 (Asia/Kolkata)**; recorded gate execution timestamps/durations below are retained. No application changes followed the final passing gate runs.

### Demonstrated gaps and completed targeted plan

1. Native Chromium could not sign in because `ApiClient` stored unbound native fetch and called it with the client instance as receiver. `web/src/api.ts:128` now defaults to `fetch.bind(globalThis)`. `web/src/tests/api.test.ts:16` permanently exercises a receiver-sensitive default transport; the actual production browser authenticates through real issuer→me→capabilities. No global shim or parallel auth system.
2. Once login worked, three old browser assertions exposed harness mistakes: a global definition selector read service “Ready” instead of the scenario; a native API fixture sent string “75” despite the numeric DTO; a private-query assertion demanded abstention while public authorized evidence existed. Scoped the scenario label, sent numeric75 and verified absence of private91-day text/private citations plus cache isolation. Exact abstention is separately proved after all student-visible evidence is hidden. No backend formula/DTO/fixture or security rule was changed to satisfy those assertions.
3. Chromium can cancel a Blob-document request while handing it to its built-in PDF viewer or closing it. The harness records failures and classifies only exact Blob URLs registered by the successful PDF journey, and the explicit `/chat` cancellation in the real200ms-latency logout test. Unexpected application failures still fail the gate; no blanket ERR_ABORTED/console/status suppression. Browser profile evidence records actual cancellations and the distinct throttled security profile.
4. Strengthened the final audit to exercise both native <3-course fallback and a real three-course radar at all4 widths, and all21 full golden objects through TypeScript plus actual authenticated REST. Existing4.5 skip-link main focus and44px Edit-target repairs were reverified in native keyboard/axe/screenshots. No additional component/style edits were needed during4.6.

### P4-A–P4-F evidence map

| Requirement | Owning implementation / tests | Actual verification | Limit |
| --- | --- | --- | --- |
| **P4-A PASS** strict typed API/auth | web/src/types.ts:1; api.ts:127; auth.tsx:45/143; components/AuthPanel.tsx; tests/api.test.ts:16; tests/auth.test.tsx; e2e/security.spec.ts:5 | Exact OpenAPI fields checked against actual route/model/auth/error implementations. Strict lint/types and217 frontend cases; real browser signed guest/staff issuance, /me restore, wrong staff401, expired/forged401, logout204→401, role transitions and private-history removal.1335 Python cases cover issuer/cohort/owner/role/401/403/409/422/429/503/error sanitation | Browser tokens are temporary guest identities, not enrollment/SSO; loss/expiry cannot recover attendance. Disabled-role503/storage-denial/me mismatch/network states are component+real API unit evidence, not live-provider/browser claims |
| **P4-B PASS** exact attendance/radar | web/src/attendance.ts:21/60; components/AttendanceRadar.tsx:6; AttendanceSimulator.tsx:17; tests/attendance.test.ts; tests/dashboard.test.tsx; e2e/dashboard.spec.ts:8/160 |21/21 full expected=TS=REST objects, including16 base+5 mixed-future cases;9450 independent frontend inequality combinations. Actual save40/29/v1, reload same identity; hypothetical +4 attended gives75%/recovery0 without persisting. Three saved40/30,40/29,40/32 courses render SVG and equivalent table at320/375/768/1440; fallback has no misleading polygon. Real409/no-op→reload→reapply→explicit savev3 | Percent rounding is display-only;75% is configured arithmetic, not official eligibility. Small-screen table scrolls within its labeled keyboard-focusable region; no hidden-overflow workaround |
| **P4-C PASS** schedule/conflicts/calendar | components/SchedulePanel.tsx:50/106; ConflictBanner.tsx:14; api.ts calendar parser; tests/dashboard.test.tsx; tests/test_schedule.py; tests/test_calendar.py; e2e/dashboard.spec.ts:8/90 | Actual IST synthetic2030-01-07→12 exclusive:6 occurrences/3 conflicts, real event-detail focus links. One-click authenticated browser download “unipulse.ics”; independent icalendar parse proves6 unique UIDs, timed UTC04:30 and all-dayJan10→11 exclusive. Staff browser creates real manual event (DB5→6); student403 leaves events unchanged | Browser seed exercises class/exam-lab/holiday overlaps; all5 conflict types and window/recurrence/escaping boundaries are covered by domain/TS tests. Synthetic2030 dates are labeled demo |
| **P4-D PASS** safe cited chat/private sources | components/ChatPanel.tsx:21/59; CitationDrawer.tsx:17/102; api.ts:268; tests/chat.test.tsx; e2e/security.spec.ts:5/72/103 | Actual synthetic73% source/physicalpage2, authorized title/version/provenance/text, bearer PDF200 and Blob#page=2; pypdf independently proves2 pages/73% on page2. Hidden private page/file404, faculty91-day cache miss→hit, new student cache miss/no private data. Real ACL ingestnarrowing bumps generation2→3/version1→2 and clears cache; old source404 invalidates historical answer, then exact abstention. React treats hostile script/img strings as text; no executable nodes/provider HTML | L1 verifies evidence membership/sentence coverage, not semantic truth or institutional approval. Source rechecks cannot recall bytes already delivered; no push-freshness claim. 503/provider/degraded/network/429,500/501emoji, reingest/delete, Blob MIME/races/lost-focus states also have component+actual backend test coverage; live AI disabled |
| **P4-E PASS** accessible production/browser/budgets | App.tsx:40; styles.css; vite.config.ts:16; scripts/check_bundle.mjs:59; playwright.config.ts:50; e2e/accessibility.spec.ts:4/25 |14 real-backend E2E passed,0 skipped/flaky; all4 widths with full dashboard,radar/source screenshots visually inspected.13 axe analyses/9 attached JSON reports,0 violations; keyboard skip/Tab/ShiftTab/Escape/focus restore/inert background/reduced motion,44px controls and zero page horizontal overflow. Actual manifest proves entry→chat→drawer split. Sizes/timings below | Automated axe plus focused visual/keyboard review is not a complete accessibility certification. Browser engine Chromium only; no cross-browser/hosted/slow-WAN/global speed claim |
| **P4-F PASS** tested states/security/handoff | web/src/tests/{api,auth,attendance,dashboard,chat}.test.*; tests/conftest.py:162/275; scripts/check_bundle.mjs; docs/contracts.md; this evidence; PHASE_HANDOFF.md | Full gates below.14 SQLite snapshots plus14 safe browser profiles prove positive mutations and negative no-ops;259 observed browser requests,0 unexpected page/console/network/nonloopback failures. Canary build scan and literal-JWT report audit pass. Runtime has no localStorage credentials/rawHTML/fake answers/debug/TODO/dead placeholder controls. All23 direct dependencies have actual imports/tools/type/required-peer consumers; no added design/font package | Unit injected transports/fixed vectors are labeled fixtures. E2E never intercepts application REST; mandatory embeddings and loopback gates use real services. No optional remote capability elevated into a verified claim |

### Fresh full gates

Commands run from repository root. UV_CACHE_DIR=/tmp/unipulse-uv-cache selects the writable tool cache only. Production build uses exported VITE_API_BASE_URL=https://127.0.0.1:4173, matching the owned local TLS preview; production HTTPS validation is unchanged. Self-signed trust exception is test-browser-only.

| Exact command | Actual result |
| --- | --- |
| uv sync --frozen --group dev | PASS,92 environment packages checked30ms; locks unchanged |
| uv run --no-sync ruff check src tests scripts | PASS |
| uv run --no-sync ruff format --check src tests scripts | PASS,55 files already formatted |
| uv run --no-sync mypy --strict src scripts | PASS,32 source files |
| uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests --ignore=tests/integration | **1335 passed,1 loopback deselected in61.68s** |
| uv run --no-sync pytest --disable-socket --allow-unix-socket --allow-hosts=127.0.0.1,localhost -q tests/test_mcp.py -m loopback | **1 passed,83 selector-deselected in0.62s**; actual official legacy client/TCP lifecycle |
| uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests/integration/test_local_embeddings.py | **2 passed in2.33s**, actual cached384-dimensional weights/CLI/replacement, no downloads/sockets |
| uv run --no-sync python scripts/export_openapi.py --check | PASS, SHA25639b0e00b17a555d8379418b975c239c02fdf76e176be92e3b48d85533c9d3d2d |
| pnpm --dir web install --frozen-lockfile | PASS,350ms,already up to date |
| pnpm --dir web lint | PASS,0 warnings, source/Vite/config/all specs |
| pnpm --dir web typecheck | PASS,strict/no-emit two projects plus all E2E/config sources |
| pnpm --dir web test | **217 passed/5 files in19.22s**,0 skips; prior216 plus native-default-transport regression |
| pnpm --dir web build | PASS,29 modules/119ms,production mode/explicit HTTPS test origin |
| node scripts/check_bundle.mjs | PASS,actual manifest/emitted gzip9 assets; limits unchanged |
| pnpm --dir web e2e | **14 passed in100960.376ms (~1.7min),0 skipped/flaky/failed**, real local backend+production preview |
| git diff --check | PASS |
| git status --short | Only uncommitted Phase4 work and preserved earlier Phase4 changes; no commit/push |

Pinned runtime remains Node24.19.0/pnpm11.24.0, React/react-dom19.3.1,Vite8.4.1,Tailwind/plugin4.3.5,TypeScript6.0.3,Playwright1.65.2,axe-playwright4.14.1; actual Chromium159.0.8154.6. No package or lock changes during4.6. Existing C3–C10/Phase4 application code, actual OpenAPI models/routes and current diff were reviewed; only demonstrated owning gaps were repaired.

### Full shared golden expected/actual parity

Every row compares the **entire** expected object, including target/status/version, against actual TypeScript and actual signed REST; Python full-suite independent integer/Decimal oracles independently pass. Display below: current_pct;recovery,safe_absences,margin. Fixtures/formulas unchanged. Complete objects are in ignored web/playwright-report/phase-4-audit.json and the golden-parity.json report attachment.

| Shared case | Expected | TypeScript actual | REST actual | Full-object match |
| --- | --- | --- | --- | --- |
|no_classes|None;0,0,0|None;0,0,0|None;0,0,0|PASS|
|exact_75|75;0,0,0|75;0,0,0|75;0,0,0|PASS|
|below_75|72.5;4,0,-1|72.5;4,0,-1|72.5;4,0,-1|PASS|
|above_75|80;0,2,2|80;0,2,2|80;0,2,2|PASS|
|zero_attended|0;30,0,-8|0;30,0,-8|0;30,0,-8|PASS|
|high_target_recovery|0;999,0,-1|0;999,0,-1|0;999,0,-1|PASS|
|minimum_target_met|1;0,0,0|1;0,0,0|1;0,0,0|PASS|
|minimum_target_below|0;1,0,-1|0;1,0,-1|0;1,0,-1|PASS|
|maximum_target_met|99.9;0,0,0|99.9;0,0,0|99.9;0,0,0|PASS|
|three_decimal_met|33.33;0,0,0|33.33;0,0,0|33.33;0,0,0|PASS|
|three_decimal_below|33.33;1,0,-1|33.33;1,0,-1|33.33;1,0,-1|PASS|
|float_recovery_drift|0;7,0,-6|0;7,0,-6|0;7,0,-6|PASS|
|float_margin_drift|28;0,0,0|28;0,0,0|28;0,0,0|PASS|
|float_absence_drift|29.17;0,1,0|29.17;0,1,0|29.17;0,1,0|PASS|
|rounded_display_below|75;4,0,-1|75;4,0,-1|75;4,0,-1|PASS|
|maximum_recovery|0;99900000,0,-99900|0;99900000,0,-99900|0;99900000,0,-99900|PASS|
|recovery_scenario|75;0,0,0|75;0,0,0|75;0,0,0|PASS|
|mixed_future|72.73;4,0,-1|72.73;4,0,-1|72.73;4,0,-1|PASS|
|future_from_zero|50;2,0,-1|50;2,0,-1|50;2,0,-1|PASS|
|safe_missed_scenario|76.19;0,0,0|76.19;0,0,0|76.19;0,0,0|PASS|
|excess_missed_scenario|74.42;1,0,-1|74.42;1,0,-1|74.42;1,0,-1|PASS|

### Actual production size and local timing

The final `node scripts/check_bundle.mjs` follows the actual Vite manifest's static import closure, requires two distinct dynamic edges/chunks, checks emitted assets (including all CSS), and uses gzip level9. No C9 threshold or formula changed. Earlier4.5 oversize negative controls rejected all3 budgets; the checker is unchanged during4.6.

| Final emitted asset | Raw bytes | gzip9 bytes | Limit |
| --- | ---: | ---: | ---: |
| assets/index-D0sH8yhX.js / complete initial JS closure |278468|84518|184320 combined |
| assets/ChatPanel-DvCJudgB.js |6156|2601|163840 per lazy chunk |
| assets/CitationDrawer-a3IoI3qM.js |5828|2194|163840 per lazy chunk |
| assets/index-2MAx4kL_.css / all CSS |17337|4832|40960 combined |

Machine/profile: AppleM2/8cores/16GiB, macOSDarwin25.6.0 arm64, Node24.19.0/pnpm11.24.0, headlessChromium159.0.8154.6, one serial worker/fresh context per case, local TLS HTTP/2 preview→HTTP Uvicorn loopback proxy, no WAN/CPU/bandwidth throttle, cached actual BGE weights already exercised by trusted corpus ingestion. The separate cancellation test declares200ms CDP latency, unlimited bandwidth, and is **not** used for speed figures. No operator .env was loaded into the harness.

Measured one real restored-session production reload with one saved private course and the default current-IST7-day schedule window: **navigation→dashboard controls/data usable91.157ms** (limit3000ms); **open-dashboard click→usable70.777ms** after verified sign-in. Native navigation entry for the initial page reports31.1ms. Usable means authorized attendance loaded/Save enabled and authorized schedule loaded/calendar download enabled, not merely a screenshot. The synthetic2030 seed is outside that default current-date window; later journey steps apply its explicit dates and verify6 occurrences/3 conflicts. These are actual individual local observations with a warm restored session, not a cold-device/percentile/remote/global client speed claim. Full timing/navigation entries are attached as dashboard-timing.json and production-navigation-timing.json.

### Durable mutations and negative no-op evidence

- A real guest's **BROWSER_MATH(held40,attended29,target75,version1)** survives browser reload and the same /me-verified token. The +4-attended slider projects75%/recovery0; saved row remains40/29/v1 after logout. Server session row is revoked. Separate DURABLE40/29/v1 stays in SQLite while a second independently issued student sees no saved courses; slider changes leave it byte-for-byte equal at the selected business fields.
- The stale-save journey creates STALE40/29/v1, a concurrent actual API update changes it to40/30/v2, and the UI's stale PUT409 leaves v2 unchanged. Reload/reapply does not persist; explicit Save writes40/29/v3. No optimistic success or silent scenario persistence.
- Staff test starts with5 seeded events. A student's create403 and hidden document/page404 requests leave events/attendance unchanged. Wrong faculty passcode401 issues no staff session; valid Argon2id faculty UI creates exactly one manual event atv1, so events=6. Faculty-only91-day answer is cached miss→hit; switching back clears history and yields a distinct student's cache miss with no private text/citations. Final state:3 signed sessions,2 revoked,3 subject-scoped cache rows,0 attendance rows.
- Forged token has0 sessions and no writes; a genuinely signed expired session is created through the actual issuer with a past clock, then /me and attempted write return401 without business mutation. Source ACL narrowing uses actual trusted ingest, not an HTTP stub: public sourcev1→faculty-onlyv2,generation2→3,cache1→0. Student source recheck404 clears old cited answer; no private PDF fallback; subsequent answer is exact abstention with no citations. Both document scopes are then faculty-only; cache remains0.
- Parsed browser download has6 unique VEVENTs; example timed DTSTART2030-01-07T04:30:00+00:00, all-day2030-01-10→2030-01-11 exclusive. The actual authenticated PDF has2 physical pages; page2 text is “Synthetic: the laboratory attendance target is 73%.” (extracted spacing preserved in JSON). Blob URL has#page=2 and is revoked on close; native viewer handoff/close cancellation is explicitly registered, not confused with a failing PDF HTTP request.
- 21 golden REST calculations leave attendance/events/cache/generation/session counts unchanged. Four viewport cases each create exactly3 saved records(40/30,40/29,40/32), not fake SVG data. Every final business snapshot is attached as durable-state.json and included in the safe audit JSON.

### Actual ignored artifacts and visual review

- **web/playwright-report/index.html**, **web/playwright-report/results.json**, **web/playwright-report/phase-4-audit.json**: final14-case PASS,14 SQLite snapshots,14 browser profiles,21 complete expected/local/REST objects, parsed downloads and timings. **259 observed browser requests;0 unexpected nonloopback requests/page errors/uncaught console errors/unexpected HTTP or required-request failures.** Two exact cancellations are recorded: native PDF Blob viewer handoff/close, and the explicitly canceled pending chat during logout. Expected404/409/401 cases retain exact response assertions.
- **web/test-results/accessibility-keyboard-axe-and-viewport-at-320px/**, and the corresponding **375px/768px/1440px** directories each contain their width-specific files: **dashboard-320.png/attendance-320.png/source-320.png**, **dashboard-375.png/attendance-375.png/source-375.png**, **dashboard-768.png/attendance-768.png/source-768.png**, and **dashboard-1440.png/attendance-1440.png/source-1440.png**, respectively, for12 actual PNGs. Full dashboard/radar and source drawer renders were visually inspected at all4 widths; no page horizontal overflow, concealed overflow hack, overlapping controls or escaped hostile HTML observed. The long table intentionally has its own labeled keyboard-scrollable region. Both fallback and real3-course SVG are exercised before screenshots.
- **web/test-results/dashboard-durable-mutation-ce9fe-es-are-independently-parsed/** contains actual parsed-calendar.ics and parsed-source.pdf (exact path available in report test output); the first dashboard journey also saves downloaded-unipulse.ics and authorized-page2.pdf. Paths are generated by testInfo.outputPath; inspect the current report if a test-title hash changes. Screenshots are supplementary, not persistence/download proof.
- 13 axe executions (standalone signed-out plus signed-out/dashboard/source at each width) return0 violations;9 full JSON audit attachments are retained. Native Tab/ShiftTab/Escape/focus restore/inert/reduced-motion/44px checks pass. This combines automation and focused visual/keyboard review; it does not claim complete assistive-technology/browser accessibility certification.
- Historical4.5 failed-run artifacts remain separately ignored under web/screenshots/phase-4.5-blocked/; they are not the final verdict. Temporary DBs/WALs/corpus/PDF originals/certificates/random secrets and all owned servers are removed; descriptor absent and ports4173/4174 have no listeners. Built assets pass generated-server-secret/unused-VITE-canary scanning; report JSON/HTML/MD contains no literal JWTs. Real operator .env, pinned model data, fixtures, backend/schema/OpenAPI/dependency locks are unchanged during4.6. No commit/push.

Optional boundaries: actual offline model/SQLite/REST/legacy MCP TCP and modern pinned-profile ASGI/schema VERIFIED locally; remote AI/Telegram DISABLED in E2E; live cloud/free-tier eligibility/native TraceGuard/modern official-client TCP/hosted HTTPS/CDN/proxy/container/remote CI UNVERIFIED. Synthetic corpus remains nonofficial. Phase4 local PASS authorizes the next implementation phase, not a public-launch verdict.

```text
PASS / FAIL Gate Summary
Phase: 4 — final Prompt 4.6 audit
Prerequisite audit: PASS — native browser transport repaired and reverified
Requirements: PASS — P4-A/P4-B/P4-C/P4-D/P4-E/P4-F; mapped above
Lint / types / unit / integration / security / UI: PASS;1335 Python ordinary,217 frontend,1 real MCP TCP,2 actual local-model integration,14 real browser; security included;4 widths/13 axe analyses/0 violations
Required checks not executed: none
Optional live capabilities: local services VERIFIED; remoteAI/Telegram DISABLED; hosted/live providers/native TraceGuard/remote CI UNVERIFIED
Gaps and completed repairs: bound default native fetch + receiver regression; corrected3 browser contract assertions and exact PDF cancellation classification; verified prior skip-focus/44px repairs; all21 REST goldens and native responsive radar added
Handoff: docs/PHASE_HANDOFF.md (<=120 lines)
Gate: PASS — LOCAL PHASE 4 only
Next: fresh chat Prompt5.1 only. STOP.
```
