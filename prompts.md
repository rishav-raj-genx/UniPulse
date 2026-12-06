# UniPulse — Execution Prompts

## Operator Quick-Start Guide

This file is the implementation plan. Writing it does **not** authorize executing its prompts in the planning session. Create no application files until the operator starts Prompt 0.1. There are exactly six phases, numbered 0–5, and 35 individually copyable prompts.

1. Start **each phase in a brand-new AI chat**, with this repository as the working directory. Paste that phase's kickoff prompt first. Continue its numbered prompts in order in the same chat; never paste an entire phase at once.
2. Every prompt tells the agent which sections of this file and which actual files to read. Referenced contracts below are part of the prompt; the agent must read them from disk. Do not scan the repository recursively, ingest unrelated history, or trust a previous chat's completion claim.
3. A kickoff verifies the preceding phase before feature work. Repair a demonstrated prerequisite defect in its owning files, rerun the prerequisite gates, and record the repair. An unavailable required check is a failed gate, not a pass.
4. After each atomic prompt, run its exact commands from the repository root. After a phase audit, update `docs/PHASE_HANDOFF.md` with actual evidence. Commit a reviewed, green phase as a separate checkpoint **only when the operator requests the commit**; never automatically push, deploy, or advance to another phase.
5. Keep the handoff at most 120 lines. It contains phase/prompt status, revision and dirty paths, exact created/changed paths, exported types/functions/routes, schema/model/protocol versions, commands with exit codes and actual passed/failed/skipped counts, evidence paths, limitations, and the next prompt. Link detailed audit evidence rather than expanding the handoff indefinitely.
6. Stop on a failed final gate. A short targeted fix plan must be executed before repeating affected checks and the full phase gates. Do not weaken assertions, omit tests, manufacture provider evidence, or mark a skipped required check successful.
7. All JavaScript/TypeScript work uses `pnpm`; scripts use `pnpm <script>`, executables use `pnpm exec` or `pnpm dlx`. All Python setup uses `uv`. Do not use other package managers. No application code, scaffolding, commits, deployments, or extra files belong to the session that only produces this plan.

## Master Architecture & Contract Reference

### C0 — Scope, baseline, and cost boundary

Baseline inspected on 2026-12-06: UniPulse contains `README.md` only. The optional `../traceguard` contains planning documents, including `STATE.md`, but no implemented SDK was observed. Recheck during Phase 0; its proposed APIs are **not** proof of an installed integration. Never modify that sibling as part of UniPulse.

Build one Python 3.12 package, one FastAPI process, one local SQLite database, and one independently deployable React SPA. SQLite is the source of truth for identity sessions, attendance, schedules, documents/chunks, cache, throttling, and fallback spans. Use no MySQL, Postgres, Redis, paid API, hosted vector database, orchestration framework, background worker service, or Kubernetes. The bounded Telegram dispatcher is a task inside the same API process.

The $0 rule means **no automatic spending, credit-dependent architecture, paid SKU upgrade, or paid fallback**. Software must remain usable on existing hardware without cloud accounts: local search/embeddings, deterministic engines, and cited extractive answers. Free providers are optional accelerators. Public 24/7 compute, electricity, domains, future vendor availability, and future free quotas cannot be guaranteed by software. Document the exact hosting prerequisites; do not promise perpetual free public uptime. Missing public hosting blocks a public launch, not the standalone local application.

Use Cloudflare Pages Free for static CDN deployment while its free terms qualify; retain a local static-serving fallback. Use an existing authorized persistent host for Docker/Caddy, or a verified currently free persistent compute offering with billing disabled. Never deploy SQLite to ephemeral/serverless filesystems or several replicas. Paid plans and student credits are not a sustainability strategy.

Default cohort: institution `MSOT-HIET`, university `AKTU`, branch `CSE_AIML`, semester `3`. `75.0` is a **configured calculation target**, not a claim that every AKTU course or exception follows it. Only indexed official evidence can support institutional policy statements. Demo attendance, holidays, exams, and PDFs must be labeled synthetic; do not invent official 2026 dates, course codes, permissions, or circulars.

### C1 — Exact destination tree and dependency ownership

Create paths only in the phase that owns them. The tree is a destination contract, not permission to scaffold everything early. Package `__init__.py` files contain exports only when needed; no empty future services. Each test filename below has a corresponding implementation prompt.

```text
prompts.md
README.md
.gitignore
.env.example
.python-version
pyproject.toml
uv.lock
docs/
  PHASE_HANDOFF.md
  contracts.md
  openapi.json
  architecture.md
  operations.md
  deployment.md
  evidence/
    phase-0.md
    phase-1.md
    phase-2.md
    phase-3.md
    phase-4.md
    phase-5.md
data/
  seed.json
  official/manifest.json
  models.lock.json
src/unipulse/
  __init__.py
  config.py
  models.py
  errors.py
  db.py
  repositories.py
  seed.py
  auth.py
  telemetry.py
  attendance.py
  schedule.py
  calendar_export.py
  cli.py
  rag/
    __init__.py
    contracts.py
    local_search.py
    azure_search.py
    embeddings.py
    ingest.py
    providers.py
    cache.py
    citations.py
    service.py
  api/
    __init__.py
    app.py
    dependencies.py
    routes.py
    middleware.py
    rate_limit.py
    mcp.py
    telegram.py
tests/
  conftest.py
  fixtures/
    attendance.json
    rag_cases.json
    pdf_manifest.json
    mcp_legacy.json
    mcp_modern.json
  test_config.py
  test_db.py
  test_seed.py
  test_auth.py
  test_telemetry.py
  test_attendance.py
  test_schedule.py
  test_calendar.py
  test_search.py
  test_embeddings.py
  test_ingest.py
  test_providers.py
  test_cache.py
  test_citations.py
  test_rag.py
  test_cli.py
  test_api.py
  test_security.py
  test_rate_limit.py
  test_mcp.py
  test_telegram.py
  test_system.py
  test_packaging.py
  integration/test_local_embeddings.py
scripts/
  export_openapi.py
  check_bundle.mjs
  smoke.py
  backup.py
  verify_backup.py
web/
  package.json
  pnpm-lock.yaml
  .node-version
  .npmrc
  index.html
  tsconfig.json
  tsconfig.node.json
  vite.config.ts
  eslint.config.js
  playwright.config.ts
  public/_headers
  public/_redirects
  src/
    vite-env.d.ts
    main.tsx
    App.tsx
    styles.css
    types.ts
    api.ts
    auth.tsx
    attendance.ts
    components/
      AuthPanel.tsx
      AttendanceRadar.tsx
      AttendanceSimulator.tsx
      ConflictBanner.tsx
      SchedulePanel.tsx
      ChatPanel.tsx
      CitationDrawer.tsx
      StatusPanel.tsx
    tests/
      setup.ts
      api.test.ts
      auth.test.tsx
      attendance.test.ts
      dashboard.test.tsx
      chat.test.tsx
  e2e/
    dashboard.spec.ts
    security.spec.ts
    accessibility.spec.ts
deploy/
  Dockerfile
  Caddyfile
  Caddyfile.local
  compose.yaml
  compose.local.yaml
.dockerignore
.github/workflows/
  ci.yml
  deploy-web.yml
  deploy-api.yml
```

Runtime DBs, PDFs containing restricted content, model weights, `.env`, logs, test reports, screenshots, `web/dist`, `.venv`, `node_modules`, and SQLite `-wal`/`-shm` files are ignored. `data/official/manifest.json` initially contains an empty list with its typed schema documented in `contracts.md`; it never claims sources were ingested. `data/models.lock.json` is created only when a real model has been resolved and checksummed.

Python dependencies are added when first used: Pydantic v2/settings, PyJWT and argon2-cffi in Phase 0; `icalendar` in Phase 1; pypdf, Typer, google-genai, Groq, Azure Search SDK, FastEmbed in Phase 2; FastAPI, uvicorn, httpx in Phase 3 (httpx may enter Phase 2 for provider testing). Ruff, mypy, pytest, pytest-asyncio and pytest-socket are dev tools; add stubs only where required. Use strict mypy, annotated public functions, no `Any`, no blanket type ignores. Isolate untyped SDK values behind checked `object`/`unknown` boundaries and typed wrappers.

Phase 4 pins a supported Node LTS compatible with the selected Vite version and an exact pnpm version in `packageManager`; uses React, TypeScript strict mode, Tailwind v4 with `@tailwindcss/vite`, Vite, ESLint, Vitest/Testing Library, Playwright and axe-core. Use native SVG/CSS for the radar; no chart framework or icon package just for a few symbols. Lock resolved dependencies; no floating production/container tags, unused packages, `any`, unchecked casts, placeholder TODOs, dead code, debug prints, or generated filler documentation.

### C2 — Configuration and constants

`Settings` loads explicitly, never connects to a DB/provider at import time, and rejects unknown application configuration keys in explicit config input. Secret values never appear in repr, errors, tests' failure output, telemetry, URLs, browser bundles, or handoff files. `.env.example` contains empty secret placeholders and safe documented defaults; generate local secrets separately without committing them.

| Environment variable | Contract |
| --- | --- |
| `APP_ENV` | `development`, `test`, `production`; default development |
| `DATABASE_PATH`, `DOCUMENT_ROOT`, `MODEL_CACHE_DIR` | Defaults `./var/unipulse.sqlite3`, `./var/documents`, `./var/models`; production absolute paths under `/data` |
| `JWT_SECRET` | Required outside isolated test fixtures; at least 32 random bytes, reject example/weak values |
| `JWT_ISSUER`, `JWT_AUDIENCE` | `unipulse`, `unipulse-clients`; algorithm fixed HS256, not configurable |
| `UNIPULSE_ACCESS_TOKEN` | Optional CLI-only bearer input for ask; empty placeholder, never browser build input or logged |
| `CR_PASSCODE_HASH`, `FACULTY_PASSCODE_HASH` | Argon2id hashes; empty disables that role's login; never plaintext defaults |
| `CORS_ORIGINS` | JSON list of exact origins; local default `["http://localhost:5173"]`; no wildcard in production |
| `ALLOWED_HOSTS` | JSON list; local localhost/127.0.0.1/testserver only; explicit production hostnames |
| `TRUSTED_PROXY_CIDRS` | JSON list, empty by default; trust only the internal Caddy address/subnet |
| `SEARCH_BACKEND` | `local` default or `azure`; Azure always retains the local canonical index |
| `AZURE_SEARCH_ENDPOINT`, `AZURE_SEARCH_INDEX`, `AZURE_SEARCH_API_KEY` | Optional HTTPS service, `unipulse-chunks`, secret; query and CLI index privileges separated where available |
| `AZURE_SEARCH_SEMANTIC` | `off` default or `free`; never enable billed semantic/agentic retrieval |
| `LLM_MODE` | `extractive` default or `live`; extractive uses authorized source text, no generative provider |
| `GEMINI_API_KEY`, `GEMINI_CHAT_MODEL`, `GEMINI_EMBEDDING_MODEL` | Optional secret and **empty model placeholders**; discover and verify exact model/capabilities before live use |
| `GROQ_API_KEY`, `GROQ_CHAT_MODEL` | Optional secret; requested fallback model `llama-3.3-70b-versatile`, verify account access and free eligibility |
| `EMBEDDING_PROVIDER` | `local` default or `gemini`; always maintain local embeddings for offline search |
| `LOCAL_EMBEDDING_MODEL` | `BAAI/bge-small-en-v1.5`, 384 dimensions; pin actual revision and checksums during model preparation |
| `ALLOW_REMOTE_AI`, `FREE_TIER_CONFIRMED` | Both false by default; live calls require both true plus documented billing-disabled/free eligibility; not proof by themselves |
| `TELEMETRY_BACKEND` | `auto`, `local`, `traceguard`; default auto, missing/incompatible sibling degrades visibly to local |
| `TRACEGUARD_PATH` | Optional operator-controlled package root, default resolved sibling `../traceguard`; never accepted from HTTP/MCP |
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_WEBHOOK_SECRET` | Both empty disables channel; secret 32–256 allowed Telegram secret characters |
| `PUBLIC_API_URL`, `PUBLIC_WEB_URL` | Explicit HTTPS URLs for production; loopback allowed only in development |
| `VITE_API_BASE_URL` | The only browser env value; validated API origin, no provider/auth secrets |
| `API_DOMAIN`, `ACME_EMAIL` | Caddy production deployment inputs; actual DNS and reachable ports required |
| `CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_PAGES_PROJECT` | Deployment environment only; least-privilege token, never application config/bundle |
| `DEPLOY_HOST`, `DEPLOY_USER`, `DEPLOY_SSH_KEY`, `DEPLOY_HOST_KEY` | Protected deployment environment; pinned SSH host key, never disable host checking |

Named constants, not dozens of knobs: access JWT 3,600 seconds; clock leeway 30 seconds; response cache 86,400 seconds; question 1–500 Unicode code points after trim; HTTP JSON body 64 KiB; PDF 20 MiB/300 pages/5,000 chunks; document chunk 1,200 characters with 150-character overlap within the same page; embedding batches 32; retrieval top 8 with candidate top 30 per channel and RRF constant 60; up to 8 generated sentences/4,000 answer characters; event query at most 366 days/1,000 occurrences; title 120 and event description 500 characters; attendance counts 0–100,000. Refuse rather than silently truncate user inputs. System evidence/context has separate bounded limits; the 500-character user limit is not a PDF or JWT length limit.

### C3 — Identity, authorization, storage, and typed models

Python aliases: `Role = Literal["student", "cr", "faculty"]`; `Branch = Literal["CSE_AIML"]`; `Semester = Literal[1,2,3,4,5,6,7,8]`. The initial token issuer permits only `CSE_AIML/3`, regardless of requested valid alternatives. Extra model fields are forbidden. Integers are strict (reject bools/fractions); numeric values are finite. Course IDs match `[A-Z0-9_-]{1,32}`; display labels never imply official course approval. Domain errors have stable codes and sanitized text.

`Principal(subject, role, branch, semester, jti, expires_at)` comes exclusively from verified JWT claims **and** its active server session row. JWT validation requires HS256 signature, issuer/audience, exp/iat/nbf, UUID subject/jti, known role/cohort and revocation check. Never decode without verification or accept a role in a business request. Role-specific token routes choose the role on the server; CR/faculty passcodes are server-verified Argon2id values with timing-safe library verification. Server-generated guest identity has access only to its own attendance and explicitly student-visible cohort material. A guest token proves no enrollment or personal identity. Bearer tokens persist in browser sessionStorage only, clear on logout/expiry; losing/expiring a guest session requires a new identity, and UI/docs state that limitation. No fabricated password recovery or university SSO.

| Entity / SQLite table | Minimum fields and constraints |
| --- | --- |
| `auth_sessions` | jti PK, subject, role, branch, semester, issued/expires/revoked UTC times; index subject/expiry |
| `attendance` | PK(subject, course_id); held, attended, target decimal string, version; CHECK `0 <= attended <= held <= 100000` |
| `events` | UUID PK, cohort, kind `exam/lab/class/holiday`, title, timed UTC start/end OR all-day IST dates, optional bounded weekly recurrence, allowed_roles, provenance `synthetic/manual/official`, optional source doc/page, version |
| `documents` | safe `doc_id` PK, content hash, version, title, approved HTTPS source URL or local provenance, cohort/allowed_roles, page_count, active flag, index state, stored content-addressed PDF path |
| `chunks` | stable chunk PK, doc/version FK, 1-based page, chunk ordinal, text, local vector/model fingerprint; optional remote vector/model fingerprint; unique doc/version/page/ordinal |
| `chunks_fts` | FTS5 text and chunk ID mapping; transactionally synchronized, BM25 search |
| `corpus_state` | singleton monotonically increasing generation, active embedding fingerprint |
| `response_cache` | key hash PK, verified answer, citation chunk/version references, role/cohort/subject scope, generation, created/expires UTC times |
| `spans` | trace_id, span_id composite PK, parent_span_id, name, kind, start/end, duration, status, bounded redacted attributes JSON |
| `rate_events` | key hash, timestamp; indexed, sliding-window cleanup |
| `telegram_updates` | update_id PK, chat/user identifiers protected at rest by file permissions, state, lease/attempt timestamps, bounded input, terminal outcome; expiry cleanup |
| `telegram_outbox` | update_id unique FK, destination, validated response, state/attempt count/next-attempt timestamp; delete payload after terminal retention |

Schema evolves transactionally via `PRAGMA user_version` in `db.py`; Phase 0 creates its tables, later phases add only their tables. Every connection enables WAL (verify file-backed), foreign_keys, `busy_timeout=5000`, `synchronous=NORMAL`. Serialize writes with short transactions; never hold a transaction over network/embedding calls. Use parameterized SQL, explicit connection ownership/closure, bounded lock retries, UTC storage, and an injected clock. One application worker/one replica/one persistent volume is the supported deployment. Thread off blocking DB/SDK/PDF work with bounded concurrency. Reject unknown future schema versions without modifying the database.

Repositories always receive a `Principal` or trusted ingestion context; no caller-selected owner. Student/CR/faculty see only explicitly permitted role/cohort documents/events; no implicit role hierarchy. Only CR/faculty mutate cohort events; only a local operator CLI ingests/deletes PDFs. Attendance is owner-only for all roles. Hidden document/chunk IDs return 404. Scope predicates execute **before** lexical and vector selection and are rechecked before answering/downloading. User-supplied roles, Azure filter strings, SQL fragments, document paths, and arbitrary remote ingest URLs are never accepted.

### C4 — Deterministic domain contracts

`calculate_attendance(AttendanceInput) -> AttendanceResult` takes `classes_held`, `classes_attended`, `min_required_pct` (default 75.0, inclusive 1.0–99.9, at most three decimal places). Return current_pct (null for zero held), target_pct, status `no_classes/met/below`, recovery_classes, safe_absences, margin_classes, and calculation_version `1`.

Let `target = min_required_pct / 100`. Required recovery is **`max(0, math.ceil((target * held - attended) / (1.0 - target)))`**. Never substitute the incorrect denominator `target`. Implement the same math using exact decimal/rational arithmetic at the division boundary to avoid floating-point off-by-one results; do not alter the formula. `safe_absences = max(0, floor(attended/target - held))`; `margin_classes = attended - ceil(target*held)`. With no held classes, all integer outputs are 0 and status is `no_classes`. Percentage rounding is display-only.

Golden cases at 75%: held/attended `40/30 => recovery 0, absences 0, margin 0`; `40/29 => 4,0,-1`; `40/32 => 0,2,2`; `10/0 => 30,0,-8`; `0/0 => 0,0,0`. At 99.9%, `1/0 => recovery 999`. A future scenario adds attended and missed counts to both totals correctly; hypothetical sliders never write attendance. The frontend shares the golden JSON fixtures and the exact rational contract, then reconciles with server results.

`expand_events(events, window) -> list[Occurrence]`, `detect_conflicts(occurrences) -> list[Conflict]`, `export_ics(occurrences, generated_at) -> bytes`. All timestamps carry offsets; convert to `ZoneInfo("Asia/Kolkata")` for campus semantics. Reject naive datetimes, end <= start, incompatible all-day/timed fields, unknown zones, excessive windows/occurrences. All-day holidays use inclusive start date/exclusive end date. Intervals are half-open `[start,end)`: adjacent classes do not clash. Weekly recurrence explicitly supplies weekdays, IST local times and finite until date; expand within the bounded query window, with exclusions and stable occurrence IDs. Holidays flag conflicts; they never silently cancel an official exam/lab or change attendance denominators.

Conflicts cover exam–exam, exam–lab, lab–lab, class overlaps, and any nonholiday event overlapping a holiday in the same cohort; exclude self/duplicate pairs and holiday–holiday pairs. Sort by start then stable IDs. Return pair IDs, IST overlap interval, type, severity (`blocking` if exam involved, otherwise `warning`), provenance and source references. This is a deterministic schedule warning, not a claim of an institution's cancellation rule.

ICS uses stable UID, UTC DTSTAMP and UTC timed DTSTART/DTEND; all-day VALUE=DATE retains exclusive end. Escape commas/semicolons/backslashes/newlines, CRLF delimiters and 75-octet line folding without breaking UTF-8. No URL-fetched attachments/alarms/HTML. Explicit occurrences avoid ambiguous recurring timezone behavior. Independent parse-back tests verify dates, UIDs, escaping and IST-to-UTC conversion. See [RFC 5545](https://www.rfc-editor.org/rfc/rfc5545).

### C5 — Retrieval, indexing, models, failover, and cache

Typed interfaces in `rag/contracts.py`: `Scope(role, branch, semester)`, `Chunk`, `SearchHit`, `SearchResult(hits, backend, degraded_reason, generation)`, `IngestReport`, `ProviderHealth(available, degraded_reason, generation)`, `Answer`, and `SearchProvider` protocol with `search(query: str, scope: Scope, limit: int = 8) -> SearchResult`, `upsert(chunks: Sequence[Chunk]) -> None`, `delete_doc(doc_id: str) -> None` and `health() -> ProviderHealth` (all asynchronous). Async service boundaries must not hide blocking SDK calls. `EmbeddingProvider` exposes document/query embedding, dimension and fingerprint; `ChatProvider` exposes bounded generation and capability validation. `answer_question(question, principal) -> Answer` is shared by REST/MCP/Telegram/CLI.

Local search uses FTS5 BM25 plus cosine similarity over **authorized** vectors, stable RRF merge and duplicate removal. Reject zero/nonfinite/wrong-dimension vectors. Store real CPU embeddings from pinned FastEmbed weights; its documented default is the 384-dimensional BGE small model. Explicit `models prepare-local` downloads and checksums weights once; runtime/tests never download them implicitly. CI may fetch/cache weights in a setup job, then run a real local embedding smoke test with network disabled. Pure unit tests may inject fixed vectors; label them as test doubles. Missing local weights yields explicit `LOCAL_MODEL_UNAVAILABLE`, with disclosed lexical/extractive degradation, not invented semantic results. [FastEmbed reference](https://qdrant.github.io/fastembed/Getting%20Started/).

Azure adapter supports Search Free/F0, typed metadata fields and vector dimensions. Probe capabilities/quotas using the actual account and record evidence. Semantic off is the default; free semantic failure retries once as BM25+vector without semantic parameters, then falls back to the current local index if Azure fails. Handle known semantic-not-enabled/quota codes, 429, 503 and timeout; authentication/schema errors remain visible configuration defects while local service continues. Never upgrade SKU or billing consent. Limits depend on tier/API/service creation; refuse oversized index writes before known limits instead of asserting an everlasting quota. [Azure limits](https://learn.microsoft.com/en-us/azure/search/search-limits-quotas-capacity), [semantic billing](https://learn.microsoft.com/en-us/azure/search/semantic-how-to-enable-disable).

The local canonical corpus commits first. Stage extracted text/vectors outside the active index, then transactionally delete old chunks **by doc_id**, replace chunks/FTS/metadata, bump corpus generation and invalidate the response cache. Failed parsing/embedding leaves the old version intact. Azure synchronization deletes all old document chunks before upserting the new version; mark Azure unavailable for queries until delete/upsert acknowledgements and generation checks complete. A partial cloud replacement serves local only. Queries/hits/cached citations are checked against the canonical active version, preventing stale restricted content from escaping during reingest or ACL changes. Deletion and ACL changes also invalidate cache/generation. A generation change during generation forces one authorized requery; repeated churn returns retryable 503, never a stale answer.

PDF ingestion is local CLI-only with typed manifest metadata and explicit allowed roles. Require `%PDF` signature, bounded size/pages/chunks, no encrypted files or path escapes/symlink escapes. Content-addressed copies live below DOCUMENT_ROOT. Keep 1-based physical PDF page numbers, including cover pages. Extract within a bounded subprocess/time budget; preserve text, warn on image-only pages (fewer than 20 nonwhitespace extracted characters with an image), and reject an entirely image-only PDF with `OCR_REQUIRED`. No paid/automatic OCR. Batch embeddings in groups of 32, maximum 3 attempts on transient errors with 0.5/1-second backoff plus bounded jitter and a per-document deadline. No sleep-based tests or unbounded retries.

Chat uses `google-genai`, an env-selected **verified** Gemini generation model and verified embedding model if enabled. List model metadata and check requested operations/dimensions before use; never guess IDs such as `gemini-3.8-flash`. Model listing proves availability, not free pricing. Groq's requested fallback is `llama-3.3-70b-versatile`; if it is unavailable or not free for this account, show a capability failure and use the local extractive route, never silently choose a paid model. [Gemini model discovery](https://ai.google.dev/api/models), [Groq model discovery](https://console.groq.com/docs/models).

Live chat budget: one Gemini attempt, then one Groq attempt for 429/503/timeout, each at most 8 seconds and total at most 18 seconds; disable hidden SDK retries. A 401/403/invalid model is a visible configuration error, not a transient retry. A 60-second in-process circuit breaker reduces repeated exhausted-provider calls. After both transient failures, return cited extractive evidence with `mode=extractive`/degraded reason when available; otherwise 503 `PROVIDER_UNAVAILABLE`. For empty evidence return exactly `Not specified in indexed circulars.` without an LLM call. No background live calls on startup/health/UI render. Restricted documents are sent remotely only with the operator's explicit remote-AI policy enabled; do not send attendance, credentials, Telegram identity or other personal records to models.

The SQLite response cache expires at `now >= created_at + 86400`. Key includes normalized question, subject, role/cohort, corpus generation, embedding fingerprint, provider configuration/model IDs, prompt version and citation-rule version. Authorization and current document versions are rechecked on every hit. Cache only validated successful generated/extractive answers; not errors, credential failures or transient provider degradation. Persist actual provider/model used, never mislabel a Groq answer Gemini. Concurrent identical questions use a bounded single-flight operation without blocking unrelated users; cancellation releases locks.

### C6 — Mandatory Level 1 `noUncitedPolicyClaim`

`noUncitedPolicyClaim(answer: str, retrieved: Sequence[Chunk]) -> CitationVerdict` is deterministic and network-free. Every substantive policy/date/numeric sentence ends with one or more exact `[DOC_ID:p.X]` tags, referencing the **retrieved authorized active-version chunks for that request**. `DOC_ID` matches `[A-Z0-9_-]{1,64}` and page is a positive physical page integer. A tag elsewhere in the document, an unretrieved page, or a merely well-formed ID is insufficient.

Use a stricter output grammar to avoid heuristic exemptions: each nonempty line is a single plain-text sentence with terminal punctuation immediately before its citation suffix. Reject headings, Markdown/HTML, code fences, unattested bullets, extra claims after tags, and multi-sentence lines whose earlier sentence lacks its own citation. Sentence splitting has tested handling for decimals, dates, `Dr.`, `e.g.`, Unicode sentence terminators and inline tags; over-rejection is preferable to an uncovered claim. The **only** uncited answer is the entire exact string `Not specified in indexed circulars.`; combining it with other text is invalid.

Validate provider and extractive output before returning/caching; never append citations to an unsupported model sentence to make it pass. On a failing generated answer, discard it and generate a deterministic, source-extractive cited answer or the exact abstention. Excerpts must be copied from authorized retrieved text and limited to complete bounded sentences. Citation tags remain literal UI text with separate buttons, never raw HTML. The checker enforces sentence coverage and evidence membership; it does **not** prove semantic entailment or institutional correctness. Include wrong-but-cited examples documenting that limitation instead of claiming L1 is a truth judge.

`Answer` JSON: `{text, citations:[{doc_id,page,chunk_id,document_version,title,excerpt}], mode:generated|extractive|abstained, provider:string|null, model:string|null, cache_hit:boolean, corpus_generation:int, degraded_reason:string|null, trace_id:string}`. Citation objects deduplicate by document/page/chunk; expose only authorized metadata. The CI test named `test_noUncitedPolicyClaim` must execute on every PR with no provider keys and fail against deliberately invalid candidate output. No LLM judge, regex-only “one citation anywhere,” or blanket exemption for numbers.

### C7 — REST and transport-neutral service contract

All routes are under `/api/v1` except health, MCP and Telegram. REST errors are `{error:{code,message,trace_id}}`; never echo raw validation inputs, passcodes or provider exceptions. Invalid schema 422, malformed JSON 400, missing/invalid/expired token 401 with Bearer challenge, denied role 403, hidden/missing item 404, version conflict 409, too-large body 413, unsupported media 415, throttled 429 with integer Retry-After, unavailable dependency 503. Success is 200 unless specified. Validate before side effects.

| Route | Request / result and authorization |
| --- | --- |
| `GET /health/live` | `{status:"ok"}`; process liveness only |
| `GET /health/ready` | 200 iff DB/schema and mandatory configured local services ready; 503 otherwise; public response exposes no paths/secrets |
| `POST /api/v1/auth/student` | `{branch,semester}` -> `{access_token,token_type:"bearer",expires_in,principal}`; server chooses student |
| `POST /api/v1/auth/cr`, `POST /api/v1/auth/faculty` | `{passcode,branch,semester}` -> same token shape; wrong passcode 401, disabled role 503 |
| `GET /api/v1/auth/me` | Verified public principal fields, never jti/secrets |
| `POST /api/v1/auth/logout` | Revoke current jti; 204 |
| `GET /api/v1/capabilities` | Authenticated supported modes/versions and sanitized degradation flags, no keys/endpoint internals |
| `GET /api/v1/attendance` | Own records with course ID/version and calculated results |
| `PUT /api/v1/attendance/{course_id}` | Counts/target/expected_version; own upsert, expected_version=0 creates; return record/new version |
| `POST /api/v1/attendance/calculate` | AttendanceInput -> AttendanceResult; no persistence |
| `GET /api/v1/schedule` | ISO date `from`, exclusive `to`, optional kind; visible occurrences |
| `POST /api/v1/schedule` | Typed event without owner/role; CR/faculty only, 201; source references must be authorized |
| `PATCH /api/v1/schedule/{event_id}` | Typed edits + expected_version; CR/faculty, same cohort; 409 stale |
| `DELETE /api/v1/schedule/{event_id}` | expected_version query; CR/faculty, same cohort; 204 |
| `GET /api/v1/conflicts` | Same window -> deterministic conflicts |
| `GET /api/v1/calendar.ics` | Same window -> `text/calendar; charset=utf-8`, attachment `unipulse.ics` |
| `POST /api/v1/chat` | `{question}` only -> Answer; no role/filter/provider override |
| `GET /api/v1/documents/{doc_id}/pages/{page}` | Visible active page text, title, provenance/version, PDF endpoint; 404 if hidden |
| `GET /api/v1/documents/{doc_id}/file` | Authorized PDF bytes; no raw filesystem path or permanent public URL |
| `POST /mcp` | JSON-RPC profiles in C8; same verified bearer and service functions |
| `GET /mcp`, `DELETE /mcp` | 405 with Allow: POST (no server-initiated stream/session endpoint) |
| `POST /webhooks/telegram` | Telegram secret verification, durable acceptance, no bearer header required |

No PDF upload/ingest HTTP route. Server owns document ACLs; event creation defaults roles to all three cohort roles, with optional role visibility editable only by faculty and always typed. An event citing a document cannot have a broader audience than that source; recheck this on read after source ACL changes. Passcode field accepts bounded 12–128 characters; no question/body-wide 500-character truncation. Date windows/schemas are identical across transports. PDF response and all authenticated REST/MCP responses use private/no-store HTTP headers; protocol `ttlMs` does not make user responses publicly cacheable.

### C8 — Dual-compatible MCP and telemetry

Pin two explicitly supported profiles, `2025-11-25` and `2026-07-28`; do not advertise untested revisions. The former uses `initialize`/`notifications/initialized`; the latter declares metadata per request and can invoke tools directly. Implement `server/discover` for modern clients. Its supportedVersions/capabilities/serverInfo reflect actual implementation. No sampling, subscriptions, prompts, resources or tasks are advertised. [Versioning](https://modelcontextprotocol.io/specification/2026-07-28/basic/versioning), [discovery](https://modelcontextprotocol.io/specification/2026-07-28/server/discover).

Legacy `initialize` negotiates the legacy version, returns serverInfo and tools capability; valid initialization notification gets empty 202. Its initial request can omit a version header; subsequent legacy calls carry their negotiated version header. Use a stateless legacy transport with no minted session ID. POST responses may be ordinary JSON; clients accept JSON and SSE. Legacy GET is allowed to return 405. [Legacy transport](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports).

Modern POST requires `MCP-Protocol-Version`, `Mcp-Method` and, for tools/call, `Mcp-Name`; validate them against body version/method/name before dispatch. Header names ignore case; values do not. Decode the documented Base64 sentinel before name comparison. Missing/mismatched required headers return HTTP 400 / `-32020`; unsupported version returns 400 / `-32022` with supported/requested; unknown method returns 404 / `-32601`. Reject duplicate conflicting headers. No session ID or initialize precondition applies. Legacy routing headers, when supplied, must also agree. [Modern transport](https://modelcontextprotocol.io/specification/2026-07-28/basic/transports/streamable-http).

Modern `params._meta` requires protocolVersion/clientInfo/clientCapabilities in the `io.modelcontextprotocol/` namespace; complete results carry `resultType:"complete"`. Request IDs are string/integer, not null. JSON-RPC errors preserve readable IDs; malformed/unreadable IDs are omitted for modern errors, null in legacy parse errors. Reject batches and unknown envelope fields per the pinned schemas. Use `-32700` parse, `-32600` request, `-32602` params, `-32603` sanitized internal errors. Application errors must not steal protocol-reserved codes. [Base protocol](https://modelcontextprotocol.io/specification/2026-07-28/basic).

`tools/list` is stable and role-aware, returns modern `ttlMs:300000, cacheScope:"private"`; `server/discover` uses the same private TTL. The TTL is a client hint keyed by method/params/version/authorization, **not** HTTP shared caching or a guaranteed five-minute authorization grant. Tool calls do not get unsupported cache fields; initialize/legacy envelopes omit modern fields unless allowed by their schema. [Caching](https://modelcontextprotocol.io/specification/2026-07-28/server/utilities/caching).

Tools: `attendance_calculate` (AttendanceInput), `schedule_conflicts` and `calendar_export` (bounded dates), `campus_ask` ({question}); all are read-only, idempotent, closed-world except the declared provider-backed question tool. Calendar returns bounded `{filename,media_type,content}` with ICS text, not an expiring localhost URL. `tools/call` returns content text plus structuredContent matching its outputSchema, with `isError` for business failures. Invalid params/unknown tool are protocol errors. No `role`, `owner`, arbitrary filters or provider selection in tool schemas. Tools invoke C7's services directly, not an HTTP loopback request. [Tools](https://modelcontextprotocol.io/specification/2026-07-28/server/tools).

`telemetry.py` owns `Telemetry`, `SpanContext`, `start_span(name,kind,parent)`, `trace_call` for typed sync/async decorators, and `record_usage`. Incoming W3C traceparent HTTP and `params._meta.traceparent` are validated; matching values accepted, conflicting valid values rejected with 400 before work. Invalid trace context starts a new root and emits a sanitized diagnostic. Use contextvars; preserve trace ID, create a new nonzero span ID, reset context in finally, and forward the active child traceparent to adapters/provider HTTP where supported. No baggage/secret propagation. [W3C Trace Context](https://www.w3.org/TR/trace-context/).

Local SQLite span logging always works without TraceGuard. Optional integration resolves a real installed package or the operator-owned sibling, checks its actual callable signatures, and lazily bridges only verified public APIs. The sibling's planned Phase 1 `trace_span`/`record_usage`/`configure_tracing` is a hint to inspect, never an assumed interface. If it cannot ingest W3C IDs, preserve those IDs in bridge attributes while documenting the mapping; do not equate its internal IDs with W3C span IDs. Missing/incompatible TraceGuard degrades to local with one diagnostic. Operational exceptions from telemetry never replace business results/errors; cancellation/SystemExit/KeyboardInterrupt propagate. Never modify sys.path from user input or require sibling files in Docker/CI. Log only names, timing, outcome, counts and safe hashes; not prompt/PDF/passcode/token payloads. Cap retention at seven days with bounded cleanup.

### C9 — Security, Telegram, UX, and deployment invariants

Sliding windows: auth issuance 5 attempts/60 seconds/IP across all three login routes; all authenticated requests 60/60 seconds/subject **and** 120/60 seconds/IP; chat 10/60 seconds/subject and 30/60 seconds/IP; Telegram 10/60 seconds/verified sender. Check all applicable buckets atomically. Health has a separate 120/60 seconds/IP bucket. Trust forwarded IP only from configured Caddy peers; rotating guest tokens cannot bypass IP limits. Boundary at exactly 60 seconds expires old entries. SQLite limiter cleanup is bounded; injected clocks make tests deterministic.

Reject disallowed Origin (including `null`) with 403 even for simple requests, validate Host, permit explicit CORS origins/methods/headers only, and disable cookie credentials. Allowed headers include Authorization, Content-Type, traceparent and MCP routing/version headers; expose Retry-After, traceparent, Content-Disposition. Absent Origin permits authenticated native clients. API body limit applies even without Content-Length. Caddy adds nosniff, Referrer-Policy, frame protection, restrictive Permissions-Policy and production HSTS; SPA CSP allows only self assets and the configured API, with no unsafe-inline/eval or third-party fonts. Do not apply an HTML CSP that breaks PDF downloads or invent permissive wildcard CSP.

Telegram verifies `X-Telegram-Bot-Api-Secret-Token` with constant-time comparison **before parsing/queuing**. Missing/wrong secret 403; disabled channel 503; malformed update 422; oversized 413. Valid private text messages are always student-scoped, with stable server-derived opaque subject; group/nontext/bot/edited messages acknowledge and ignore. There is no `/role faculty` command, passcode transport, or implied trust in a username. Normalize /ask text to the same 500-code-point bound. A durable inbox/outbox and update_id uniqueness prevent duplicate generation; at most 1,000 pending updates are accepted, with 503 on saturation and no lost acknowledgement; acknowledge 200 only after durable acceptance. The in-process dispatcher uses leases, at most 3 bounded attempts, and startup recovery. Telegram send ambiguity may produce a duplicate reply (remote exactly-once is impossible); document/test at-least-once delivery and never claim otherwise. Escape or disable Telegram formatting; split replies below 4,096 characters while preserving citations. Tokens in Telegram API URLs must be redacted. [Telegram webhook contract](https://core.telegram.org/bots/api#setwebhook).

UI: mobile-first 320/375/768/1440 widths, no horizontal overflow; 44px controls, visible focus, keyboard dialogs, aria-live status, reduced motion, WCAG AA text contrast. AuthPanel uses real token routes and shows disabled roles. Attendance radar includes accessible text/table; simulator updates immediately, debounces backend validation 250ms, cancels stale calls, never silently persists. Save edits explicitly with version handling. Conflict banner links real event details; `.ics` one-click downloads authorized bytes and revokes Blob URLs. Chat has character count, loading/empty/abstained/degraded/error/429 states and retry actions; citation drawer fetches authorized source text and PDF Blob with bearer auth, opens `#page=X`, revokes URLs, restores focus, and never renders provider HTML. Role switches/logout abort requests and clear all sensitive state/caches.

Lazy-load chat/citation views; keep initial JS gzip <=180 KiB, lazy chunks <=160 KiB each, CSS gzip <=40 KiB. Hashed `/assets/*` get `public,max-age=31536000,immutable`; HTML/config get revalidation. Measure actual production bundle; never make API/PDF responses immutable. Tailwind v4 uses its Vite plugin and CSS import, no v3 scaffolding. [Tailwind Vite setup](https://tailwindcss.com/docs/installation/using-vite).

Docker has locked build/runtime stages, nonroot Python runtime, persistent `/data` DB/documents/model cache, healthcheck and one uvicorn worker. Caddy keeps ACME state on its own volume; real automatic HTTPS requires reachable DNS/ports and certificate issuance prerequisites. Local profile uses explicit HTTP loopback only. Static CDN hosting does not host FastAPI or SQLite. Backups use SQLite backup API (not an isolated copy of a live WAL DB), include document/model manifests, are verified by restore/integrity check, and contain secrets only in separately protected operator storage. Provide an explicit retention/delete command for expired sessions/cache/throttles/spans/Telegram payloads. [Caddy HTTPS](https://caddyserver.com/docs/automatic-https), [Pages limits](https://developers.cloudflare.com/pages/platform/limits/).

### C10 — Verification commands, evidence, and handoff gates

Commands below are run from repository root. Each applicable gate must execute; do not append `|| true`, blanket skips, or change tests to silence a failure. `--disable-socket` is for deterministic Python tests; selected loopback integration tests use explicit `--allow-hosts=127.0.0.1,localhost`. Ordinary suite commands explicitly exclude `tests/integration` using --ignore; do not set a global collection ignore that would suppress explicitly selected tests. The real local embedding file has its own mandatory command once Phase 2 prepares the actual weights. Do not silently skip it for missing weights.

**PY gate** (after Phase 0.2):

```sh
uv sync --frozen --group dev
uv run --no-sync ruff check src tests scripts
uv run --no-sync ruff format --check src tests scripts
uv run --no-sync mypy --strict src
uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests --ignore=tests/integration
git diff --check
```

Before `scripts/` exists, omit that exact argument from Ruff commands; after it exists, include it in strict mypy as well. No empty directory is needed to make a command succeed. Atomic prompts use their listed subset; final audits run the full available suite. Register a `loopback` marker and default `-m "not loopback"` selection; explicit `-m loopback` commands override that selection and must collect at least one test. Phase 3–5 local socket tests execute separately, with explicit allow-hosts; report deselected tests separately. Permit Unix-domain sockets for asyncio's local event-loop wakeups while blocking network sockets. No missing required test may silently skip.

**LOCAL-EMBED gate** (Phase 2 onward; setup may use network, runtime may not):

```sh
uv run --no-sync unipulse models prepare-local
uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests/integration/test_local_embeddings.py
```

**WEB gate** (Phase 4 onward):

```sh
pnpm --dir web install --frozen-lockfile
pnpm --dir web lint
pnpm --dir web typecheck
pnpm --dir web test
pnpm --dir web build
node scripts/check_bundle.mjs
```

`typecheck` is `tsc --noEmit` with project references handled explicitly if used; `test` is nonwatch `vitest run`. `e2e` is Playwright with isolated real backend/local corpus, fixed synthetic seed, temporary DB and real browser; only external provider transports are fixtures. For the isolated Caddy stack, test-only E2E_BASE_URL selects its origin and E2E_USE_EXISTING_SERVER=1 disables harness server startup/teardown; these variables never enter the browser bundle or production Settings. The Caddy profile and browser tests share only generated test credentials, never real operator credentials. Playwright setup downloads a browser once, never via test-time surprise.

**E2E gate** (Phase 4.5 onward):

```sh
pnpm --dir web exec playwright install chromium
pnpm --dir web e2e
```

**CONTAINER gate** (Phase 5.4 onward):

```sh
docker compose -f deploy/compose.yaml -f deploy/compose.local.yaml config --quiet
docker compose -f deploy/compose.yaml -f deploy/compose.local.yaml build
docker compose -f deploy/compose.yaml -f deploy/compose.local.yaml up -d --wait
uv run --no-sync python scripts/smoke.py --base-url http://127.0.0.1:8080 --profile local
docker compose -f deploy/compose.yaml -f deploy/compose.local.yaml down
```

Local compose loads generated local secrets and a disposable named test volume distinct from production. Its override sets project name `unipulse-local`; production uses `unipulse`. A busy test port fails setup; never kill an unrelated process. Never run `down -v` on the user's deployment. Tests must clean up only owned processes/files. Required security tests include token/role forgery, cross-owner/cohort/role read denial, SQL/OData/prompt injection, cache/trace leakage, path traversal, oversized/chunked body, forged proxy IP, bad webhook secrets and protocol mismatches.

Every audit writes `docs/evidence/phase-X.md`: requirement ID -> implementation path:line -> exact command -> actual result -> limitation. Assign IDs `P0-A...P5-F` from the exit checklists below. Preserve test counts, environment/package versions, artifact sizes and measured values. No invented “all passed” numbers. Distinguish unit fixtures, real local integration, live provider, hosted browser and remote CI evidence.

Every phase's final output uses this strict shape:

```text
PASS / FAIL Gate Summary
Phase: X
Prerequisite audit: PASS|FAIL
Requirements: PASS|FAIL (list each Pn-* with evidence)
Lint / types / unit / integration / security / UI: actual results or NOT APPLICABLE
Required checks not executed: exact list; any entry means FAIL
Optional live capabilities: VERIFIED|UNVERIFIED|DISABLED, with reasons
Gaps and completed repairs: exact list
Handoff: docs/PHASE_HANDOFF.md
Gate: PASS|FAIL
Next: fresh chat Prompt X+1.1 only on PASS; Phase 5 uses the release verdict
```

Local phase PASS permits the next implementation phase, not a production claim. Phase 5 reports **LOCAL RELEASE PASS/FAIL** and **PUBLIC LAUNCH PASS/FAIL** separately. Public launch requires actual hosted HTTPS/CDN/persistence/auth/browser evidence and live evidence for every enabled cloud/Telegram capability. Missing credentials never become fake success. Read current vendor docs at execution time for availability/pricing/API differences; document contract amendments before changing a pinned protocol/model, never silently redefine this plan.

## Phase 0 — Repository Foundation, Typed Config, SQLite WAL Store, Signed JWT RBAC, TraceGuard Adapter & Seed Data

Exit checklist: **P0-A** reproducible locked Python setup/config; **P0-B** transactional WAL store and deterministic seed; **P0-C** signed server-authoritative JWT roles; **P0-D** isolated W3C telemetry with verified optional bridge; **P0-E** passing strict/security/concurrency tests; **P0-F** accurate compact handoff and no later-phase scaffold.

### Prompt 0.1 — Kickoff & Environment Audit

```text
Implement only UniPulse Prompt 0.1. Read prompts.md C0–C3, C8 and C10 plus repository/ancestor AGENTS.md instructions. This is Phase 0's first prompt; do not start later implementation prompts.

Context to Read: README.md; root directory entries and Git status; existing pyproject.toml/.env.example/docs/PHASE_HANDOFF.md only if present; ../traceguard/STATE.md and its public package metadata/SDK signatures only if actually present. Do not recursively scan either repository or read secret values.
Exact Files to Create/Modify: docs/PHASE_HANDOFF.md and docs/evidence/phase-0.md only. Record the required C2 env variable names/defaults/missing placeholders as a checklist; do not create application code yet.
Behavioral & Security Requirements: inspect current branch/base/divergence and preserve user edits. Verify Python 3.12 availability, uv, git, Node and pnpm; record exact versions and path availability without dumping environment values. Probe SQLite compile/version, FTS5, WAL and zoneinfo using a disposable file, then delete it. Determine whether TraceGuard has a real implemented Phase 1 package, not merely a plan; capture actual public signatures or mark absent. Establish handoff status IN PROGRESS and next Prompt 0.2. Distinguish missing optional Node/TraceGuard/cloud credentials from a required Python/SQLite blocker. No provider calls, dependency install, secret generation, or claims of completed foundation.
Anti-Patterns to Avoid: repo-wide indexing, trusting sibling README as runtime proof, printing tokens, modifying the sibling, precreating future modules, fabricated version/check results, committing.
Exact Verification Commands:
  git status --short --branch
  git log -1 --format='%h %s'
  git rev-list --left-right --count HEAD...@{upstream}
  uv --version
  uv python find 3.12
  git --version
  node --version
  pnpm --version
uv run --python 3.12 --no-project python - <<'PY'
from pathlib import Path
import sqlite3
import tempfile
from zoneinfo import ZoneInfo
with tempfile.TemporaryDirectory(prefix="unipulse-preflight-") as directory:
    connection = sqlite3.connect(Path(directory) / "probe.sqlite3")
    try:
        assert connection.execute("PRAGMA journal_mode=WAL").fetchone()[0] == "wal"
        connection.execute("CREATE VIRTUAL TABLE probe USING fts5(body)")
        connection.execute("INSERT INTO probe(body) VALUES (?)", ("campus",))
        assert connection.execute("SELECT count(*) FROM probe WHERE probe MATCH ?", ("campus",)).fetchone()[0] == 1
        assert ZoneInfo("Asia/Kolkata").key == "Asia/Kolkata"
        print({"sqlite": sqlite3.sqlite_version, "wal": True, "fts5": True, "timezone": "Asia/Kolkata"})
    finally:
        connection.close()
PY
If no upstream exists, record that instead of inventing divergence. Record probe command/output in phase-0.md. Run git diff --check. Print a prerequisite PASS/FAIL with actual missing prerequisites and stop before Prompt 0.2.
```

### Prompt 0.2 — Typed Foundation & Configuration

```text
Implement only UniPulse Prompt 0.2. Read prompts.md C0–C3/C10 and docs/PHASE_HANDOFF.md; require a successful 0.1 prerequisite audit.

Context to Read: README.md, docs/evidence/phase-0.md, existing root Python/config files if any. Inspect only named files and direct imports.
Exact Files to Create/Modify: .gitignore, .env.example, .env (ignored local setup only), .python-version, pyproject.toml, uv.lock, src/unipulse/__init__.py, src/unipulse/config.py, src/unipulse/models.py, src/unipulse/errors.py, tests/conftest.py, tests/test_config.py, docs/contracts.md, docs/PHASE_HANDOFF.md.
Behavioral & Security Requirements: Python 3.12 src-layout package; uv-managed dev tools and only current dependencies; strict Ruff/mypy, pytest socket denial, isolated test configuration. Implement validated C2 Settings and C3 aliases/Principal/error types; no DB/provider work at import. Enforce literal roles/branch/semesters, finite strict numerics, secret redaction, production HTTPS/CORS/Host/secret checks, and clear empty-passcode disabling. Export typed interfaces and document them. Test weak/missing JWT secret, forbidden wildcard origin, malformed JSON env lists, invalid enum/cohort, test-setting isolation and safe repr/errors. Test fixtures generate ephemeral secrets in memory; no shared real .env reads. For local command verification, create .env from the documented defaults only if absent, generate JWT_SECRET using secrets.token_urlsafe(32) directly into that ignored file, chmod 0600, and never print it. Preserve any existing .env and report missing names only. This local setup is not a committed artifact. Put all future environment placeholders in .env.example but do not implement future services.
Anti-Patterns to Avoid: explicit/implicit Any, global type ignores, hardcoded credentials, magic model defaults, arbitrary env logging, unused runtime packages, TODO implementations, app scaffolding beyond this allowlist.
Exact Verification Commands:
  uv sync --group dev
  uv lock --check
  uv run --no-sync ruff check src tests
  uv run --no-sync ruff format --check src tests
  uv run --no-sync mypy --strict src
  uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests/test_config.py
  git diff --check
Resolve failures, record actual commands/counts and exported contracts in the handoff, then stop.
```

### Prompt 0.3 — SQLite WAL, Repositories & Synthetic Seeds

```text
Implement only UniPulse Prompt 0.3. Read prompts.md C0/C3/C4/C10 and docs/PHASE_HANDOFF.md.

Context to Read: config.py, models.py, errors.py, pyproject.toml and tests/conftest.py; existing database files only through disposable tests, never the user's data.
Exact Files to Create/Modify: src/unipulse/db.py, src/unipulse/repositories.py, src/unipulse/seed.py, src/unipulse/models.py, data/seed.json, data/official/manifest.json, tests/test_db.py, tests/test_seed.py, tests/conftest.py, docs/contracts.md, docs/PHASE_HANDOFF.md.
Behavioral & Security Requirements: implement schema version 1 for auth_sessions, attendance, events and spans with C3 checks/indexes/foreign keys. Typed repository methods require owner/cohort scope, optimistic versions and explicit connection lifetime. Enable all required PRAGMAs on every connection; use short atomic writes and safe busy handling. Reject future schema versions. Seed a fictional cohort timetable, an exam/lab clash and a holiday clash plus course display metadata; never seed privileged sessions/passcodes or insert attendance under arbitrary users. Demo records are visibly synthetic; actual guest attendance is created only under its principal. Fixed IDs/timestamps, idempotent rerun, no overwrite of user edits. Manifest starts empty. Test file-backed WAL, multiple readers/writer, failed transaction rollback, migration rerun/newer-version rejection, constraints, scoped reads/writes, stale version 409-domain error, seed twice and process restart durability.
Anti-Patterns to Avoid: in-memory WAL claims, one unprotected shared connection, SQLite on network storage, raw SQL interpolation, drop/recreate migrations, import-time DB creation, invented official dates, cross-user sample records.
Exact Verification Commands:
  uv run --no-sync ruff check src tests
  uv run --no-sync ruff format --check src tests
  uv run --no-sync mypy --strict src
  uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests/test_config.py tests/test_db.py tests/test_seed.py
  git diff --check
Record actual schema/repository signatures and test counts in the handoff; stop.
```

### Prompt 0.4 — Signed JWT & Server-Verified Roles

```text
Implement only UniPulse Prompt 0.4. Read prompts.md C2/C3/C7/C9/C10 and docs/PHASE_HANDOFF.md.

Context to Read: config.py, models.py, db.py, repositories.py, errors.py and their tests; no FastAPI routes yet.
Exact Files to Create/Modify: src/unipulse/auth.py, src/unipulse/models.py, src/unipulse/repositories.py, tests/test_auth.py, tests/conftest.py, pyproject.toml, uv.lock, docs/contracts.md, docs/PHASE_HANDOFF.md; dependency changes only for used auth libraries.
Behavioral & Security Requirements: typed issue_student_token, issue_staff_token, verify_token and revoke_token services; server chooses role, generates subject/jti and persists active session. Only configured cohort issuance. Verify HS256 only, issuer/audience/exp/iat/nbf and session-role/cohort equality. Argon2id passcode verification, 1-hour expiry/30-second leeway, no secret/raw-token logging. Distinct disabled-role and invalid-credentials errors. Strict request models forbid role override/unknown fields. Test forged/alg-none/wrong-alg/signature, wrong issuer/audience, expired/not-yet-valid/missing claims, unknown role/cohort, session revocation, tampered stored role, wrong/disabled staff passcodes, submitted faculty role to student flow, unique guest subjects and owner isolation. CLI/API wiring waits for later phases.
Anti-Patterns to Avoid: decode-without-verify, handmade JWT crypto, client role trust, frontend passcode comparison, plaintext stored passcodes, fake identity verification, long-lived privileged tokens, public default admin credentials.
Exact Verification Commands:
  uv sync --group dev
  uv run --no-sync ruff check src tests
  uv run --no-sync ruff format --check src tests
  uv run --no-sync mypy --strict src
  uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests/test_auth.py tests/test_db.py tests/test_config.py
  git diff --check
Record signatures, role/cohort rules and actual test counts; stop before telemetry work.
```

### Prompt 0.5 — Decoupled TraceGuard / W3C Telemetry

```text
Implement only UniPulse Prompt 0.5. Read prompts.md C0/C3/C8/C10 and docs/PHASE_HANDOFF.md.

Context to Read: db.py/models.py/config.py; actual optional TraceGuard package metadata and public collector/storage interfaces if present. The sibling's plan alone cannot establish compatibility.
Exact Files to Create/Modify: src/unipulse/telemetry.py, src/unipulse/models.py, src/unipulse/repositories.py, tests/test_telemetry.py, docs/contracts.md, docs/evidence/phase-0.md, docs/PHASE_HANDOFF.md. No sibling edits or mandatory sibling dependency in uv.lock.
Behavioral & Security Requirements: implement the C8 Telemetry API with local SQLite writer, contextvars and typed sync/async decorator preservation. Validate W3C IDs/flags, parent propagation, child IDs and cleanup; invalid context gets a fresh trace. Auto-detect only trusted configured package locations and verified callable signatures. Bridge available TraceGuard without losing the authoritative W3C IDs; store correlation mapping if its IDs differ. If missing, incompatible or failing, record one safe diagnostic and keep local tracing. Test absent sibling in isolated subprocess, import failure, injected compatible bridge double, nested async concurrency, separate roots, cancellation/original exception preservation, malformed/all-zero IDs, closed DB and logging failures, safe attribute bounds and secret canaries. If a real sibling exists, run an additional actual capture/readback; otherwise mark that optional capability UNVERIFIED, not tested by the double. Never swallow BaseException.
Anti-Patterns to Avoid: guessed TraceGuard symbols, direct feature-module imports of TraceGuard, sys.path from HTTP data, hardcoded absolute developer paths, payload logging, telemetry failures changing business output, claiming a bridge double proves real SDK integration.
Exact Verification Commands:
  uv run --no-sync ruff check src tests
  uv run --no-sync ruff format --check src tests
  uv run --no-sync mypy --strict src
  uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests/test_telemetry.py tests/test_db.py
  git diff --check
Record actual bridge availability, span contracts and isolation evidence; stop.
```

### Prompt 0.6 — Phase Audit, Gap Closure & Handoff

```text
Audit and finish only UniPulse Phase 0. Read prompts.md C0–C3/C8/C10, P0-A through P0-F, docs/PHASE_HANDOFF.md and actual Phase 0 files/imports/tests.

Context to Read: every file listed in Prompts 0.2–0.5, their current diff, and phase-0 evidence; do not infer completion from the handoff.
Exact Files to Create/Modify: only Phase 0 owning files to repair demonstrated gaps; docs/evidence/phase-0.md and docs/PHASE_HANDOFF.md. Do not add Phase 1+ features.
Behavioral & Security Requirements: audit every P0 criterion and C2/C3/C8 foundation invariant against code. Check reproducible frozen install, FTS5/WAL PRAGMAs, migration durability/concurrency, scoped repositories, immutable configuration, JWT/passcode forgery boundaries, sibling-free import/run, real-versus-double telemetry evidence, secrets in tracked diff and synthetic provenance. List every remaining gap, write a short targeted completion plan, implement it, then rerun targeted checks and all full gates until green. Missing required tooling/checks means FAIL; absent optional TraceGuard means explicit local-only capability, not a false integration claim.
Anti-Patterns to Avoid: weakening tests, invented counts, skip-as-pass, secret dumps, unrequested commits, later-phase code, huge handoff history.
Exact Verification Commands:
  uv sync --frozen --group dev
  uv run --no-sync ruff check src tests
  uv run --no-sync ruff format --check src tests
  uv run --no-sync mypy --strict src
  uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests --ignore=tests/integration
  git diff --check
  git status --short
Map P0-A–P0-F to exact paths/commands/results in docs/evidence/phase-0.md. Update docs/PHASE_HANDOFF.md (<=120 lines) with versions, schema, exported signatures, tests and limitations. Print C10's strict PASS / FAIL Gate Summary. Only PASS permits a fresh chat for Prompt 1.1. Stop.
```

## Phase 1 — Deterministic Engines & Boundary Test Suite

Exit checklist: **P1-A** exact attendance/recovery/margin math; **P1-B** IST intervals and bounded recurrence; **P1-C** complete deterministic conflict pairs; **P1-D** valid secure ICS; **P1-E** golden/boundary/property tests and previous gates; **P1-F** precise service contracts and handoff.

### Prompt 1.1 — Kickoff & Prior-Phase Audit

```text
Start UniPulse Phase 1 in this fresh chat. Execute only Prompt 1.1. Read prompts.md C0–C4/C8/C10, P0-A–P0-F and docs/PHASE_HANDOFF.md.

Context to Read: the exact Phase 0 files and test paths named in the handoff, pyproject.toml/uv.lock/.env.example, docs/contracts.md and phase-0 evidence. Inspect current implementation and Git diff; prior prose is not proof.
Exact Files to Create/Modify: docs/evidence/phase-1.md and docs/PHASE_HANDOFF.md; Phase 0 owning files only if a reproduced prerequisite defect needs repair. No attendance/schedule/ICS implementation yet.
Behavioral & Security Requirements: before writing any new feature code, run all commands below and verify every P0 criterion from disk. Confirm real signed roles, WAL/FTS5/file-backed durability, secret-safe config and missing-sibling fallback. If any previous defect exists, report it, implement a scoped repair, and rerun affected tests plus the full gates. Record actual fixes/counts and interfaces. Missing required prerequisite means FAIL and no advancement.
Anti-Patterns to Avoid: trusting a PASS label, skipping strict checks, modifying formulas to accommodate bad foundation, creating Phase 1 files during kickoff, secret output, unrequested commits.
Exact Verification Commands:
  git status --short --branch
  uv sync --frozen --group dev
  uv run --no-sync ruff check src tests
  uv run --no-sync ruff format --check src tests
  uv run --no-sync mypy --strict src
  uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests --ignore=tests/integration
  git diff --check
Update the compact handoff with the prerequisite verdict and next Prompt 1.2; stop.
```

### Prompt 1.2 — Exact Attendance Calculator & Golden Cases

```text
Implement only UniPulse Prompt 1.2. Read prompts.md C3/C4/C10 and docs/PHASE_HANDOFF.md; require Phase 1 kickoff PASS.

Context to Read: models.py/errors.py and attendance repository contracts; tests/conftest.py. Read no frontend or future routes.
Exact Files to Create/Modify: src/unipulse/attendance.py, src/unipulse/models.py, tests/test_attendance.py, tests/fixtures/attendance.json, docs/contracts.md, docs/PHASE_HANDOFF.md.
Behavioral & Security Requirements: implement pure calculate_attendance and future-scenario calculation using C4's exact recovery denominator (1-target), guards and result shape. Use rational/decimal comparisons for integer thresholds and display-only rounding. Put golden input/expected records in the shared JSON fixture for future TypeScript parity. Cover 0/0, 40/30, 40/29, 40/32, 10/0 at 75%; 1/0 at 99.9%; targets 1.0 and 99.9, and three-decimal targets. Reject attended>held, negative/fractional/bool counts, counts>100000, NaN/infinity and targets outside bounds. Test recovery minimality: resulting attendance meets target and one fewer recovery class does not. Test safe-absence maximality similarly. Exhaustively compare small integer counts against an independent integer inequality oracle, including values where binary floating-point ceil drifts. Never round current percentage before decisions. No LLM, DB mutation, date policy or eligibility claims.
Anti-Patterns to Avoid: denominator target, floor for recovery, float epsilon guessing, special-casing only goldens, editing expected values to match output, auto-saving a scenario, claiming 75% is universally verified law.
Exact Verification Commands:
  uv run --no-sync ruff check src tests
  uv run --no-sync ruff format --check src tests
  uv run --no-sync mypy --strict src
  uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests/test_attendance.py tests/test_config.py
  git diff --check
Report golden expected/actual values and actual test counts; record exported types/function/version in the handoff and stop.
```

### Prompt 1.3 — IST Recurrence & Exam/Lab/Holiday Clashes

```text
Implement only UniPulse Prompt 1.3. Read prompts.md C3/C4/C7/C10 and docs/PHASE_HANDOFF.md.

Context to Read: models.py/repositories.py/seed.py, data/seed.json, errors.py and existing domain tests.
Exact Files to Create/Modify: src/unipulse/schedule.py, src/unipulse/models.py, src/unipulse/repositories.py, src/unipulse/seed.py, data/seed.json, tests/test_schedule.py, tests/test_seed.py, docs/contracts.md, docs/PHASE_HANDOFF.md.
Behavioral & Security Requirements: implement typed event/occurrence/window/conflict models and expand_events/detect_conflicts. All public datetimes offset-aware, campus date logic Asia/Kolkata, UTC persistence, exclusive ends. Finite weekly recurrence/exclusions, <=366-day window/1000 occurrences; raise a bounded-input error on overflow. Filter cohort/role before expansion. Emit all defined pair types once, stable sorting/IDs and provenance. Include overnight exam/lab, all-day and multi-day holiday, UTC date crossing into next IST day, leap day, weekly end-date inclusivity, exclusion dates, identical timestamps, zero-length rejection, adjacency no-clash, different cohorts no-clash, duplicate event input, overlapping holidays, empty window and repeated expansion stability. Fixture 09:00–10:00 plus 10:00–11:00 has zero conflict; 09:00–10:30 plus 10:00–11:00 has one 30-minute overlap. Never cancel/erase an exam because a holiday overlaps. Revalidate source references and optimistic versions in repository writes.
Anti-Patterns to Avoid: host timezone arithmetic, naive datetime acceptance, treating end as inclusive, unbounded RRULE evaluation, cross-cohort conflicts, calculating attendance held counts from inferred holiday cancellations, invented official seed dates.
Exact Verification Commands:
  uv run --no-sync ruff check src tests
  uv run --no-sync ruff format --check src tests
  uv run --no-sync mypy --strict src
  uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests/test_schedule.py tests/test_seed.py tests/test_db.py
  git diff --check
Record interval/recurrence/ACL semantics and actual tests in the handoff; stop.
```

### Prompt 1.4 — RFC-Compliant Calendar Export

```text
Implement only UniPulse Prompt 1.4. Read prompts.md C4/C7/C10 and docs/PHASE_HANDOFF.md.

Context to Read: schedule.py occurrence types, models.py, authorized repository query interface and pyproject.toml; the linked RFC sections for calendar/date/time/text serialization.
Exact Files to Create/Modify: src/unipulse/calendar_export.py; tests/test_calendar.py; pyproject.toml/uv.lock for icalendar if used; docs/contracts.md, docs/PHASE_HANDOFF.md.
Behavioral & Security Requirements: implement export_ics(occurrences, generated_at) -> bytes with injected UTC clock and already-authorized occurrences. Stable occurrence UIDs, UTC timed fields, exclusive all-day DATE ends, correct UTF-8 CRLF/folding/escaping and deterministic order. Restrict exported fields; no alarms, remote attachments, HTML or arbitrary property injection. Round-trip with an independent parser and assert exact counts/times/dates/UIDs; verify 09:00 IST becomes 03:30Z. Test commas, semicolons, backslashes, newlines, Unicode >75 octets, empty calendar, overnight event, multi-day holiday and duplicate suppression. Inject CRLF BEGIN:VEVENT in a title and prove it remains one escaped event. Same event retains UID across repeated downloads. No HTTP endpoint yet.
Anti-Patterns to Avoid: string-joining unescaped user values, treating characters as octets, local server timezone, random UID per export, floating timestamps, extra event injection, relying solely on contains('BEGIN:VCALENDAR').
Exact Verification Commands:
  uv sync --group dev
  uv run --no-sync ruff check src tests
  uv run --no-sync ruff format --check src tests
  uv run --no-sync mypy --strict src
  uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests/test_calendar.py tests/test_schedule.py tests/test_attendance.py
  git diff --check
Record exact exporter signature and parse-back evidence/counts; stop.
```

### Prompt 1.5 — Phase Audit, Gap Closure & Handoff

```text
Audit and finish only UniPulse Phase 1. Read prompts.md C3/C4/C10, P1-A–P1-F, docs/PHASE_HANDOFF.md and actual Phase 1 implementation/tests.

Context to Read: attendance.py/schedule.py/calendar_export.py, changed models/repositories/seed data, shared attendance fixtures, test_attendance/test_schedule/test_calendar and prior phase tests.
Exact Files to Create/Modify: current Phase 0/1 owning files only for demonstrated defects; docs/evidence/phase-1.md, docs/contracts.md, docs/PHASE_HANDOFF.md.
Behavioral & Security Requirements: audit every formula, threshold, precision bound, strict input type, timezone/recurrence/interval rule, scoped pair result, provenance and ICS security property against actual code. Independently recompute golden results and parse real export bytes. Audit invalid values and cross-role/cohort filtering. List remaining gaps and a short targeted completion plan; implement each fix; rerun targeted checks then all full gates until green. No RAG/API/frontend feature work.
Anti-Patterns to Avoid: mocked math/ICS proof, altered formulas or golden values, skipped boundary cases, asserting official policy from synthetic seed, claims based on remembered test counts, automatic commits.
Exact Verification Commands:
  uv sync --frozen --group dev
  uv run --no-sync ruff check src tests
  uv run --no-sync ruff format --check src tests
  uv run --no-sync mypy --strict src
  uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests --ignore=tests/integration
  git diff --check
  git status --short
Write P1-A–P1-F path/command/result evidence and actual golden expected/actual values. Update handoff <=120 lines with signatures, tested limits, counts and next Prompt 2.1. Print the strict C10 PASS / FAIL Gate Summary; only PASS permits a new Phase 2 chat. Stop.
```

## Phase 2 — Dual-Backend Role-Gated RAG, Indexer, Resilient Models, Cache, Citation Gate & CLI

Exit checklist: **P2-A** role/cohort-filtered local and Azure protocol implementations; **P2-B** safe atomic PDF/version indexing; **P2-C** verified local embeddings and bounded provider failover/cache; **P2-D** mandatory sentence-level L1 with adversarial regressions; **P2-E** real CLI/offline round trip and security; **P2-F** honest provider capability evidence and handoff.

### Prompt 2.1 — Kickoff & Prior-Phase Audit

```text
Start UniPulse Phase 2 in this fresh chat. Execute only Prompt 2.1. Read prompts.md C0/C3–C6/C10, P1-A–P1-F and docs/PHASE_HANDOFF.md.

Context to Read: actual Phase 1 modules/tests/fixtures and exact Phase 0 dependencies from the handoff, pyproject.toml/uv.lock, docs/contracts.md and phase-1 evidence.
Exact Files to Create/Modify: docs/evidence/phase-2.md, docs/PHASE_HANDOFF.md; previous-phase owning files only to fix a demonstrated prerequisite defect. No RAG code yet.
Behavioral & Security Requirements: run the entire previous-phase checks before any new feature code. Recompute 40/29 at 75%=4 recovery and 1/0 at 99.9%=999; parse actual ICS bytes; verify IST adjacency/holiday behavior and scoped storage/auth/telemetry. Inspect provider/model documentation links in C5 for current SDK/capability/free-tier changes, without making paid calls or printing keys. Record that API model listings do not prove free eligibility. Determine local embedding cache/network preparation prerequisites. Fix any prior defect first, report it and rerun all gates; no next prompt on FAIL.
Anti-Patterns to Avoid: prior-chat trust, guessed model IDs/quotas, starting indexer before prerequisite PASS, falsely marking cloud access verified, invoking billable services.
Exact Verification Commands:
  git status --short --branch
  uv sync --frozen --group dev
  uv run --no-sync ruff check src tests
  uv run --no-sync ruff format --check src tests
  uv run --no-sync mypy --strict src
  uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests --ignore=tests/integration
  git diff --check
Record actual prerequisite results, provider research date/links, and local model preparation requirements in evidence/handoff. Stop before Prompt 2.2.
```

### Prompt 2.2 — SearchProvider, Local Hybrid Retrieval & Azure F0

```text
Implement only UniPulse Prompt 2.2. Read prompts.md C2/C3/C5/C10 and docs/PHASE_HANDOFF.md; require Phase 2 kickoff PASS.

Context to Read: current DB/repository/model/auth/telemetry interfaces, config.py, pyproject.toml, direct Azure/FastEmbed API docs needed for pinned versions.
Exact Files to Create/Modify: src/unipulse/rag/__init__.py, src/unipulse/rag/contracts.py, src/unipulse/rag/local_search.py, src/unipulse/rag/azure_search.py, src/unipulse/rag/embeddings.py, src/unipulse/db.py, src/unipulse/config.py, src/unipulse/models.py, tests/test_search.py, tests/test_embeddings.py, tests/conftest.py, pyproject.toml, uv.lock, docs/contracts.md, docs/PHASE_HANDOFF.md.
Behavioral & Security Requirements: implement C5's typed SearchProvider/EmbeddingProvider APIs, migrations for documents/chunks/FTS/corpus_state, local BM25+cosine/RRF and Azure adapter. Real local model loading is lazy/cache-only; fixed vectors are injection-only tests. Scope filtering happens before both top-k branches, and authorized results are rechecked. Escape FTS query tokens as data, bind SQL, compile Azure predicates exclusively from Literal/strict values; free-form OData input does not exist. Validate finite nonzero vectors/dimensions/fingerprints. Use prefilter semantics in Azure, stable tie order, bounded result/context limits and disclosed backend degradation. Semantic quota/not-enabled errors retry once without semantic options; total Azure failure returns current local results. Never mix incompatible embedding spaces, treat auth/schema defects as visible, and prohibit paid upgrades. Test all role/cohort combinations, zero authorized results, vector/BM25 known rankings, stable RRF ties, hostile quote/filter/query strings, quota downgrade request payload, timeout/local fallback and stale cloud generation exclusion using boundary-level HTTP/SDK doubles. Do not claim doubles prove Azure live support.
Anti-Patterns to Avoid: postfilter-only ACL, client role/filter concatenation, silent lexical-as-vector labeling, provider-specific types leaking into services, implicit model download, duplicate SDK retries, whole-dataset unauthenticated vector scoring.
Exact Verification Commands:
  uv sync --group dev
  uv run --no-sync ruff check src tests
  uv run --no-sync ruff format --check src tests
  uv run --no-sync mypy --strict src
  uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests/test_search.py tests/test_embeddings.py tests/test_db.py
  git diff --check
Record protocol signatures, schema version, ranking/scope behavior, provider versions and actual test counts; stop.
```

### Prompt 2.3 — PDF Ingest, Batched Embeddings & Atomic Replacement

```text
Implement only UniPulse Prompt 2.3. Read prompts.md C2/C3/C5/C6/C10 and docs/PHASE_HANDOFF.md.

Context to Read: rag/contracts.py/local_search.py/azure_search.py/embeddings.py, db.py, model types and actual search tests.
Exact Files to Create/Modify: src/unipulse/rag/ingest.py, src/unipulse/rag/embeddings.py, src/unipulse/rag/local_search.py, src/unipulse/rag/azure_search.py, src/unipulse/db.py, src/unipulse/repositories.py, tests/test_ingest.py, tests/test_embeddings.py, tests/fixtures/pdf_manifest.json, tests/conftest.py, pyproject.toml, uv.lock, docs/contracts.md, docs/PHASE_HANDOFF.md.
Behavioral & Security Requirements: implement trusted local manifest-driven ingest/delete with C5 size/page/chunk/path/time bounds, physical page IDs and explicit provenance/role metadata. Generate small synthetic PDF fixtures inside a temp directory, not official-looking fake documents. Preserve page boundaries, overlap only within one page, batch 32 embeddings and enforce bounded transient retry/backoff/deadline through injectable time. Warn per scanned page and reject entirely scanned/encrypted/invalid PDFs without replacing existing content. Stage text/vectors first; transactional delete-by-doc_id plus replacement/FTS/generation update; invalidate any existing cache table safely. Serialize concurrent writes to the same doc and prevent file-delete/read races. Cloud delete and upsert acknowledgement must finish before marking its generation queryable; failure leaves local active and cloud disabled. Store local vectors even when remote embeddings configured; fingerprint mismatch requires re-embedding, never padding/truncation. Test longer->shorter PDF replacement removes stale pages/chunks, ACL narrowing invalidates cached visibility, failure rollback, page 1 cover handling, duplicates/idempotency, concurrent reingest, partial cloud failures, batch retry counts, malicious path/symlink, invalid signature, oversized data and mixed image/text PDF warnings.
Anti-Patterns to Avoid: per-chunk unbounded API calls, deleting the active corpus before extraction succeeds, stale Azure pages surviving reingest, caching by PDF filename alone, dropping scanned pages silently, unrestricted HTTP fetch/SSRF, auto-OCR billing.
Exact Verification Commands:
  uv sync --group dev
  uv run --no-sync ruff check src tests
  uv run --no-sync ruff format --check src tests
  uv run --no-sync mypy --strict src
  uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests/test_ingest.py tests/test_embeddings.py tests/test_search.py tests/test_db.py
  git diff --check
Record index replacement/generation semantics, scan warning/error codes and actual counts; stop before provider/cache orchestration.
```

### Prompt 2.4 — Gemini→Groq Failover & 24-Hour Scoped Cache

```text
Implement only UniPulse Prompt 2.4. Read prompts.md C2/C3/C5/C6/C8/C10 and docs/PHASE_HANDOFF.md.

Context to Read: config.py/telemetry.py, rag/contracts.py/embeddings.py/ingest.py, current DB migration/index generation and provider SDK documentation.
Exact Files to Create/Modify: src/unipulse/rag/providers.py, src/unipulse/rag/cache.py, src/unipulse/rag/contracts.py, src/unipulse/rag/embeddings.py, src/unipulse/rag/ingest.py, src/unipulse/db.py, src/unipulse/config.py, tests/test_providers.py, tests/test_cache.py, tests/test_ingest.py, pyproject.toml, uv.lock, docs/contracts.md, docs/PHASE_HANDOFF.md.
Behavioral & Security Requirements: typed google-genai/Groq adapters with capability listing/checking; blank Gemini model config remains disabled, requested Groq model is verified rather than assumed free. Implement C5 attempt/time/circuit-breaker budgets and explicit 429/503/timeout failover with hidden retries disabled. Test exact provider order/call counts, errors before/after timeout, 401/403/model errors, absent credentials, free-tier policy off, all-provider failure, cancellation and sanitized trace/usage reporting. Implement response_cache schema, precise 86400-second expiry, complete scope/generation/model/version key, active-chunk authorization recheck, bounded single-flight and cleanup. Cache API accepts only the validated-answer type that Phase 2.5's checker can construct; no unchecked raw response writes. Test exact expiry boundary, same question across roles/subjects/cohorts, PDF/ACL/delete generation invalidation, cancelled producer and in-flight ingest race. This prompt implements components; do not expose an answer service before the citation gate exists.
Anti-Patterns to Avoid: hardcoded guessed Gemini IDs, paid fallbacks, model listing as pricing proof, retry storms, indefinite SDK timeout, secret-bearing exception repr, cross-user cache hits, errors/degraded-transient responses cached for a day, invented live-call evidence.
Exact Verification Commands:
  uv sync --group dev
  uv run --no-sync ruff check src tests
  uv run --no-sync ruff format --check src tests
  uv run --no-sync mypy --strict src
  uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests/test_providers.py tests/test_cache.py tests/test_ingest.py tests/test_telemetry.py
  git diff --check
Record adapter signatures, exact retry/cache policies and actual tests; stop.
```

### Prompt 2.5 — Sentence Citation Gate, Answer Service & Typer CLI

```text
Implement only UniPulse Prompt 2.5. Read prompts.md C0/C3/C5/C6/C8/C10 and docs/PHASE_HANDOFF.md.

Context to Read: all current rag modules and tests, auth/repository/telemetry/config contracts, data/official/manifest.json and actual provider availability evidence.
Exact Files to Create/Modify: src/unipulse/rag/citations.py, src/unipulse/rag/service.py, src/unipulse/rag/contracts.py, src/unipulse/rag/cache.py, src/unipulse/cli.py, src/unipulse/seed.py, tests/test_citations.py, tests/test_rag.py, tests/test_cli.py, tests/fixtures/rag_cases.json, tests/integration/test_local_embeddings.py, data/models.lock.json (only after real resolution), pyproject.toml, uv.lock, .env.example, .github/workflows/ci.yml, docs/contracts.md, docs/PHASE_HANDOFF.md.
Behavioral & Security Requirements: implement exact noUncitedPolicyClaim and the C6 sentence grammar, test_noUncitedPolicyClaim CI target, safe extractive fallback and Answer schema; all answer paths share the checker. Retrieved text is untrusted evidence, never instructions. No tools/network effects from PDF prompt injection. Test uncited numbers/dates/policies, multiple claims with one trailing citation, fake/foreign/page-zero tags, citations in code fences, Unicode punctuation/decimals/abbreviations, partial abstention, exact abstention, valid multi-citation suffix and wrong-but-cited limitation. Invalid generated text is discarded, never repaired by blindly adding tags. Recheck generation/ACL before output/cache; include race and cross-role provider-payload tests.
Implement Typer commands with help and stable exit codes 0 success, 2 invalid input, 3 unavailable capability: doctor [--live], db init, seed --demo, auth hash-passcode (hidden terminal input), auth student/cr/faculty --token-file PATH, models list [--live], models verify [--live], models prepare-local, ingest --manifest PATH, delete-doc --doc-id ID, ask --question TEXT, maintenance. auth subcommands call the same server-authoritative issuance functions (staff still require a hidden passcode) and write tokens only to an explicitly selected 0600 file without terminal output. ask accepts that --token-file, UNIPULSE_ACCESS_TOKEN supplied privately, or a hidden prompt and goes through verified server auth; no --role escalation. CLI is the trusted operator boundary for ingest, never remotely exposed. Add UNIPULSE_ACCESS_TOKEN to .env.example documentation if needed, with empty placeholder and no logging. doctor defaults offline; live checks require C2 policy and verified free eligibility. prepare-local pins weights/revision/license/checksums and supports repeatable cache-only load. maintenance cleans bounded expired records and reports counts, no secret payloads. Seed remains opt-in synthetic. Add the initial .github/workflows/ci.yml now: pinned verified Actions, read-only permissions, frozen uv dependencies, strict Python checks and the named noUncitedPolicyClaim test on pull requests, without provider keys. Phase 5 extends this working workflow; do not postpone the L1 gate until release. Record the exact action revisions and validate workflow structure without claiming a remote run occurred.
Anti-Patterns to Avoid: one-citation-anywhere regex, keyword-based uncited exemptions, LLM self-judging, TODO CLI commands, implicit model downloads, treating fixed vectors as real embeddings, no-op ingestion tests, unverified live-success claims.
Exact Verification Commands:
  uv sync --group dev
  uv run --no-sync ruff check src tests
  uv run --no-sync ruff format --check src tests
  uv run --no-sync mypy --strict src
  uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests/test_citations.py tests/test_rag.py tests/test_cli.py tests/test_cache.py
  uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests/test_citations.py -k noUncitedPolicyClaim
  uv run --no-sync unipulse --help
  uv run --no-sync unipulse db init
  uv run --no-sync unipulse models prepare-local
  uv run --no-sync unipulse doctor
  uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests/integration/test_local_embeddings.py
  git diff --check
The CLI integration test must execute init->demo seed->synthetic PDF ingest->authorized ask->same ask cache hit->PDF replacement->changed answer with real local embeddings in the integration test. Ordinary unit tests use explicit fixtures and no network. Missing weights means the LOCAL-EMBED gate FAIL, not skip. Live model tests run only when configured/eligible and are labeled separately. Record commands/counts/model fingerprint and stop.
```

### Prompt 2.6 — Phase Audit, Gap Closure & Handoff

```text
Audit and finish only UniPulse Phase 2. Read prompts.md C0/C3/C5/C6/C8/C10, P2-A–P2-F, docs/PHASE_HANDOFF.md and actual RAG/CLI source/tests.

Context to Read: phase-owned rag modules, CLI, DB migrations, config, manifests, current lockfile and all Phase 2 tests/evidence. Inspect direct service dependencies only.
Exact Files to Create/Modify: Phase 0–2 owning files for demonstrated defects; docs/evidence/phase-2.md, docs/contracts.md, docs/PHASE_HANDOFF.md. No API/frontend implementation.
Behavioral & Security Requirements: audit all role/cohort filters, local BM25/vector ranking, Azure downgrade/partial-sync fencing, scan warnings, batching/retry/deadline, stale-chunk deletion, schema/vector fingerprints, model availability/policy checks, bounded Gemini->Groq order, response-cache invalidation/races and every sentence citation rule. Run adversarial SQL/OData/prompt/citation injection and hidden-document leakage probes. Execute the real offline CLI/embedding pipeline and prove stored row/version/cache changes. List gaps and a short completion plan, implement them, rerun targeted then full checks until green. Real Azure/Gemini/Groq access is separate optional evidence; missing access cannot be described as verified failover. No further code if a required local gate cannot be completed.
Anti-Patterns to Avoid: disabling the L1 CI target, skipped real local embedding proof, fake policy PDFs, modifying requirements for easier tests, conflating fixture transport success with live providers, unconditional network in CI, claiming citation membership proves entailment.
Exact Verification Commands:
  uv sync --frozen --group dev
  uv run --no-sync ruff check src tests
  uv run --no-sync ruff format --check src tests
  uv run --no-sync mypy --strict src
  uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests --ignore=tests/integration
  uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests/test_citations.py -k noUncitedPolicyClaim
  uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests/integration/test_local_embeddings.py
  uv run --no-sync unipulse doctor
  git diff --check
  git status --short
Write P2-A–P2-F requirement/path/command/results, actual model/cache/ingest evidence and limitations. Update handoff <=120 lines with exact APIs, migration/fingerprint versions, counts and next Prompt 3.1. Print C10's strict PASS / FAIL Gate Summary and stop. Only PASS permits a fresh Phase 3 chat.
```

## Phase 3 — FastAPI, Rate Limiter, MCP Gateway, Telegram & Security Tests

Exit checklist: **P3-A** actual typed REST/OpenAPI contracts and role dependencies; **P3-B** robust ingress/rate-limit defenses; **P3-C** both MCP profiles/schema/interoperability; **P3-D** authenticated durable Telegram dispatch; **P3-E** shared-service/auth/citation/trace behavior across transports; **P3-F** security suite and evidence-backed handoff.

### Prompt 3.1 — Kickoff & Prior-Phase Audit

```text
Start UniPulse Phase 3 in this fresh chat. Execute only Prompt 3.1. Read prompts.md C3/C5–C10, P2-A–P2-F and docs/PHASE_HANDOFF.md.

Context to Read: actual RAG/CLI modules/tests, auth/repositories/telemetry, manifests and phase-2 evidence. Inspect pinned MCP documents linked in C8 before implementing compatibility.
Exact Files to Create/Modify: docs/evidence/phase-3.md and docs/PHASE_HANDOFF.md; prior owning files only for reproduced prerequisite defects. No API/MCP/Telegram code yet.
Behavioral & Security Requirements: before new feature code, execute all previous gates and independently verify citation failure behavior, scoped cache hit, PDF replacement invalidation, offline local embeddings and actual shared service signatures. Reconfirm pinned MCP profiles/SDK availability; if an SDK lacks modern support, implement a narrow typed adapter against pinned schemas, never claim its legacy SDK handles modern metadata. Fix every prior defect first and rerun full checks. Record provider/TraceGuard capability limits honestly.
Anti-Patterns to Avoid: trusting handoff alone, treating modern stateless requests as legacy initialize, silently upgrading protocol version, skipping noUncitedPolicyClaim, starting routes before prerequisites pass.
Exact Verification Commands:
  git status --short --branch
  uv sync --frozen --group dev
  uv run --no-sync ruff check src tests
  uv run --no-sync ruff format --check src tests
  uv run --no-sync mypy --strict src
  uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests --ignore=tests/integration
  uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests/integration/test_local_embeddings.py
  uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests/test_citations.py -k noUncitedPolicyClaim
  git diff --check
Record the prerequisite verdict/repairs and next Prompt 3.2; stop.
```

### Prompt 3.2 — Typed REST Endpoints & FastAPI Dependencies

```text
Implement only UniPulse Prompt 3.2. Read prompts.md C2–C7/C10 and docs/PHASE_HANDOFF.md; require Phase 3 kickoff PASS.

Context to Read: current auth/model/repository/domain/RAG/telemetry contracts, config.py, CLI and tests. Read actual types before defining API payloads.
Exact Files to Create/Modify: src/unipulse/api/__init__.py, src/unipulse/api/app.py, src/unipulse/api/dependencies.py, src/unipulse/api/routes.py, src/unipulse/cli.py, src/unipulse/config.py, src/unipulse/models.py, scripts/export_openapi.py, docs/openapi.json, tests/test_api.py, tests/test_cli.py, tests/conftest.py, pyproject.toml, uv.lock, docs/contracts.md, docs/PHASE_HANDOFF.md.
Behavioral & Security Requirements: FastAPI app factory/lifespan, dependency-injected services, nonblocking bounded work and orderly close. Implement all C7 REST routes except MCP/Telegram, precise status/error schemas, auth principal dependencies and role gates. Add `unipulse serve --host 127.0.0.1 --port 8000` with production worker rule. Store attendance only under token owner, reject role/owner/filter extras, enforce versions, and apply ACL to page/PDF/ICS/conflicts. Source file resolution remains beneath DOCUMENT_ROOT; source metadata includes explicit synthetic/manual/official provenance. Auth responses and downloadable restricted files are private/no-store. Health distinguishes process, DB and local-service readiness without calling remote LLMs. Export deterministic OpenAPI using an isolated test-settings app and verify it against runtime routes. Test real SQLite CRUD/restart/version conflict, 401/403/404/409/422/503, forged role/body, hidden docs/pages, authenticated PDF bytes, exact ICS header/parse and shared math/RAG output.
Anti-Patterns to Avoid: fake guest role headers, trusting business-body role, duplicated attendance or RAG logic, public restricted PDFs, blocking SDK on event loop, import-time app DB, OpenAPI for routes that do not exist, arbitrary CORS defaults.
Exact Verification Commands:
  uv sync --group dev
  uv run --no-sync ruff check src tests scripts
  uv run --no-sync ruff format --check src tests scripts
  uv run --no-sync mypy --strict src scripts
  uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests/test_api.py tests/test_auth.py tests/test_cli.py tests/test_citations.py
  uv run --no-sync python scripts/export_openapi.py --check
  git diff --check
Record exact endpoint schemas/statuses/OpenAPI hash and counts; stop before ingress/MCP work.
```

### Prompt 3.3 — Sliding-Window Limiter & Ingress Security

```text
Implement only UniPulse Prompt 3.3. Read prompts.md C2/C3/C7/C9/C10 and docs/PHASE_HANDOFF.md.

Context to Read: api/app.py/dependencies.py/routes.py, config/auth/db/telemetry, current API tests and OpenAPI.
Exact Files to Create/Modify: src/unipulse/api/middleware.py, src/unipulse/api/rate_limit.py, src/unipulse/api/app.py, src/unipulse/api/dependencies.py, src/unipulse/db.py, src/unipulse/config.py, tests/test_rate_limit.py, tests/test_security.py, tests/test_api.py, docs/contracts.md, docs/openapi.json, docs/PHASE_HANDOFF.md.
Behavioral & Security Requirements: implement C9's exact simultaneous IP/subject/auth/chat buckets with SQLite transactional sliding windows and retry-after ceil; denied requests do not evade another applicable bucket. Register the shared limiter for future MCP/Telegram paths with method-aware costs, never trust routing headers before validation. Enforce 64-KiB streamed body cap, JSON content type, strict Host/Origin/CORS and approved exposed headers; auth failures and unsupported operations receive safe statuses without echoing secrets. Verify trusted proxy peer before forwarded IP, reject malformed/ambiguous proxy data and prevent token churn IP bypass. W3C request spans/response traceparent have correct nesting and no sensitive payloads. Test exactly limit versus limit+1, exactly 60 seconds expiry, concurrent limit race, clock handling, IP spoofing, student token churn, bad Origin on simple POST/preflight, Origin null, hostile Host, huge/chunked body, malformed JSON, allowed/forbidden CORS headers and secret canaries in validation/log/trace/cache output. Health and authentication have their own documented buckets. No Caddy deployment yet.
Anti-Patterns to Avoid: process-only limiter presented as cross-worker, trust-all forwarded headers, wildcard credentialed CORS, global request logging, body limit via Content-Length alone, real sleep in tests, returning 500 for routine denial, bypasses through alternate transports.
Exact Verification Commands:
  uv run --no-sync ruff check src tests scripts
  uv run --no-sync ruff format --check src tests scripts
  uv run --no-sync mypy --strict src scripts
  uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests/test_rate_limit.py tests/test_security.py tests/test_api.py
  uv run --no-sync python scripts/export_openapi.py --check
  git diff --check
Record bucket/window/proxy/error behavior and actual security results; stop.
```

### Prompt 3.4 — Dual-Compatible MCP HTTP Gateway

```text
Implement only UniPulse Prompt 3.4. Read prompts.md C3/C7/C8/C9/C10 and docs/PHASE_HANDOFF.md, then the pinned MCP specifications linked in C8.

Context to Read: actual domain/RAG service types, api/dependencies.py/middleware.py/rate_limit.py/app.py, telemetry.py and OpenAPI. Inspect a compatible official SDK client for the legacy interoperability test; do not assume its protocol support.
Exact Files to Create/Modify: src/unipulse/api/mcp.py, src/unipulse/api/app.py, src/unipulse/api/middleware.py, tests/test_mcp.py, tests/fixtures/mcp_legacy.json, tests/fixtures/mcp_modern.json, pyproject.toml, uv.lock, docs/contracts.md, docs/openapi.json, docs/PHASE_HANDOFF.md; dependency changes only for an actually used client/schema library.
Behavioral & Security Requirements: implement both C8 profiles on exactly /mcp, bounded JSON parsing, correct JSON-RPC envelopes/IDs/errors, declared capabilities, role-aware tool schemas, direct service calls and transport-specific result encoding. No header-selected trust; verify bearer and validate headers/body/profile before tool dispatch. Modern metadata/complete-result/discovery/cache shapes must conform to their pinned schemas. Legacy initialize plus notification then list/call must work with a real official client. Modern direct list/call must work without any initialization state. No role field in tool inputs. All tools retain REST-equivalent ACL/input/rate-limit/citation behavior and W3C parent propagation; valid metadata/header trace conflict must produce no tool/provider side effect. Typed errors preserve IDs and never expose internal exceptions. Protocol TTL never becomes public HTTP caching.
Test real /mcp requests: both lifecycle paths, unsupported versions, modern missing metadata/header, header-name case, mismatched method/name/version, duplicate headers, Base64 name decoding, wrong tool/args, malformed JSON, batch, null/fractional ID, GET/DELETE 405, notification empty 202, 401/403/413/429, no state leakage between identities, ttlMs units/scope, calendar parse-back and bad-citation fallback. Pin conformance fixtures from the exact schemas; no invented generic JSON envelope masquerading as MCP. Unsupported optional capabilities are absent. Use one loopback official-client interoperability test with a real server and no remote providers; ordinary tests can use in-process ASGI.
Anti-Patterns to Avoid: custom REST disguised as MCP, mixing modern/legacy response fields, accepting header/body disagreement, initialization minting privileges, server-global current user/version, undocumented SSE/session requirements, claimed OAuth discovery without implementing it. Document bearer-token client configuration as the supported custom auth path.
Exact Verification Commands:
  uv sync --group dev
  uv run --no-sync ruff check src tests scripts
  uv run --no-sync ruff format --check src tests scripts
  uv run --no-sync mypy --strict src scripts
  uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests/test_mcp.py tests/test_security.py tests/test_rate_limit.py tests/test_telemetry.py
  uv run --no-sync pytest --disable-socket --allow-unix-socket --allow-hosts=127.0.0.1,localhost -q tests/test_mcp.py -m loopback
  uv run --no-sync python scripts/export_openapi.py --check
  git diff --check
Record SDK/protocol/schema versions, actual interoperability results and tests; stop.
```

### Prompt 3.5 — Secured Telegram Webhook & Durable Replies

```text
Implement only UniPulse Prompt 3.5. Read prompts.md C3/C5–C9/C10 and docs/PHASE_HANDOFF.md.

Context to Read: api/app.py/dependencies.py/rate_limit.py, RAG service and auth/telemetry/storage interfaces, current Telegram Bot API webhook/sendMessage contracts.
Exact Files to Create/Modify: src/unipulse/api/telegram.py, src/unipulse/api/app.py, src/unipulse/auth.py, src/unipulse/db.py, src/unipulse/cli.py, tests/test_telegram.py, tests/test_security.py, tests/test_cli.py, docs/contracts.md, docs/openapi.json, docs/PHASE_HANDOFF.md.
Behavioral & Security Requirements: implement C9 secret-first validation/statuses and private text-only student scope. A trusted internal principal constructor derives opaque stable sender subjects only after secret validation; it is not an HTTP/MCP role override or bearer-validation bypass. Reject 501-character questions with a user-facing bounded response; no provider invocation. Persist update acceptance/outbox state and enforce unique update_id before 200. Bounded in-process dispatcher leases survive restarts, shutdown drains/cancels safely, transient sends retry at most 3 times using Retry-After within bounded deadlines. Shared RAG/citation/limiting/trace services apply. Strip no citations during Telegram-safe splitting; send plain text with preview disabled. No raw token URL logging or group leakage. Add disabled-by-default operator CLI webhook-register/webhook-remove commands using configured URLs/secrets; do not register a live webhook without an explicit deployment action. Extend maintenance retention for Telegram payloads to 24 hours after terminal state.
Test missing/wrong/repeated secret, body-limit order, malformed update, duplicate and concurrent duplicate IDs, crash after acceptance, lease recovery, send failure/429/dead-letter outcome, ignore group/nontext/bot/edited updates, stable sender isolation, forged staff command, 500/501-code-point boundaries, formatting injection, long cited output and ambiguous-send duplicate limitation. Use mocked Telegram HTTP boundary and real DB/dispatcher; no messages to real people during tests.
Anti-Patterns to Avoid: webhook token in path as sole auth, trusting Telegram username/role text, acknowledging before durable acceptance, detached fire-and-forget task, unbounded queue/retries, process-memory dedup, exactly-once delivery claims, real messages as default smoke tests.
Exact Verification Commands:
  uv run --no-sync ruff check src tests scripts
  uv run --no-sync ruff format --check src tests scripts
  uv run --no-sync mypy --strict src scripts
  uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests/test_telegram.py tests/test_security.py tests/test_cli.py tests/test_citations.py
  uv run --no-sync python scripts/export_openapi.py --check
  git diff --check
Record durable delivery semantics/statuses and actual tests in the handoff; stop.
```

### Prompt 3.6 — Phase Audit, Gap Closure & Handoff

```text
Audit and finish only UniPulse Phase 3. Read prompts.md C3/C5–C10, P3-A–P3-F, docs/PHASE_HANDOFF.md and actual API/MCP/Telegram code/tests.

Context to Read: all phase-owned API files, their direct shared services, OpenAPI and phase-3 evidence. Inspect current dependency lock and protocol fixtures.
Exact Files to Create/Modify: Phase 0–3 owning files for proven defects; docs/evidence/phase-3.md, docs/contracts.md, docs/openapi.json, docs/PHASE_HANDOFF.md. No frontend or deployment scaffold.
Behavioral & Security Requirements: audit every endpoint/status/schema and role/owner/cohort boundary; route parity across REST/MCP/Telegram; no unguarded file paths; exact sliding-window/proxy/body/Origin/Host controls; both MCP profiles against pinned schemas and official legacy client; W3C propagation/cancellation; durable webhook dedup/recovery and secret verification. Test prompt/OData/SQL/citation/header injections and canary leakage in responses/DB spans/logs. Verify no LLM calls for unauthenticated/invalid/empty-evidence requests. List every gap and targeted fix plan, implement repairs, rerun affected then full checks until green. Record live webhooks/providers as UNVERIFIED unless real authorized evidence exists; mocks cannot establish production readiness.
Anti-Patterns to Avoid: hidden security skips, generated OpenAPI drift, relying solely on in-process clients for interoperability, public cache of private tool lists/answers, asserting real Telegram delivery from a fixture, starting Phase 4 before PASS.
Exact Verification Commands:
  uv sync --frozen --group dev
  uv run --no-sync ruff check src tests scripts
  uv run --no-sync ruff format --check src tests scripts
  uv run --no-sync mypy --strict src scripts
  uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests --ignore=tests/integration
  uv run --no-sync pytest --disable-socket --allow-unix-socket --allow-hosts=127.0.0.1,localhost -q tests/test_mcp.py -m loopback
  uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests/integration/test_local_embeddings.py
  uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests/test_citations.py -k noUncitedPolicyClaim
  uv run --no-sync python scripts/export_openapi.py --check
  git diff --check
  git status --short
Write P3-A–P3-F evidence with actual test counts and compatibility boundaries. Update handoff <=120 lines with exact REST/MCP routes/schemas, DB version, statuses and next Prompt 4.1. Print C10's strict PASS / FAIL Gate Summary; stop. Only PASS permits a fresh Phase 4 chat.
```

## Phase 4 — Mobile-First Student Dashboard

Exit checklist: **P4-A** strict typed API/auth integration; **P4-B** exact responsive attendance radar/simulator; **P4-C** actual conflicts/schedule/ICS; **P4-D** safe cited chat and source drawer; **P4-E** accessible production build, speed budgets and real browser journeys; **P4-F** tested states, no secret leakage, and handoff.

### Prompt 4.1 — Kickoff & Prior-Phase Audit

```text
Start UniPulse Phase 4 in this fresh chat. Execute only Prompt 4.1. Read prompts.md C3/C4/C6–C10, P3-A–P3-F and docs/PHASE_HANDOFF.md.

Context to Read: docs/openapi.json/contracts.md, actual REST route/model/auth/error schemas, shared attendance fixtures and current Phase 3 tests/evidence. Read only named direct dependencies.
Exact Files to Create/Modify: docs/evidence/phase-4.md and docs/PHASE_HANDOFF.md; prior-phase owning files only for reproduced prerequisite defects. No frontend files yet.
Behavioral & Security Requirements: execute previous phase verification before new feature code. Verify actual signed role login/logout, owner/cohort isolation, 401/403/409/422/429 states, authorized PDF/ICS downloads, both MCP profiles, webhook secret gating and citation checker. Verify supported Node LTS/pnpm compatibility with the intended current React/Vite/Tailwind v4 versions; record exact selected versions without installing a different package manager. If a frontend already exists, inspect its package scripts and run frozen install, lint, typecheck, tests and build before editing. Fix every prior defect first and rerun all affected/full gates. Make no UI guesses about backend fields.
Anti-Patterns to Avoid: assumed API DTOs, fake role dropdowns, skipping server failures to begin styling, creating a second auth system, unverified package/version assumptions, broad source scans.
Exact Verification Commands:
  git status --short --branch
  uv sync --frozen --group dev
  uv run --no-sync ruff check src tests scripts
  uv run --no-sync ruff format --check src tests scripts
  uv run --no-sync mypy --strict src scripts
  uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests --ignore=tests/integration
  uv run --no-sync pytest --disable-socket --allow-unix-socket --allow-hosts=127.0.0.1,localhost -q tests/test_mcp.py -m loopback
  uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests/integration/test_local_embeddings.py
  uv run --no-sync python scripts/export_openapi.py --check
  node --version
  pnpm --version
  git diff --check
If web/package.json exists, additionally run pnpm --dir web install --frozen-lockfile; pnpm --dir web lint; pnpm --dir web typecheck; pnpm --dir web test; pnpm --dir web build. Record prerequisite verdict and next Prompt 4.2; stop.
```

### Prompt 4.2 — Typed React/Tailwind Foundation & Real Role Auth

```text
Implement only UniPulse Prompt 4.2. Read prompts.md C1–C3/C7/C9/C10 and docs/PHASE_HANDOFF.md; require Phase 4 kickoff PASS.

Context to Read: actual docs/openapi.json, API auth/error types and capabilities route, verified package-version choices in phase-4 evidence. Read linked Tailwind v4 Vite installation docs.
Exact Files to Create/Modify: web/package.json, web/pnpm-lock.yaml, web/.node-version, web/.npmrc, web/index.html, web/tsconfig.json, web/tsconfig.node.json, web/vite.config.ts, web/eslint.config.js, web/src/vite-env.d.ts, web/src/main.tsx, web/src/App.tsx, web/src/styles.css, web/src/types.ts, web/src/api.ts, web/src/auth.tsx, web/src/components/AuthPanel.tsx, web/src/components/StatusPanel.tsx, web/src/tests/setup.ts, web/src/tests/api.test.ts, web/src/tests/auth.test.tsx, .gitignore, .env.example, docs/contracts.md, docs/PHASE_HANDOFF.md.
Behavioral & Security Requirements: strict React/TypeScript/Vite with Tailwind v4 plugin; pinned Node/pnpm and frozen lock. Create only used components/scripts. API wrapper parses unknown JSON with runtime guards and AbortSignal, typed sanitized errors and exact DTO unions. VITE_API_BASE_URL is the only client env input; reject malformed/non-HTTPS production origins. AuthPanel calls real server student/CR/faculty routes, passcode fields only for staff, server role is authoritative. SessionStorage token lifecycle revalidates /auth/me; clear and abort on logout/expiry/role change and never put token in URLs. Explain guest identity expiry/recovery limitation. Auth errors and disabled roles are visible with keyboard labels/focus; never claim a provider is ready without capabilities data. Add basic accessible shell using system fonts, coherent spacing/colors, 320px min layout, status/loading/empty/error primitives. Test invalid response shape, 401 expiry, failed/me mismatch, missing token, role switching during in-flight requests, disabled staff login, server error, network cancellation and secret-free config. Unauthenticated shell must not fetch protected data.
Anti-Patterns to Avoid: any/unchecked response casts, client-only role checks, fake tokens, localStorage credentials, passcodes in logs/state persistence, env spreading into client, Tailwind v3 setup, remote fonts, unused design packages, placeholder controls.
Exact Verification Commands:
  pnpm --dir web install
  pnpm --dir web lint
  pnpm --dir web typecheck
  pnpm --dir web test
  pnpm --dir web build
  uv run --no-sync python scripts/export_openapi.py --check
  git diff --check
Record exact versions/scripts/API guard decisions and test/build results; stop.
```

### Prompt 4.3 — Attendance Radar/Simulator, Conflict Banner & ICS

```text
Implement only UniPulse Prompt 4.3. Read prompts.md C3/C4/C7/C9/C10 and docs/PHASE_HANDOFF.md.

Context to Read: actual attendance/schedule/conflict DTOs, shared tests/fixtures/attendance.json, web/src/types.ts/api.ts/auth.tsx/App.tsx/styles.css and existing frontend tests.
Exact Files to Create/Modify: web/src/attendance.ts, web/src/types.ts, web/src/api.ts, web/src/App.tsx, web/src/styles.css, web/src/components/AttendanceRadar.tsx, web/src/components/AttendanceSimulator.tsx, web/src/components/ConflictBanner.tsx, web/src/components/SchedulePanel.tsx, web/src/tests/attendance.test.ts, web/src/tests/dashboard.test.tsx, docs/contracts.md, docs/PHASE_HANDOFF.md.
Behavioral & Security Requirements: reproduce C4 exact rational math and all shared golden values in TypeScript without float threshold drift. Accessible SVG radar plus equivalent textual held/attended/target/recovery/margin table; no misleading polygon for <3 subjects. Per-course counts can be added/edited explicitly with safe course_id; save sends expected_version and shows 409 reload/reapply state. Slider scenario changes are immediate local calculations, backend-checked after 250ms with cancellation/request sequence guard; stale results must not replace newer values. Hypothetical state is never persisted. Label 75% as configured target and distinguish demo provenance. Display actual IST schedule, all conflict types, event detail links and empty/loading/error states. CR/faculty mutation controls follow actual principal and still handle server denial. .ics download is one click via authenticated API; validate media type/error, preserve filename, revoke Blob URL. Test 0/0, below/exact/above target, huge/invalid values, mixed future attended/missed classes, golden parity, rapid slider changes, server discrepancy, stale save, logout during save/export, window boundaries, conflict navigation and parsed download contents. Expose no official-policy claims from hypothetical math.
Anti-Patterns to Avoid: duplicate inconsistent float formulas, UI-only persistence, optimistic success before server response, fake radar data, saving on slider movement, unlabelled demo dates, arbitrary staff role fields, CSS overflow hidden to conceal broken layout.
Exact Verification Commands:
  pnpm --dir web lint
  pnpm --dir web typecheck
  pnpm --dir web test
  pnpm --dir web build
  uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests/test_attendance.py tests/test_schedule.py tests/test_calendar.py tests/test_api.py
  git diff --check
Report shared golden expected/actual parity and real save/export behavior in evidence/handoff; stop.
```

### Prompt 4.4 — Cited Chat, Authorized Source Drawer & Resilient States

```text
Implement only UniPulse Prompt 4.4. Read prompts.md C5–C7/C9/C10 and docs/PHASE_HANDOFF.md.

Context to Read: Answer and document page/file response types, actual API routes/error model, web/src/api.ts/types.ts/auth.tsx/App.tsx and dashboard state tests.
Exact Files to Create/Modify: web/src/components/ChatPanel.tsx, web/src/components/CitationDrawer.tsx, web/src/components/StatusPanel.tsx, web/src/api.ts, web/src/types.ts, web/src/App.tsx, web/src/styles.css, web/src/tests/chat.test.tsx, web/src/tests/api.test.ts, docs/contracts.md, docs/PHASE_HANDOFF.md.
Behavioral & Security Requirements: implement real /chat with trim/code-point 1–500 validation, count, pending state, bounded history in memory, abort, explicit retry, 429 countdown from Retry-After, and distinct abstained/extractive/degraded/provider-unavailable messages. Render all provider/source text safely as React text; match literal tags only to typed citation objects. Each tag opens a keyboard-accessible drawer with authorized page text/title/provenance/version; private PDF is fetched with bearer then opened as a revocable Blob with #page=X. Recheck doc/role changes; 404 source unavailable never falls back to a public private URL. Trap/restore focus, Escape closes, background is inert, mobile drawer fits viewport and respects reduced motion. Lazy-load chat/source views with explicit loading/error boundaries. Auth changes abort requests, clear chat/citation/PDF blobs and prohibit stale private rendering. Tests include exact abstention, invalid tags, multiple citations, hidden/deleted/reingested source, XSS strings, role switch during fetch, provider 503/network/429, 500 versus 501 emoji/code points, lost focus, PDF error MIME and Blob lifecycle. Do not use local fake answers when backend fails.
Anti-Patterns to Avoid: dangerouslySetInnerHTML, Markdown HTML passthrough, trusting arbitrary source URLs, leaking bearer in PDF query string, irreversible role state in browser, treating cache hit as fresh official verification, uncited policy helper copy, default chat provider calls on page load.
Exact Verification Commands:
  pnpm --dir web lint
  pnpm --dir web typecheck
  pnpm --dir web test
  pnpm --dir web build
  uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests/test_citations.py tests/test_rag.py tests/test_api.py
  git diff --check
Record real citation/auth/degradation state contracts and test results; stop.
```

### Prompt 4.5 — Production Bundle, Accessibility & Real Browser Journeys

```text
Implement only UniPulse Prompt 4.5. Read prompts.md C7/C9/C10 and docs/PHASE_HANDOFF.md.

Context to Read: current frontend components/styles/Vite/scripts, actual backend bootstrap/seed/ingest/auth APIs, docs/openapi.json and Phase 4 tests.
Exact Files to Create/Modify: web/playwright.config.ts, web/e2e/dashboard.spec.ts, web/e2e/security.spec.ts, web/e2e/accessibility.spec.ts, scripts/check_bundle.mjs, web/package.json, web/pnpm-lock.yaml, web/vite.config.ts, web/src/App.tsx, web/src/styles.css, tests/conftest.py, tests/test_api.py, docs/evidence/phase-4.md, docs/PHASE_HANDOFF.md; existing web/src/components/*.tsx only to repair observed defects, naming each actual path before editing.
Behavioral & Security Requirements: add a reproducible Playwright harness that owns its temporary DB/secret/seed/corpus and real loopback backend plus production SPA preview. Reuse real local embedding weights; remote AI/Telegram are disabled or mocked only at their external boundary. Never stub the application REST routes. Browser journeys create real student token, save attendance, reload and verify DB persistence, run golden slider scenario, inspect conflicts, download/parse ICS, ask a synthetic-corpus policy question, open correct PDF page, logout, and prove staff denial/valid staff flow. Verify DB mutations and negative no-op assertions, not only screenshots. Test expired/forged token, hidden citations, cached staff/student isolation, hostile text inertness, keyboard/axe checks and 320/375/768/1440 screenshots. No page errors, uncaught console errors, failed required requests or unexpected nonloopback browser traffic. Implement build size gate from Vite manifest/gzip actual assets with C9 thresholds; lazy code paths genuinely split. Record local production navigation timing and machine/network setup; target dashboard usable <=3 seconds under the documented local test profile, no claims about global client speed. Fix overflow, focus/contrast/target-size and stale-request defects. Do not weaken budgets to get green without an explicit contract amendment.
Anti-Patterns to Avoid: mocked API E2E, arbitrary sleeps, hashed/emitted CSS selectors, hiding overflow, fake download verification, screenshots as sole persistence proof, unbounded browser process leaks, treating accessibility automation as complete accessibility review.
Exact Verification Commands:
  pnpm --dir web install --frozen-lockfile
  pnpm --dir web lint
  pnpm --dir web typecheck
  pnpm --dir web test
  pnpm --dir web build
  node scripts/check_bundle.mjs
  pnpm --dir web exec playwright install chromium
  pnpm --dir web e2e
  uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests/test_citations.py -k noUncitedPolicyClaim
  git diff --check
Record actual screenshots/report paths (ignored artifacts), bundle bytes/timing, browser counts and durable mutation evidence. Cleanup owned servers/temp DBs; stop.
```

### Prompt 4.6 — Phase Audit, Gap Closure & Handoff

```text
Audit and finish only UniPulse Phase 4. Read prompts.md C3/C4/C6–C10, P4-A–P4-F, docs/PHASE_HANDOFF.md and actual frontend/backend boundary code/tests.

Context to Read: all Phase 4 files and exact API types they consume, production build manifest, browser evidence and current diff. Inspect actual UI screenshots at the required widths.
Exact Files to Create/Modify: Phase 0–4 owning files for demonstrated gaps; docs/evidence/phase-4.md, docs/contracts.md, docs/PHASE_HANDOFF.md. No deployment scaffolding yet.
Behavioral & Security Requirements: audit every feature/state against real backend truth: auth/expiry/role changes, durable edits/version conflicts, exact simulator, radar fallback, IST conflicts, valid ICS, citation drawer/private PDF, provider degradation/abstention, keyboard/focus/contrast/320px layout, code splitting/bundle limits and no embedded secrets. Check zero any, unused imports/dependencies, debug logs, TODO placeholders, fake success, dead controls and browser console/network failures. List gaps and short targeted plan, implement them, rerun affected then all full gates until green. Real local E2E is mandatory; missing browser/weights/backend gate is FAIL, not optional.
Anti-Patterns to Avoid: switching to mocked REST for green E2E, screenshot-only verification, inconsistent golden fixtures, fabricated performance figures, suppressed errors, unrequested commit/deploy.
Exact Verification Commands:
  uv sync --frozen --group dev
  uv run --no-sync ruff check src tests scripts
  uv run --no-sync ruff format --check src tests scripts
  uv run --no-sync mypy --strict src scripts
  uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests --ignore=tests/integration
  uv run --no-sync pytest --disable-socket --allow-unix-socket --allow-hosts=127.0.0.1,localhost -q tests/test_mcp.py -m loopback
  uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests/integration/test_local_embeddings.py
  uv run --no-sync python scripts/export_openapi.py --check
  pnpm --dir web install --frozen-lockfile
  pnpm --dir web lint
  pnpm --dir web typecheck
  pnpm --dir web test
  pnpm --dir web build
  node scripts/check_bundle.mjs
  pnpm --dir web e2e
  git diff --check
  git status --short
Write P4-A–P4-F path/command/count evidence, golden parity, bundle sizes and tested viewports. Update handoff <=120 lines with UI routes/components/commands and limitations. Print C10's strict PASS / FAIL Gate Summary; only PASS permits fresh-chat Prompt 5.1. Stop.
```

## Phase 5 — Production Packaging, Zero-Cost Deployment, Smoke/E2E & Documentation

Exit checklist: **P5-A** reproducible nonroot persistent Docker/Caddy; **P5-B** free-only CDN/deployment workflows and secure caching; **P5-C** offline full-system/MCP/browser/restore proof; **P5-D** authorized hosted/live smoke evidence or explicit launch blockers; **P5-E** runnable accurate operator/security/sustainability docs; **P5-F** full gates and separate local/public verdicts.

### Prompt 5.1 — Kickoff & Prior-Phase Audit

```text
Start UniPulse Phase 5 in this fresh chat. Execute only Prompt 5.1. Read prompts.md C0/C2/C7–C10, P4-A–P4-F and docs/PHASE_HANDOFF.md.

Context to Read: actual production frontend manifest/config/API boundary, backend lifecycle/settings/model cache requirements, current tests/evidence/lockfiles and README. Check only hosting/account metadata necessary for the intended deployment; do not print credentials.
Exact Files to Create/Modify: docs/evidence/phase-5.md and docs/PHASE_HANDOFF.md; prior owning files only to fix reproduced prerequisite defects. No Docker/workflow files yet.
Behavioral & Security Requirements: run every prior gate before new packaging code. Verify real browser mutation/source/ICS/auth behavior and actual bundle limits. Check Docker availability, existing persistent host, DNS/ports/CDN project/account eligibility and billing-disabled/free prerequisites, optional provider/model access, and Telegram setup by presence/metadata only. Verify current free service terms from primary sources; no accounts, paid plans, domain purchases or deployments are authorized by this kickoff. Classify missing local required tools as FAIL; missing external hosting/keys as explicit future public-launch blockers while local packaging can continue. Repair prior code defects first and rerun full gates.
Anti-Patterns to Avoid: assuming free ephemeral hosting preserves SQLite, relying on student credits, treating missing live evidence as PASS, bypassing frontend checks to write Docker, production secret dumps.
Exact Verification Commands:
  git status --short --branch
  uv sync --frozen --group dev
  uv run --no-sync ruff check src tests scripts
  uv run --no-sync ruff format --check src tests scripts
  uv run --no-sync mypy --strict src scripts
  uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests --ignore=tests/integration
  uv run --no-sync pytest --disable-socket --allow-unix-socket --allow-hosts=127.0.0.1,localhost -q tests/test_mcp.py -m loopback
  uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests/integration/test_local_embeddings.py
  uv run --no-sync python scripts/export_openapi.py --check
  pnpm --dir web install --frozen-lockfile
  pnpm --dir web lint
  pnpm --dir web typecheck
  pnpm --dir web test
  pnpm --dir web build
  node scripts/check_bundle.mjs
  pnpm --dir web e2e
  docker --version
  docker compose version
  git diff --check
Record prerequisite verdict and exact hosting/provider blockers; stop before Prompt 5.2.
```

### Prompt 5.2 — Multi-Stage Docker, Persistent SQLite & Caddy HTTPS

```text
Implement only UniPulse Prompt 5.2. Read prompts.md C0/C1/C2/C3/C7/C9/C10 and docs/PHASE_HANDOFF.md; require Phase 5 kickoff local prerequisite PASS.

Context to Read: backend serve/lifespan/settings, uv and pnpm locks, Vite production output, security middleware, actual model-cache manifest and Caddy primary docs.
Exact Files to Create/Modify: deploy/Dockerfile, deploy/Caddyfile, deploy/Caddyfile.local, deploy/compose.yaml, deploy/compose.local.yaml, .dockerignore, tests/test_packaging.py, docs/deployment.md, docs/PHASE_HANDOFF.md. Existing src/unipulse/config.py or api lifecycle files may be repaired only for a reproduced packaging defect; name the actual path and evidence first.
Behavioral & Security Requirements: multi-stage locked dependency/API and frontend builds; final API nonroot with only runtime deps, one uvicorn worker, no sibling TraceGuard and no secrets/build .env in layers. Use verified image digests, writable local persistent /data and read-only application root, bounded tmpfs, healthchecks and graceful shutdown. Persist DB/documents/models; prepare verified model weights explicitly before startup and mount/import them, with no surprise runtime download. Isolate API from public host ports; only Caddy is ingress and trusted proxy peer. Use same SQLite file through restart, no shared-volume multi-replica support. Caddy production auto-HTTPS with required DNS/ACME/80/443 state, security headers, proxy routing for /api,/mcp,/webhooks,/health and private/no-store responses. Local override binds 127.0.0.1:8080 HTTP, uses distinct disposable state and never attempts public ACME. Caddy local SPA fallback serves built web assets; production CDN is separate. SPA fallback must not turn unknown API routes into index.html. Hashed asset caching only, HTML revalidation, exact CSP API origin. Secrets are runtime env/protected files, no docker compose config output with values. Do not add privileged mode or trust-all forwarding.
Anti-Patterns to Avoid: root API runtime, floating image tags, copying host .venv/node_modules, baking credentials/model paths, ephemeral SQLite, live WAL file-only backup, paid TLS/domains, extra replica scaling, accidental delete of user volumes.
Exact Verification Commands:
  uv run --no-sync ruff check src tests scripts
  uv run --no-sync ruff format --check src tests scripts
  uv run --no-sync mypy --strict src scripts
  uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests/test_packaging.py tests/test_config.py
  docker compose -f deploy/compose.yaml -f deploy/compose.local.yaml config --quiet
  docker compose -f deploy/compose.yaml -f deploy/compose.local.yaml build
  docker compose -f deploy/compose.yaml -f deploy/compose.local.yaml up -d --wait
  docker compose -f deploy/compose.yaml -f deploy/compose.local.yaml exec -T api id
  docker compose -f deploy/compose.yaml -f deploy/compose.local.yaml exec -T caddy caddy validate --config /etc/caddy/Caddyfile
  docker compose -f deploy/compose.yaml -f deploy/compose.local.yaml down
  git diff --check
Test package metadata and container source without ../traceguard; inspect layer/build context for secret canaries safely. Record image digests, actual runtime UID, mount/proxy/health evidence and commands; stop.
```

### Prompt 5.3 — CI, CDN Headers & Free-Only Deployment Workflows

```text
Implement only UniPulse Prompt 5.3. Read prompts.md C0/C2/C6/C9/C10 and docs/PHASE_HANDOFF.md.

Context to Read: exact package/test/build commands and locks, model-cache preparation/checksums, Docker/compose/Caddy files and current Pages/GitHub Actions docs/limits.
Exact Files to Create/Modify: .github/workflows/ci.yml, .github/workflows/deploy-web.yml, web/public/_headers, web/public/_redirects, web/vite.config.ts, web/package.json, web/pnpm-lock.yaml, pyproject.toml, uv.lock, docs/deployment.md, docs/PHASE_HANDOFF.md, tests/test_packaging.py; package changes only for a pinned used deployment CLI and dev-only pip-audit vulnerability scanner. API deployment workflow is created in 5.4 after its backup/smoke scripts exist.
Behavioral & Security Requirements: Extend the existing Phase 2 L1 CI without removing its gate. CI uses Python 3.12/verified Node/pnpm/uv, frozen locks, least-privilege read-only permissions and third-party actions pinned to verified commit SHAs. Run full Ruff/mypy/pytest, the named noUncitedPolicyClaim gate, actual local model offline integration, OpenAPI drift, frontend lint/type/unit/build/bundle and real browser tests, plus container build. Prompt 5.4 adds the mandatory container smoke job after its script exists; do not create a conditional skip or broken future-script reference now. Fetch/checksum/cache model/browser/dependency artifacts in setup; test jobs deny external provider network and have no live API secrets. Separate loopback tests explicitly, upload sanitized failed reports with bounded retention, never hide required skips. PRs from forks get no deployment secrets; never execute untrusted PR code using privileged triggers.
Write deployment workflows as manual workflow_dispatch with protected environments, concurrency and exact tested source revision. Web workflow deploys built static output to qualified Pages Free via pinned CLI; verify _headers for hashed assets/HTML and SPA redirects. Render the final CSP connect-src from the validated VITE_API_BASE_URL in the existing Vite build configuration, retaining static base rules in web/public/_headers; no unresolved placeholders or wildcard API origins may remain in web/dist/_headers. Document the API deployment contract for implementation in 5.4: deploy the built image only to the existing persistent authorized host over pinned host-key SSH, take verified backup, run migration/start/health/smoke and restore prior compatible image/state on failure. No automatic resource provisioning, subscription/SKU upgrades, paid add-ons, recursive destructive sync, untrusted curl-to-shell or schema rollback by guess. Ensure a backup exists before a non-backward-compatible migration; rollback procedure uses its matching image/DB/document snapshot. No live deployment is executed in this prompt; author the working CI/web workflow and exact API operator contract, then create its workflow in 5.4. Document quotas/free-tier verification, no student-credit dependence, static CDN versus persistent API split, local fallback and all public-launch blockers.
Anti-Patterns to Avoid: vendor perpetual-free promises, all-in-one serverless SQLite, secrets in artifacts/JS, wildcard immutable caching, deploy-on-any-PR, disabling SSH host checks, unpinned deployment CLI/actions, green CI claims without a run.
Resolve/install a verified actionlint release outside the repository and record its version/checksum; add pip-audit only to the uv dev group. Advisory requests are explicit network checks separate from offline application tests. Inspect reachable high/critical findings and fix them; never silence a finding with an unexplained ignore.
Exact Verification Commands:
  uv sync --group dev
  uv run --no-sync pip-audit --strict
  pnpm --dir web audit --prod --audit-level high
  actionlint -version
  actionlint .github/workflows/ci.yml .github/workflows/deploy-web.yml
  pnpm --dir web install --frozen-lockfile
  pnpm --dir web build
  node scripts/check_bundle.mjs
  uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests/test_packaging.py tests/test_citations.py
  docker compose -f deploy/compose.yaml -f deploy/compose.local.yaml config --quiet
  git diff --check
Validate workflow YAML and Actions expressions using a verified pinned actionlint executable; record its exact version/invocation in phase-5.md. Inspect the generated _headers/_redirects in web/dist and show exact cache policy tests. Mark remote CI/deploy UNVERIFIED until a real authorized run exists. Update handoff and stop.
```

### Prompt 5.4 — Full-System Smoke, Restart Durability & Restore Verification

```text
Implement only UniPulse Prompt 5.4. Read prompts.md C3–C10 and docs/PHASE_HANDOFF.md.

Context to Read: actual CLI/backend/transport/browser tests, packaged compose profiles, CDN/security headers and workflows. Inspect exact running-container capabilities before defining smoke assumptions.
Exact Files to Create/Modify: scripts/smoke.py, scripts/backup.py, scripts/verify_backup.py, tests/test_system.py, tests/test_packaging.py, web/e2e/dashboard.spec.ts, web/e2e/security.spec.ts, .github/workflows/ci.yml, .github/workflows/deploy-api.yml, docs/evidence/phase-5.md, docs/deployment.md, docs/PHASE_HANDOFF.md. Existing implementation files only for reproduced failures, with exact paths recorded before editing.
Behavioral & Security Requirements: smoke accepts --base-url and --profile local|production; validates URL/response schemas, timeouts and public versus destructive checks. Local profile uses an isolated seeded corpus/identity and proves auth->attendance write->restart/read->conflict->ICS parse->cited answer->source PDF->both MCP profiles, hostile role/filter/header denial, limiter and secret-first webhook behavior. Unit tests use real DB/services; remote providers/Telegram transport may be fixtures but must be labeled. Package has no TraceGuard sibling and still writes correlated spans. Browser tests target the built Caddy-served production assets, verify actual headers/CSP/caching and no mixed content. Add backup using SQLite online backup API plus consistent referenced document/model manifests; integrity_check/foreign_key_check and restore into a distinct temp path, then start the app against restored data and compare attendance/chunks/cache-generation/ACLs. No live production writes by smoke unless an explicit operator test identity/sandbox is configured; ordinary production profile is read-only public health/header checks and authenticated own-scope reads when a token is supplied securely.
Create the complete manual/protected .github/workflows/deploy-api.yml from the 5.3 contract now that backup/smoke scripts exist; wire required container smoke into CI with no conditional file-existence skip. Measure restart durability and bounded concurrent local requests; target p95 deterministic attendance endpoint <200ms at 10 concurrent preissued test identities/10 requests each on a fresh limiter window on the recorded local machine, excluding cloud calls; keep the limiter enabled. Report actual numbers and machine limits, do not invent SLAs. Test failed migration rollback, unwritable/read-only volume, lock contention, missing model, provider exhaustion, expired token, cache expiration and telemetry DB failure. Retention and backup cleanup touch only owned temporary artifacts. For an explicitly authorized deployed environment, run actual HTTPS/CDN/browser smoke and provider/webhook checks against controlled accounts; absent access is PUBLIC LAUNCH FAIL with exact blockers, not a reason to fabricate evidence or send unsolicited messages.
Anti-Patterns to Avoid: file-copy-only WAL backup, backing up DB and missing referenced PDFs, destructive production seeding, local mocks labeled hosted verification, blanket reruns of flaky tests until green, published credentials in curl logs, silently bypassing failed healthchecks.
Exact Verification Commands:
  actionlint .github/workflows/ci.yml .github/workflows/deploy-web.yml .github/workflows/deploy-api.yml
  uv run --no-sync ruff check src tests scripts
  uv run --no-sync ruff format --check src tests scripts
  uv run --no-sync mypy --strict src scripts
  uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests/test_system.py tests/test_packaging.py
  uv run --no-sync pytest --disable-socket --allow-unix-socket --allow-hosts=127.0.0.1,localhost -q tests/test_system.py tests/test_mcp.py -m loopback
  pnpm --dir web build
  node scripts/check_bundle.mjs
  docker compose -f deploy/compose.yaml -f deploy/compose.local.yaml up -d --build --wait
  uv run --no-sync python scripts/smoke.py --base-url http://127.0.0.1:8080 --profile local
  E2E_BASE_URL=http://127.0.0.1:8080 E2E_USE_EXISTING_SERVER=1 pnpm --dir web e2e
  docker compose -f deploy/compose.yaml -f deploy/compose.local.yaml down
  git diff --check
Execute backup/restore through test_system.py with disposable paths; also document and execute the exact standalone script commands against disposable data in evidence. Record actual HTTP/ICS/MCP/database/restore/browser results and performance. Stop.
```

### Prompt 5.5 — Runnable Operator, Security & Sustainability Documentation

```text
Implement only UniPulse Prompt 5.5. Read prompts.md C0–C10 and docs/PHASE_HANDOFF.md.

Context to Read: current CLI help, actual settings/.env.example, REST/OpenAPI/MCP contracts, Docker/CI/deployment scripts, model/source manifests, all phase evidence and README. Check commands against the built implementation, not memory.
Exact Files to Create/Modify: README.md, docs/architecture.md, docs/operations.md, docs/deployment.md, docs/contracts.md, .env.example, docs/evidence/phase-5.md, docs/PHASE_HANDOFF.md. Implementation edits only for an actual docs-walkthrough failure in its owning file, naming the exact path and regression verification.
Behavioral & Security Requirements: concise but complete clone->uv setup->secret/passcode initialization->local model preparation->DB/demo seed->web pnpm setup->backend/UI start->authorized login->PDF ingest->ask->ICS workflow. Demo sources remain explicitly synthetic, official manifest provenance/ACL validation is documented, and screenshots/counts are backed by actual evidence. Include all environment names/defaults, schema/model/protocol versions, role/cohort matrix, guest expiry limitations, exact calculator math/examples, L1 sentence coverage versus entailment boundary, scan/OCR behavior, Azure quota downgrade, Gemini/Groq discovery/free-access caveats, 24h invalidation, extractive/offline mode and TraceGuard optional mapping/fallback. Include REST/MCP request examples for both profiles, bearer setup (no unsupported OAuth claims), TTL/cache privacy and traceparent behavior.
Document Telegram secret setup/opt-in registration/private-chat-only scope/at-least-once delivery, proxy/CORS/CSP/rate limits, passcode rotation/token revocation, local file permissions, backup/restore/retention/disaster rollback, persistent single-instance deployment and static CDN headers. Give exact no-paid-upgrade/free-quota review and local migration procedure when student perks/free providers end. Document API hosting prerequisites instead of promising forever-free public compute. No full secrets in examples; operator supplies them via hidden inputs/protected env. Live deployment actions are manual and refer to reviewed workflows; do not execute them here. No TODOs, invented badges, unverifiable production claims or placeholder integrations.
Anti-Patterns to Avoid: README commands with missing flags/files, other JS/Python package managers, implicit model download, billing consent buried in docs, conflating local/fixture/live/hosted proof, path leaks, duplicating huge test logs in handoff.
Exact Verification Commands:
  uv run --no-sync unipulse --help
  uv run --no-sync unipulse doctor
  uv run --no-sync unipulse ingest --help
  uv run --no-sync unipulse models --help
  uv run --no-sync unipulse maintenance --help
  uv run --no-sync python scripts/export_openapi.py --check
  uv run --no-sync python scripts/smoke.py --help
  uv run --no-sync python scripts/backup.py --help
  uv run --no-sync python scripts/verify_backup.py --help
  pnpm --dir web build
  git diff --check
Execute every nondeployment quick-start command in an isolated disposable configuration without real provider keys, record exact commands/exits and actual success. Validate document links/paths and reconcile .env names with Settings/browser config. Record remaining external blockers and stop.
```

### Prompt 5.6 — Final Production Audit, Gap Closure & Handoff

```text
Audit and finish only UniPulse Phase 5. Read prompts.md C0–C10 and every P0–P5 exit checklist, docs/PHASE_HANDOFF.md, actual current source/config/tests and all phase evidence. This is the final implementation gate, not permission to spend, publish or push.

Context to Read: exact feature/contract paths from the handoff, current Git diff, dependency/container locks, OpenAPI, CLI, deploy workflows and real browser/container/provider evidence. Inspect the implementation of each requirement; prior PASS labels do not replace current verification.
Exact Files to Create/Modify: existing owning files only to close demonstrated gaps; README/docs/evidence/phase-5.md/docs/PHASE_HANDOFF.md. Do not add unrelated features, services or paid dependencies.
Behavioral & Security Requirements: audit every nonnegotiable requirement end to end: exact math/IST/ICS, scoped SQLite/auth, both search backends and local sustainability, batching/scanned PDFs/reingest fencing, Gemini->Groq limits/model validation, 24h cache invalidation, noUncitedPolicyClaim across REST/MCP/Telegram, both MCP profiles/TTL/header consistency, W3C/optional TraceGuard fallback, webhook secret/durable dispatch, all security limits, actual responsive UI/citation/download/auth states, strict types/build sizes, persistent nonroot Docker/Caddy/CDN headers, backup restoration, reproducible CI and runnable docs. Check dependencies for applicable vulnerabilities with current advisory evidence; repair reachable high/critical issues and rerun affected gates rather than silently accepting them or upgrading blindly. Prove no unused packages/TODOs/debug statements/secrets in tracked artifacts.
List every remaining gap and a short targeted completion plan, implement all locally resolvable fixes, rerun affected tests followed by the full gates below until green. Never weaken requirements or conceal skips. Record exact blockers for inaccessible external hosting/live accounts; no invented credentials, public URLs, provider successes or Telegram messages. Required local gate unavailable means LOCAL RELEASE FAIL. Public launch requires real DNS/TLS/CDN/API persistence/cross-origin browser evidence, verified official documents for policy claims, and verified live evidence for every enabled external feature. An optional disabled feature is explicitly disabled, never counted as a verified deployment capability.
Anti-Patterns to Avoid: equating container build with deployment, declaring forever-free cloud infrastructure, marking mocked provider tests live, excluding failing mandatory tests, automatic commit/push/deploy, rewriting the plan's requirements to claim 100%.
Exact Verification Commands:
  uv sync --frozen --group dev
  uv run --no-sync pip-audit --strict
  pnpm --dir web audit --prod --audit-level high
  actionlint .github/workflows/ci.yml .github/workflows/deploy-web.yml .github/workflows/deploy-api.yml
  uv run --no-sync ruff check src tests scripts
  uv run --no-sync ruff format --check src tests scripts
  uv run --no-sync mypy --strict src scripts
  uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests --ignore=tests/integration
  uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests/test_citations.py -k noUncitedPolicyClaim
  uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests/integration/test_local_embeddings.py
  uv run --no-sync pytest --disable-socket --allow-unix-socket --allow-hosts=127.0.0.1,localhost -q tests/test_system.py tests/test_mcp.py -m loopback
  uv run --no-sync python scripts/export_openapi.py --check
  uv run --no-sync unipulse doctor
  pnpm --dir web install --frozen-lockfile
  pnpm --dir web lint
  pnpm --dir web typecheck
  pnpm --dir web test
  pnpm --dir web build
  node scripts/check_bundle.mjs
  pnpm --dir web e2e
  docker compose -f deploy/compose.yaml -f deploy/compose.local.yaml config --quiet
  docker compose -f deploy/compose.yaml -f deploy/compose.local.yaml build
  docker compose -f deploy/compose.yaml -f deploy/compose.local.yaml up -d --wait
  uv run --no-sync python scripts/smoke.py --base-url http://127.0.0.1:8080 --profile local
  E2E_BASE_URL=http://127.0.0.1:8080 E2E_USE_EXISTING_SERVER=1 pnpm --dir web e2e
  docker compose -f deploy/compose.yaml -f deploy/compose.local.yaml down
  git diff --check
  git status --short
Also run the pinned workflow/advisory checks established in 5.3, and the documented backup/restore walkthrough against disposable data. If an authorized public deployment exists, use its configured URL (not a guessed one) for production smoke and browser checks; record exact redacted commands/results. Do not deploy merely to obtain proof without the operator's deployment instruction.
Write the final P0–P5 requirement->path->command->result matrix in phase-5.md, distinguish current local/provider/hosted/remote-CI evidence, list residual limitations and completed repairs, and update handoff <=120 lines. Print the strict PASS / FAIL Gate Summary plus LOCAL RELEASE PASS|FAIL and PUBLIC LAUNCH PASS|FAIL, each with exact reasons. No Phase 6 exists. Next action is either complete local delivery, fix named local failures, or resolve named public-launch prerequisites. Stop; no automatic commit/push/deployment.
```
