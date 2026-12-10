# UniPulse Phase Handoff

## Authorized launch follow-up

- The operator now authorizes pushing the reviewed work and resolving existing free public-launch prerequisites. This supersedes the earlier stop/no-push boundary; no paid resource/account/domain purchase is authorized.
- GitHub access confirmed for the public rishav-raj-genx/UniPulse repository. Remote main added README-only commit23ad0bd; reconcile it without force-push, retain the overview intent and use the actual audited commands/contracts. The remote README contains unsupported CLI/tool/hosting/TraceGuard claims, so its prose cannot replace verified behavior.
- Existing remote CI48023112641 failed two cache cancellation tests in the zero-delay polling helper. tests/test_cache.py now uses lock-release events, keeping the2s bound and all cancellation assertions.39 cache cases and the complete1397-case local suite pass; app cache code is unchanged. Fresh remote results must be read from the exact published revision's Actions run.
- api-production/pages-production environments now exist with user-selected reviewer rishav-raj-genx,prevent_self_review=true and protected-branch-only policies. This session uses that same account; it cannot approve its own dispatch. Only collaborator currently is the owner, so an independent dispatcher/reviewer is still needed.
- API host/domain/SSH/runtime env and Pages project/account/token/free evidence are absent; no deployment can proceed until the operator supplies the existing authorized identifiers and protected credentials. Public launch remains FAIL. No host/account was provisioned or live deployment run.
- First source push e6dbc55 succeeded without force after preserving23ad0bd history. Real Linux CI48089426414 passed advisories/cache cancellations but failed3 Compose canary assertions (1394passed/3failed/2deselected); container job correctly skipped. Pin checksum-verified Compose5.7.0 in both jobs, retain secret guard and add sanitized-output regression. Actual isolated nonroot Linux probes pass both profiles; local full1398 now pass. Verified public model/browser caches save during setup before app gates; no secret/report caching. Exact digests/results in phase-5 evidence; next source must pass fresh remote CI.
- Prior Phase5 local evidence below is historical at its stated revisions. Current remote CI is visible at https://github.com/rishav-raj-genx/UniPulse/actions/workflows/ci.yml; publishing source is not hosted verification.
- Published source cf2ab7e1d513901b7ebac8ce6e4e79335c958c19: actual run48094259268 completed SUCCESS for python/advisories/container_smoke.1398Python,52L1,2loopback,2real-model,15preview and15Caddy browser tests pass; actual container p95=105.05ms/100requests/concurrency10. Verified release artifact16187053230 matches that SHA. main requires strict Actions checks including admins; force-push/deletion disabled. Both production environments have can_admins_bypass=false with independent approval retained. Later revisions require their own successful exact-source run.
- Operator confirms no existing API server/Pages project and requests a review before signup/spending. [Dated free-hosting review](deployment.md#free-hosting-review-requested-by-the-operator): conditional Oracle A1 or owned hardware plus static Pages; Render ephemeral storage/Google billing terms do not meet this launch contract. A1 requires a tested ARM64 CI release and separately authorized initial host bootstrap. No account, card authorization, resource, domain or deployment was created.

## Phase 5 final audit snapshot

- **2026-12-08, Asia/Kolkata. Phase 5 final local Gate PASS / LOCAL RELEASE PASS / PUBLIC LAUNCH FAIL.** All requested local gates executed; public/live blockers below remain. No Phase 6 exists. Stop; next action is local delivery/review or separately authorized resolution of public prerequisites, never automatic commit/push/deploy.
- Base **f909ac63e831ca8d9bf68f100f78e6b79a84da52**, main/origin-main0/0 against existing refs. Unpublished5.1–5.5 work preserved. This audit changes only **.github/workflows/ci.yml, tests/test_packaging.py, README.md, .env.example, docs/architecture.md, docs/operations.md, docs/deployment.md, docs/evidence/phase-5.md, this handoff**. No src/dependency/lock/model/Docker/Caddy/Compose recipe or real.env change; no account/plan/domain/SSH/webhook/publication action.
- [Final P0–P5 matrix/exact commands/results](evidence/phase-5.md#prompt-56-final-cross-phase-audit-and-local-delivery), [operator setup](../README.md), [architecture](architecture.md), [operations](operations.md), [contracts](contracts.md), [deployment/recovery](deployment.md), [OpenAPI](openapi.json). Earlier phase evidence remains historical; final counts below are freshly executed.

## Demonstrated repair and scope

- Both CI actionlint invocations omitted deploy-api.yml. Disposable invalid API expression: old validators0/all-three validator1. Strengthened test first failed, then passed1/34deselected after fixing both invocations. Both final mandatory validators reject the invalid fixture; clean verified actionlint passes. Original Python/L1 identity/security gates retained; all three workflows now checked for pinned read-only trust boundaries.
- Corrected stale final-audit status and documented the existing integration-model/browser setup selectors as comments/tool inputs. All35 runtime Settings + nine ignored deployment inputs retained. No new env knob, API endpoint/schema, package or paid capability.
- Minor test import ordering and disposable probe assumptions (TestClient non-IP address; omitted scenario defaults) corrected explicitly. No app formula/security/timeout/skip change.135 public texts reviewed; no TODO/debug/explicit-any/credential literal or actual private-env value found;14 runtime dependency imports and dev/JS tool/peer ownership reviewed.

## Final current gates

Python3.12.13/uv0.12.4; Node24.19.0/pnpm11.24.0; Docker29.9.3/Compose5.7.0. Actionlint1.7.12 verified binary SHA8db11704dc296f096216db4db65d86cd7f0ebfdf4c38453a1da276b137b88388; six unique action release SHAs reread from primary metadata. No new dependencies.

| Command group | Actual final result |
| --- | --- |
| uv sync --frozen --group dev |0;109 packages,locks unchanged |
| Strict pip-audit + prod/full pnpm audits |0;no known vulnerabilities;108 exact third-party versions match app environment. Default project pip-audit1 is unpublished unipulse0.1.0, so established frozen --no-install-project audit env is used; no ignores. |
| actionlint ci.yml/deploy-web.yml/deploy-api.yml |0;all three workflows and expressions |
| Ruff lint/format; strict mypy src scripts |0;60 formatted/35 typed files |
| Full socket-denied Python excluding integration |0;**1397 passed/2 loopback-deselected,73.72s**,0 skipped/failures |
| Named noUncitedPolicyClaim |0;**52 passed/8 selector-deselected,0.05s** |
| Actual offline local embeddings |0;**2 passed,2.26s**,real cached weights/CLI |
| Explicit system/MCP loopback |0;**2 passed/110 selector-deselected,2.26s** |
| OpenAPI check + offline doctor/model preparation |0;schema6/model ready;OpenAPI SHA39b0e00b17a555d8379418b975c239c02fdf76e176be92e3b48d85533c9d3d2d |
| pnpm frozen install/lint/types/unit/build/bundle |0;**226 passed/5 suites**;gzip9 initial84580/chat2601/drawer2194/CSS4832 bytes;limits184320/163840each/40960 |
| Real HTTPS production-preview E2E |0;**15 expected/0 skipped/unexpected/flaky,82178.312ms** |
| Compose config--quiet/build/up--wait + native smoke |0;healthy/read-only/nonroot,persistent state,actual restart/auth/ICS/MCP/PDF/security/span checks |
| Final exact-image Caddy E2E |0;**15 expected/0 skipped/unexpected/flaky,183063.621ms** |
| Standalone backup.py/verify_backup.py + restored app |0;**schema6/10files/7state tables**,same session40/29/v1/recovery4,cache hit/generation2,PDF200/private404 |
| Compose down / diff--check / final status/hashes |0;owned containers/networks stopped;named volumes retained;only intended owning changes plus prior work |

Final local unpublished arm64 image IDs: API **sha256:bd271f85f60d7c8d06add4c4f73046d4c8326ace295ded896617006a13d6e8bd**; Caddy **sha256:a547a0dc010ff355f5dfb983b97fcbbdd409f748d48bd1fb1eed67a85e407351**. Actual API id uid/gid10001, both USER10001:10001/healthy/read-only. API8000 unbound; Caddy127.0.0.1:8080 only. Same persistent DB inode591287/mode0600/schema6/WAL/integrityok/FK0 across recreation/restart. No sibling/runtime dev dependency required.

## Actual local system, recovery and limits

- Native student issuance→explicit40/29/v1/recovery4 write→actual API restart→same-session read→stale409/cross-owner empty. Three synthetic conflicts/six independently parsed unique ICS events; real-model extractive73% physical-page2 citation/two-page private PDF; both MCP profiles/mismatch denial; expired/forged/role/filter/Host/Origin/rate denials; disabled Telegram503 before malformed parse; correlated spans1.
- Final100 GETs/10 preissued fixture identities/concurrency10: **p95 nearest-rank84.705ms/median61.641ms,target<200ms met**,all successful,limiter enabled/fresh owned window. Earlier package83.204/61.230ms also passed; rebuild changed README wheel metadata,not runtime source. Mac14,2/AppleM2/8cores/16GiB/Darwin25.6.0; DockerVM8CPU/8319705088bytes; API2CPU/2GiB/one worker. Warm loopbackHTTP,no cloud/auth timing;not a public SLA.
- Online SQLite backup under writer reservation plus referenced PDFs/pinned models; integrity/FK/seven logical state fingerprints; matching image identity and distinct restore. Actual restored app reuses signed session,exact attendance,cache-generation/ACLs and PDF access; document binding regenerates. Standalone snapshot matches the earlier tested local d2ae... image; final image identities above are separate.
- Full current suite exercises real failed5→6 transaction rollback after ALTER,future7 refusal/matching6 restore,corruption/escape/symlink/existing-output rejection,lock contention,read-only/unwritable DB,missing model/no download,cache/token expiry,telemetry DB failure,provider exhaustion and enabled secret-first Telegram via explicit HTTP fixtures. Docker restored subpath/nonroot inference verified. No live WAL-only copy/schema guess/production seed.
- Both real browser profiles verify auth/save/version recovery,all shared goldens,3 conflicts/6-event ICS,cited source/PDF bytes,ACL/expiry/role/cancellation,no mixed origins,headers/CSP/cache404 and320/375/768/1440 keyboard/axe journeys. No intercepted business routes,skips,retry inflation or fabricated hosted/rendered-PDF certification.

## Retained implementation and security contracts

- One Python API worker/replica and one persistent SQLite store; schema6/18tables including FTS shadows; WAL/FK/busy_timeout5000/synchronousNORMAL; transactional0–5→6 and future-version rejection. Separate Caddy ACME state; no ephemeral/NFS/shared-volume replica support.
- Real BGE-small384-D CPU revision aa8f8b060edb00e03bfdd08813a2949946c8ba55/MIT; fingerprint c496b8969915c68d5a11c1baac1f0e9fb894878ccd4963d30d6e9b6b199228aa. Six files explicitly imported/verified before startup,local_files_only,no baked weights/download. Official manifest empty;demo PDFs/events synthetic. Five event definitions expand to six demonstrated occurrences.
- HS256 issuer/audience/time/UUID validation AND active server session;server-issued CSE_AIML/3 roles,Argon2id staff passcodes,owner-only attendance,explicit cohort/role/source ACLs. No hierarchy/enrollment/SSO/guest recovery. SessionStorage/header bearer only. Rotation/revocation/permissions/retention/free-exit procedure in operations.md.
- Exact rational recovery denominator1-target;21 unchanged Python/TypeScript/REST goldens independently rechecked. IST bounded half-open recurrence/conflicts;stable UID/UTC timed/exclusive DATE/UTF8-folded ICS. Scenarios never persist;write versions are explicit.
- ACL before lexical/vector top-k;canonical generations/versions/hash rechecked on answers/cache/PDF. Reingest/delete invalidates cache.86400s expiration/scoped configuration keys/single-flight. L1 version2 checks each sentence's exact authorized suffix/membership,not entailment or institutional truth. Empty evidence exact abstention.
- RESTv1/OpenAPI22operations20paths;sanitized errors/body/Host/Origin/CORS/proxy/rate gates. Limitsauth5/IP/60s,ordinary60/subject+120/IP,chat10/subject+30/IP,Telegram10/sender,health120/IP;atomic sliding windows/exact60s boundary. Exact Caddy /32 peer only,no trust-all.
- MCP2025-11-25 official legacy SDK TCP plus2026-07-28 native/schema proof;header/body/version/name consistency,modern complete results,private discovery TTL300000,no shared HTTP cache/OAuth/SSE/session/resources/tasks claims. Modern official-SDK TCP remains unverified.
- Local W3C span/usage readback works with no installed TraceGuard;one bridge_unavailable diagnostic,authoritative IDs/mapping and failure isolation retained. Native bridge readback unverified. No prompt/PDF/passcode/token spans. Telegram durable leases/outbox/secret-first/generation checks fixture-verified;remote delivery at-least-once only,channel disabled here.
- Default local/extractive;optional SDKs have bounded attempts/timeouts/capability/free-evidence checks. Cloud keys absent;stock API does not load CLI evidence and canonical embeddings remain local. Provider enablement requires reviewed integration/account evidence,not flags alone. No paid fallback/model substitution/student-credit requirement.
- Locked nonroot/read-only images,resource/tmpfs/capability/drain/health controls;private API and separate loopback local state/no ACME. Only emitted hashed static assets immutable;HTML/config revalidate,private API/PDF no-store,exact CSP API origin and guarded backend404. Manual protected workflows/pinned SSH/verified backup before migration/matching image-state rollback;remote execution unverified.

## Cleanup, public blockers and stop

- New owned **unipulse-p54-audit56** stack is down;named synthetic volumes retained. All earlier local/production volumes and unrelated services untouched. Owned temporary credentials/raw state/snapshots/reports cleanup and final link/whitespace/hash counts are in phase-5 evidence;no down-v/prune/recursive user-data deletion.
- **PUBLIC LAUNCH FAIL:** no authorized persistent free/billing-disabled API host/capacity/prior layout,SSH identity/pinned host key,owned DNS80/443/actual ACME/TLS,public API/web origins/exact CORS,qualified Pages account/project/token/Free record,verified GitHub environment/reviewer/branch/budget eligibility,remote CI or hosted HTTPS/CDN/cross-origin auth/browser/persistence/restore proof. Official provenance/ACL verification is needed before institutional policy claims.
- Optional cloud/Telegram remain DISABLED/UNVERIFIED;requested Groq free model retired,no replacement selected. Published service terms are dated evidence,not account eligibility or forever-free promises. Generic OS-image CVE/cross-browser/native PDF/modern SDK/native TraceGuard certification not claimed.
- **Required local checks not executed:none. LOCAL RELEASE PASS / PUBLIC LAUNCH FAIL.** Next: complete local delivery/review,or obtain explicit authorization and the named public prerequisites before any reviewed manual workflow/live checks. No Phase6,automatic commit/push/deploy or unsolicited bot message.
