# Phase 5 evidence

## Prompt 5.1 prerequisite audit — 2026-12-08 (Asia/Kolkata)

**Application prerequisites: PASS after two reproduced harness repairs. Local packaging prerequisite: FAIL because the installed Docker client has no reachable engine. Public launch: FAIL / blocked.** Prompt 5.2 has not started. No Docker, Caddy, workflow or deployment code was created; no account, plan, domain, webhook, hosted resource, commit or push was performed by this audit.

### Source revision and scope

At entry, `git status --short --branch` showed main at `1ecc64d29793ce7b661aeaff413d4e28c2547652`, tracking origin/main, with prior Phase 4 modifications and untracked browser components/harness. During the audit, a separate actor committed that work as **f909ac63e831ca8d9bf68f100f78e6b79a84da52** (`all`, 14:16:40 IST); the local origin/main reference also advanced. `git rev-list --left-right --count HEAD...origin/main` then returned `0 0`; this audit did not fetch, stage, commit or push. The complete final gate run is against f909ac6 plus the two harness repairs below. Prior implementation is preserved.

Read: prompts.md C0/C2/C7–C10, P4-A–P4-F and Prompt 5.1; docs/PHASE_HANDOFF.md, final Phase 4 evidence and contracts; README.md; actual web package/config/lock/API/browser files; Python manifest/lock, Settings, application lifespan/services, CLI serve and real model loader/tests. README.md currently contains only `# UniPulse`; operator/security/sustainability instructions remain future P5-E work, not a completed documentation claim.

Only audit changes: this file, docs/PHASE_HANDOFF.md and the reproduced prerequisite defects in web/src/tests/dashboard.test.tsx:243 and tests/conftest.py:162. Existing `.env`, dependencies, locks, models, production code and deployment scaffolding were not edited.

### Reproduced defects and repairs

`pnpm --dir web test` initially returned **216 passed / 1 failed**. The focused command `pnpm --dir web exec vitest run src/tests/dashboard.test.tsx -t 'aborts old date-window reads'` reproduced **1 failed / 40 selector-skipped** at `ready()` (line 93): Reload schedule remained disabled. On 2026-12-08 IST the initial seven-day window starts on the same date as the test's deferred request; the fixture matched only `from=2026-12-08`, inadvertently deferring initial setup before the intended mutation.

The existing handler now also requires `to=2026-12-10`, selecting the intended two-day request and distinguishing it from every initial seven-day window. The production date behavior and abort/stale-response assertions are unchanged. Focused rerun: **1 passed / 40 selector-skipped**, 812ms. First post-date-repair full suite: **217 passed / 5 files / zero skips**, 19.49s. No timeout increase, clock spoof, skip or production behavior change. All named prerequisite gates were rerun after this repair; that run exposed the additional defect below.

With `VITE_API_BASE_URL=https://127.0.0.1:4173` inherited by the complete runner, E2E reproduced **12 passed / 2 failed** (79.2421s): `expired` and `hide-public` control subprocesses raised sanitized ConfigurationError. The isolated server already removed inherited Settings inputs, but `e2e_control` did not; test Settings rightly reject production-style loopback URLs. The repair factors the existing cleanup into `_clear_e2e_environment()` and calls it in **both** server and control processes before creating Settings. An additional real expired-session probe with inherited APP_ENV=production, the loopback build origin and an inert provider-key canary passes, removes those settings and prints no token. The final full rerun preserves the triggering exported build origin, so both formerly failing actions must execute successfully. No URL/security validation, scenario or assertion was weakened.

Initial restricted-sandbox MCP and browser runs could not bind loopback (`PermissionError: Operation not permitted`). The same commands ran with approved local-network access and passed. These failures are retained in the temporary audit logs, not presented as successful tests. Docker also fails outside the sandbox; that failure is a real local prerequisite blocker.

### Current production boundary and packaging inputs

| Requirement | Actual owning code / evidence | Packaging implication |
| --- | --- | --- |
| Reproducible separate SPA | web/package.json:1, pnpm-lock.yaml:1, pnpm-workspace.yaml:1; pyproject.toml:1, uv.lock:1 | Node 24.19.0 / pnpm 11.24.0; Python 3.12.13 / uv 0.12.4; both frozen installs pass. No new dependencies. |
| Browser configuration/auth | web/vite.config.ts:9; web/src/api.ts:36,128; web/src/auth.tsx | Only VITE_API_BASE_URL enters emitted code; production build requires explicit HTTPS API origin. Bearer auth, omit credentials, no-store, abort propagation and receiver-bound native fetch. No provider secrets in the SPA. Audit build uses loopback TLS only, not a deployable public origin. |
| Runtime lifecycle | src/unipulse/api/app.py:155; api/dependencies.py:57,149; cli.py:448 | Lifespan creates services, initializes DB, starts configured Telegram dispatcher and closes/drains on shutdown; CLI fixes one Uvicorn worker, bounded concurrency and proxy_headers=False. No separate worker service. |
| Persistent application state | src/unipulse/config.py:243; db.py; tests/test_api.py:264 | Production DB/documents/model paths must be absolute beneath `/data`; explicit nonloopback HTTPS URLs/hosts/origins required. SQLite schema 6/WAL, one process/replica and persistent storage; static CDN/serverless filesystem cannot host this state. Container persistence/backup/restore still untested. |
| Mandatory offline model | rag/embeddings.py:93,150; data/models.lock.json:1; tests/integration/test_local_embeddings.py:35,59 | Real CPU BGE-small 384-D snapshot, revision aa8f8b060edb00e03bfdd08813a2949946c8ba55, MIT; local_files_only with manifest/file checksum verification. Preserve/preprovision cache under persistent `/data`, not an empty model directory or network download at runtime. |
| Readiness and optional providers | api/dependencies.py:162; config.py:243; CLI doctor/models verify | Schema/DB and actual local model readiness; no remote generation on health. Actual fingerprint c496b8969915c68d5a11c1baac1f0e9fb894878ccd4963d30d6e9b6b199228aa. Offline doctor and models verify pass; remote eligibility remains unverified. |
| Exact API | api/routes.py; api/mcp.py; docs/openapi.json | Export check reproduces SHA256 39b0e00b17a555d8379418b975c239c02fdf76e176be92e3b48d85533c9d3d2d. Existing REST, private source/PDF/ICS, MCP and webhook boundaries unchanged. |

### Full post-repair command gates

All commands run from repository root. Environment: `UV_CACHE_DIR=/tmp/unipulse-uv-cache`; explicit `VITE_API_BASE_URL=https://127.0.0.1:4173` for web gates. The existing E2E harness generates its own self-signed certificate/ephemeral secrets, temporary SQLite and synthetic PDFs, reuses actual offline weights, and rebuilds the production SPA. Real operator `.env` values are not injected into it. No contract/budget was relaxed.

| Exact command | Final actual result |
| --- | --- |
| `git status --short --branch` | Executed at entry and close; revision transition and final scope documented here. |
| `uv sync --frozen --group dev` | PASS; checked 92 packages, 21ms. |
| `uv run --no-sync ruff check src tests scripts` | PASS. |
| `uv run --no-sync ruff format --check src tests scripts` | PASS; 55 files formatted. |
| `uv run --no-sync mypy --strict src scripts` | PASS; 32 source files. |
| `uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests --ignore=tests/integration` | PASS; **1335 passed / 1 loopback-deselected**, 47.00s; includes security/citation/ACL/domain/API/MCP/Telegram tests. |
| `uv run --no-sync pytest --disable-socket --allow-unix-socket --allow-hosts=127.0.0.1,localhost -q tests/test_mcp.py -m loopback` | PASS; **1 passed / 83 selector-deselected**, 0.38s; actual official legacy client and TCP server. |
| `uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests/integration/test_local_embeddings.py` | PASS; **2 passed**, 1.95s; actual cache-only embeddings and CLI ingest/auth/cache/replace. |
| `uv run --no-sync python scripts/export_openapi.py --check` | PASS; exact SHA above. |
| `pnpm --dir web install --frozen-lockfile` | PASS; already current, 214ms. |
| `pnpm --dir web lint` | PASS; zero warnings. |
| `pnpm --dir web typecheck` | PASS; strict application, unit, config and E2E types. |
| `pnpm --dir web test` | PASS; **217 passed / 5 files / 0 skips**, 19.76s. |
| `pnpm --dir web build` | PASS; 29 modules, Vite 8.4.1, 87ms build after typecheck. |
| `node scripts/check_bundle.mjs` | PASS; actual manifest, emitted files and gzip9; exact sizes below. |
| `pnpm --dir web e2e` | PASS; **14 passed / 0 failed / 0 skipped / 0 flaky**, report duration 79.248964s; both repaired controls execute with the triggering build-origin environment. |
| `docker --version` | PASS; Docker 29.9.3, build 5457199. |
| `docker compose version` | PASS; Compose v5.7.0. |
| `git diff --check` | PASS; rerun after evidence/handoff edits. |

Additional required-availability probe: `docker info --format '{{json .ServerVersion}}'` returns exit **1**, no ServerVersion, and `connect: no such file or directory` for the local desktop-linux daemon socket. Docker Desktop app and client/Compose are installed, but the engine is unavailable. The outside-sandbox probe reproduces the same failure. No daemon was started, containers changed, license accepted or tool installed. **Local Docker availability: FAIL**, despite successful CLI version commands. `wrangler` and `az` are absent; neither is required by this kickoff's local gates, and missing provider CLIs are not evidence of missing tools for offline packaging.

Temporary raw command logs and metadata are under `/tmp/unipulse-p51/`, authoritative post-both-repairs command records `/tmp/unipulse-p51/repaired/results.json` (the earlier `final/` directory preserves the intermediate 12/14 failure); this document carries durable results because `/tmp` is not permanent repository evidence.

### P4-A–P4-F current proof

| ID | Owning path / command | Actual result / limitation |
| --- | --- | --- |
| P4-A | web/src/api.ts:127; auth.tsx; web/e2e/security.spec.ts:5,55; full API/unit/E2E gates | PASS; real student issuance/restore, incorrect staff 401, verified staff, student 403, hidden sources 404, forged/expired 401/no SQLite mutation, logout/revocation. Guest sessions still prove no enrollment and cannot recover a lost identity. |
| P4-B | web/e2e/dashboard.spec.ts:8,90,137,160; src/tests/attendance.test.ts; full gates | PASS; all 21 complete shared golden results match TypeScript and real REST; real save 40/29/v1 survives reload, second owner sees no records, sliders do not persist, stale 409 preserves v2 until explicit save v3. Python oracle and 9450 frontend inequality combinations included. |
| P4-C | dashboard.spec.ts:8,90; tests/test_schedule.py; tests/test_calendar.py | PASS; 3 synthetic conflict kinds, real authorized one-click ICS, independent parser proves 6 distinct UIDs, UTC04:30 and all-day Jan10→11 exclusive. Dates are synthetic 2030, not official dates. Domain suite covers all 5 conflict types. |
| P4-D | dashboard.spec.ts:90; security.spec.ts:5,72,103; src/tests/chat.test.tsx | PASS; bearer PDF bytes parsed independently: 2 pages, synthetic 73% on physical page2, correct Blob#page=2; private 91-day staff cache miss→hit, new-student isolation; actual ACL reingest changes version1→2/generation2→3/cache1→0, denies old source and yields abstention. Hostile text stays inert. No live generation claimed. |
| P4-E | accessibility.spec.ts:4,25; playwright.config.ts:50; scripts/check_bundle.mjs:1 | PASS; real production browser at 320/375/768/1440, keyboard/focus/44px/no page overflow/axe, lazy asset and cache-header checks. New 320px dashboard and 1440px source screenshots visually inspected. Chromium only; focused accessibility review, not certification or WAN speed evidence. |
| P4-F | tests/conftest.py:284; playwright.config.ts:50; dashboard.test.tsx:243; all gates | PASS after the date-collision and control-environment repairs. Harness owns temporary DB/credentials/corpus/cert, clears operator configuration and scans emitted assets for generated secret canaries; no application REST stubs. Only remote capabilities remain disabled/unverified. |

Authoritative ignored browser artifacts: `web/playwright-report/{index.html,results.json}` and `web/test-results/`. Final JSON reports **14 passed / 0 unexpected / 0 skipped / 0 flaky**, duration **79248.964ms**. Readback confirms 14 durable SQLite snapshots, 14 browser profiles, **259 browser requests**, zero unexpected page/console/request failures or nonloopback traffic, 21 complete golden-parity objects, independent six-event ICS and two-page PDF parse results. Nine attached axe reports have zero violations; four additional signed-out viewport analyses are asserted inside the tests (13 analyses total). Screenshot artifacts cover all four required widths; focused visual inspection was limited to the 320px dashboard and 1440px source.

Actual final local navigation→usable **88.46725ms**, open-dashboard click→usable **51.299166ms**, both under the unchanged 3000ms target. Apple M2 / 8 cores / 16GiB / Darwin25.6.0 / Chromium159.0.8154.6, serial worker, unthrottled loopback TLS, warmed actual BGE weights, restored session/one saved course/default IST window; separate logout-cancellation case uses 200ms CDP latency. These are local single observations, not remote/cold/WAN or global performance claims. Remote AI and Telegram are disabled; application REST routes are never mocked.

After the run, harness descriptor is absent and `lsof -nP -iTCP:4173 -iTCP:4174 -sTCP:LISTEN` finds no listeners. Harness-owned temporary DBs/WALs/corpus/secrets/certs are removed by its context-managed teardown. Emitted assets pass the harness-generated canary scan. A separate scan of operator secret bytes against emitted assets/reports finds no matches, without printing secret values. Final tracked changes are only docs/PHASE_HANDOFF.md, tests/conftest.py, web/src/tests/dashboard.test.tsx, plus new docs/evidence/phase-5.md; protected env/locks/model manifest hashes are unchanged across final closeout. HEAD remains f909ac6. `git diff --check` passes.

Actual emitted gzip9 budget evidence (`scripts/check_bundle.mjs`, bytes):

| Emitted asset | Raw | gzip9 | Limit |
| --- | ---: | ---: | ---: |
| index-D0sH8yhX.js (initial closure) | 278468 | 84518 | 184320 |
| ChatPanel-DvCJudgB.js | 6156 | 2601 | 163840 each lazy chunk |
| CitationDrawer-a3IoI3qM.js | 5828 | 2194 | 163840 each lazy chunk |
| index-2MAx4kL_.css (all CSS) | 17337 | 4832 | 40960 total |

Actual Vite manifest has distinct index→ChatPanel→CitationDrawer dynamic edges. Preview proves immutable hashed static assets and revalidated HTML; hosted CDN CSP/HSTS/caching is future P5-B proof. API/PDF responses are not immutable.

### Hosting, accounts and optional-channel metadata

Inspection was limited to the application's existing `.env`, inherited named environment inputs, known project deployment config paths and tool presence. Secret values, account IDs, usernames, addresses and raw credential stores were not printed. Absence means **not configured for this workspace**, not proof that the person has no external accounts. No authenticated provider call was attempted without credentials and verified free eligibility.

| Capability | Presence/metadata only | Verdict / exact unblock requirement |
| --- | --- | --- |
| Existing persistent backend host | DEPLOY_HOST, DEPLOY_USER, DEPLOY_SSH_KEY, DEPLOY_HOST_KEY absent; no existing compose/deployment config | **PUBLIC BLOCKER:** authorized target, pinned host key/SSH access, persistent writable disk for DB/WAL/documents/model cache and Caddy ACME, one replica, capacity/backup path and actual $0 ownership or billing-disabled free eligibility not established. Local development hardware is not proven public 24/7 hosting. No eligible cloud compute offering has been verified or provisioned. |
| DNS, TLS and ingress | API_DOMAIN, ACME_EMAIL, PUBLIC_API_URL, PUBLIC_WEB_URL, VITE_API_BASE_URL absent | **PUBLIC BLOCKER:** actual authorized hostname/HTTPS origins, DNS A/AAAA target and reachable external 80/443 plus firewall/NAT/Caddy bind prerequisites unknown. No hostname/host exists to test; arbitrary domains or unrelated public ports were not probed. Local test TLS is not public ACME proof. |
| Cloudflare Pages | CLOUDFLARE_ACCOUNT_ID, CLOUDFLARE_API_TOKEN, CLOUDFLARE_PAGES_PROJECT absent; known root/web Wrangler config paths absent | **PUBLIC BLOCKER:** existing authorized account/project, qualifying Pages Free eligibility/current quotas, billing-disabled/free-only status and least-privilege Pages token unverified. No account/project lookup possible from workspace metadata; no account/project created. Static local fallback remains required. |
| Gemini | GEMINI_API_KEY, GEMINI_CHAT_MODEL, GEMINI_EMBEDDING_MODEL absent | **OPTIONAL DISABLED:** exact model/capability/region/project access, actual quota and free billing status unavailable. Neither paid tier nor trial/student credits qualify. No model substituted or live request sent. |
| Groq | GROQ_API_KEY absent; requested model setting present (`llama-3.3-70b-versatile`, nonsecret model metadata) | **OPTIONAL BLOCKER if enabled:** current primary docs deprecate public access and list enterprise-only availability; not a verified free fallback. Requires explicit documented model-contract amendment and actual account/free-capability verification before enabling. Configuration was preserved. |
| Azure Search | Endpoint/key absent; default index setting present; SEARCH_BACKEND=local | **OPTIONAL DISABLED:** actual dedicated F0 resource/region/quota, account billing policy and query/index permissions unverified. No S-tier/serverless/semantic paid fallback. Canonical local index continues. |
| Telegram | TELEGRAM_BOT_TOKEN and TELEGRAM_WEBHOOK_SECRET absent | **OPTIONAL DISABLED:** bot identity/ownership/webhook metadata/delivery unknown; HTTPS API missing. No getMe/getWebhookInfo, registration, removal or message performed. Bot setup/live verification only if later explicitly enabled/authorized. |
| Local identity/configuration | JWT_SECRET present; CR_PASSCODE_HASH/FACULTY_PASSCODE_HASH absent; APP_ENV=development | Guest-only operator config; disabled staff login is explicit. Harness staff passcodes are generated test fixtures, not deployed operator credentials. Production settings/secrets still require deliberate operator setup. |
| Remote policy | LLM_MODE=extractive, SEARCH_BACKEND=local, EMBEDDING_PROVIDER=local, ALLOW_REMOTE_AI=false, FREE_TIER_CONFIRMED=false | Safe offline capability verified; presence of a false flag is not confirmation of free billing. No remote capability advertised as verified. |

Missing external metadata blocks **public launch**, not local packaging once the Docker engine is usable. Optional provider/Telegram gaps do not block an explicitly offline, extractive launch with those features disabled; enabling any requires its own live/free evidence. Hosting, secure configuration, persistent runtime, CDN and hosted auth/browser evidence remain mandatory public blockers.

### Current primary-source service terms (read 2026-12-08)

These are vendor-document observations, not account eligibility certification or perpetual-free promises. No credit-backed compute or new paid resource is proposed.

- **Cloudflare:** static requests that do not invoke Functions are free/unlimited; Free allows 500 builds/month, one concurrent build, 20,000 files and 25MiB per asset. Functions use a separate Workers quota/billing boundary and will not host this Python/SQLite backend. [Pages pricing](https://developers.cloudflare.com/pages/functions/pricing/), [Pages limits](https://developers.cloudflare.com/pages/platform/limits/). Current [Direct Upload guidance](https://developers.cloudflare.com/pages/get-started/direct-upload/) recommends Workers Static Assets for new CLI sites while still documenting Pages upload; intended Pages account/project eligibility must be confirmed. This audit does not silently switch the C0 architecture or create a project.
- **Caddy:** the planned ordinary public HTTPS route needs correct A/AAAA, external 80/443 reachability, binding/forwarding permission and writable persistent ACME state. No domain purchase or certificate issuance occurred. [Automatic HTTPS requirements](https://caddyserver.com/docs/automatic-https).
- **Docker:** Desktop free use covers personal, education, noncommercial open source and qualifying small businesses (<250 employees AND <$10M revenue); larger commercial/government use requires paid licensing. This user's actual organizational eligibility is unverified; installed software does not certify it. No license acceptance/subscription change. [Desktop license](https://docs.docker.com/subscription-billing/desktop-license/).
- **Gemini:** Free tier provides limited access to selected models/quotas; model pricing and project verification vary. Free service content can be used to improve products. Paid tiers require billing setup; the project has no key/model/account eligibility evidence. Keep remote AI disabled. [Pricing](https://aistudio.google.com/docs/pricing), [billing](https://aistudio.google.com/docs/billing).
- **Groq:** organization-level free rate limits differ by model; Developer is pay-as-you-go and upgrading requires a payment method. Public `llama-3.3-70b-versatile` shutdown is dated **2026-08-16**; the current model catalog lists it under enterprise/contact-sales. This blocks the requested model's free-fallback claim; no replacement was selected. [Rate limits](https://console.groq.com/docs/rate-limits), [billing FAQ](https://console.groq.com/docs/billing-faqs), [deprecations](https://console.groq.com/docs/deprecations), [model catalog](https://console.groq.com/docs/models).
- **Azure:** the dedicated Free tier is limited/shared, one free service per subscription and 50MB storage, with possible removal after inactivity. Serverless billing began 2026-09-13; it is not a free replacement for F0. These limits provide no account/region/billing eligibility proof. [Service limits and pricing tiers](https://learn.microsoft.com/en-us/azure/search/search-limits-quotas-capacity).
- **Telegram:** ordinary bot operation is distinct from optional paid broadcasts; the latter explicitly charge Stars and are outside the $0 scope. Webhooks require HTTPS, supported ports 443/80/88/8443 and a secret header when configured; no bot/webhook was touched. [Bot API webhook](https://core.telegram.org/bots/api#setwebhook), [sendMessage paid-broadcast parameter](https://core.telegram.org/bots/api#sendmessage).

### Verdict and stop boundary

```text
PASS / FAIL Gate Summary
Phase: 5 — Prompt 5.1 only
Prerequisite audit: FAIL — Docker engine unavailable; application prerequisites PASS after repair
Requirements: P4-A PASS; P4-B PASS; P4-C PASS; P4-D PASS; P4-E PASS; P4-F PASS; P5-A–P5-F not implemented/audited as release criteria
Lint / types / unit / integration / security / UI: PASS — full command and real-browser evidence above
Required checks not executed: none for Prompt 5.1; Docker daemon probe executed and FAIL
Optional live capabilities: local embeddings/REST/SQLite/browser/legacy MCP VERIFIED; remote AI/Telegram DISABLED; provider eligibility/native TraceGuard/modern official TCP/hosted CDN/HTTPS/remote CI UNVERIFIED
Gaps and completed repairs: repaired date-colliding cancellation fixture and control-process environment isolation; Docker engine still unavailable; public host/DNS/CDN/billing metadata absent; requested Groq free model no longer qualifies
Handoff: docs/PHASE_HANDOFF.md
Gate: FAIL — local packaging prerequisite
LOCAL RELEASE: FAIL — unavailable engine and P5.2–P5.6 release work not executed
PUBLIC LAUNCH: FAIL — hosting/security/persistence/CDN/hosted smoke evidence missing; optional services remain disabled
Next: restore Docker engine availability and rerun prerequisite availability/gates before Prompt 5.2; STOP here
```

## Prompt 5.3 CI and static deployment

Date **2026-12-08 (Asia/Kolkata)**; base **f909ac63e831ca8d9bf68f100f78e6b79a84da52**, main/origin-main0/0. Phase5.2 local prerequisite was PASS. No commit/push/fetch/deployment/workflow dispatch/account/domain/plan/webhook action. Remote CI and deployment remain **UNVERIFIED**. The historical5.1 failure above was superseded by5.2; it is not current Docker evidence.

### Scope and requirement mapping

Read prompts.md C0/C2/C6/C9/C10 and5.3, handoff, exact manifests/locks/commands, real cache preparation and six-file checksum manifest, existing Docker/Compose/Caddy and current primary vendor docs. Preserved preexisting5.1/5.2 changes. Source changes are the5.3 allowlist plus **web/pnpm-workspace.yaml explicitly approved in this chat**; this evidence file is required explicitly by the actionlint instruction. No backend source, image recipes or runtime requirements were changed. Protected hashes for .env, data/models.lock.json and var/models/manifest.json remain unchanged. Snapshot hashes confirm all10 preexisting non-owning files unchanged.

| ID / requirement | Implementation and evidence | Limit |
| --- | --- | --- |
| P5-A locked packaging retained | deploy files/.dockerignore unchanged; updated uv/pnpm locks build both targets; packaging tests use actual Docker/context/Caddy/wheel |5.4 container smoke/restore remains deferred |
| P5-B extended original L1 CI | .github/workflows/ci.yml; original workflow/job name retained; Python/web/model/OpenAPI/browser/container gates; network-denied application step and separate advisories | Existing Phase2 test requires exactly2 actions and currently rejects7; exception pending below |
| P5-B protected exact-revision static deployment | .github/workflows/deploy-web.yml; successful same-repo main/push/SHA CI metadata, existing independent-review environment/protected branch, sealed artifact ID/digests, pinned CLI, reviewed Free record and existing-project GET | Local authorizer fixture tests are not live GitHub/Cloudflare evidence; no remote run |
| P5-B exact CSP and cache behavior | web/vite.config.ts + web/public/_headers/_redirects; actual two-mode Vite builds, emitted-asset/security/canary/invalid-origin tests and real local Pages emulator probes | Hosted CDN/HTTPS/auth behavior UNVERIFIED |
| P5-C / P5-D / P5-E / P5-F | docs/deployment.md describes exact5.4 image/SSH/backup/migration/health/smoke/restore contract and current free limits/blockers | Full-system restore, hosted/live proof, final operator docs and release audit are later gates; LOCAL RELEASE FAIL / PUBLIC LAUNCH FAIL |

Only new direct packages: dev-group **pip-audit2.10.1** and web dev **wrangler4.171.1**. All preexisting Python package versions and direct web pins/runtime dependency entries are unchanged. uv.lock adds17 third-party packages; pnpm lock adds127 package keys and removes none. Frozen installs pass. Strict pnpm initially rejected Wrangler's install scripts; the approved policy explicitly denies esbuild0.28.2/workerd1.20261203.1 scripts, preserves strictDepBuilds and adds only the exact verified Wrangler release-age exception. An isolated frozen install, actual locked install, CLI Pages help and real local emulator all pass; no script approval was inferred.

### Verified action and tool revisions

Publisher release/tag metadata was resolved through the official GitHub API; exact commit action.yml inputs/runtime were inspected. No floating action tags are used. All six action families use Node24:

| Action / verified release | Commit SHA |
| --- | --- |
| [actions/checkout v7.0.1](https://github.com/actions/checkout/releases/tag/v7.0.1) |3d3c42e5aac5ba805825da76410c181273ba90b1 |
| [astral-sh/setup-uv v10.4.2](https://github.com/astral-sh/setup-uv/releases/tag/v10.4.2) |36300bab3f61b84e19f32b6bd26b7897f3c7e951 |
| [actions/setup-node v7.2.0](https://github.com/actions/setup-node/releases/tag/v7.2.0) |8fccf151e3ba8038c300f83b40c8fd1e94f9c5ce |
| [actions/cache v6.1.0](https://github.com/actions/cache/releases/tag/v6.1.0) |55cc8345863c7cc4c66a329aec7e433d2d1c52a9 |
| [actions/upload-artifact v7.0.2](https://github.com/actions/upload-artifact/releases/tag/v7.0.2) |cf430e030ddbb5b0abf93d22962f4752f3646cd9 |
| [actions/download-artifact v8.0.2](https://github.com/actions/download-artifact/releases/tag/v8.0.2) |9000827ccba6bdab643e8b6fd33ac0654aef8333 |

Installed verified [actionlint1.7.12](https://github.com/rhysd/actionlint/releases/tag/v1.7.12) outside the repo at **/tmp/unipulse-p53/tools/actionlint**. Download archive matched both the GitHub release asset digest and publisher checksum manifest; extracted only the regular executable. SHA256: publisher checksum file **433028cf0ba3c42163ea1a668dedce30fcdbe84fe912b1a5e288c006eab8a4f5**; darwin_arm64 archive **aba9ced2dee8d27fecca3dc7feb1a7f9a52caefa1eb46f3271ea66b6e0e6953f**; extracted binary **8db11704dc296f096216db4db65d86cd7f0ebfdf4c38453a1da276b137b88388**. CI's independently verified Linux amd64 archive pin is **8aca8db96f1b94770f1b0d72b6dddcb1ebb8123cb3712530b08cc387b349a3d8**. Version output:1.7.12, release download, go1.26.1/darwin-arm64.

Exact invocations from repository root:

```sh
PATH="/tmp/unipulse-p53/tools:$PATH" actionlint -version
PATH="/tmp/unipulse-p53/tools:$PATH" actionlint .github/workflows/ci.yml .github/workflows/deploy-web.yml
```

Both PASS. Initial lint correctly rejected runner.temp at job-level env; values now enter GITHUB_ENV from setup steps where RUNNER_TEMP is available. Workflow YAML/Actions expressions are checked with the actual verified executable, not regex validation alone.

### Checksummed setup and network boundary

CI pins Python3.12.13/uv0.12.4 and Node24.19.0/pnpm11.24.0, frozen dependency graphs, verified actions, model revision **aa8f8b060edb00e03bfdd08813a2949946c8ba55** and real384-D BGE CPU inference. Model fingerprint remains **c496b8969915c68d5a11c1baac1f0e9fb894878ccd4963d30d6e9b6b199228aa**; no runtime downloads. Model setup verifies all six locked file hashes after cache restore. Browser setup uses these SHA256 pins computed from downloaded official primary archives, with ZIP CRC checks; these are independently measured download hashes, not a claim of publisher-signed browser checksums:

| Playwright1.65.2 Linux archive | SHA256 |
| --- | --- |
| [Chromium159.0.8154.6 /1255](https://cdn.playwright.dev/builds/cft/159.0.8154.6/linux64/chrome-linux64.zip) |370601106c1b5619aae5f06f7a3fdc60836486135934779461e2a208d777f596 |
| [Headless shell159.0.8154.6 /1255](https://cdn.playwright.dev/builds/cft/159.0.8154.6/linux64/chrome-headless-shell-linux64.zip) |77a6442fd3c8acd3bef9e1067fc26f5ef464277d22f0e8cb58dc3e4077a3e458 |
| [FFmpeg1013 Linux](https://cdn.playwright.dev/dbazure/download/playwright/builds/ffmpeg/1013/ffmpeg-linux.zip) |ee986434d158f74fb5d9c5ff1092026ceedb63f324fe90b5be89460926b7b679 |

The pinned SDK's Linux dry-run confirmed mirror paths. CI caches verified ZIPs, then uses a fresh browser directory and owned loopback installer mirror, with system-library setup before firewall denial. The current runner firewall/complete workflow has not run remotely; only the individual local commands/artifacts have been verified. Application steps reject new external IPv4/IPv6 connections, allow loopback/established runner control traffic and provide no provider secrets. Failure artifacts contain bounded numeric counts only with three-day retention. Advisory jobs intentionally retain network access.

### Exact local command results

Tool environment: macOSarm64/AppleM2; Python3.12.13/uv0.12.4; Node24.19.0/pnpm11.24.0; Docker29.9.3/Compose5.7.0. Python uses UV_CACHE_DIR=/tmp/unipulse-uv-cache; pnpm runs CI=true with approved access to its existing store. Unrestricted access is needed for Docker socket/owned loopback and dependency stores; restricted pnpm commands initially selected an inaccessible-store fallback and aborted module purging without a TTY. Actual frozen install/build gates were then run in the consistent authorized environment, not counted from stale output.

| Command | Observed final result |
| --- | --- |
| `uv sync --group dev` | PASS;113 resolved,109 checked |
| `uv run --no-sync pip-audit --strict` | PASS, no known vulnerabilities, using the isolated locked audit environment described below |
| `pnpm --dir web audit --prod --audit-level high` | PASS, no known vulnerabilities; supplementary full dev/deployment graph audit also PASS |
| `actionlint -version`; `actionlint .github/workflows/ci.yml .github/workflows/deploy-web.yml` | PASS, exact PATH/version/checksums above |
| `pnpm --dir web install --frozen-lockfile` | PASS, pnpm11.24.0;404 lock entries verified against supply-chain policy |
| `pnpm --dir web lint`; `pnpm --dir web typecheck` | PASS; strict app/config/E2E checks |
| `pnpm --dir web test --reporter=junit --outputFile=/tmp/unipulse-p53/web-unit.xml` | PASS;226 tests/5 suites,0 failures/errors/skips,21.182207751s |
| `pnpm --dir web build`; `node scripts/check_bundle.mjs` | PASS;29modules; gzip9 initial84580<=184320,chat2601/drawer2194<=163840each,CSS4832<=40960; lazy graph unchanged |
| `uv run --no-sync ruff check src tests scripts`; `ruff format --check src tests scripts`; `mypy --strict src scripts` | PASS;56 formatted/32 typed files |
| `uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests/test_packaging.py tests/test_citations.py` | PASS;86 passed,3.30s,0 skips/failures |
| Full `pytest --disable-socket --allow-unix-socket -q tests --ignore=tests/integration` | FAIL;1360 passed/1 failed/1 loopback-deselected,51.71s; final full run, obsolete CI-shape test described below, not suppressed |
| Explicit `tests/test_citations.py -k noUncitedPolicyClaim` | PASS;52 passed/8 selector-deselected,0.07s |
| Explicit `tests/test_mcp.py -m loopback` with127.0.0.1,localhost allowed | PASS;1 passed/83 selector-deselected,0.45s |
| Explicit `tests/integration/test_local_embeddings.py` with socket denial/HF offline | PASS;2 passed,2.13s,actual weights/CLI |
| `uv run --no-sync python scripts/export_openapi.py --check` | PASS; exact39b0e00b17a555d8379418b975c239c02fdf76e176be92e3b48d85533c9d3d2d |
| `pnpm --dir web e2e` | PASS;14 expected,0 skipped/unexpected/flaky,92145.739ms; real HTTPS production-preview/backend/model/browser |
| `docker compose -f deploy/compose.yaml -f deploy/compose.local.yaml config --quiet` | PASS; no resolved secret output |
| Same Compose `build` | PASS; API index sha256:db19bef5db4a888290e6d198dcda8c0aaec71c889583aec9dd3394e365d9249f; Caddy index sha256:fadc1f832d2b324a277477cd7537e5d3f79f98fffd60580a88843f0fb76ac91c; local unpublished builds, not runtime/hosted proof |
| `git diff --check`; final status | PASS whitespace; only intended5.3 plus preserved earlier changes; no stage/commit/push |

The actual Linuxarm64 container build independently ran the unchanged bundle checker: gzip9 initial84567,chat2600,drawer2191,CSS5602 bytes, all within the same limits. These are distinct container assets, not substituted host measurements.

The project environment's initial strict pip-audit failed because local editable `unipulse==0.1.0` does not exist on PyPI. `--skip-editable` also fails under strict mode and was not retained. The actual strict passing command uses **the same frozen third-party/dev graph with only the first-party install omitted**, without advisory ignores:

```sh
UV_CACHE_DIR=/tmp/unipulse-uv-cache UV_PROJECT_ENVIRONMENT=/tmp/unipulse-p53/audit-venv uv sync --frozen --group dev --no-install-project
UV_CACHE_DIR=/tmp/unipulse-uv-cache UV_PROJECT_ENVIRONMENT=/tmp/unipulse-p53/audit-venv uv run --no-sync pip-audit --strict
```

No reachable high/critical findings were reported by the strict Python/full JavaScript scans; no finding was silenced. This audits third-party dependencies, not unpublished application source.

### Reproduced defects and exact cache proof

The real local Pages emulator initially returned the SPA for bare `/api` and `/mcp`; `_redirects` now canonicalizes bare reserved prefixes into their guarded directory404s. An initial `/app` rewrite to index.html also canonicalized to308; it is now an explicit302 root alias. Actual final loopback probes asserted18 responses using wrangler4.171.1/workerd1.20261203.1, no account/token/deployment:

| Request | Actual status / cache / body |
| --- | --- |
| `/`, `/future/route` |200; `no-cache`; SPA |
| `/index.html`, `/app` |301/302 respectively; Location `/`; `no-cache` |
| bare `/api`, `/mcp`, `/webhooks`, `/health` |301 to same prefix + `/`; `private,no-store`; no SPA |
| corresponding directory `/` paths and `/api/v1/missing` |404; emulator's `no-store`; no SPA |
| `/assets/missing.js` |404; `no-store`; no immutable, no SPA |
| all4 actual hashed JS/CSS assets |200; exactly `public,max-age=31536000,immutable` |

Every response carried the rendered exact `connect-src https://127.0.0.1:4173` and static security base. Generated web/dist/_headers has13 rules: global revalidation/security,8 private backend-prefix rules and4 exact immutable paths, with detach directives before overrides. `_redirects` has7 explicit rules and no catch-all API rewrite. Actual build tests separately exercise HTTPS and local-loopback rendering, exact emitted assets, rule/line limits, guards, private environment canary exclusion and rejected remote HTTP origins. Local selector emits self; no unresolved marker, wildcard API origin, unsafe-inline or unsafe-eval remains. This is local emulator evidence, not hosted Cloudflare evidence.

A preexisting packaging echo fixture intermittently captured zero request headers because it sent a response before reading the request. Its test initially failed83/1, then a draft FIFO correction timed out because a background child inherited the writer. The final test waits for the full header terminator, closes inherited FIFO writers and only then responds; targeted1/23 and complete84/0 reruns passed before adding the two canary cases. No application/Caddy security behavior was weakened. The identified pre-fix stalled container and local Pages emulator were stopped; user volumes retained. No blind retry/timeout increase or missing-header suppression.

The full Python run exposed **tests/test_cli.py:296** requiring exactly two actions. The extended workflow needs seven verified actions; the original workflow/job identity was restored, and a focused run reproduces `assert (7 == 2)` (1 failed/44 selector-deselected). No test was bypassed. A concrete review patch at `/tmp/unipulse-p53/cli-workflow-test.patch` retains checkout/setup-uv requirements and SHA validation while permitting additional actions. **User approval is pending because this file is outside Prompt5.3's allowlist. It has not been edited.** Until approved/fixed/full-gate-rerun, the authored CI has this known failing prerequisite and Prompt5.3 Gate is FAIL.

Current free-tier/qualification sources and exact future API operator contract are in [deployment.md](../deployment.md#prompt-53-ci-and-pages-contract). Public blockers: authorized persistent free/billing-disabled API host/SSH identity/capacity, owned DNS80/443/ACME, actual API/web origins/CORS, qualified existing Pages account/project/token/reviewed Free status, GitHub environment/reviewer/branch/budget eligibility, remote CI and hosted HTTPS/auth/browser/persistence/restore proof. Optional providers/model access and Telegram remain disabled/unverified; the prior requested Groq model remains ineligible. No student credit, ephemeral SQLite hosting or paid fallback is assumed.

**Prompt5.3 Gate: FAIL pending the explicit CI-test file exception. Required listed commands not executed: none; required full-suite failure remains. Remote CI/deploy: UNVERIFIED. LOCAL RELEASE FAIL / PUBLIC LAUNCH FAIL. Stop before5.4.**

## Prompt 5.4 full-system smoke and recovery

**2026-12-08 (Asia/Kolkata). Prompt5.4 local Gate: PASS.** The prior5.3 local prerequisite FAIL is superseded: the reproduced Phase2 CI assertion now permits additional actions while retaining checkout/setup-uv and SHA checks, and the complete suite passes. **LOCAL RELEASE FAIL / PUBLIC LAUNCH FAIL** remain separate:5.5 operator documentation,5.6 final audit and authorized public/live gates are incomplete. Remote CI/web/API deployment are **UNVERIFIED**, not claimed green. No SSH/public deployment, webhook/account/domain/plan action, commit or push occurred.

### Scope, source and real runtime boundary

Read prompts.md C3–C10/5.4, handoff, actual CLI/Settings/lifespan/DB/ingest/transport/cache/telemetry/browser code, packaged profiles, prior CDN/workflow evidence and current primary SQLite/Docker/OpenSSH/GitHub docs. Base remains **f909ac63e831ca8d9bf68f100f78e6b79a84da52**, main/origin-main0/0 with preserved uncommitted5.1–5.3 work. The new implementation is the5.4 allowlist. Four additional owning files were repaired only after named/reproduced prerequisites: tests/test_cli.py:296, web/playwright.config.ts:9, tests/conftest.py:e2e_control and web/e2e/accessibility.spec.ts:11. No backend source, dependency/lock, Docker/Compose/Caddy source, README, model source or real.env change in5.4. Protected.env/models.lock/real model-manifest hashes match their prior snapshots.

Before relying on container tools, the running API reported **UID10001,Python3.12.13,linux/arm64**, writable/data and unwritable/app. Runtime has unipulse/httpx/pypdf; **no pytest/reportlab/icalendar/TraceGuard**. Model generation uses real preverified BGE-small CPU weights, revision aa8f8b060edb00e03bfdd08813a2949946c8ba55; fingerprint **c496b8969915c68d5a11c1baac1f0e9fb894878ccd4963d30d6e9b6b199228aa** unchanged. Dev-only PDF/ICS parsers execute on the host; runtime controls use only installed runtime modules. No sibling package or surprise download is required.

All destructive local work used the new **unipulse-p54** project, separate named state/Caddy volumes and fresh0600 test credentials, not the retained unipulse-local or production state. Models and two explicitly synthetic two-page PDFs were prepared before import. The API remains private; only Caddy127.0.0.1:8080 is published. Actual final image IDs: API **sha256:57a0d47d4ca0d18258014b7c6157498f715f6b89b3fbc178c3d98e60471c3e64**; Caddy **sha256:bf9d8e59f02c05cd9319741e4d1d01eeb373fcd1fbb1a1e198d5fedc7547a179**. Both are unpublished local images, USER10001:10001. Runtime-only graph, read-only roots, exact proxy peer, persistent/data, one worker and resource bounds are retained.

### Requirement -> implementation -> proof -> limit

| ID / requirement | Owning implementation | Actual proof / limit |
| --- | --- | --- |
| P5-A runtime/persistence retained | existing deploy/*; scripts/smoke.py local ownership/Compose controls | Actual healthy nonroot containers, same-session attendance through API restart; final build/bundle checks pass. No shared-volume replicas or live WAL-file copy. |
| P5-B mandatory CI and built-image deploy | .github/workflows/ci.yml:container_smoke; deploy-api.yml | Required smoke/browser job without existence skip; exact tested image artifact/source/run/digests; manual independent-review environment, pinned SSH, existing free-host review, maintenance/backup/migration/health/restore contract. Real actionlint/compiled embedded Python and metadata-fixture tests pass. Remote job/SSH deployment UNVERIFIED. |
| P5-C HTTP/MCP/browser | scripts/smoke.py; tests/test_system.py; web/e2e/dashboard.spec.ts/security.spec.ts | Auth/save/restart/read, conflicts/ICS, real cited source/PDF, both MCP profiles, denials/limiter and15 native Caddy browser journeys pass; no REST mutation substitutes. |
| P5-C backup/restore/failures | scripts/backup.py; scripts/verify_backup.py; tests/test_system.py | Real online SQLite snapshot + referenced PDFs/pinned models; integrity/FK/file/state checks, matching-image/new-path restore; actual restored app/session/cache/ACL/PDF; true failed5→6 SQL transaction rollback plus schema7 refusal/recovery; runtime readonly/missing-model failures and actual volume-subpath inference. |
| P5-C optional transport fixtures | tests/test_system.py provider/Telegram tests | Actual SDKs with explicitly synthetic HTTP replies503/429 and circuit-open, no live provider calls; wrong webhook secret403 before malformed JSON with empty inbox/outbox. Running local Telegram is disabled503, not live success. |
| P5-D hosted/live | docs/deployment.md public blockers | FAIL/UNVERIFIED: no authorized public host/free billing proof/SSH identity/DNS/ACME/CDN credentials/hosted browser/restore/provider/Telegram evidence. |
| P5-E/P5-F operator/final release | deployment.md + this file + handoff |5.4 exact commands/contract recorded;5.5/5.6 remain unexecuted. LOCAL RELEASE FAIL / PUBLIC LAUNCH FAIL. |

### Exact command evidence

From repository root: UV_CACHE_DIR=/tmp/unipulse-uv-cache, CI=true for pnpm, and pinned Node24.19.0/pnpm11.24.0/Python3.12.13/uv0.12.4. Local Compose commands additionally exported **COMPOSE_PROJECT_NAME=unipulse-p54**, **UNIPULSE_LOCAL_ENV_FILE=/tmp/unipulse-p54/stack/runtime.env**, **UNIPULSE_SMOKE_STATE=/tmp/unipulse-p54/stack/state.json**. These are disposable test inputs; no secret contents were printed.

| Exact command | Final observed result |
| --- | --- |
| `PATH="/tmp/unipulse-p53/tools:$PATH" actionlint -version` |1.7.12, verified release executable retained outside repo; SHA2568db11704dc296f096216db4db65d86cd7f0ebfdf4c38453a1da276b137b88388, archive/publisher checksums recorded above |
| `actionlint .github/workflows/ci.yml .github/workflows/deploy-web.yml .github/workflows/deploy-api.yml` with that PATH | PASS; actual YAML/Actions-expression executable validation; embedded Python and remote operator code also compile in packaging tests |
| `uv run --no-sync ruff check src tests scripts` | PASS |
| `uv run --no-sync ruff format --check src tests scripts` | PASS;60 files |
| `uv run --no-sync mypy --strict src scripts` | PASS;35 source files |
| `uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests/test_system.py tests/test_packaging.py` | **62 passed/1 loopback-deselected,17.39s**,0 skips/failures |
| `uv run --no-sync pytest --disable-socket --allow-unix-socket --allow-hosts=127.0.0.1,localhost -q tests/test_system.py tests/test_mcp.py -m loopback` | **2 passed/110 selector-deselected,1.90s**; actual local HTTP and official legacy SDK TCP |
| `uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests --ignore=tests/integration` | **1397 passed/2 explicit-loopback-deselected,68.13s**,0 skips/failures; prior exactly-two-actions failure repaired and retained L1 gate passes |
| Explicit `tests/test_citations.py -k noUncitedPolicyClaim` |52 passed/8 selector-deselected,0.07s |
| `uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests/integration/test_local_embeddings.py` |2 passed, actual offline weights/CLI; no test double |
| `uv run --no-sync python scripts/export_openapi.py --check` | PASS; unchanged SHA39b0e00b17a555d8379418b975c239c02fdf76e176be92e3b48d85533c9d3d2d |
| `pnpm --dir web build` with VITE_API_BASE_URL=https://127.0.0.1:4173 | PASS; strict app/config/E2E typecheck and actual production build |
| `node scripts/check_bundle.mjs` | PASS; host gzip9 initial84580/184320;chat2601/drawer2194/163840 each;CSS4832/40960; separate lazy edges |
| `pnpm --dir web lint`; `pnpm --dir web test` | PASS;226 tests/5 files,0 skips/failures,19.97s |
| `docker compose -f deploy/compose.yaml -f deploy/compose.local.yaml up -d --build --wait` | PASS; new p54 project only; API/Caddy both healthy; exact runtime UID10001. Linux image's own bundle gate independently measured84567/2600/2191/5602 bytes within unchanged limits. |
| `uv run --no-sync python scripts/smoke.py --base-url http://127.0.0.1:8080 --profile local` | PASS; final native HTTP/MCP/ICS/PDF/restart/security/limiter/performance JSON below |
| `E2E_BASE_URL=http://127.0.0.1:8080 E2E_USE_EXISTING_SERVER=1 pnpm --dir web e2e` | **15 expected/0 skipped/unexpected/flaky**,188561.974ms; final rebuilt-image run, no preview server |
| `docker compose -f deploy/compose.yaml -f deploy/compose.local.yaml down` | PASS; only p54 containers/networks removed, named state retained; no-v/production volume change |
| `git diff --check` and final status | PASS; intended5.4 plus preserved earlier work only; no stage/commit/push |

### Actual local smoke and measured limits

Final native result: health ready; student bearer; attendance **40 held/29 attended/version1/recovery4**, same signed session/record after actual API restart; stale write409; separate owner sees[]; three synthetic conflicts; **six independently parsed VEVENTs/six unique UIDs**; extractive73% answer with authorized physicalpage2 source; **two parsed PDF pages** and private/no-store bytes without HTML CSP; legacy initialize/initialized/tool call and modern namespaced tool call both return correct recovery4, mismatch400. Forged/expired401, role403, injected filter/role422, hostile Origin403/Host400, and limiter429 with positive bounded Retry-After pass. Disabled Telegram returns503 on raw malformed JSON before parsing. A supplied W3C parent produces persisted local child spans: correlated count1 after restart, no sibling SDK.

Final benchmark: **100 attendance GETs,10 preissued fixture identities,10 concurrent workers, all successful; nearest-rank p95=92.764ms, median=45.531ms, target<200ms met**. A prior successful measurement was92.326ms/51.412ms before bounded-response hardening; both are labeled observations, not retries to hide a target miss. Only the owned fixture limiter rows were cleared to establish a fresh window; subject/IP limiter enforcement remained enabled and was separately observed429 before measurement. No auth issuance or remote provider timing is included.

Machine: **AppleM2,8 cores,17179869184 bytes RAM,Darwin25.6.0/arm64**; Docker VM8 CPUs/8319705088 bytes; API constrained2 CPUs/2GiB/128PIDs and one worker, Caddy1CPU/256MiB. LoopbackHTTP/Caddy, warmed real BGE model, no network/CPU throttle. No public/cold/cloud performance SLA. The browser run separately measured the UI and applied explicit CDP200ms latency only during its cancellation security case.

### Backup/restore and standalone execution

The system recovery test writes40/29 attendance and a validated cached answer into real WAL SQLite; reserves writes, invokes sqlite3.Connection.backup, captures referenced content-addressed PDFs and pinned model files, and verifies integrity_check/foreign_key_check plus seven logical table fingerprints. Restore into a distinct private path preserves the original signed session, exact attendance/version/calculation, chunks/corpus generation, cache hit and source ACLs. The restored actual app reports ready, serves the authorized PDF and denies the faculty-only PDF404. Its document binding is regenerated for the restored database path. The actual API image also initializes the restored volume subdirectory and returns a real384-D CPU vector at UID10001, with Docker's actual VolumeOptions.Subpath verified. Its uniquely labeled probe container/volume are removed after testing.

Corrupt PDF/model/DB, symlink/path/extra-file changes, wrong image identity, existing destination, non-quiesced source and writer contention fail closed. A separate actual5→6 migration injects a SQLite error **after ALTER and before final version change**; transaction rollback retains version5, excludes the partial column and preserves auth/attendance/events/document/chunk/cache state. A future7 schema is independently refused without modification, and a matching verified6 snapshot restores a clean compatible store while retaining failed7 state. Read-only telemetry DB fails span writes without replacing a successful business HTTP result. Actual nonroot/network-disabled runtime probes fail unwritable DB/missing-model startup rather than downloading or weakening permissions.

The following exact standalone commands were executed successfully against **disposable host data**, not production. The source SHA is the dirty checkout's base identity, not a claim that uncommitted changes are published. The snapshot matched the then-existing local API image db19... (retained previous image); final rebuilt image IDs are separately recorded above.

```sh
UV_CACHE_DIR=/tmp/unipulse-uv-cache uv run --no-sync python scripts/backup.py \
  --data /tmp/unipulse-p54/stack/data --output /tmp/unipulse-p54/standalone-snapshot \
  --source-sha f909ac63e831ca8d9bf68f100f78e6b79a84da52 \
  --image-digest sha256:db19bef5db4a888290e6d198dcda8c0aaec71c889583aec9dd3394e365d9249f --quiesced
UV_CACHE_DIR=/tmp/unipulse-uv-cache uv run --no-sync python scripts/verify_backup.py \
  --snapshot /tmp/unipulse-p54/standalone-snapshot --restore /tmp/unipulse-p54/standalone-restored \
  --expected-image sha256:db19bef5db4a888290e6d198dcda8c0aaec71c889583aec9dd3394e365d9249f
```

Actual outputs: `{"snapshot":"verified","schema":6,"files":10}` and `{"restore":"verified","schema":6,"tables":7}`; both exit0. These standalone source data contain the labeled seed/corpus; the independent system test above adds/asserts attendance and cache mutations. Backup/restore directories0700/files0600; no live WAL file copy, operator env/JWT key or sibling package included. Cleanup touches only owned temporary files; no user volume or existing backup is deleted.

### Reproduced prerequisite/harness defects and repairs

- **tests/test_cli.py:296**: focused failure7==2 from5.3. This5.4 request authorizes existing-file repairs for reproduced failures; changed the obsolete count to permit extra actions while explicitly requiring checkout/setup-uv and all SHA pins. Full1397 suite and named52-case L1 gate pass; no bypass/skip.
- **web/playwright.config.ts:9 / tests/conftest.py:e2e_control**: requested external-server variables were ignored by a hardcoded4173 origin and host-browser.sqlite3 control path. They now require paired explicit Caddy mode/origin plus owned state, suppress preview startup, and run real container controls; absolute4173 Blob expectation now derives from the selected origin. Original HTTPS preview mode remains a separate supported test profile. No production setting/browser secret knob was added.
- **scripts/smoke.py fixture transfer**: initial native PDF503 despite valid source text/model was traced to copied document-store `.database` binding hashing the host DB path. Runtime metadata showed correctUID/mode and a catalog-lock refusal. Import now excludes those nonportable lock/binding files; the identified copied binding was removed only from the owned stopped p54 test volume. Real PDF, restore/path-rebind and browser checks now pass; no backend storage guard was weakened.
- **web/e2e/accessibility.spec.ts:11**: first packaged run14passed/1failed because Caddy emits standard optional whitespace in `public, max-age=31536000, immutable`; the assertion now parses commas and requires the same three exact directives. The corrected full run and final rebuilt-image15-case run both pass; no timeout/retry/skip change.
- New tests initially exposed their own mismatched expectations (missing source binding, SQL expiry invariant, telemetry client address, synthetic provider model ID and a missing test import); fixtures/assertions were corrected to the actual contracts before final full gates. Failed evidence is retained in temporary logs; earlier red runs are not represented as passes.

### Deployment boundaries, evidence and final verdict

The required CI container job is authored and locally its constituent commands pass; its Ubuntu firewall/Actions execution is still **remote UNVERIFIED**. The manual API workflow checks exact trusted main CI source/run/artifact and existing independent-review environment; uploads only built images and tested operator files; pins SSH host identity; requires current reviewed free/billing-disabled persistent-host evidence; stops mutation ingress, verifies a matching backup/restore before migration; health/smokes and restores the prior image with matching clean snapshot state on failure. Existing host layout/subpath/UID/storage/DNS/ACME requirements and recovery-point limits are explicit in [deployment.md](../deployment.md#manual-api-deployment-implementation-and-required-existing-host-layout). No unknown host was contacted, no resource provisioned, and no rollback was guessed on real user data. Local metadata-fixture/source compilation/config validation are not hosted deployment evidence.

Public blockers remain exact: authorized persistent free/billing-disabled host and capacity; protected SSH key/pinned host identity and prior healthy deployment/layout; owned DNS/reachable80/443/ACME; actual public API/web origins/CORS; qualified existing Pages account/project/token/Free review; GitHub environment/reviewer/branch/budget eligibility; real remote CI and hosted HTTPS/auth/browser/persistence/restore. Optional live providers and Telegram remain DISABLED/UNVERIFIED, including recorded ineligible requested Groq model; synthetic SDK/Telegram fixture replies do not satisfy live verification. No official institutional corpus or enrollment proof is claimed.

Ancestor code-navigation helper XERJ was unavailable at localhost:9200 (definition lookup exit2); bounded direct symbol/file reads were used. No repository-wide index or external feedback was created. This optional navigation helper is not an application verification gate.

**Prompt5.4 Gate PASS; required checks not executed: none. LOCAL RELEASE FAIL / PUBLIC LAUNCH FAIL pending5.5/5.6 and authorized public gates. Stop after5.4.**

## Prompt 5.5 operator documentation and disposable walkthrough

**2026-12-08 (Asia/Kolkata). Prompt 5.5 documentation Gate: PASS.** Read C0–C10, handoff, current CLI/Settings/env, REST/OpenAPI/MCP, deployment/workflows/scripts, model/source manifests and all phase evidence. The scope is exactly README.md, docs/architecture.md, docs/operations.md, docs/contracts.md, docs/deployment.md, .env.example, this evidence and docs/PHASE_HANDOFF.md. No implementation/dependency/lock/workflow/container edit, real-secret change or later-prompt work occurred. The existing uncommitted 5.1–5.4 changes were preserved; base remains f909ac63e831ca8d9bf68f100f78e6b79a84da52, main/origin-main 0/0. No commit/push/deployment, account/plan/domain/SSH action or Telegram message/registration was executed.

### Requirement, implementation, command, result and limitation

| Requirement | Current documentation / verification | Actual result and boundary |
| --- | --- | --- |
| P5-E runnable setup/identity/PDF/ask/ICS | README.md:7, six executable shell blocks; real isolated CLI/native HTTP/Chromium walkthrough below | PASS; actual private configuration, BGE CPU weights, DB, synthetic corpus, attendance and parsed ICS. Tested current working-tree overlay, not a claim that unpublished code is in a remote clone. |
| P5-E contracts/security/calculator | docs/contracts.md:7; docs/operations.md:5; .env.example:1; exact OpenAPI check and both executable MCP profiles | PASS; 35 runtime names + nine explicitly ignored deployment names reconciled, no unknown active dotenv key. Schema 6, calculator 1, citation rule 2, REST v1, MCP 2025-11-25 / 2026-07-28; source-derived role/cohort, math, cache, L1 and trace boundaries. |
| P5-E source/model/provider/channel operations | docs/operations.md:93; docs/architecture.md:30; real model verification/ingest/doctor and explicit empty official manifest | PASS locally; synthetic provenance retained, official manifest empty. OCR/free account access/stock API evidence/embedding-selector limitations disclosed; no live provider/Telegram/native TraceGuard readback claim. |
| P5-E revocation/recovery/sustainability | docs/operations.md:40; docs/deployment.md:281; stopped-server rotation and standalone SQLite snapshot/restore below | PASS on disposable state. Existing-host/CDN/free-service exit/retention and matching image/state rollback documented; no host migration/publication executed. |
| P5-A/P5-B/P5-C preserved implementation | prior 5.2–5.4 evidence; current source/locks unchanged; production build and actual bundle gate rerun | Prior packaging/Caddy/system/restore test results are historical evidence, not rerun counts in 5.5. Dev-server walkthrough here complements the prior built-Caddy suite. |
| P5-D/P5-F public/final release | docs/deployment.md:196; current handoff | PUBLIC LAUNCH FAIL for exact external blockers below. LOCAL RELEASE FAIL pending 5.6 final audit; 5.5 does not perform that audit or establish remote CI success. |

### Isolation and exact quick-start execution

Executed `git clone https://github.com/rishav-raj-genx/UniPulse.git /tmp/unipulse-p55/project` (exit 0). The disposable clone was checked out at the base above and overlaid with the reviewed tracked diff and nonignored untracked source files. Ignored env/var/dependencies/private data were not copied. This is necessary because the implementation is still unpublished. Every README nondeployment quick-start command then ran from that disposable root with a whitelisted environment, no real provider/Telegram keys, UV_CACHE_DIR=/tmp/unipulse-uv-cache, CI=true and WRANGLER_SEND_METRICS=false. Fresh JWT/passcode/token files stayed private; prompts used an owned pseudo-terminal and values were never printed.

The six checksum-verified public model files and manifest were explicitly staged from the existing local prepared cache. `models prepare-local` reverified those locked bytes and ran real CPU inference; this is **cached preparation**, not a new download claim. Runtime calls did not acquire weights. Revision aa8f8b060edb00e03bfdd08813a2949946c8ba55, MIT, 384 dimensions, fingerprint c496b8969915c68d5a11c1baac1f0e9fb894878ccd4963d30d6e9b6b199228aa; the ONNX file is 66,465,124 bytes. Existing source model/manifest and real backend .env hashes remained unchanged.

| Exact command / executable documented block | Exit / actual result |
| --- | --- |
| `uv sync --frozen --group dev` | 0; locked 109-package Python graph, no lock edits |
| `pnpm --dir web install --frozen-lockfile` | 0; 313 packages added/reused on this platform, no resolution/lock change |
| README private configuration block (`umask 077`, `mkdir -p var`, `uv run --no-sync python - <<'PY' … PY`) | 0; exclusive new .env mode 0600, generated signing key and hidden confirmed synthetic faculty passcode; CR/providers/Telegram disabled |
| `uv run --no-sync unipulse models prepare-local` | 0; verified cached locked files plus real CPU inference |
| `uv run --no-sync unipulse models verify` | 0; real offline model ready |
| `uv run --no-sync unipulse db init` | 0; schema 6 |
| `uv run --no-sync unipulse seed --demo` | 0; **five event definitions**, six occurrences in the demonstrated window; no attendance/official policy inserted |
| `uv run --no-sync unipulse doctor` | 0 after setup and again as the required check; local/extractive, mandatory model ready |
| README synthetic PDF/manifest Python block | 0; actual two-page PDF; title begins `Synthetic: `, public-to-all-three-roles cohort ACL, no institutional provenance claim |
| `uv run --no-sync unipulse ingest --manifest var/demo/manifest.json` | 0; one canonical document, two chunks with physical pages retained |
| `uv run --no-sync unipulse auth student --token-file var/student.token` | 0; exclusive 0600 file, bearer withheld |
| `uv run --no-sync unipulse ask --token-file var/student.token --question 'What target appears in the synthetic laboratory example?'` | 0; extractive 73% sentence with DEMO_PUBLIC physical-page-2 citation |
| `uv run --no-sync unipulse auth faculty --token-file var/faculty.token` | 0; hidden passcode verified, private token file |
| `uv run --no-sync unipulse serve --host 127.0.0.1 --port 8000` | Started, readiness 200 and real HTTP flows passed; intentional SIGINT exit 130 on owned teardown |
| `pnpm --dir web dev` | Started on localhost:5173 and real browser flows passed; intentional SIGINT exit -2 on owned teardown |
| README native HTTP/ICS Python block | 0; own CLI_DEMO 40/29/version 1/recovery 4; authenticated text/calendar parsed independently as six VEVENTs and saved to private var/demo.ics |
| `uv run --no-sync unipulse maintenance --limit 100` | 0; bounded count-only cleanup, no business row deletion |
| docs/contracts.md MCP Python block | 0; both negotiated/native profiles, recovery 4, modern private TTL 300000/complete envelope and no session header |

Browser **Chromium 159.0.8154.6**, real dev SPA/backend without intercepted business routes: student login, explicit 40/29 save/reload, three conflicts, six-event ICS download/parse, cited 73% answer/source page 2/private PDF, faculty login and logout all passed. Only http://localhost:5173 and http://localhost:8000 were observed; no page/console/failed-network issues. This verifies bytes and intended PDF page target, not rendered native-viewer/cross-browser certification. CLI and browser guests intentionally own different records.

The first browser checker completed those business flows but incorrectly expected the student-start button immediately after faculty logout (Faculty remained selected). It failed once; the disposable checker was corrected to select Student explicitly and the full walkthrough was repeated with a fresh CLI identity, preserving old rows. No application change, timeout increase, skip or flaky-test rerun was used. After the two complete walkthroughs, the disposable DB contained four attendance rows, five event definitions, one document and two chunks. Six refers to **calendar occurrences**, not seed definitions; README/deployment wording was corrected accordingly. No screenshot/count is invented.

### Required commands and build evidence

All required help/check commands below exited **0** against that actual isolated implementation:

```sh
uv run --no-sync unipulse --help
uv run --no-sync unipulse doctor
uv run --no-sync unipulse ingest --help
uv run --no-sync unipulse models --help
uv run --no-sync unipulse maintenance --help
uv run --no-sync python scripts/export_openapi.py --check
uv run --no-sync python scripts/smoke.py --help
uv run --no-sync python scripts/backup.py --help
uv run --no-sync python scripts/verify_backup.py --help
VITE_API_BASE_URL=https://127.0.0.1:4173 pnpm --dir web build
node scripts/check_bundle.mjs
```

OpenAPI is unchanged, SHA256 39b0e00b17a555d8379418b975c239c02fdf76e176be92e3b48d85533c9d3d2d. Production build includes strict frontend/E2E-config typechecks and passed in the disposable clone and again in the actual working tree. The build-only HTTPS loopback origin is explicit and starts no server. Actual gzip-9 bytes: initial JS **84,580 / 184,320**, lazy chat **2,601 / 163,840**, drawer **2,194 / 163,840**, CSS **4,832 / 40,960**; bundle failures []. Generated CSP contains that exact API origin; immutable rules address emitted hashes only, HTML/config revalidate, no unresolved API placeholder. The root build initially encountered sandbox pnpm-store access/module-reinstall detection (exit 1); using the installed tool/store with CI=true and authorized access passed, with package/locks unchanged. This was not an application failure. No full Python/unit/container suite is claimed rerun for documentation-only changes; their dated 5.4 counts remain above.

### Rotation, snapshot and operator-command verification

With both owned servers stopped, executed these exact additional commands on disposable data (all exit 0):

```sh
uv run --no-sync python scripts/backup.py --data /tmp/unipulse-p55/project/var --output /tmp/unipulse-p55/rotation-snapshot --source-sha f909ac63e831ca8d9bf68f100f78e6b79a84da52 --image-digest sha256:57a0d47d4ca0d18258014b7c6157498f715f6b89b3fbc178c3d98e60471c3e64 --quiesced
uv run --no-sync python scripts/verify_backup.py --snapshot /tmp/unipulse-p55/rotation-snapshot --restore /tmp/unipulse-p55/rotation-restored --expected-image sha256:57a0d47d4ca0d18258014b7c6157498f715f6b89b3fbc178c3d98e60471c3e64
uv run --no-sync unipulse ingest --manifest data/official/manifest.json
```

Snapshot/restore report schema 6, nine files and seven verified table fingerprints, integrity/foreign-key checks, referenced PDF and pinned model hashes. Image identity is the existing local 5.4 image, not a published release or a claim that this host quick start ran inside it. The official manifest command is a genuine empty no-op. The matching restored-app startup/ACL/cache proof remains the separately executed 5.4 system evidence, not an invented 5.5 run.

The first draft of docs/operations.md's rotation heredoc reproduced EOFError (exit 1) because `input()` tried to read consumed stdin. An intermediate `open('/dev/tty','r+')` attempt was unsuitable for a nonseekable terminal; the final example uses hidden `getpass` terminal input for role/passcode. The **exact final documented block** passed twice: faculty rotation (exit 0), then all-signing/session rotation (exit 0). Old faculty `ask --token-file var/faculty.token --question 'What is the synthetic laboratory target?'` returned expected auth exit 2; the same ask with var/student.token still returned 0. `auth faculty --token-file var/replacement-faculty.token` accepted the new hidden passcode (0). After all rotation both old student/replacement faculty asks returned expected 2. Active sessions=0; all four attendance rows, five event definitions, one document and two chunks remained; .env stayed 0600. Finally `uv run --no-sync unipulse delete-doc --doc-id DEMO_PUBLIC` returned 0 on that explicitly owned synthetic document. No implementation file required repair.

### Configuration, links, service review and stop

Reconciled all 35 Settings names/defaults with .env.example and browser build code; nine existing deployment-only active names are deliberately ignored by Settings. Additional workflow/tool selectors are comments only, not invalid backend dotenv entries. The build exports only validated VITE_API_BASE_URL; real provider/JWT values are absent. Local document paths/fragments/source line anchors were checked across all eight allowed files; final result and cleanup are recorded below. No new package or lock change occurred in 5.5.

Current primary-source review retains selected-model [Gemini free/privacy limits](https://aistudio.google.com/docs/pricing), [Azure dedicated Free/shared 50MB versus billed serverless](https://learn.microsoft.com/en-us/azure/search/search-limits-quotas-capacity), [Groq's 2026-08-16 free/developer retirement of the requested model](https://console.groq.com/docs/deprecations), [Pages Free limits](https://developers.cloudflare.com/pages/platform/limits/) and [Telegram HTTPS/secret registration contract](https://core.telegram.org/bots/api#setwebhook). These are dated terms, not actual account eligibility or perpetual promises. No replacement paid/free model was silently chosen. The stock API does not load the CLI eligibility file; its remote generation remains unqualified, and stock canonical embeddings remain local. The operational limitations are explicitly documented.

Public launch blockers: existing authorized persistent free/billing-disabled API host and durable capacity; protected SSH identity/pinned host key/prior healthy layout; owned DNS and reachable 80/443/ACME state; actual public API/web origins and exact CORS/CSP; qualified existing Pages account/project/token/current Free evidence; GitHub protected-environment/reviewer/branch/budget eligibility; real remote CI and hosted HTTPS/auth/browser/persistence/restore proof. Optional cloud providers/live Telegram/native TraceGuard bridge readback remain DISABLED/UNVERIFIED; no official institutional corpus or enrollment verification is claimed.

Final checks: **96 local Markdown path/fragment/source-line links, zero errors**; Settings example validates with a generated private signing value; all 35 runtime names/nine ignored deployment names match with zero missing/unknown active keys. Twenty actual implementation/workflow/container files match the isolated walkthrough source. Protected real .env/model-source/model-manifest hashes and pyproject/uv/frontend package/lock hashes match the pre-5.5 baseline. Built JS contains none of the actual nonempty private secret/key/token/passcode values checked. `git diff --check` exits 0. Handoff is **67 lines**, within 120. No implementation repairs or new dependencies were needed.

Owned backend/UI processes are stopped and ports 8000/5173 are closed. Removed only /tmp/unipulse-p55/project, rotation-snapshot, rotation-restored, private.json and the owned raw walkthrough logs; sanitized command/result/browser/rotation/link/check metadata remain in /tmp/unipulse-p55. The failed sandbox pnpm-store probe also created a new 8KiB .pnpm-store directory (absent from initial status); that owned tool artifact was removed. No prior-phase backup, model cache, unrelated process or Docker/user volume was removed. The temporary rotation-file probe failed before any state mutation; the final terminal-safe example was fully verified before cleanup.

**Required 5.5 checks not executed: none. Prompt 5.5 documentation Gate PASS. LOCAL RELEASE FAIL pending 5.6 final audit. PUBLIC LAUNCH FAIL for the blockers above. Stop after 5.5; no deployment or later-prompt work.**

## Prompt 5.6 final cross-phase audit and local delivery

**2026-12-08, Asia/Kolkata.** This is the final Phase 5 audit, not deployment/publication authority. Read C0–C10, every P0–P5 exit checklist, all phase evidence, the current handoff/diff, owning source/tests, locks, schemas, CLI, workflows, packaging and operator documentation. Existing local refs remain main/origin-main 0/0 at **f909ac63e831ca8d9bf68f100f78e6b79a84da52**; the reviewed implementation includes preserved unpublished working-tree changes. No commit, push, resource/account/plan/domain operation, SSH connection, Telegram registration/message or public deployment occurred.

### Demonstrated gaps and completed targeted plan

1. **CI omitted API workflow validation.** Both `.github/workflows/ci.yml` actionlint commands named CI/web only. In a disposable copy, inserting an invalid API Actions expression still returned 0 from the old command, while all-three-workflow validation returned 1. Extend both existing invocations to deploy-api.yml and strengthen **tests/test_packaging.py:434** to include the API workflow in pinned-action/read-only/privileged-trigger checks and require complete validation in both mandatory jobs. The new assertion first failed; after repair **1 passed/34 deselected**. Both actual final CI validator commands now reject the invalid disposable API workflow (expected exit 1), and clean actionlint passes. The original L1/Python gate identity and all security assertions remain.
2. **Operator metadata/current status.** The final audit makes the old current README/architecture/deployment “audit pending” text obsolete. Update those owning docs, operations and handoff to distinguish local delivery from public launch, and document the existing integration-only **UNIPULSE_TEST_MODEL_CACHE** and Playwright setup/cache selectors as comments/tool inputs, never active backend Settings. The 35 runtime names/nine ignored deployment inputs and configuration validation remain unchanged.
3. Rerun affected validation and the full requested local gates, including current advisories, native model/HTTP/MCP, both real-browser profiles, actual container health/restart, standalone backup/restore and hygiene. A temporary import-order lint failure in the strengthened test was corrected and final Ruff passed. The standalone restore harness initially supplied TestClient's non-IP default address; the real ingress correctly rejected it. Using an explicit loopback address passed without changing ingress. The independent golden helper initially assumed omitted scenario fields existed; it now respects their documented zero defaults. No app formula/schema, scope predicate, timeout, required test or skip policy was weakened.

Exact changed owners in this audit: **.github/workflows/ci.yml, tests/test_packaging.py, README.md, .env.example, docs/architecture.md, docs/operations.md, docs/deployment.md, docs/evidence/phase-5.md, docs/PHASE_HANDOFF.md**. No src implementation, dependency/package/lock, model/source manifest, Docker/Caddy/Compose recipe or real .env change. A 137-file baseline includes the public source inventory and protected hashes. All earlier uncommitted changes remain intact.

### Final P0–P5 requirement → path → command → result matrix

Command aliases refer to the exact command ledger below. **PY** includes real file-backed services and explicit SDK/transport doubles; **EMBED** is actual cached CPU inference with Python sockets denied; **LOOP** uses actual loopback TCP; **PREVIEW/CADDY** are real Chromium with real business APIs. A local PASS does not certify an unavailable provider/account/host/native bridge. No mock is classified as hosted/live proof.

| ID | Owning implementation / durable verification | Command → actual local result; limitation |
| --- | --- | --- |
| P0-A | pyproject.toml:1; config.py:117; test_config.py | SETUP/TYPES/PY → PASS, frozen graph, immutable validated settings, weak-key and sanitized-error cases; entropy still comes from secrets generation. |
| P0-B | db.py:298; repositories.py:119/:192/:370; seed.py:60 | PY/RESTORE/SMOKE → PASS, transactional schema 6/WAL/FK/rollback/concurrency, versioned owner writes and restart durability; one local persistent store. |
| P0-C | auth.py:239; models.py; test_auth.py | PY/LOOP/SMOKE → PASS, real HS256/Argon2id and active sessions, expiry/revocation/cohort/role/owner denial; no enrollment/SSO/recovery claim. |
| P0-D | telemetry.py:126/:203; repositories.py:522 | PY/LOOP/SMOKE plus real fallback probe → PASS locally, W3C parent/child IDs, cancellation/privacy/usage and storage-failure isolation; installed native bridge absent/unverified. |
| P0-E | test_config.py/test_db.py/test_auth.py/test_telemetry.py | TYPES/PY → PASS, strict/security/clock/concurrency regressions included; not extra additive tests. |
| P0-F | current tree, contracts.md, this matrix, handoff | HYGIENE → PASS, bounded handoff, exact scope and current contracts; later phases are now authorized/completed, no unrelated service/Phase 6 scaffold. |
| P1-A | attendance.py:13/:42; models.py:85; test_attendance.py:352 | PY and independent integer-threshold probe → PASS, all 21 unchanged golden records including 40/29→4 and 1/0/99.9→999. |
| P1-B | schedule.py:24/:49; models.py campus_datetime; test_schedule.py | PY/SMOKE → PASS, aware IST intervals, finite recurrence/exclusions/overnight, half-open and window/occurrence bounds. |
| P1-C | schedule.py:129; test_schedule.py; dashboard.spec.ts | PY/PREVIEW/CADDY → PASS, deterministic five conflict types/complete scoped pairs; three synthetic window conflicts observed. |
| P1-D | calendar_export.py:53; test_calendar.py | PY/SMOKE/PREVIEW/CADDY → PASS, independently parsed six unique VEVENTs, UTC timed/exclusive DATE ends, stable UIDs/escaping/75-octet UTF8 folding and valid empty calendar. |
| P1-E | test_attendance.py/test_schedule.py/test_calendar.py | PY/TYPES plus unchanged shared fixtures → PASS, boundary/oracle/property coverage retained; measured case counts are not invented assertion totals. |
| P1-F | contracts.md:23; README.md; handoff | HYGIENE → PASS, exact rational math and service/ICS contracts; 75% and demo dates remain configured/synthetic. |
| P2-A | rag/contracts.py:264; local_search.py:70; azure_search.py:81/:135 | PY/EMBED → PASS, ACL before BM25/vector top-k, RRF60, vector validity, actual Azure SDK/preFilter wire and downgrade/fencing; Azure HTTP responses are fixtures, not a qualified F0 service. |
| P2-B | rag/ingest.py:322/:590; embeddings.py:50; test_ingest.py | PY/EMBED → PASS, bounded PDF subprocess, scans/OCR_REQUIRED, safe paths, 32-item/three-attempt embedding batches, atomic shorter replacement/delete/ACL/generation/cache fencing. No paid OCR. |
| P2-C | embeddings.py:93; providers.py:183/:359/:486; cache.py:121 | PY/EMBED/RESTORE → PASS, actual locked local 384-D weights, Gemini→Groq transient order/8s/18s/60s bounds and SDK retries, exact 86400s/single-flight/private cache via real DB and explicit provider HTTP fixtures. |
| P2-D | citations.py:65/:119; service.py:52; test_citations.py | L1/PY → PASS, 52 named adversarial candidate cases; every returned/cached sentence is sealed against authorized evidence. L1 is coverage/membership, not entailment/truth. |
| P2-E | cli.py:118/:367/:482/:510; test_cli.py; integration/test_local_embeddings.py | PY/EMBED/DOCTOR → PASS, actual offline CLI init/seed/ingest/auth/ask/cache/replacement and safe secret/token files; no implicit model acquisition. |
| P2-F | providers.py:81/:148; cli.py:242; operations.md | PY/ADVISORY plus presence-only review → PASS for honest qualification/failure boundaries. Cloud keys absent; current requested Groq free model retired. Live free-account/model proof UNVERIFIED. |
| P3-A | api/routes.py:67; dependencies.py:57/:276; models.py; openapi.json | PY/OPENAPI/LOOP → PASS, 22 operations/20 schema paths, closed DTOs/defaults, exact roles/status/error/PDF/ICS contracts. |
| P3-B | api/middleware.py:179/:216; rate_limit.py:119 | PY/LOOP/SMOKE → PASS, streamed 64KiB cap, Host/Origin/CORS/framing/proxy/duplicate-header guards, atomic subject/IP/chat/health/Telegram windows, exact 60s expiry and positive Retry-After. |
| P3-C | api/mcp.py:94/:265/:287/:504; fixtures/mcp_legacy.json/mcp_modern.json | PY/LOOP/SMOKE → PASS, both pinned profiles, schemas/headers/Base64 consistency/private discovery TTL300000/result envelopes. Official legacy SDK TCP and modern native HTTP are verified; modern official-SDK TCP certification remains unverified. |
| P3-D | api/telegram.py:205/:365/:571/:735; auth.py:67 | PY → PASS, actual durable inbox/outbox/leases/restart/retry/generation/secret-first guards with explicitly mocked remote HTTP. Running package channel DISABLED; live delivery/registration UNVERIFIED, no exactly-once claim. |
| P3-E | service.py:52; dependencies.py:57; telemetry.py:446; cross-transport tests | PY/L1/LOOP/SMOKE → PASS, common auth/answer/citation/cache/trace services; unauthorized/invalid/empty paths generate zero provider calls; no prompt/PDF/token payload spans. |
| P3-F | test_security.py/test_rate_limit.py/test_mcp.py/test_telegram.py | PY/TYPES/OPENAPI → PASS, no required skips, security canaries and exact protocol boundaries; remote transport fixtures stay labeled. |
| P4-A | web/src/api.ts:36; auth.tsx; types.ts | WEB/PREVIEW/CADDY → PASS, receiver-bound fetch, unknown-JSON guards, real guest/staff routes, sessionStorage only, abort/expiry/role clearing and disabled roles. |
| P4-B | AttendanceSimulator.tsx/AttendanceRadar.tsx; attendance.ts | WEB/PREVIEW/CADDY → PASS, shared goldens/BigInt exactness, 250ms hypothetical validation, explicit versioned save/reload/reapply and accessible native SVG/text. |
| P4-C | ConflictBanner.tsx/SchedulePanel.tsx; dashboard.spec.ts | WEB/PREVIEW/CADDY → PASS, real authorized event details/conflicts and independently parsed download; scenarios do not mutate counts. |
| P4-D | ChatPanel.tsx/CitationDrawer.tsx; api.ts | WEB/PREVIEW/CADDY → PASS, loading/empty/abstention/degraded/error/429/cancellation, literal citations/hostile text, current-version bearer source/PDF, Blob page target/revocation/focus. Native PDF rendered-page/cross-browser certification not claimed. |
| P4-E | styles.css; accessibility.spec.ts; check_bundle.mjs | WEB/PREVIEW/CADDY → PASS, 320/375/768/1440, keyboard/axe/reduced motion/contrast and actual gzip budgets. Automated measured coverage is not blanket accessibility certification. |
| P4-F | web tests/E2E, build headers, .gitignore | WEB/HYGIENE → PASS, actual state mutation/auth invalidation and no private config value in public artifacts; no screenshot/uptime badge invented. |
| P5-A | deploy/Dockerfile:1; compose.yaml/local; Caddyfile/local | CONTAINER/SMOKE/PY → PASS, locked multi-stage/no sibling/nonroot/read-only/bounded runtime, explicit model import, one persistent DB/documents/models volume and exact Caddy peer; no public ACME in local profile. |
| P5-B | all three workflows; web/vite.config.ts:10; public headers/redirects; test_packaging.py | ACTIONLINT/PY/WEB/CADDY → PASS locally, verified action SHAs/CLI/locks, no secret-bearing PR trigger, mandatory offline gates, manual protected image/static publication and exact cache/CSP policies. Remote Actions/deploy UNVERIFIED. |
| P5-C | scripts/smoke.py/backup.py/verify_backup.py; test_system.py | PY/LOOP/SMOKE/RESTORE/PREVIEW/CADDY → PASS, real restart/identity/HTTP/ICS/MCP/PDF/spans, online backup and restored app/ACL/cache, failed migration/lock/read-only/missing-model/expiry/provider-exhaustion/telemetry failure cases. |
| P5-D | deployment.md:196; production read-only smoke; external presence metadata | Explicit blocker alternative documented, no authorized public URL/host/account available. **PUBLIC LAUNCH FAIL**; no local fixture substituted for DNS/TLS/CDN/persistence/cross-origin/live proof. |
| P5-E | README.md; architecture.md/operations.md/deployment.md/contracts.md; .env.example | Current command/Settings review, unchanged executable 5.5 setup plus fresh DOCTOR/EMBED/RESTORE/browser gates → PASS locally; free-exit/secret/retention/rotation/rollback and unsupported capability limits explicit. |
| P5-F | this complete ledger/matrix; current handoff; final scope/hashes | All required local gates executed; final local/public verdicts are separate below. No automatic publication, push or Phase 6. |

Implementation paths without prefix above are under src/unipulse; tests are under tests; browser components are under web/src/components. Prior phase logs remain dated history, not substituted current counts.

### Exact final local gate ledger

Application test commands ran without live provider keys; ordinary Python explicitly denies sockets and excludes only the separately run integration directory. Tests clear application env and use isolated DBs; loopback tests are selected explicitly. Advisory requests and public action-tag metadata reads are separate network operations. UV_CACHE_DIR=/tmp/unipulse-uv-cache; CI=true; WRANGLER_SEND_METRICS=false; HF_HUB_OFFLINE=1/TRANSFORMERS_OFFLINE=1. Production WEB/PREVIEW build context sets **VITE_API_BASE_URL=https://127.0.0.1:4173**. ACTIONLINT uses PATH=/tmp/unipulse-p53/tools:$PATH. No values from real .env were printed.

| Alias / exact command | Exit / final actual result |
| --- | --- |
| SETUP `uv sync --frozen --group dev` |0;109 packages checked, unchanged lock |
| ADVISORY `uv run --no-sync pip-audit --strict` |0 in the established isolated frozen third-party environment described below; no known vulnerabilities |
| `pnpm --dir web audit --prod --audit-level high` |0;no known vulnerabilities |
| `pnpm --dir web audit --audit-level high` |0;full dev/build graph also reports no known vulnerabilities |
| ACTIONLINT `actionlint .github/workflows/ci.yml .github/workflows/deploy-web.yml .github/workflows/deploy-api.yml` |0;verified1.7.12 executable, final three-workflow YAML/Actions expressions valid |
| TYPES `uv run --no-sync ruff check src tests scripts` |0;all checks passed after import-order correction |
| `uv run --no-sync ruff format --check src tests scripts` |0;60 files formatted |
| `uv run --no-sync mypy --strict src scripts` |0;35 source files |
| PY `uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests --ignore=tests/integration` |0;**1397 passed/2 explicit loopback-deselected,73.72s**,0 skipped/failures |
| L1 `uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests/test_citations.py -k noUncitedPolicyClaim` |0;**52 passed/8 selector-deselected,0.05s** |
| EMBED `uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests/integration/test_local_embeddings.py` |0;**2 passed,2.26s**;actual local weights and CLI, not fixed vectors |
| LOOP `uv run --no-sync pytest --disable-socket --allow-unix-socket --allow-hosts=127.0.0.1,localhost -q tests/test_system.py tests/test_mcp.py -m loopback` |0;**2 passed/110 selector-deselected,2.26s** |
| OPENAPI `uv run --no-sync python scripts/export_openapi.py --check` |0;unchanged39b0e00b17a555d8379418b975c239c02fdf76e176be92e3b48d85533c9d3d2d |
| DOCTOR `uv run --no-sync unipulse doctor` |0;schema6/real local model ready/offline-extractive |
| `uv run --no-sync unipulse models prepare-local` |0;explicit cached preparation verifies locked files/inference; no new download claimed |
| WEB `pnpm --dir web install --frozen-lockfile` |0;frozen policies/graph, no package/lock edit |
| `pnpm --dir web lint` |0;strict typed ESLint, including E2E |
| `pnpm --dir web typecheck` |0;strict app/config/E2E types |
| `pnpm --dir web test` |0;**226 passed/5 suites**,0 skips/failures |
| `pnpm --dir web build`; `node scripts/check_bundle.mjs` |0 each;gzip9 initial84580/chat2601/drawer2194/CSS4832 bytes,limits184320/163840each/40960;failures[] |
| PREVIEW `pnpm --dir web e2e` |0;**15 expected/0 skipped/unexpected/flaky,82178.312ms**,actual HTTPS production-preview/backend/model/Chromium |
| CONTAINER `docker compose -f deploy/compose.yaml -f deploy/compose.local.yaml config --quiet` |0;no resolved secret configuration output |
| Same Compose `build`; `up -d --wait` |0 each;final packages healthy on retained owned state, nonroot actual runtime |
| SMOKE `uv run --no-sync python scripts/smoke.py --base-url http://127.0.0.1:8080 --profile local` |0;actual final-image restart/auth/ICS/MCP/PDF/security/span checks and bounded benchmark below |
| CADDY `E2E_BASE_URL=http://127.0.0.1:8080 E2E_USE_EXISTING_SERVER=1 pnpm --dir web e2e` |Final exact-image result recorded below; earlier audited-image run also15 expected/0 skipped/unexpected/flaky,189761.649ms |
| Same Compose `down`; HYGIENE `git diff --check`; `git status --short` |Final cleanup/hygiene results recorded below; no down-v/commit/push |

**Strict advisory environment is not an ignore.** Running the exact pip-audit command in the application environment also reproduced exit1 because unpublished editable unipulse==0.1.0 has no PyPI distribution. As established in5.3, executed `UV_PROJECT_ENVIRONMENT=/tmp/unipulse-p56/audit-venv uv sync --frozen --group dev --no-install-project`, then `UV_PROJECT_ENVIRONMENT=/tmp/unipulse-p56/audit-venv uv run --no-sync pip-audit --strict` (both0). Distribution comparison proves **all108 third-party distributions and exact versions equal the application environment; only unipulse==0.1.0 is omitted**. No advisory ID/package ignore, severity suppression or blind upgrade. Application source is tested/inspected, not represented as a PyPI advisory-scanned distribution. Current Python/prod-JS/full-JS advisory responses contain no known findings; no reachable high/critical finding remains from these scans. This is not an OS-image CVE certification or a promise against future advisories.

Reverified all six unique action release-tag commits against public primary GitHub metadata: checkout v7.0.1/3d3c42e5aac5ba805825da76410c181273ba90b1; setup-uv v10.4.2/36300bab3f61b84e19f32b6bd26b7897f3c7e951; setup-node v7.2.0/8fccf151e3ba8038c300f83b40c8fd1e94f9c5ce; cache v6.1.0/55cc8345863c7cc4c66a329aec7e433d2d1c52a9; upload-artifact v7.0.2/cf430e030ddbb5b0abf93d22962f4752f3646cd9; download-artifact v8.0.2/9000827ccba6bdab643e8b6fd33ac0654aef8333. Existing externally installed actionlint1.7.12 binary SHA256 **8db11704dc296f096216db4db65d86cd7f0ebfdf4c38453a1da276b137b88388** matches the verified5.3 release chain above. No new dependency or action revision was chosen. CI's Linux firewall/runner execution remains remote UNVERIFIED; local parsing, negative metadata fixtures/embedded-script compilation, SDK wires, real browsers/containers are verified separately.

### Current runtime, model, security and measured limits

The audit uses **COMPOSE_PROJECT_NAME=unipulse-p54-audit56**, UNIPULSE_LOCAL_ENV_FILE=/tmp/unipulse-p56/stack/runtime.env and UNIPULSE_SMOKE_STATE=/tmp/unipulse-p56/stack/state.json. `scripts.smoke.prepare_local` was called with that exact owned project before import; it creates only labeled synthetic PDFs/events/identities and fresh0600 credentials. A new tar imports the verified models/corpus while excluding document lock/path-binding files; no preexisting local/production volume is reused. Only Caddy127.0.0.1:8080 publishes; API8000 has no host binding. No public ACME, cloud request or Telegram transport is enabled.

Final local unpublished arm64 image identities: API **sha256:bd271f85f60d7c8d06add4c4f73046d4c8326ace295ded896617006a13d6e8bd**; Caddy **sha256:a547a0dc010ff355f5dfb983b97fcbbdd409f748d48bd1fb1eed67a85e407351**. The first API image d2ae3a2741e8250522e668ee49cfb11900bbab2eb28c17cfb860e6e915055bd2 was rebuilt because the final README changes wheel metadata; app source/lock/model bytes are unchanged. Final native smoke and exact-image browser validation are separate from that earlier run. The standalone matching-prior-image restore below deliberately retains its original image identity.

Actual `exec -T api id`: **uid10001(unipulse),gid10001(unipulse)**; both image USER fields10001:10001, both roots read-only/healthy, bounded tmpfs/capability/resource controls retained. API2CPU/2147483648bytes, Caddy1CPU/268435456bytes. API mounts only its named app-data at/data; Caddy mounts its separate state/config and read-only Caddyfile. Caddy validate exits0. Across actual recreation/restarts the same DB inode **591287**,mode0600,uid10001,schema6,WAL,integrity=ok and zero FK violations remain; same signed-session40/29/v1 readback passes. Actual runtime import check finds no TraceGuard sibling.

Final SMOKE: health ready; same-owner attendance40/29/version1/recovery4 after restart; stale409/cross-owner empty; three synthetic conflicts; six independently parsed calendar events; cited synthetic73% physical-page2 answer and two-page private PDF; both MCP profiles plus mismatch denial; expired/forged/auth/role/filter/Host/Origin/rate denial; disabled Telegram503 before malformed parse; persisted W3C-correlated spans=1. The enabled-channel wrong-secret case and provider503/429 exhaustion in PY use explicit remote HTTP fixtures, not a live bot/provider.

Final100 attendance GETs/10 preissued synthetic identities/concurrency10: **p95 nearest-rank84.705ms,median61.641ms,all100 successful,target<200ms met**. The preceding successful package measurement was83.204ms/61.230ms; the rebuild, not a target miss/flaky rerun, required the final check. Limiter remains enabled; only owned fixture rows are reset for a fresh window before timing. Machine **Mac14,2 / AppleM2,8cores,17179869184bytes,Darwin25.6.0 arm64/macOS26.6.2**; Docker29.9.3/Compose5.7.0 VM8CPUs/8319705088bytes. Warm verified BGE on loopbackHTTP, no remote generation or auth issuance in timed requests. This is measured local behavior, not a public/cold/cloud SLA.

Actual model revision aa8f8b060edb00e03bfdd08813a2949946c8ba55/MIT/384dimensions, fingerprint c496b8969915c68d5a11c1baac1f0e9fb894878ccd4963d30d6e9b6b199228aa, six locked files. No weights baked into images or implicit startup fetch. Source corpus remains empty for official provenance. Independent threshold search rechecked all21 shared calculator goldens against expected JSON and actual Python results without using production recovery division. Local W3C probe: one persisted usage-bearing span, installed traceguard=None, bridge_available=false and exactly one bridge_unavailable diagnostic. No native SDK readback is fabricated.

### Standalone backup/restore walkthrough and adversarial recovery

On the separately staged disposable host state, the actual app issued a private session, wrote **STANDALONE40/29/version1/recovery4** and cached a real-model cited answer at corpus_generation2. It was stopped before these exact commands (both exit0):

```sh
uv run --no-sync python scripts/backup.py --data /tmp/unipulse-p56/stack/data --output /tmp/unipulse-p56/standalone-snapshot --source-sha f909ac63e831ca8d9bf68f100f78e6b79a84da52 --image-digest sha256:d2ae3a2741e8250522e668ee49cfb11900bbab2eb28c17cfb860e6e915055bd2 --quiesced
uv run --no-sync python scripts/verify_backup.py --snapshot /tmp/unipulse-p56/standalone-snapshot --restore /tmp/unipulse-p56/standalone-restored --expected-image sha256:d2ae3a2741e8250522e668ee49cfb11900bbab2eb28c17cfb860e6e915055bd2
```

Outputs: **snapshot verified/schema6/files10**, **restore verified/schema6/tables7**. SQLite online backup, integrity/FKs, all referenced PDFs and pinned model manifests/hashes verified. Starting the actual app against the distinct restore returned ready200, accepted the same signed session, read exact40/29/v1/recovery4, returned cache_hit=true at generation2, served the authorized PDF200 and denied faculty-only PDF404. Protected env/JWT values and document bindings are not copied into the snapshot; the app regenerates the binding at the new path. These are existing local-image identities and a dirty-source base identity, not published releases.

The full current PY suite also executes actual failed5→6 migration rollback after ALTER (schema/rows unchanged), future7 refusal and matching6 state recovery, writer reservation/contention, corrupt/escaped/symlink/extra/missing PDF/model/DB snapshot failures, read-only/unwritable runtime and missing-model startup without downloads, expired sessions/cache, provider exhaustion, secret-first enabled Telegram fixture and read-only telemetry DB failure. The restored-volume runtime test uses actual Docker volume-subpath metadata/nonroot CPU inference. No schema rollback is guessed and no live WAL file-only backup is used.

### Artifact hygiene, dependencies, documentation and external boundary

Audited all **135 public baseline text files** including tracked/untracked source, locks, Docker/Caddy/header/config files; matched none of the actual nonempty private env values, complete credential/private-key patterns, application TODO/FIXME/debug stubs or explicit TypeScript any. Strict compiler/linter and no-unused declarations pass. All14 declared Python runtime packages map to real source imports; dev packages map to executed tools/tests/parsers, and JS direct/runtime/build/test/type/required-peer ownership was reviewed. No unused package was identified; no package was added/removed to game an audit. CLI/script report output is intentional, not debug logging; the one narrow reportlab import-untyped annotation is a dev PDF-fixture boundary, not a blanket ignore. Real .env stays ignored/private; runtime secrets and model-source/model-manifest/package/lock hashes remain unchanged.

Current generated dist/_headers has one exact HTTPS API connect-src, retained static security rules, only emitted hash-specific immutable caching and HTML/config revalidation. dist/_redirects matches the reviewed source; reserved backend/missing-asset routes remain404 instead of SPA index. PY runs the real Pages local emulator/cache/security and Docker context-canary/wheel/no-sibling checks; browser CADDY verifies actual served headers/CSP/blob source/bytes/no mixed origins. No hosted Pages or public cross-origin proof is inferred from these local checks.

Current presence-only metadata: Gemini/Groq/Azure keys, Telegram token/secret, public API/web URLs, deploy host/SSH key/host key and Pages account/token/project are **all absent**. No authorized configured public environment exists to smoke; no guessed URL/account was used. Primary [Pages limits](https://developers.cloudflare.com/pages/platform/limits/), [Azure dedicated Free versus billed serverless](https://learn.microsoft.com/en-us/azure/search/search-limits-quotas-capacity), [Groq requested-model retirement](https://console.groq.com/docs/deprecations) and [GitHub protection eligibility](https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/manage-environments) were reread on2026-12-08; published terms are not actual eligibility. No student-credit dependence, free-forever assertion, model substitution, paid fallback or billing consent.

Remaining public blockers: an authorized existing persistent free/billing-disabled API host/capacity and reviewed prior healthy layout; protected SSH key/pinned host identity; owned DNS/reachable80/443/actual TLS/ACME state; actual public API/web origins and exact CORS/CSP; qualified existing Pages project/account/token/current Free evidence; GitHub visibility/plan/protected environments/independent reviewers/branch/budget eligibility; real remote CI/deployment and hosted HTTPS/CDN/cross-origin auth/browser/persistence/backup-restore proof. Official documents/publisher/ACL verification is required before institutional policy claims; the official manifest is still empty and demos are explicitly synthetic. Optional remote providers/Telegram remain **DISABLED/UNVERIFIED**. Stock API does not load CLI free-evidence and canonical embeddings remain local; optional provider deployment requires a reviewed integration/evidence amendment, not environment flags alone. Modern official-SDK MCP/native TraceGuard/rendered-PDF/cross-browser certification and generic OS-image CVE certification are not claimed local capabilities.

### Final exact-image results, cleanup and verdict

Final rebuilt API/Caddy **CADDY command exit0:15 expected,0 skipped,0 unexpected,0 flaky,183063.621ms**. That browser run used the final bd271f... API image and unchanged a547a0... Caddy image above. The prior189761.649ms Caddy and initial81861.851ms preview observations also passed; final post-repair preview is82178.312ms. Rebuilds/reruns are labeled and no failing/flaky browser run was rerun until green. Final Compose `down` exited0 and stopped only the new audit project's containers/networks; its named synthetic volumes remain. No older local/production volume, unrelated process/service or user backup was removed.

Final metadata/config/link checks: **94 local Markdown paths/fragments/source anchors,0 errors**; handoff **63 lines** (limit120); valid example Settings with a generated private signing value; all35 runtime names/nine ignored deployment names reconciled. Protected .env, data/models.lock.json, var/models/manifest.json, pyproject.toml, uv.lock, web/package.json and pnpm lock hashes match the audit-start snapshot. Only the nine named owning files changed during5.6; prior dirty paths/untracked implementation are preserved. `git diff --check` exits0, final `git status --short` exits0; no staging/commit/push. Optional XERJ definition lookup again returned2/no local node; direct bounded source reads were used, without index/server/feedback. That navigation helper is not an application gate.

Owned private cleanup completed: removed only /tmp/unipulse-p56/stack, standalone-snapshot, standalone-restored, audit-venv and state.tar. Sanitized result/command metadata and private test logs remain in the0700 audit folder; ignored local browser reports contain synthetic test evidence. The source .env/model cache, prior-phase backups and all Docker named volumes remain untouched.

**LOCAL RELEASE PASS:** complete reviewed checkout, all required local checks executed with actual counts and explicit offline/fixture boundaries; the reproduced CI gap is repaired and no unresolved demonstrated local failure remains. Strict third-party auditing uses its documented equivalent frozen environment, not an unexplained ignore of a failed advisory. Source remains unpublished and platform evidence is local Darwinarm64/actual Linuxarm64 containers, not an Ubuntu Actions run.

**PUBLIC LAUNCH FAIL:** no authorized configured public host/account/origins, actual DNS/TLS/CDN/cross-origin persistence/restore proof or remote CI; official institutional-source verification and any enabled external capability must satisfy their separate evidence gates. Optional external features remain disabled, not verified. Resolving this requires the operator to qualify the existing host/free account/protections/DNS first, then explicitly authorize reviewed manual workflows against an exact successful CI revision and controlled identities, take a matching verified backup, and execute hosted/read-only production smoke/browser/persistence/restore checks. Live providers/Telegram require additional current account/model/privacy/free evidence and controlled opt-in transport verification if enabled. No spending/publication authority is inferred.

```text
PASS / FAIL Gate Summary
Phase: 5 final audit (Prompt 5.6)
Prerequisite audit: PASS, independently rerun
Requirements: P0-A–P5-F local implementation/blocker alternatives PASS; public evidence remains FAIL
Lint / types / unit / integration / security / UI: PASS as quantified above
Required local checks not executed: none
Optional live capabilities: DISABLED/UNVERIFIED, exact reasons above
Gaps and completed repairs: both CI workflow-validator targets, trust-boundary regression and current operator metadata/status
Handoff: docs/PHASE_HANDOFF.md
Gate: PASS for local delivery
LOCAL RELEASE PASS
PUBLIC LAUNCH FAIL — named external prerequisites/hosted proof absent
Next: complete local delivery/review or resolve named public prerequisites with explicit authorization; no Phase 6
```


## Authorized public-launch and push follow-up

The operator explicitly requested resolving public launch and pushing after the final local audit. GitHub API metadata confirms public repository rishav-raj-genx/UniPulse and administrative/push access. A fresh fetch found remote README-only commit23ad0bd8e4de1d90e2b7f878c127e9ddda1e28f7; integration must preserve that history without force-push. Its overview intent is retained with corrected actual architecture/commands: no invented policy, student-credit/forever-free host, native TraceGuard, unsupported Telegram/MCP commands or nonexistent files. Current source remains the audited Phase5 implementation.

Remote run48023112641 (the older1335-case source) actually failed two test_cache cancellation cases,1333passed/2failed/1loopback-deselected. Both waited in joined()'s asyncio.sleep(0) polling loop. Replace only that test synchronization with lock-release event notifications, retaining the2-second bound and all owner/waiter cancellation assertions. Focused cache39 passed/1.14s; full socket-denied suite1397 passed/2loopback-deselected after repair; Ruff/format/mypy/L1/offline embeddings/loopback/OpenAPI/doctor pass. No application cache behavior was changed to hide a failure. The published revision's real Linux workflow remains the required remote validation.

Presence-only local/repository metadata found no API host/domain/runtime env/SSH key/known host, Pages account/project/token/free record or public API/web URL. Repository variables/secrets/environments initially were empty; main initially unprotected. Existing active UniPulse artifacts were0bytes. Current primary GitHub terms confirm standard public-repository runners are free; artifact/cache storage have separate allowances and no paid upgrade/limit increase is authorized. No cloud account or host was created.

Per the operator's reviewer choice, api-production and pages-production environments were configured with rishav-raj-genx as reviewer,prevent_self_review=true and protected-branch-only deployment. Both writes succeeded and were read back. The authenticated identity and only collaborator also is rishav-raj-genx, so it cannot self-approve its own dispatch; another authorized dispatcher/reviewer is still required. No bypass or fabricated approval is used. Branch protections and exact-source CI must be verified before manual publication; no live workflow is dispatched while hosting/account inputs are absent.

Source publication is authorized; public launch remains blocked on the named existing host/domain/Pages inputs, protected credentials/current free qualification, independent approval and real hosted DNS/TLS/CDN/persistence/cross-origin checks. Remote CI status is checked from GitHub for the pushed SHA, never inferred from local PASS. No paid plan, purchase, public API write, webhook registration or unsolicited message is authorized by a missing configuration.


### First published Linux CI and pinned Compose repair

The reviewed source was rebased onto the existing README-only remote commit and pushed without force as e6dbc55e5cbeda8745524e50f122a2c79fb53e04. Real run48089426414 passed advisories and checksum/browser setup, and its former cache-cancellation failures were gone. It then reported1394passed/3failed/2loopback-deselected: the three packaging configuration tests found their synthetic runtime canary in output despite --no-env-resolution. The runner's unpinned Compose behaved differently from the verified local5.7.0 tool; no production key was present. This failure is retained, not labeled PASS, and the dependent container job correctly did not execute.

Both mandatory CI jobs now install **Compose5.7.0** outside the checkout, verifying the primary publisher Linuxx86_64 binary SHA256 **7758048ad38e580f22559603312874fec8bb638d021a9e64182385fc17cc12a2** before execution. It matches GitHub release asset metadata and the publisher checksums.txt (SHA256 **0b5dd535abafc1fe1b30107006e2393c1cab768cdc05f8feed0aabd2c311fa6d**). Independently downloaded Linuxaarch64 binary **15861535d14e26555736b49376c95e14bfd94285366c8446bfac7156a972e76f** was executed in a disposable nonroot/read-only/network-disabled Linux container: version5.7.0 and both production/local real Compose profiles retain env_file references with no runtime canary/value or JWT_SECRET in resolved environment output. The guard remains mandatory. Its failure now raises a sanitized message; a new regression proves the fixture value is withheld rather than printed by assertion introspection. Five focused cases and the complete1398-case local suite pass, with lint/format/types/L1/offline models/loopback/OpenAPI/doctor also green.

The failed run skipped post-job caches, so both jobs now save only checksum-verified public model/browser caches immediately after setup. This uses the already verified actions/cache v6.1.0 commit's save action, not a floating/new vendor revision; source policy tests require exactly var/models and runner-temp/unipulse-browser-zips. No env/runtime state or browser report is cached, and cache restoration still rechecks every pinned artifact. No required application gate is conditional or skipped. This avoids repeating validated downloads merely because a later application test fails.

The next pushed revision must pass actual Linux CI before hosted publication is considered. No live deployment or host/account creation occurs while the operator's API host/domain/SSH/runtime and Cloudflare Pages account/project/free inputs remain absent. The selected deployment reviewer is still the current dispatch account, so independent dispatch/approval remains required.

### Protected repository and operator-requested free-hosting review

Published source **cf2ab7e1d513901b7ebac8ce6e4e79335c958c19** is on main. At **2026-12-08 16:07UTC**, actual [run48094259268](https://github.com/rishav-raj-genx/UniPulse/actions/runs/48094259268) was in progress: advisories and the complete Python/frontend/preview-browser job passed; required container smoke was pending. Completed job logs confirm1398Python passed/2loopback-deselected,52L1 passed,2loopback passed,2real-model passed and15browser passed. Pinned Compose setup passed and verified browser/model caches saved before the offline application gates. This observation does not assert a final run conclusion; read the exact run's completed status before publication. Cache metadata confirms only the reviewed public artifacts, with browser archive341480824bytes and model60968525bytes.

**Final remote result, verified2026-12-08 16:13UTC: SUCCESS** for all three required jobs, python/advisories/container_smoke, on that exact main SHA. The packaged smoke actually reports ready health, same-session attendance40/29/v1 after restart,3conflicts,6parsedICS events,2MCP profiles,2source-PDF pages,1correlated span, enabled limiter and disabled Telegram503-before-parse.100local HTTP requests/10concurrent preissued identities: **p95=105.05ms,median80.299ms,target200ms met** on reported Linuxx86_64/4hostCPUs, API bounded to2CPU/2GiB. This is hosted CI exercising local containers, not a publicly deployed API or SLA. Actual Caddy-served browser gate: **15passed/4.2min**, with required zero-skip/unexpected/flaky guards. Ruff/format/mypy, complete Python/L1/loopback/real embeddings/OpenAPI, frontend lint/types/unit/build/bundle/preview browser, packaging build and explicit advisory checks all completed successfully.

The successful run sealed **api-release-cf2ab7e1d513901b7ebac8ce6e4e79335c958c19**, artifactID **16187053230**, **185067758bytes**, archive digest **sha256:359357cbfe3d37649ca0709c003ea92505752b1a6832a9a36114afc7e53d150b**. Artifact API readback confirms unexpired/source SHA matches; retention is3days. It contains the exact tested x86-64 images/operator scripts and no model/runtime env. This artifact is not an ARM64 release, a permanent registry publication or proof of a live host. Every later source revision requires its own successful trusted push run and matching artifact before deployment.

GitHub main protection was set and independently read back: strict required python/advisories/container_smoke checks from Actions app15368, enforce_admins=true, force_push=false, deletions=false, conversation resolution required. Both production environments still require protected branches and the operator-selected reviewer rishav-raj-genx with prevent_self_review=true. The default administrator environment bypass was then explicitly disabled; both responses confirm can_admins_bypass=false. The current account cannot approve its own dispatch. Further source updates use a branch/PR and required checks; no protection bypass or live dispatch occurred.

The operator confirms no existing persistent API server or Pages account/project and asks for free options before signup/spending. [Deployment review](../deployment.md#free-hosting-review-requested-by-the-operator) records current primary terms and exclusions, including A1's reduced allowance, reclamation/capacity and verification risks. Critically, current hosted release artifacts are x86-64 while A1 is ARM64; a matching tested CI release and authorized initial host bootstrap are prerequisites, not a claim of deployment readiness. No account/card authorization, paid upgrade, resource, DNS record or domain purchase was made. Public launch remains FAIL until an approved host/account, independent dispatch/approval, official policy provenance and actual hosted proof exist.
