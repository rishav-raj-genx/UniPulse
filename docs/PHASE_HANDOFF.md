# UniPulse Phase Handoff

- Date: **2026-12-08 (Asia/Kolkata)**. **Phase4 / Prompt4.6 LOCAL Gate: PASS. P4-A–P4-F PASS.** Required checks not executed: none. Earlier4.5 native-browser failure is repaired and superseded.
- Next: **fresh chat Prompt5.1 only**. No deployment scaffold/hosted action/live webhook/commit/push. Local phase PASS is not a public-launch verdict.
- Current proof: [final Phase4 requirement/command/golden/artifact evidence](evidence/phase-4.md#phase-4-final-audit--prompt-46-2026-12-07-asiakolkata), [audited browser boundary](contracts.md#audited-phase-4-browser-boundary--prompt-46), [OpenAPI](openapi.json). Earlier4.2–4.4 detailed contracts remain historical implementation context.
- main/local origin/main HEAD **1ecc64d29793ce7b661aeaff413d4e28c2547652**, divergence0/0/no fetch. Working tree contains preserved prior Phase4 work plus verified audit edits; nothing staged/committed/pushed. Final audit changed only demonstrated Phase4 owning files/docs; backend/fixtures/OpenAPI/dependencies/locks/.env/model data unchanged.

## Runtime, backend and trust boundary

- Python3.12.13/macOSarm64/SQLite3.53.1/uv0.12.4; Ruff0.17.6/mypy2.4.1/pytest9.2.0; FastAPI0.165.2/Starlette1.10.0/Uvicorn0.55.0. Frozen environment92 packages; no lock change. Node24.19.0/pnpm11.24.0 pinned; local web/pnpm-workspace.yaml isolates ancestor workspaces and enforces engines/peers/lock.
- React/react-dom19.3.1; Vite8.4.1/react-plugin6.3.1; Tailwind4.3.5/Vite plugin; TypeScript6.0.3; ESLint10.16.0/typescript-eslint8.74.0; Vitest5.1.2/jsdom31.0.1; Playwright1.65.2/axe-playwright4.14.1; actual Chromium159.0.8154.6. pnpm only; all23 direct declarations used.
- **Schema6 /18 tables including FTS shadows**; transactional0–5→6, reject future7+. WAL/FK/busy_timeout5000/synchronousNORMAL; one worker/replica/persistent volume supported.6 adds Telegram outbox corpus-generation proof and fences stale restricted retries; no deployed container/profile yet.
- Actual pinned/checksummed BGE-small384-dimensional CPU weights under var/models are mandatory and verified offline. Model manifest/preprocessing/prompt/citation versions unchanged. Official manifest empty; browser corpus is explicitly synthetic, not institutional approval.
- Bearer verification checks HS256/issuer/audience/exp/iat/nbf/UUID claims AND active server session. Student guest identity proves no enrollment; lost/expired identity cannot recover attendance. Argon2id CR/faculty passcodes; server chooses role. No role hierarchy; owner-only attendance; explicit role/cohort/source predicates.
- Real CLI server remains `uv run --no-sync unipulse serve --host 127.0.0.1 --port 8000`; production Settings require actual HTTPS origins and paths under/data. Shared ApiServices handles domain/RAG/cache/telemetry through bounded blocking work. No provider generation from health/UI startup/unauthorized/empty evidence.
- REST error `{error:{code,message,trace_id}}`; private,no-store; bearer headers only. Host/Origin/proxy/framing/body limits and rate budgets enforced. 401 challenge;403 role/origin;404 hidden/missing;409 stale;422 schema;429 integer Retry-After;503 dependency; sanitized500.
- Ordinary rate60/subject AND120/IP per60s; auth5/IP across roles; chat10/subject AND30/IP additional. Exact60s expiry/atomic SQLite buckets. No client-selected role/owner/query/provider overrides.
- Canonical document generations/ACL/version checks protect query/cache/source/PDF access and invalidate cache on replace/delete. L1 proves cited sentence/evidence membership, not semantic truth. Generated fallback remains cited/extractive/abstained; no fake local answer on error. Optional cloud free eligibility/capabilities remain unverified.

## Exact public and authenticated REST surface

20 REST business/health operations18 paths; plus MCP/Telegram =22 operations20 OpenAPI paths. OpenAPI3.1.0/109 component schemas/338104bytes; SHA256 **39b0e00b17a555d8379418b975c239c02fdf76e176be92e3b48d85533c9d3d2d**.

| Method/path | Actual result / boundary |
| --- | --- |
| GET /health/live; GET /health/ready | process200; DB/model200 or503; no remote LLM readiness claim |
| POST /api/v1/auth/student | {branch,semester}→signed guest token/principal; issuer CSE_AIML/3 |
| POST /api/v1/auth/cr; POST /api/v1/auth/faculty | bounded staff passcode+cohort→signed server role; wrong401/disabled503 |
| GET /api/v1/auth/me; POST /api/v1/auth/logout | verified PublicPrincipal; current-session revoke204 |
| GET /api/v1/capabilities | sanitized actual modes/local readiness/disabled roles/degradation; remote configured != verified |
| GET /api/v1/attendance | owner-only AttendanceView[] |
| PUT /api/v1/attendance/{course_id} | numeric counts/target/expected_version;0 creates,stale409; no scenario persistence |
| POST /api/v1/attendance/calculate | AttendanceInput→exact rational AttendanceResult; read-only |
| GET /api/v1/schedule; GET /api/v1/conflicts | typed from/to exclusive/kind window; authorized IST occurrences/conflicts |
| POST /api/v1/schedule | typed EventCreate→201; CR/faculty, only faculty chooses audience |
| PATCH /api/v1/schedule/{event_id}; DELETE /api/v1/schedule/{event_id} | expected_version; real role/cohort/source gates; stale409; delete204 |
| GET /api/v1/calendar.ics | authorized window→text/calendar UTF-8; attachment unipulse.ics |
| POST /api/v1/chat | {question} only; trimmed1–500 code points→closed Answer union |
| GET /api/v1/documents/{doc_id}/pages/{page} | safe ID/physical page→authorized DocumentPage with version/provenance/text/PDF endpoint |
| GET /api/v1/documents/{doc_id}/file | bearer-authorized root/hash-safe PDF bytes; no public/private URL fallback |

- Framework GET/openapi.json, CORS OPTIONS and typed ingress remain as before. No HTTP ingest/upload; trusted local CLI only. No new DTO/endpoint from frontend work; actual schema/route types were reviewed.
- MCP exactly POST/mcp: legacy2025-11-25 initialize→initialized→list/call (actual official SDK TCP PASS), modern2026-07-28 stateless namespaced metadata/header/pinned-schema checks PASS in ordinary suite. GET/DELETE405; no OAuth/SSE/session/resources/prompts/tasks/sampling. Modern official-client TCP remains unverified.
- Telegram POST/webhooks/telegram: constant-time secret before parse, durable bounded inbox/outbox/dedup/lease/retry; generation proof rechecked on send reservations. Remote exactly-once delivery impossible. Local tests pass; live channel/webhook/provider actions disabled/unverified.

## Frontend behavior and completed repairs

- One production SPA `/`: AuthPanel/status, explicit attendance/schedule opening, lazy ChatPanel→lazy CitationDrawer. No router/chart/font/design package. Actual conflict anchors focus occurrence details. System fonts,320px minimum, semantic status/loading/empty/error/retry, reduced motion/visible focus.
- **Repaired native browser defect:** api.ts default transport now fetch.bind(globalThis), with permanent receiver-sensitive regression. Prior unit injected-fetch/Node probes missed Chromium's illegal receiver. Final audit scope explicitly authorized the owning fix; no pending permission remains.
- Unknown JSON closed guards/sanitized errors/AbortSignal; no any escapes/client env spreading. Only VITE_API_BASE_URL enters browser; HTTPS required for production. Dev loopback allowed only in dev. Root.env untouched. No token URL/localStorage credential/passcode persistence.
- Existing AuthProvider owns issuer→me verification, sessionStorage token, session lifetime abort/clear, server-authoritative role, expiry/revocation disclosure. Auth changes clear dashboard/chat/source/Blob state and fence late work. Guest loss/recovery limitation is visible.
- BigInt rational recovery denominator1-target, exact status/margins/absences; rounding display-only. All21 full shared golden objects match TS AND real REST; Python independent oracle passes.9450 frontend inequality combinations pass.75% is configured target, not policy.
- Explicit save uses course_id/counts/numeric target/expected_version; stale409 preserves draft→reload→reapply→explicit save. Sliders are immediate local mixed-future arithmetic +250ms cancel/fenced REST check, never saved. Accessible radar/table uses actual persisted data; <3 measured courses has no polygon.
- Actual IST/exclusive schedule windows, all5 conflict types in domain/TS tests,3 seed conflict types in real browser. Synthetic2030 dates labeled demo. CR/faculty create/rename/delete use verified principal and server denial/version handling. One-click authenticated ICS validates MIME/UTF-8/framing/filename and revokes Blob.
- Real chat explicit send/cancel/retry;1–500 Python-compatible trimmed code points;10 completed in-memory turns; no mount-time provider call. Separate abstained/extractive/degraded/unavailable/429-countdown states. React text only; literal tags map to typed citation objects; cache hit is not fresh official verification.
- CitationDrawer rechecks authorized page/version, physical-page/title/provenance;404/version change invalidates old answers. Private PDF MIME/%PDF-/20MiB guarded and metadata checked before/after bearer fetch; Blob#page=X revoked on close/recheck/auth/unmount. No source_url fallback or stale-byte recall claim.
- Keyboard portal is inert/trapped/restores focus/Escape; previous skip-main focus and44px Edit-width repairs validated. Screenshots/axe at320/375/768/1440 show responsive actual3-course radar and source text; wide table scrolls inside its labeled focusable region, not page overflow. Focus/AA checks are partial review, not complete certification.
- Corrected3 harness assumptions (scoped scenario selector/numeric target/authorized-public-excerpt vs abstention); monitor accepts only explicitly registered exact PDF-viewer/chat cancellation paths. No REST stubs, arbitrary waits, blanket error suppression, fake answers/saves, TODO/dead controls or debug logs.

## Fresh full final gates

Tool cache UV_CACHE_DIR=/tmp/unipulse-uv-cache only; build uses exported VITE_API_BASE_URL=https://127.0.0.1:4173. Test browser trusts its owned self-signed local cert; production origin validation unchanged.

| Required command | Actual result |
| --- | --- |
| uv sync --frozen --group dev | PASS,92 environment packages/30ms |
| uv run --no-sync ruff check src tests scripts | PASS |
| uv run --no-sync ruff format --check src tests scripts | PASS,55 formatted |
| uv run --no-sync mypy --strict src scripts | PASS,32 source files |
| uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests --ignore=tests/integration | **1335passed/1loopback-deselected,61.68s** |
| uv run --no-sync pytest --disable-socket --allow-unix-socket --allow-hosts=127.0.0.1,localhost -q tests/test_mcp.py -m loopback | **1passed/83selector-deselected,0.62s** |
| uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests/integration/test_local_embeddings.py | **2passed,2.33s**,actual offline weights/CLI |
| uv run --no-sync python scripts/export_openapi.py --check | PASS,exact SHA above |
| pnpm --dir web install --frozen-lockfile | PASS,350ms |
| pnpm --dir web lint; pnpm --dir web typecheck | PASS,0 warnings/strict no-emit own app/tests/config/E2E |
| pnpm --dir web test | **217passed/5files,19.22s**,0skips |
| pnpm --dir web build; node scripts/check_bundle.mjs | PASS,29modules119ms; limits unchanged |
| pnpm --dir web e2e | **14passed,100960.376ms (~1.7min),0failed/skipped/flaky** |
| git diff --check; git status --short | PASS whitespace/scope; only preserved+intended uncommitted Phase4 work |

- Browser real native flow saves40/29/v1→reload same token; second owner sees[]; sliders no-op SQLite; stale409 leaves40/30/v2→explicit reapply-save40/29/v3. Student create403 no-op; valid faculty creates DB event5→6/v1.3 sessions/2 revoked; private91-day cache miss→hit/new student miss/no private citations.
- Real authorized ICS download independently parses6 unique events/UTC04:30/all-dayJan10→11. Authorized2-page PDF independently parses73% on physicalpage2 and opens Blob#page=2. ACL narrowing actual ingestv1→v2/generation2→3/cache1→0 invalidates old citation and yields exact student abstention. Forged/expired401 do not mutate business rows.
- Final raw/gzip9 bytes: initial278468/84518 (limit184320); chat6156/2601,drawer5828/2194 (limit163840each); CSS17337/4832 (limit40960total). Manifest proves separate entry→chat→drawer edges; checker unchanged, no weakened budget.
- Local one-observation navigation→usable91.157ms and open click→usable70.777ms (<3000ms), restored session/one saved course/default IST window. AppleM2/8cores/16GiB/macOSDarwin25.6.0/headlessChromium159,serial worker/unthrottled loopbackTLS/warm real BGE. No cold/remote/global speed claim;200ms security cancellation test recorded separately.
- Actual ignored report web/playwright-report/{index.html,results.json,phase-4-audit.json};14 SQLite snapshots+14 profiles/259 browser requests/0 unexpected failures or external traffic.13 axe analyses/0 violations;9 attached audit JSONs.12 inspected PNGs under web/test-results/accessibility-keyboard-axe-and-viewport-at-{320,375,768,1440}px/{dashboard,attendance,source}-WIDTH.png; actual parsed .ics/.pdf in dashboard test directories.
- All owned servers/tempDBs/WALs/corpus originals/secrets/certs removed; descriptor absent/ports4173/4174 free. Generated canaries absent from assets/reports; operator.env/model data untouched. Historical failed4.5 artifacts separately ignored; final report above is authoritative.
- VERIFIED local DB/domain/REST/browser/weights/legacyTCP/modern-schema/citation/W3C. DISABLED remoteAI/Telegram in E2E. UNVERIFIED live provider/free eligibility/native TraceGuard/modern official TCP/hosted HTTPS/CDN/container/remoteCI; no official corpus. No production/public-launch claim.
- **Gate: LOCAL PHASE4 PASS. Required checks not executed: none. Next: fresh chat Prompt5.1 only. STOP.**
