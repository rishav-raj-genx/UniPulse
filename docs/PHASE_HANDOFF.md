# UniPulse Phase Handoff

- Date: **2026-12-06 (Asia/Kolkata)**. **Phase 4 / Prompt 4.2 local Gate: PASS.** Kickoff4.1 PASS; remaining dashboard features/Phase4 completion pending.
- Next: **Prompt 4.3 only**. No deployment, live webhook registration/message, commit or push.
- Authoritative proof: [Prompt4.2 implementation/verification](contracts.md#phase-4-frontend-foundation--prompt-42), [Phase4 kickoff](evidence/phase-4.md), [Phase3 final evidence](evidence/phase-3.md#prompt-36--final-audit-and-gap-closure), [OpenAPI](openapi.json). Earlier counts/absence statements are historical.
- main; HEAD/local origin/main **1bad43ccb3a2a70f9356a454a8e9a7cf6b784a73**, divergence0/0, no fetch. Existing untracked implementation retained. Direct hash/allowlist check covers25 requested files plus user-approved web/pnpm-workspace.yaml; backend/OpenAPI/prior evidence/Python locks unchanged. No secrets/model/runtime stores included.
- Python3.12.13/macOS arm64/SQLite3.53.1/uv0.12.4; Ruff0.17.6/mypy2.4.1/pytest9.2.0; FastAPI0.165.2/Starlette1.10.0/Uvicorn0.55.0. Lock96 records/environment92 unchanged; SDK/schema mcp/mcp-types2.3.0/jsonschema4.26.0; httpx0.28.1 and SDK httpx2 2.18.0 coexist.
- **Schema6 /18 tables including FTS shadows**. Atomic0–5→6; reject future7+. Migration6 adds nullable nonnegative telegram_outbox.corpus_generation, dead-letters pending generated schema5 RAG replies lacking proof; static notices/ungenerated/completed work preserved. Injected post-ALTER failure rolls back column/state/version. CLI labels use SCHEMA_VERSION. WAL/FK/busy_timeout5000/synchronousNORMAL retained.
- Models manifest1/preprocessingv1/prompt1/citation2 unchanged; BGE384-dimensional checksummed CPU weights exercised offline. Official manifest empty; synthetic/manual corpus is not university approval. L1 checks sentence coverage/retrieved evidence membership, not semantic truth.

## Exact REST routes and schemas

All business routes require verified bearer/session except health and token issuance. Common REST error: `{error:{code,message,trace_id}}`. Full DTO fields/bounds are in OpenAPI; no caller role/owner/filter/provider override.

| Method/path | Input → success; authorization |
| --- | --- |
| GET /health/live | none→Liveness200; process only |
| GET /health/ready | none→Readiness200/503 {status,database_ready,local_model_ready}; DB/schema/local service, no remote LLM |
| POST /api/v1/auth/student | StudentTokenRequest{branch,semester}→ApiTokenResponse200{access_token,token_type,expires_in,principal}; server student/CSE_AIML/3 |
| POST /api/v1/auth/cr; POST /api/v1/auth/faculty | StaffTokenRequest{passcode,branch,semester}→ApiTokenResponse200; Argon2id role passcode; wrong401/disabled503 |
| GET /api/v1/auth/me | none→PublicPrincipal200{subject,role,branch,semester,expires_at}; no jti |
| POST /api/v1/auth/logout | none→empty204; revoke current jti |
| GET /api/v1/capabilities | none→Capabilities200; sanitized modes/versions/local readiness/degradation |
| GET /api/v1/attendance | none→list[AttendanceView]200; token owner only |
| PUT /api/v1/attendance/{course_id} | AttendanceUpdate{classes_held,classes_attended,min_required_pct,expected_version}→AttendanceView200; own, version0 creates/stale409 |
| POST /api/v1/attendance/calculate | AttendanceInput→AttendanceResult200; shared exact rational math, no persistence |
| GET /api/v1/schedule | ScheduleQuery{from,to,kind?}→list[Occurrence]200; exclusive-to dates, role/cohort/source ACL |
| POST /api/v1/schedule | EventCreate→Event201; CR/faculty only, only faculty chooses visibility |
| PATCH /api/v1/schedule/{event_id} | EventUpdate+expected_version→Event200; CR/faculty/same cohort/stale409 |
| DELETE /api/v1/schedule/{event_id} | DeleteEventQuery{expected_version}→empty204; same gates |
| GET /api/v1/conflicts | same ScheduleQuery→list[Conflict]200; shared visible occurrences/conflicts |
| GET /api/v1/calendar.ics | same ScheduleQuery→200 ICS bytes; text/calendar; charset=utf-8; attachment unipulse.ics |
| POST /api/v1/chat | ChatQuestion{question}→Answer200{text,citations,mode,provider,model,cache_hit,corpus_generation,degraded_reason,trace_id}; 1–500 trimmed code points |
| GET /api/v1/documents/{doc_id}/pages/{page} | safe ID/physical page→DocumentPage200; visible title/provenance/version/text/PDF endpoint |
| GET /api/v1/documents/{doc_id}/file | safe ID→PDF200; authorized content-address/hash/root-safe bytes, no public path |

- **20 REST operations/18 paths**, plus POST/mcp and POST/webhooks/telegram = **22 operations/20 OpenAPI paths**. Framework GET/openapi.json serves the schema through ingress; middleware handles CORS OPTIONS. No HTTP upload/ingest.
- REST/ingress statuses: malformed JSON/header/proxy/Host400; missing/invalid/expired/revoked bearer401+WWW-Authenticate:Bearer; role/Origin/CORS403; hidden/missing404; unsupported method405; stale version409; body413; media415; schema422; rate429+integer Retry-After; dependency503; sanitized internal500. Ready503 declares Readiness or safe ingress error.
- All responses private,no-store with validated traceparent; restricted PDF/auth responses never public cache. Owner-only attendance, explicit role/cohort predicates, no hierarchy, event audience bounded by source and rechecked after source changes. DOCUMENT_ROOT resolution rejects traversal/symlink/hash substitution; metadata has explicit synthetic/manual/official provenance.

## Shared services, ingress and W3C

- ApiServices injects actual repositories/domain/RAG/cache/telemetry; bounded blocking runner/request semaphore32. Lifespan drains/cancels requests and closes owned dispatcher/services. `unipulse serve --host 127.0.0.1 --port 8000`; one worker/replica/volume only; CLI concurrency64/proxy_headers=False/access logging disabled.
- Shared calculate_attendance(AttendanceInput)→AttendanceResult; occurrences(principal,ScheduleQuery); detect_conflicts; export_ics; async AnswerService.answer_question(question,principal)→Answer. MCP uses direct calls; Telegram shares RAG/citation/cache/auth, no duplicated answer logic.
- SQLite BEGIN IMMEDIATE simultaneous 60s windows: auth5/IP across three issuers; ordinary60/subject AND120/IP; chat adds10/subject AND30/IP; health120/IP; Telegram adds10/verified sender. Validated MCP campus_ask uses chat; others ordinary. Denials fill other available applicable buckets; invalid MCP falls back ordinary. Exactly60s expiry, longest ceil Retry-After, persisted rollback clamp, bounded1000 cleanup, hashed keys. Cross-instance races pass; no process-only limiter claim.
- Proxy peer verified against configured private CIDRs before one bare XFF; untrusted XFF ignored. RFC Forwarded/duplicate/chain/port/zone/malformed/ambiguous trusted data400. IPv4-mapped forms canonicalized; token churn cannot evade IP budget. No routing header grants identity/cost before validation.
- Exact Host and explicit Origin/CORS; null/bad simple POST/preflight403, no credentials/wildcards. Explicit allowed headers/methods; expose only Retry-After,traceparent,Content-Disposition. Streamed65536-byte cap, JSON media/framing guards; not Content-Length alone. No deployed Caddy scaffold.
- Valid HTTP/metadata W3C parent conflict400 before tool/provider; invalid contexts safe roots. HTTP→RAG/provider/Telegram child nesting, error correlation, concurrent isolation/cancellation/reset verified by real span rows. Prompt/token/PDF/secret excluded from logs/spans/cache errors. Zero provider generate calls for unauthenticated/invalid/empty-evidence cases across transports.
- Shared subject/role/cohort/generation/fingerprint/config-scoped cache86400s; real replacement/delete invalidation and citation-safe fallback pass. No LLM for empty authorized evidence. Private inbox intentionally stores projected Telegram question until retention, not in telemetry.

## Exact MCP profiles and compatibility

- Exactly **POST /mcp**, shared verified bearer/session, custom client Authorization header configuration. GET/DELETE405 Allow:POST; no OAuth discovery, SSE/session requirement or session ID. Initialize never creates privileges. Tools capability only, no prompts/resources/tasks/sampling/subscriptions.
- **Legacy2025-11-25** initialize→notifications/initialized(empty202)→list/call; initialize may omit version header, later messages require it. No global initialization/user/version state. **Modern2026-07-28** direct requests without initialization; namespaced params._meta protocolVersion/clientInfo/clientCapabilities and matching MCP-Protocol-Version/Mcp-Method/Mcp-Name headers. Case-insensitive names/exact values, documented Base64 sentinel; duplicates/mismatch fail before dispatch.
- JSON-RPC IDs string/integer only; readable IDs preserved, modern unreadable omitted/legacy parse null; batch/unknown envelope/deep JSON rejected. Codes parse-32700/request-32600/params-32602/internal-32603; unknown method404/-32601; header400/-32020; version400/-32022; auth/ingress uses nonreserved positive application codes. Business failures200/isError with structured error union. Never raw exceptions.
- Tools: attendance_calculate(AttendanceInput)→AttendanceResult; schedule_conflicts(ScheduleQuery)→{conflicts}; calendar_export(ScheduleQuery)→{filename,media_type,content}; campus_ask(ChatQuestion)→Answer. No role/owner/filter/provider inputs. Modern resultType:complete, discovery namespaced serverInfo/supportedVersions/tools-only capabilities. List/discovery ttlMs300000/cacheScope:private is an authorization-scoped hint, never public caching or access grant; no call TTL.
- Fixtures unchanged, re-downloaded byte-for-byte: legacy174325 bytes SHA256 **4e01628360a2149892eab8f298ceee626d24a58862184eb8ec85d95b8f353e31** (official SDKv2.3.0); modern182025 bytes SHA256 **2e3a8972df2154523045cd33e388f8856b3505cbcd7d38d048f3cd3cf6c5d937** (official protocol commit2bbace557bbf2cb5d03d6f9b48905415cd7607b0). Links in contracts/evidence.
- SDK2.3.0 modes/actual version validators inspected; its modern snapshot differs in seven definitions, so pinned official-schema conformance is checked independently. C8 clientInfo/closed-envelope rules are intentionally stricter than upstream optional metadata/extensions. Real official **legacy** client against owned Uvicorn TCP passes full lifecycle; modern stateless pinned-schema ASGI tests pass, no modern official-client TCP claim.

## Telegram durability and audit repairs

- Exactly **POST /webhooks/telegram**, one constant-time secret before body/parse/queue. Missing/wrong/repeated403; disabled/unready503; malformed JSON400/update422; body413; throttle429; capacity503. **200 {ok:true} means durable acceptance/dedup/ignore, not delivery.** Current Bot API10.5 contracts reviewed; no live action.
- Private human text only; groups/nontext/bots/edits ignored. Internal verified-channel HMAC subject fixes student/CSE_AIML/3; usernames/body roles/commands untrusted. During shared RAG only, create short active internal session then revoke; no JWT, no HTTP/MCP bypass. 500 code points accepted; 501 queues bounded operational notice/no provider. /role staff yields help.
- Unique update_id plus inbox/outbox insert before200 in one transaction, queue<=1000. Owned task/DB scanner and60s nonce-fenced leases recover lost wake/crash/restart; generation<=3,25s/remaining budget. Sends<=3 attempts/part, max8 parts/24 calls; acceptance deadline300s, bounded Retry-After/transient retries/dead letters. No send starts at/after deadline. Shutdown2s drain then cancel/await/revoke/release or lease expiry recovery.
- **Phase 3 repair reverified:** persist RAG corpus-generation stamp and recheck canonical generation transactionally with every attempt reservation. ACL/PDF/delete change before first confirmed part requeues bounded regeneration; after a confirmed part dead-letter remainder. Schema5 generated pending replies without proof dead-letter on upgrade. Restart/migration rollback and real source ACL retry regressions pass. Already in-flight HTTP cannot be recalled after reservation; no transaction spans network.
- Plain text only/no parse_mode/entities, citation-preserving split <4096 UTF-16 units/part, previews disabled/protect_content true/paid broadcast false. Fixed HTTPS host, redirects/env proxies off; bounded HTTP10s/8s/response64KiB and remaining deadline; token URL redaction. Terminal+24h bounded payload purge keeps compact duplicate tombstones; not secure WAL erasure.
- Durable at-least-once attempts with bounded dead letters; not guaranteed/exactly-once delivery/read receipt. Ambiguous remote acceptance/local crash can duplicate unconfirmed part; tests prove limitation. CLI webhook-register/remove default disabled, explicit --live only; mock HTTP tests never message real people.
- Other reproduced repairs: deferred MCP limiter failure now safely retains privacy/trace headers; Host/Origin checked before MCP metadata conflict (bad Origin403); percentage OpenAPI defaults numeric75.0 with exact Decimal math unchanged. Four original failed probes now pass; eight new regressions green.

## Frontend foundation implemented in Prompt 4.2

- Installed/pinned **Node24.19.0 / pnpm11.24.0; React/react-dom19.3.1, Vite8.4.1, @vitejs/plugin-react6.3.1, tailwindcss/@tailwindcss/vite4.3.5**. Tailwind Vite plugin/CSS import; TypeScript6.0.3 (latest7 incompatible with lint peer), ESLint10.16.0/typescript-eslint8.74.0, Vitest5.1.2/jsdom31.0.1. Full exact used dependencies/scripts/guard decisions in4.2 contracts. No second package manager.
- User approved **web/pnpm-workspace.yaml** in addition to original allowlist: pnpm11 ignores non-registry/auth `.npmrc` settings and ancestor workspace silently skipped bare installs. Local root inclusion/engineStrict/pmOnFail:error/strict peers/autoInstallPeers:false now work. Exact frozen-command stale-lock negative control rejects with ERR_PNPM_OUTDATED_LOCKFILE/exit1; clean frozen install236 packages/reused236/downloaded0 in1.1s. Lock SHA256 eef2e0672958451c532957a371013ddcf8106d76547d187407579479d344ca08.
- `api.ts` runtime guards parse unknown closed DTOs and sanitize errors; AbortSignal, headers-only bearer, omit cookies/no-store/no redirects. `auth.tsx` uses sessionStorage token only and real issuer→me verification; compares principal metadata, revalidates restored sessions, aborts/clears on logout/expiry/role changes and rejects stale completions. Candidate revocation/storage-denial/error paths tested; unsuccessful server revoke is explicitly disclosed. Passcodes remain uncontrolled form input, cleared on submit/role change; never persisted/logged.
- App/AuthPanel/StatusPanel provide real role routes, keyboard labels, visible error focus/disabled roles, guest identity loss/recovery limits and responsive system-font shell. Signed-out shell sends zero protected requests. Capabilities is authenticated; only returned data can establish local readiness, remote configuration remains UNVERIFIED. Attendance/chat/schedule/source views and browser/axe/viewport proof remain later prompts.
- Only custom client input **VITE_API_BASE_URL**; root backend env is not loaded, envPrefix:[] and one explicit validated definition. Dev defaults localhost:8000; production builds require an explicit canonical HTTPS origin (also when mode=development). Gate build used reserved https://api.unipulse.invalid, not a deployed API; set real origin before deployment. Injected provider/VITE secret canaries absent from built assets.
- AttendanceView has course_id/counts/target/version/calculation, no display-name/catalog DTO. Version0 creates; stale409. Calculation REST accepts base totals only; future attended/missed are combined before validation, never implicitly saved. All21 shared goldens (16base/5scenario) matched full expected output and independent rational inequalities.
- Source pages expose doc_id/page/document_version/title/text/provenance/source_url/pdf_endpoint; PDF/ICS require bearer. GET schedule supplies visible occurrences; no GET event-detail or scenario-specific route exists. Full verified boundary/status/shape notes in phase-4 evidence; no invented UI DTOs.

## Fresh Prompt 4.2 verification and stop gate

| Exact command | Actual result |
| --- | --- |
| pnpm --dir web install |PASS, genuine local install after workspace fix |
| pnpm --dir web install --frozen-lockfile |PASS, clean reconstruction236 packages; negative mismatch rejects |
| pnpm --dir web lint |PASS,0 warnings |
| pnpm --dir web typecheck |PASS, both strict no-emit projects |
| pnpm --dir web test |**65 passed/2 files in1.32s** |
| pnpm --dir web build |PASS with explicit HTTPS test origin;21 modules/87ms; Vite gzipJS74.27kB/CSS3.15kB |
| uv run --no-sync python scripts/export_openapi.py --check |Exact bytes/runtime parity PASS |
| node --version; pnpm --version |**v24.19.0; 11.24.0** |
| git diff --check |Clean; direct26-file allowlist/hash/whitespace PASS |
| git status --short --branch |main...origin/main; existing untracked implementation plus scoped web root; no staging/commit/push |

- Fresh real contract probe: actual frontend ApiClient against owned Uvicorn/SQLite, **student/CR/faculty signed login→me→capabilities→logout→revoked401 PASS**. Outgoing application routes unmocked; no remote provider calls; temporary server/DB removed. Vitest fetch fixtures are unit evidence, not real JWT/hosted-browser proof.4.1's1335 ordinary/1 loopback/2 offline/52 citation/21-golden prerequisite results remain historical evidence; Python implementation unchanged.
- OpenAPI3.1.0: **20 paths/22 operations/109 component schemas/338104 bytes**, SHA256 **39b0e00b17a555d8379418b975c239c02fdf76e176be92e3b48d85533c9d3d2d**.
- VERIFIED: local frontend unit/build/client→backend auth contracts plus prior DB/model/CLI/citations/W3C/legacy TCP/modern schema evidence. UNVERIFIED: rendered browser/viewport/axe journeys, modern official-client TCP/live providers/free eligibility/native TraceGuard/live Telegram/webhook/hosted HTTPS/proxy/container/remote CI. Local PASS does not establish production readiness.
- **Prompt4.2 Gate: PASS; required checks not executed: none. No later-prompt features. Next: Prompt4.3 only. STOP.**
