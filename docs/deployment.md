# UniPulse packaging and deployment

This document covers Prompt 5.2 packaging, Prompt 5.3 CI/static deployment Prompt 5.4 local system verification/API workflow implementation Prompt 5.5 operator documentation and the final Phase 5 audit. Source publication is now authorized; the operator requests a free-hosting review before any signup or spending. No public deployment has occurred. One API process owns one persistent SQLite database; Caddy is its only ingress. The production SPA belongs on a separately qualified static CDN. The local Caddy profile serves the built SPA at **http://127.0.0.1:8080** without ACME, public ports or external AI.

## Images and runtime boundary

`deploy/Dockerfile` has separate uv, locked API build, locked web build, API runtime and Caddy runtime stages. Publisher images were resolved from their registries on 2026-12-08; each `FROM` pins both a version and its immutable multi-platform index digest:

| Publisher image | Verified index digest |
| --- | --- |
| python:3.12.13-slim-bookworm | sha256:4766d8b510c428e595d74b9cc5bbb2fae8e26316fffb4adc89908d79aacd58a2 |
| node:24.19.0-bookworm-slim | sha256:a9f5f7c91a432850b2a8a7797adf5eadb6c733ceed61167806cee7ea7fbc29df |
| ghcr.io/astral-sh/uv:0.12.4 | sha256:d0a6eca6c669dc7e9c51218707b8438a3d30402733d739dcc00adb3e213e8f5c |
| caddy:2.11.9-alpine | sha256:003a97808e781aa9f7e75cc2f43d34d461099031faf5e20faefb9f61126836f0 |

API dependencies come from `uv sync --frozen --no-dev --no-editable --compile-bytecode`. Only its installed runtime environment reaches the API image; source checkout, uv, development tools, host `.venv`, models and sibling TraceGuard do not. Node 24.19.0 uses Corepack to activate exactly pnpm 11.24.0, a frozen pnpm lock, strict build typechecks and the actual emitted-asset bundle gate. Only the public `VITE_API_BASE_URL` build argument is accepted. Do not pass authentication/provider values as build arguments.

Both runtimes use UID/GID **10001:10001**. Compose makes application roots read-only, drops capabilities, forbids privilege escalation, bounds memory/PIDs/CPU and mounts sized noexec/nosuid/nodev tmpfs at `/tmp` (API128MiB, Caddy16MiB). Caddy alone regains NET_BIND_SERVICE. PID1 init forwards shutdown; API uses `exec unipulse serve` with one Uvicorn worker, Caddy allows 30s graceful drain, and Compose allows 40s before termination. No scaling or shared-volume replicas are supported.

`/data/unipulse.sqlite3`, `/data/documents` and `/data/models` share the API's named persistent volume, owned by10001. Database creation uses umask077. Caddy has separate `/data` ACME and `/config` volumes. API has no published host port and no external network egress in this offline profile. Only Caddy joins an edge network. API trusts precisely Caddy's backplane address (`172.30.251.2/32` production, `172.30.252.2/32` local); there is no trust-all proxy CIDR or Uvicorn forwarded-header bypass. Check these two small subnets do not overlap your existing networks before use; changing one requires updating both assigned addresses and the exact trusted peer.

The Docker build context is an allowlist. `.env` files, credentials under `var/`, Git metadata, host dependencies, SQLite/WAL, PDFs, model weights and key/certificate files are excluded even beneath allowed source directories. Runtime settings come from a protected operator env file through Compose's raw `env_file` support. Secrets are not built into images or given to Caddy. Use `config --quiet`; unfiltered Compose configuration and container environment inspection can expose runtime values.

## Explicit local preparation

Run from the repository root with a running Docker engine and Compose supporting `!override` and raw env files (tested5.7.0). This uses only the `unipulse-local` project. Do not replace the commands with the production-only base profile while testing.

```sh
uv sync --frozen --group dev
uv run --no-sync unipulse models verify
```

If the mandatory snapshot is missing, explicitly run `uv run --no-sync unipulse models prepare-local` before continuing. That operator action downloads the pinned public MIT model; startup never downloads it. The installed runtime verifies the manifest and every file checksum, requires384-dimensional CPU BGE-small vectors, and has HF_HUB_OFFLINE/TRANSFORMERS_OFFLINE enabled. Current snapshot revision is `aa8f8b060edb00e03bfdd08813a2949946c8ba55`; fingerprint `c496b8969915c68d5a11c1baac1f0e9fb894878ccd4963d30d6e9b6b199228aa`.

Create an ignored local runtime file only if absent. This preserves existing operator files and never prints the generated signing secret:

```sh
mkdir -p var/deploy
uv run --no-sync python - <<'PY'
import os
from pathlib import Path
import secrets
path = Path('var/deploy/local.env')
if not path.exists():
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, 'w') as stream:
        stream.write('JWT_SECRET=' + secrets.token_urlsafe(48) + '\n')
if path.stat().st_mode & 0o077:
    raise SystemExit('Local runtime file must be private (chmod 600).')
PY
docker compose -f deploy/compose.yaml -f deploy/compose.local.yaml config --quiet
docker compose -f deploy/compose.yaml -f deploy/compose.local.yaml build
```

Import the verified model files into the local persistent volume **before** starting the API. This transfers an explicit file list through a one-off nonroot container; the host's private model directory needs no permission relaxation or bind mount. Only the temporary archive is deleted:

```sh
unipulse_model_archive="$(mktemp /tmp/unipulse-models.XXXXXX)"
trap 'rm -f "$unipulse_model_archive"' EXIT
COPYFILE_DISABLE=1 tar --no-xattrs -C var/models -cf "$unipulse_model_archive" \
  manifest.json model_optimized.onnx tokenizer.json config.json \
  tokenizer_config.json special_tokens_map.json README.md
docker compose -f deploy/compose.yaml -f deploy/compose.local.yaml run --rm -T --no-deps \
  --entrypoint tar api -xf - -C /data/models < "$unipulse_model_archive"
docker compose -f deploy/compose.yaml -f deploy/compose.local.yaml run --rm -T --no-deps \
  api unipulse models verify
docker compose -f deploy/compose.yaml -f deploy/compose.local.yaml up -d --wait
docker compose -f deploy/compose.yaml -f deploy/compose.local.yaml exec -T api id
docker compose -f deploy/compose.yaml -f deploy/compose.local.yaml exec -T caddy \
  caddy validate --config /etc/caddy/Caddyfile
```

Do not overwrite models while the API is running. Stop the local API before an intentional reimport. Empty/unverified caches fail startup; an empty directory is not model preparation. No synthetic attendance, schedules or corpus are seeded automatically. Guest identities, server-verified staff roles and lost-session limitations remain the application contract. CR/faculty hashes are empty by default and those roles are disabled; test credentials are not an enrollment system.

The local override replaces production ports and env-file lists, selects development Settings for HTTP loopback only, removes Caddy's public domain/email inputs and sets `auto_https off`. It disables Telegram and fixes local/extractive/remote-AI-off modes. The resulting public binding is exactly127.0.0.1:8080→Caddy80; API8000 and Caddy443/8081 are not published. Caddy's8081 heartbeat binds only its own loopback; the externally routed `/health/ready` still checks actual DB and local model readiness.

### Local SPA compatibility amendment

The user explicitly authorized `web/src/api.ts` and `web/src/tests/api.test.ts` after an actual `VITE_API_BASE_URL=http://127.0.0.1:8080 pnpm --dir web exec vite build` failed with the prior HTTPS-only validator. Local builds now opt into the explicit public selector **VITE_API_BASE_URL=local-loopback**. Build-time validation preserves this selector; browser startup resolves it only against an actual HTTP localhost/127.0.0.1/::1 origin and rejects every other origin. Ordinary production origin values remain HTTPS-only, including rejection of direct HTTP loopback values. No other browser environment value was introduced and no development React build or validation bypass is used. A local-selector artifact served from a public HTTPS domain fails closed; it must not be uploaded as the production CDN build.

Local HTML is revalidated and has CSP permitting self scripts/styles, exactly the local API origin, and Blob PDF frames, without unsafe-inline/eval. Only existing hashed JS/CSS under `/assets/` get immutable caching; missing assets return404. Reserved `/api`, `/mcp`, `/webhooks`, `/health` prefixes and `/openapi.json` are routed before SPA fallback and always receive private/no-store responses. API/PDF responses do not receive the HTML CSP. Backend Host/Origin/body/auth/ACL validation is retained.

The pinned Caddy adds a `Via` request header. A real Origin-bearing login initially returned403 through the proxy while direct API login returned200; a separate header-name-only probe identified Via as the sole unexpected header. Both proxy profiles now strip Via and untrusted Forwarded before the unchanged backend browser-header checks. Caddy's default X-Forwarded-* handling discards client-supplied spoofed values; the API accepts those headers only from the exact Caddy peer. A real offline Caddy/echo fixture permanently tests the metadata stripping; real browser auth separately verifies application behavior.

## Production prerequisites and configuration

The base profile is **not deployed by this prompt**. It needs an existing authorized persistent host, qualified Docker licensing, explicit free/billing-disabled eligibility, sufficient disk/RAM, a real owned DNS A/AAAA target, externally reachable80/443, an ACME email and persistent Caddy storage. Static CDN hosting cannot replace the API/SQLite host. No ephemeral/serverless database volume, student credits, purchased domain or paid fallback is assumed. Current host/DNS/CDN/account eligibility and public TLS evidence are still absent.

Prepare a separate0600 `var/deploy/production.env` (or `UNIPULSE_RUNTIME_ENV_FILE` pointing to protected storage) with a fresh random JWT secret, exact production CORS_ORIGINS/ALLOWED_HOSTS JSON lists, PUBLIC_API_URL/PUBLIC_WEB_URL/VITE_API_BASE_URL HTTPS origins and any explicitly enabled staff hashes. Compose fixes production paths under `/data`, one trusted proxy peer and offline/extractive defaults. Raw env files preserve Argon2id `$` characters; do not add shell quotes around values. Never reuse test secrets or print env-file contents.

Caddy takes only public deployment metadata from the operator environment: API_DOMAIN and ACME_EMAIL. The separate CDN build takes the actual HTTPS VITE_API_BASE_URL. Production Caddy automatically redirects HTTP to HTTPS, adds HSTS/nosniff/referrer/frame/permissions headers and proxies only the reserved backend routes; it does not serve the local SPA fallback. Missing configuration fails closed. Use direct API DNS to Caddy; an additional upstream CDN/proxy requires its own validated client-IP trust design rather than trusting arbitrary forwarding headers.

Production volumes use `unipulse_*`; local volumes use **unipulse-local_app-data**, **unipulse-local_caddy-data**, **unipulse-local_caddy-config**. The local override replaces, rather than appends, the production host-port list. Never attach two API replicas to either database. Optional cloud generation, Azure and Telegram remain disabled/unverified. The requested Groq model's free access is blocked as recorded in Phase5 kickoff evidence; no substitute model or paid SKU is selected here.

A clean local stop retains its state:

```sh
docker compose -f deploy/compose.yaml -f deploy/compose.local.yaml down
```

There is deliberately no automatic `down -v` or volume deletion. Local test volumes may be discarded only after their project labels and contents are reviewed. Production backup/restore automation and destructive restore drills belong to Prompt5.4; use SQLite's backup API for consistent DB snapshots and include documents/model manifests, rather than copying just an open WAL database file. This prompt does not claim those future gates passed.

## Verification commands

The package tests perform a real Docker-context canary export, offline Caddy validation/proxy behavior, merged local/production configuration checks without env values and wheel metadata/data inspection without sibling TraceGuard. Explicitly prepare the pinned wheel build-backend cache and publisher image once before offline tests; image pulls are forbidden inside those tests, so missing images fail instead of downloading; this is build setup, not a runtime download:

```sh
uv build --wheel --out-dir var/deploy/wheels
docker pull caddy:2.11.9-alpine@sha256:003a97808e781aa9f7e75cc2f43d34d461099031faf5e20faefb9f61126836f0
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
```

## Prompt 5.2 verification

Verification date2026-12-08, basef909ac63e831ca8d9bf68f100f78e6b79a84da52, macOSarm64/AppleM2, Python3.12.13/uv0.12.4, Node24.19.0/pnpm11.24.0, Docker Desktop/engine29.9.3/Compose5.7.0. Linuxarm64 containers were exercised; publisher indexes include amd64, but this prompt does not claim an amd64 runtime test.

The prior kickoff's Docker failure was restored by starting the existing installed Desktop (`docker desktop start --timeout 45`), then checking the live engine and rerunning **every Prompt5.1 command before packaging code**. All passed: frozen92-package sync, Ruff55 files, strict mypy32, Python1335 passed/1 loopback-deselected (50.43s), real official legacy MCP TCP1 passed/83 deselected (0.44s), actual offline embedding integration2 passed (2.13s), exact OpenAPI SHA39b0e00b17a555d8379418b975c239c02fdf76e176be92e3b48d85533c9d3d2d, frozen pnpm/lint/types,217 frontend tests (19.84s), production build/bundle and14 real browser journeys. The dated Phase5.1 evidence remains an unchanged historical failure; this fresh prerequisite PASS supersedes it for local packaging only.

| Requirement / exact command | Owning path and final observed result |
| --- | --- |
| Locked nonroot persistent packaging (P5-A local) | deploy/Dockerfile:1,24,39; deploy/compose.yaml:1; compose.local.yaml:1; .dockerignore:1. Both final images build; both runtimes10001:10001, read-only roots, bounded tmpfs, cap drops and no privilege escalation. |
| `uv run --no-sync ruff check src tests scripts` | PASS. |
| `uv run --no-sync ruff format --check src tests scripts` | PASS;56 files formatted. |
| `uv run --no-sync mypy --strict src scripts` | PASS;32 source files. |
| `uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests/test_packaging.py tests/test_config.py` | **109 passed,2.25s,0 skips/failures**; tests/test_packaging.py:68–235 covers canonical merge, exact trusted peer, real context canaries, actual offline Caddy, wheel data and real Via stripping. |
| `docker compose -f deploy/compose.yaml -f deploy/compose.local.yaml config --quiet` | PASS; no resolved secret configuration printed. |
| `docker compose -f deploy/compose.yaml -f deploy/compose.local.yaml build` | PASS; locked runtime and local-loopback SPA/Caddy targets. |
| `docker compose -f deploy/compose.yaml -f deploy/compose.local.yaml up -d --wait` | PASS; API and Caddy healthy. Additional force-recreate passes with identical persistent data and final image IDs. |
| `docker compose -f deploy/compose.yaml -f deploy/compose.local.yaml exec -T api id` | PASS; uid10001(unipulse),gid10001(unipulse). Actual runtime has no pytest/ruff/mypy/TraceGuard modules; wheel includes seed/models.lock data. |
| `docker compose -f deploy/compose.yaml -f deploy/compose.local.yaml exec -T caddy caddy validate --config /etc/caddy/Caddyfile` | PASS; valid configuration, both local servers auto-HTTPS disabled,30s grace. Production configuration separately validates in a network-disabled container with example domain/email; no certificate issued. |
| `docker compose -f deploy/compose.yaml -f deploy/compose.local.yaml down` | PASS; owned API/Caddy and networks removed, named volumes retained. No `-v`, unrelated project changes or daemon shutdown. |
| `git diff --check` | PASS after final docs. |

Final locally built OCI index digests (also confirmed as running-image IDs after explicit recreation): API **sha256:a738c34041165ceb50ace827e34e9d6efbf4c9d1f42bedbed5be2473aacda6cb**,611726855bytes; Caddy **sha256:d4b15c653cd5c28549829403b86c2a3c3dfca51e7356d579268b023467a0bbc4**,88125325bytes. These are local build artifacts, not published registry releases. Runtime inspection shows only Caddy80 mapped to127.0.0.1:8080; API8000 has no host binding. Actual backplane IPs are API172.30.252.3/Caddy172.30.252.2, and the named mounts match the separate local state names above.

Real-model import and nonroot verification passed with the exact fingerprint above. A network-disabled runtime with an empty cache returns expected capability-unavailable exit3 instead of starting/downloading. Real Chromium159.0.8154.6 at375px exercises the packaged HTTP SPA through Caddy: guest issuance, explicit40/30/v1 attendance save and reload,18 observed browser requests, no page/console/network errors or unexpected origins. Unknown reserved backend routes all return404 non-HTML/private/no-store; missing static JS returns404 without immutable caching; existing hashed assets are immutable. Hostile Origin403 and Host400 remain enforced, while spoofed X-Forwarded-For/Forwarded cannot override the proxy's authenticated peer handling.

An explicitly synthetic two-page PDF was ingested through the trusted packaged CLI (2 chunks,generation1). Real extractive chat opens authorized physicalpage2 text with synthetic73%, then bearer PDF200/application-pdf/private-no-store without HTML CSP; Blob target is page2 and independent pypdf parsing verifies2 pages/page2 text. No console/page errors occur under the actual CSP. Chromium's internal PDF viewer frame remains pending in the recorded frame list; no rendered-viewer-page assertion or cross-browser certification is claimed. The actual bytes/download and intended Blob page are verified. Native proxy checks independently parse the empty calendar's VFREEBUSY component, negotiate legacy MCP initialize200/2025-11-25, observe disabled Telegram503 and retain Host denial400. This is route-level packaging evidence, not the full Prompt5.4 MCP/browser/restore suite.

A real API restart retains the identical `/data/unipulse.sqlite3` inode**65244**,uid/gid10001,mode0600,schema6,WAL,40/30/v1 row and same signed-session readback. Final container recreation also retains that owner readback. No live-WAL file copy was used. The probe guest was revoked and its private temporary bearer deleted before teardown; local synthetic rows/corpus/model cache remain in the explicitly retained local test volume.

Exported **two final runtime image configurations and14 unique layers** were inspected:17969 members/495201364 file bytes scanned, **zero operator/test JWT or configured-provider secret matches**, no copied `/app/src`, `/app/.env`, `app/node_modules` or `var/unipulse.sqlite3` paths; the context test separately excludes Git and host state. The actual context-export test separately places secret canaries at root/nested env/key/dependency/state paths and confirms none reach the exported context. Wheel metadata/data inspection works without a sibling package. Final archive/corpus-input files are removed; small sanitized probe records remain in `/tmp/unipulse-p52/` (temporary, not durable source evidence); this document records the results.

After the approved frontend change, lint and strict typechecks pass; **226 frontend tests/5 files pass (19.59s)**, and all **14 real HTTPS production-preview E2E journeys pass (83478.793ms,0 failed/skipped/flaky)**. Actual assets copied from the running Linux Caddy image pass the unchanged gzip9 gate: initial84567/184320bytes,chat2600 and drawer2191/163840each,CSS5602/40960total. The host HTTPS build independently measures initial84580,chat2601,drawer2194,CSS4832; the host and container outputs differ, so host measurements are not substituted for container assets. Both manifests prove distinct lazy chat/drawer edges.

Prompt5.2 prerequisite and implementation gates: **PASS; required checks not executed: none**. Public HTTPS/CDN/account/free eligibility, enabled-provider/live Telegram checks, remote CI, production restore and final release audit remain unverified/deferred. **LOCAL RELEASE FAIL / PUBLIC LAUNCH FAIL** until remaining Phase5 gates are complete. No public launch is authorized or implied.

Source ownership: the two frontend files were explicitly approved in this chat. No backend Settings/lifecycle repair was needed; no Python dependency/lock/README/workflow/other-phase source changed. Prior Prompt5.1 dirty files are preserved. No account, domain, public deployment, webhook, commit or push was performed.

Primary references checked live: [uv non-editable Docker installs](https://docs.astral.sh/uv/guides/integration/docker/), [Compose merging/override semantics](https://compose-spec.github.io/compose-spec/13-merge.html), [Caddy proxy headers](https://caddyserver.com/docs/caddyfile/directives/reverse_proxy), [response header deferral](https://caddyserver.com/docs/caddyfile/directives/header), [automatic HTTPS requirements](https://caddyserver.com/docs/automatic-https), [graceful shutdown options](https://caddyserver.com/docs/caddyfile/options), [pinned Caddy release](https://github.com/caddyserver/caddy/releases/tag/v2.11.9). These sources describe software behavior; they do not establish the user's account or public-host eligibility.

**Historical Prompt5.2 stop:** subsequent Prompt5.3 implementation and its limits are recorded below. Full-system/restore, hosted launch, operator and final release gates remain outstanding.

## Prompt 5.3 CI and Pages contract

The existing **Python and L1 citation gate / python** workflow/job identity is retained. PRs and pushes to main run frozen Python3.12.13/uv0.12.4 and Node24.19.0/pnpm11.24.0 setup, then Ruff/format/strict mypy, the full deterministic suite, the explicit `noUncitedPolicyClaim` selector, separate MCP TCP loopback tests, actual offline BGE integration, OpenAPI drift, frontend lint/types/unit/build/bundle/E2E and both container builds. At the historical 5.3 boundary, container smoke was deferred. The current 5.4 implementation requires its script and CI job, as documented below. CI authoring/local checks do not establish a successful remote run or release readiness.

Setup caches dependency artifacts by locks, models by the pinned manifest/lock and browser ZIPs by the Playwright lock. Model preparation verifies every SHA256 and real inference even after cache restore. Browser archives are checked against the recorded primary-download SHA256 before the Playwright installer consumes them through an owned loopback mirror; installed browser directories are fresh. Dependency integrity comes from frozen uv/pnpm locks; setup-uv verifies tool checksums and setup-node verifies its distribution. See phase-5 evidence for action/tool/archive revisions. Cached bytes never waive verification.

Application gates run with IPv4/IPv6 OUTPUT rules rejecting new non-loopback connections, plus pytest socket denial and explicit loopback allowances. Only loopback and already-established runner control connections survive; live provider/Telegram keys are empty and remote features disabled. The trap removes only this job's firewall chains before the separate image build. Advisory requests run in a separate network-enabled job. Python's strict audit uses a frozen `--no-install-project` environment: the unpublished editable `unipulse==0.1.0` is not a PyPI distribution, while all locked third-party/dev dependencies are audited without ignores. First-party source is checked by the ordinary gates, not presented as advisory-scanned.

Third-party actions use verified full commit SHAs, read-only token permissions and checkout without persisted credentials. No privileged PR trigger or deployment secret is supplied to CI. Failed reports upload **counts only** after parsing Python/Vitest XML and Playwright statistics, with three-day retention; raw reports, DOM/screenshots, URLs, traces and environment files are excluded. Missing/skipped required suites fail; browser results require all14 expected journeys and zero skipped/unexpected/flaky. Remote execution remains UNVERIFIED until a real authorized run.

### Pages build and routing

`web/public/_headers` retains the static CSP/security/revalidation base. The existing Vite build validates `VITE_API_BASE_URL`, appends exactly that HTTPS origin to `connect-src`, and emits exact immutable rules for the real hashed JS/CSS outputs. Each rule detaches inherited Cache-Control before setting `public,max-age=31536000,immutable`, avoiding comma-joined no-cache/immutable policies. HTML, config and unmatched files revalidate with `no-cache`. There is no wildcard immutable asset rule or unresolved CSP token. The explicit local-loopback build emits `connect-src 'self'` and is forbidden in the public deployment workflow.

Pages' native SPA fallback handles browser routes because no top-level404.html is emitted. Directory404.html guards under assets/api/mcp/webhooks/health keep missing assets and backend paths out of the SPA. `_redirects` canonicalizes index.html to `/` (301), `/app` to `/` (302), and bare guarded prefixes to their trailing-slash directory (301, then404). These are static CDN denials, not API proxying; the browser uses the separate exact API origin. The local Pages emulator verified these paths and cache/CSP headers. Hosted CDN behavior is still UNVERIFIED. [Pages headers](https://developers.cloudflare.com/pages/configuration/headers/), [redirects](https://developers.cloudflare.com/pages/configuration/redirects/), [native SPA/404 behavior](https://developers.cloudflare.com/pages/configuration/serving-pages/).

### Manual web publication, only after separate authorization

`.github/workflows/deploy-web.yml` is workflow_dispatch only. It serializes publications without cancelling an approved in-progress deployment. Inputs are an exact40-hex `source_sha` and successful CI `ci_run_id`. The read-only authorizer verifies the same repository/main/push/SHA/workflow path and success, then requires an **already existing** pages-production environment with independent reviewers, self-review prevented and protected-main deployment policy. Missing metadata/protection fails before the protected job; the workflow does not create environments or alter policies.

The build checks out exactly that tested SHA with no Cloudflare secret, installs frozen dependencies and builds with repository variable `VITE_API_BASE_URL` set to the actual public HTTPS API origin. It checks bundle limits and seals static output plus the four locked CLI manifests with per-file SHA256 and source/run/origin identity. Symlinks, env files, Functions/worker entries, oversized files and excessive file counts fail. The protected publishing job downloads the exact artifact ID with digest-mismatch failure, rechecks all file hashes/identity and installs **wrangler4.171.1** from those frozen manifests before obtaining credentials. It does not check out application source or rebuild after approval.

For a future authorized run, configure only an existing qualified project:

- Repository variable `VITE_API_BASE_URL`: exact public HTTPS API origin, no path, wildcard, loopback or example domain.
- Existing protected environment pages-production variables: `CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_PAGES_PROJECT`, `PAGES_FREE_EVIDENCE`; environment secret `CLOUDFLARE_API_TOKEN`, scoped to the intended account's Cloudflare Pages Edit permission. Keep token values out of logs/artifacts.
- `PAGES_FREE_EVIDENCE` is a protected JSON record with `account_id`, `project`, `plan:"free"`, `billing_disabled:true`, `paid_addons:false`, `functions_enabled:false`, UTC ISO8601 `verified_at`, and HTTPS `record_url` pointing to the access-controlled operator account/billing review. Refresh within24hours and independently approve the environment. Do not put credentials or billing details in this record.

The workflow checks this reviewed eligibility record and GETs the existing Pages project without printing response bodies. The Pages project API proves identity/production branch, **not billing status**; account eligibility remains an operator verification requirement. Git-backed projects must already have both production and preview auto-deployments disabled. Only then may the pinned CLI upload the sealed static site to that project's production branch with the exact commit hash. No project/account creation, Workers/Functions deployment, plan changes, paid add-ons or automatic PR publication occur. [Official CI Direct Upload/token guidance](https://developers.cloudflare.com/pages/how-to/use-direct-upload-with-continuous-integration/), [project metadata API](https://developers.cloudflare.com/api/resources/pages/subresources/projects/methods/get/).

Wrangler's optional esbuild0.28.2/workerd1.20261203.1 install scripts are explicitly denied in the user-approved workspace policy, retaining strictDepBuilds. The exact wrangler4.171.1 release-age exception was verified against publisher metadata; no general age exemption or permissive build-script fallback exists. Its Pages commands and native local emulator work with that policy. Only Wrangler and dev-group pip-audit2.10.1 were added; Python runtime requirements remain unchanged.

### Current free-service qualifications and public blockers

Terms checked on **2026-12-08**: Pages Free documents500 builds/month, one concurrent build,20,000 site files and25MiB per file; static asset requests that do not invoke Functions are currently free/unlimited. Functions use separate Workers quotas/billing and are excluded here. These are current terms, not perpetual promises. Direct Upload does not run Cloudflare's Git build; the workflow also bounds artifact file count/size and serializes its own publications. Recheck deployment/build quotas and actual account usage before publishing. No student credits or automatic paid fallback are used. [Pages limits](https://developers.cloudflare.com/pages/platform/limits/), [static versus Functions pricing](https://developers.cloudflare.com/pages/functions/pricing/).

GitHub's environment/reviewer protections are available for public repositories on current Free plans; private/internal availability varies by plan, and required reviewers have further public-repository restrictions on Free/Pro/Team. Actual repository visibility, branch protection, independent reviewers, account plan, Actions minutes/storage/cache budgets and spending controls must be verified. Missing eligibility blocks publication; no subscription upgrade or visibility change is authorized. The workflow's three-day artifact retention, frozen caches, timeouts and concurrency bound usage, but do not prove an account is free-qualified. [Environment availability](https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/manage-environments), [Actions limits](https://docs.github.com/en/actions/reference/limits), [Actions billing](https://docs.github.com/en/billing/concepts/product-billing/github-actions).

Public blockers remain: no authorized existing persistent API host with free/billing-disabled proof and capacity; no pinned SSH host identity/access; no owned API DNS/80/443/ACME proof; no public API/web origins and exact CORS configuration; no qualified Pages account/project/token and reviewed Free record; no independent deployment dispatcher/reviewer or hosted HTTPS/auth/browser/persistence/backup-restore proof. Each publication also requires successful exact-source remote CI. GitHub main protection and both protected environments have now been configured and read back; dated run observations are recorded in [phase-5 evidence](evidence/phase-5.md#authorized-public-launch-and-push-follow-up), with the final status available from the linked Actions run. Optional provider/model eligibility and live Telegram are unverified/disabled, including the recorded ineligible Groq model. Metadata or a present key never counts as live success. The separate static CDN cannot preserve SQLite/documents/model state. The retained local Caddy HTTP fallback remains available without public accounts, DNS or ACME.

### Free-hosting review requested by the operator

Checked primary documentation on **2026-12-08**, before any signup, provisioning or payment consent. These are candidates and exclusions, not verified account eligibility.

| Option | Fit for this implementation |
| --- | --- |
| Oracle Cloud Always Free A1 | Conditional API candidate: current allowance is **2 OCPUs/12GB RAM**, with **200GB combined boot/block storage**. Regional capacity is uncertain; idle instances can be reclaimed after seven days. Card verification and temporary authorization holds apply; no SLA. Remain on Free, with no Pay As You Go upgrade or trial-only resources. [Resource terms](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm), [signup/eligibility terms](https://www.oracle.com/cloud/free/faq/). |
| Already owned Linux hardware | Conditional API candidate if available: persistent local disk, sufficient RAM/CPU, continuous power, controlled SSH and publicly reachable80/443. Hardware, electricity and connectivity are operator costs; no owned public server is currently available. Keep the verified local fallback meanwhile. |
| Render Free web service | Rejected for this API: SQLite/uploads disappear on restart, redeploy or idle spin-down, and Free cannot attach persistent disks. [Render Free](https://render.com/docs/free). |
| Google Cloud Free Tier | Rejected under the current billing-disabled requirement: access requires an active billing account; paid accounts can incur overages and a non-upgraded trial stops. Trial credits are not a sustainable hosting plan. [Free Tier and trial terms](https://docs.cloud.google.com/free/docs/free-cloud-features). |
| Cloudflare Pages Free | Suitable static frontend candidate within the file/build limits above. It does not run this persistent Python/SQLite/model service. Account/project approval and protected credentials are still absent. [Pages limits](https://developers.cloudflare.com/pages/platform/limits/). |

The current GitHub ubuntu-24.04 release build is **Linux x86-64**. Oracle A1 is **ARM64**: the existing local ARM64 proof does not make an x86-64 CI release deployable there. Selecting A1 first requires an architecture-matched CI build, full container smoke and exact tested release artifact; never rebuild an untested image on the host or substitute local proof for that gate. The existing API workflow updates an already healthy, reviewed host layout; a brand-new host also needs a separately authorized initial bootstrap before that update workflow is usable.

A [free dynamic DNS service](https://www.duckdns.org/) can be evaluated instead of buying a domain. Subdomain availability, account eligibility, IP ownership, update-token protection, reachable80/443 and actual Caddy TLS still need verification; no DNS account or record has been created. Pages' project hostname can serve the frontend after an approved account/project exists. Recommended next decision: assess A1 eligibility/capacity if card verification is acceptable, or retain local operation until an authorized persistent host exists. No provider is promised to remain free or continuously available.

### API operator contract for Prompt 5.4

Historical5.3 contract: no API workflow/scripts existed at that boundary. The5.4 implementation below now implements this sequence, with a manual dispatch, existing protected environment, serialized deployment and exact successful-CI source/image identity:

1. Verify the existing authorized persistent host, free/billing-disabled review, architecture, disk capacity, one-worker/replica ownership, matching Compose/runtime settings and explicitly prepared checksum-verified model volume. Accept only an immutable built API image digest for the tested source; do not build on the host. Record current image digest, schema version and state/model manifest identity before any mutation.
2. Connect over SSH using a protected private key and independently verified pinned known_hosts entry (`StrictHostKeyChecking=yes`, explicit known-hosts file). A changed/missing key fails. No trust-on-first-use, disabled checks, remote curl-to-shell, resource provisioning, recursive destructive sync or secret printing. Transfer only verified deployment artifacts to an owned release directory; runtime secrets remain protected on the host.
3. Quiesce mutations, ingestion and Telegram dispatch. Use the forthcoming `scripts/backup.py` SQLite online backup API together with a consistent referenced-document snapshot and model checksums/manifests. Include schema/source/image identity and file hashes in the snapshot manifest. `scripts/verify_backup.py` must verify integrity_check/foreign_key_check, references/checksums and an isolated restore before migration. No live WAL-file-only copy. Any non-backward-compatible migration requires this verified matching image/DB/documents snapshot; no successful backup means no migration.
4. Preserve the prior compatible image and verified snapshot. Run the packaged migration/start lifecycle once, then bounded readiness/health checks and forthcoming `scripts/smoke.py --base-url <actual-HTTPS-origin> --profile production`. Production smoke defaults to public read-only health/header checks and, when securely supplied, own-scope authenticated reads. It must not seed/write public data without a separately authorized sandbox identity. Finish only after expected schema/model readiness, ingress/TLS/auth checks and health/smoke success.
5. On failure, stop the new API and preserve failed state for investigation. For a backward-compatible unchanged schema, select the prior compatible image only after explicit compatibility validation. Otherwise restore the **matching** previous image plus verified DB/document snapshot into a clean, distinct owned restore target, verify its model manifest/schema, then start and rerun health/smoke. Never guess a down migration, combine old images with incompatible/newer data, overwrite post-snapshot writes silently, delete user volumes or destroy failed-state evidence. Keep writes quiesced throughout promotion/rollback; disclose the snapshot recovery point and any excluded writes to the operator.
6. Record sanitized source/image/snapshot identities and health/smoke/restore results. The current 5.4 implementation adds the mandatory container smoke CI gate without file-existence skips. Public launch remains blocked until an authorized real host and hosted checks exist; local restore drills must use separate temporary state.

Prompt5.3 performed no publication, SSH connection, migration, resource/plan/account/domain operation or webhook change. Local validation is recorded in [phase-5 evidence](evidence/phase-5.md#prompt-53-ci-and-static-deployment). **Historical5.3 stop; subsequent5.4 evidence follows. LOCAL RELEASE FAIL / PUBLIC LAUNCH FAIL** until the remaining operator/final audit and public gates are completed.

## Prompt 5.4 local system verification

`scripts/smoke.py --base-url ORIGIN --profile local|production` validates an exact origin, uses bounded timeouts/response sizes, rejects redirects and keeps bearer headers on relative same-origin paths. Production requires public HTTPS with certificate verification and performs **GET only**: liveness, mandatory DB/model readiness, ingress security/private-cache headers, and optional own-scope `/auth/me`/attendance reads when `UNIPULSE_ACCESS_TOKEN` is supplied privately. It neither creates identities nor mutates production data. No live production profile was executed here because no host/origin is authorized.

Local mutation requires both exact `http://127.0.0.1:8080` and a private owned `LocalState` descriptor. The descriptor restricts the project to unipulse-p54 names and identifies an explicitly prepared disposable corpus; controls also require the volume's ownership marker. The ordinary retained unipulse-local/unipulse production data are not local smoke targets. The test-only controls reset only that fixture, issue test identities, inspect its real SQLite, narrow a synthetic ACL and restart its API; none is an application HTTP endpoint.

Use a fresh local folder and project. This exact preparation copies the six checksum-verified pinned model files, creates two labeled synthetic two-page PDFs, ingests with real BGE CPU weights, seeds five synthetic event definitions (six occurrences in the demonstrated calendar window) and writes fresh0600 signing/staff credentials outside the import archive. The tar excludes document lock/path-binding files: those identify the original database path and must be regenerated at `/data`, not transferred from the host.

```sh
export UV_CACHE_DIR=/tmp/unipulse-uv-cache
export COMPOSE_PROJECT_NAME=unipulse-p54
export UNIPULSE_SMOKE_STATE=/tmp/unipulse-p54/stack/state.json
export UNIPULSE_LOCAL_ENV_FILE=/tmp/unipulse-p54/stack/runtime.env
uv run --no-sync python scripts/smoke.py --prepare-local /tmp/unipulse-p54/stack
COPYFILE_DISABLE=1 tar --no-xattrs --exclude='./documents/.*' \
  -C /tmp/unipulse-p54/stack/data -cf /tmp/unipulse-p54/data.tar .
docker compose -f deploy/compose.yaml -f deploy/compose.local.yaml run --rm -T --no-deps \
  --entrypoint tar api -xf - -C /data < /tmp/unipulse-p54/data.tar
docker compose -f deploy/compose.yaml -f deploy/compose.local.yaml up -d --build --wait
uv run --no-sync python scripts/smoke.py --base-url http://127.0.0.1:8080 --profile local
E2E_BASE_URL=http://127.0.0.1:8080 E2E_USE_EXISTING_SERVER=1 pnpm --dir web e2e
docker compose -f deploy/compose.yaml -f deploy/compose.local.yaml down
```

The example is for macOS BSD tar; Linux CI omits `--no-xattrs` and still excludes the same binding/lock files. Existing output folders fail instead of being deleted. Do not rerun preparation over retained state or change the project to production. Review the ownership marker before any local import. No `down -v`, blanket process kill, shared-volume replicas or account provisioning is used.

The native local smoke verifies exact40/29/v1 attendance, same-token API restart/readback, stale409, cross-owner isolation, three conflicts, independently parsed six-event ICS, extractive73% citation/physical-page2 PDF, both MCP versions and modern header mismatch, forged/expired/role/filter/Host/Origin denial, limiter429/Retry-After, disabled503-before-malformed-webhook parsing and persisted W3C-correlated spans. The benchmark explicitly preissues ten fixture identities, clears only the fixture limiter rows for a fresh window, then measures100 successful attendance GETs at concurrency10 with the limiter enabled. It measures deterministic attendance requests, not provider/auth throughput or a public SLA.

The browser harness honors the two existing-server variables together and refuses other external targets. Container controls operate on the actual volume through the packaged Python runtime, not a host SQLite substitute. All15 journeys run against Caddy's built production assets with no preview server, REST stubs, retries or skipped cases. They include native restart/readback, golden scenarios, ICS/PDF parse-back, roles, expired/forged sessions, stale writes, cache/ACL invalidation, cancellation, keyboard/axe/viewports and actual CSP/cache/guarded ingress checks. The local selector resolves to the actual HTTP loopback origin; the monitor rejects every other HTTP origin, including mixed-content traffic.

### Consistent private backups and restores

`scripts/backup.py` requires `--quiesced`, an existing data root, a new output directory,40-hex source identity and immutable `sha256:` image identity. Stop mutations/ingestion/model imports/Telegram before running it. A SQLite `BEGIN IMMEDIATE` reservation prevents DB writers while a separate reader uses SQLite's online backup API, copies only content-addressed referenced PDFs, and copies/verifies the pinned model manifest/weights. Snapshot DB uses DELETE journaling after the online copy, avoiding external WAL dependence. The private manifest records image/source/schema, every file checksum and logical fingerprints of auth sessions, attendance, events, documents/ACLs, chunks, corpus generation and response cache. It does not include operator env files, SSH keys or document-store process locks/bindings.

Verification rejects missing/extra/escaped/symlink/corrupt files, incompatible schema/models, foreign-key violations and failed integrity checks. New directories are0700 and files0600. Failed creation/restore removes only its own new partial directory. Existing destinations are rejected and preserved. `scripts/verify_backup.py` requires the manifest's matching image identity and restores into a **new distinct path**, retaining the source/snapshot. The app regenerates the document-store path binding at its restored DB location. Runtime tests also verify Docker's actual volume-subpath metadata and real nonroot384-D inference from restored data. This is one process/one volume; no replica-sharing or live WAL file-only copy is supported. [SQLite backup API](https://docs.python.org/3.12/library/sqlite3.html#sqlite3.Connection.backup), [Docker volume subdirectories](https://docs.docker.com/engine/storage/volumes/).

The exact standalone backup/verify commands executed on disposable host data are in phase-5 evidence. Unit/integration recovery starts the actual app against the restore, reuses the signed session, checks exact attendance and cache-generation/citation behavior, and reads the authorized PDF while denying the faculty-only source. Separate probes exercise real failed5→6 migration transaction rollback, future-schema7 refusal plus matching6 snapshot recovery, DB write contention, read-only storage, missing models, expired identity, cache expiry, provider exhaustion through explicitly simulated SDK HTTP transports and real read-only telemetry DB failure. Telegram's enabled wrong-secret/malformed-body check is a local fixture; the running local profile remains Telegram-disabled.

### Required CI smoke and API image artifact

The original Python/L1 job remains mandatory and now prebuilds the actual API runtime before offline storage tests. The additional required `container_smoke` job has no file-existence skip: verified setup, explicit corpus/model import, isolated Compose build/start, native smoke and all15 Caddy browser journeys. Its firewall allows host loopback and only the owned Caddy edge peer80 for Docker's loopback DNAT, rejects other new external IPv4/IPv6 connections and restores its own rules on teardown. Provider keys are absent and remote AI stays off. Failed browser reports upload numeric summaries only, with three-day retention.

Only after success does CI seal **the exact tested API/Caddy images**, operator scripts, tested production Caddyfile and Compose file into `api-release-SHA`, recording image IDs/source SHA/per-file SHA256. No runtime env, model volume, private corpus or credentials enter this artifact. It is retained for three days. The deployment workflow consumes that exact successful trusted main CI artifact by ID/run/SHA with enforced artifact digest and member checksums; it does not rebuild or pull a different application image.

### Manual API deployment implementation and required existing host layout

`.github/workflows/deploy-api.yml` is manual, serialized, read-only in GitHub permissions, and gated by an **already existing** api-production environment requiring independent approval/prevent-self-review and protected main. Dispatch the exact tested main workflow SHA and supply its successful CI run and `api-release` artifact ID. Fork/PR runs and mismatched/expired artifacts are refused. No SSH operation or public deployment was performed during5.4; remote CI/deploy remain UNVERIFIED.

Protected environment metadata: `DEPLOY_HOST`, `DEPLOY_USER`, `DEPLOY_ROOT` (beneath `/srv/unipulse`), the independently verified full `DEPLOY_HOST_KEY` known_hosts entry, `PUBLIC_API_ORIGIN`, and `DEPLOY_FREE_EVIDENCE`; secret `DEPLOY_SSH_KEY` only. The Free evidence JSON needs matching `host`, `plan:"free"`, `billing_disabled:true`, `persistent:true`, `ingestion_quiesced:true`, a UTC `verified_at` within24hours and HTTPS access-controlled `record_url`. This is independently reviewed operator evidence, not an API proving a perpetual free entitlement. The workflow creates no account, VM, domain, plan or persistent storage resource.

The existing authorized **Linux/Python3.12+/Docker/Compose** host must already have protected ingress/runtime files, enough capacity (at least3GiB free for this bounded release path), working DNS80/443/ACME and a healthy single-process unipulse deployment. Required layout under DEPLOY_ROOT:

- `production.env`: protected0600 server settings/credentials; never copied from CI or printed. The one-off migration fixes absolute `/data` paths and remote-AI-off defaults as the Compose profile does.
- `ingress.env`: existing public API_DOMAIN/ACME_EMAIL/VITE_API_BASE_URL metadata only; no provider/auth secrets. Compose loads this separately from raw runtime env values.
- `releases/` and a `current` symlink to a prior release containing `compose.yaml`, `image.yaml` and `release.json` with the exact prior source/API/Caddy image IDs. Preflight verifies these against the running nonroot containers and existing `unipulse_app-data` volume. An initial bootstrap is a separate authorized operator action; this workflow refuses a missing baseline.
- `backups/`: existing0700 UID10001-owned directory, accessible to the nonroot backup container. The workflow does not chmod/chown user storage or create a new volume. The existing data volume/subpath is verified from Docker metadata; rollback uses a newly created owned subdirectory on that same persistent volume.

SSH uses identity-only batch authentication, a protected0600 key/known_hosts file and **StrictHostKeyChecking=yes**. It uploads one checksummed fixed-member archive with scp, then runs the pinned operator code; no recursive destructive sync, curl-to-shell, credential logging or on-host build. The host uses a deployment lock, imports verified images, and installs a tested maintenance Caddy route that rejects public mutations while retaining HTTPS/ACME and read-only probes. After draining/stopping API, it takes and independently restores/verifies the previous image's snapshot **before** migration. It runs migration/start/readiness and the production read-only HTTPS smoke using the new runtime image.

Failure restores the **matching prior image and verified DB/document/model snapshot** to a new `.rollback-RUN-ATTEMPT` subdirectory, retains the failed original state, starts/checks the old app, and updates the selected Compose subpath. A pre-migration backup failure resumes the unchanged compatible image; it never guesses a down migration. Only the final validated ingress promotion re-enables mutations. Backup names, source/image identity and verified rollback status are sanitized outputs; operator review must treat the snapshot timestamp as the recovery point and preserve/reconcile any writes in retained failed state before cleanup. Incomplete rollback/interrupted-host recovery remains a failed deployment requiring operator inspection, never a fabricated success. No automatic user-volume or backup deletion is present. [OpenSSH pinned host checking](https://man.openbsd.org/ssh_config#StrictHostKeyChecking), [GitHub protected environments](https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/manage-environments).

Prompt5.4 local HTTP/restore/browser proofs and exact measured values are in [phase-5 evidence](evidence/phase-5.md#prompt-54-full-system-smoke-and-recovery). Public host/SSH/free eligibility/Pages/DNS/ACME/hosted browser/provider/Telegram blockers remain those listed above. **Historical 5.4 stop. LOCAL RELEASE FAIL / PUBLIC LAUNCH FAIL** pending the final audit and public-launch gates; the 5.5 documentation walkthrough is recorded below. No remote run or deployment is authorized by these files.


## Prompt 5.5 operator documentation and service exit

Use the [README quick start](../README.md#local-quick-start) for a fresh source installation and the [operator guide](operations.md) for the complete settings/defaults, passcode rotation/revocation, model/source review, Telegram opt-in, permissions, maintenance, retention and disaster recovery. [Contracts](contracts.md) document exact REST/MCP examples, roles, calculator math, citation/cache limits and trace propagation; [architecture](architecture.md) identifies the persistent state and trust boundaries. The isolated walkthrough exercised the reviewed working tree, including unpublished changes; a remote clone alone does not contain those changes.

Before any manual publication, review current primary service terms and actual account/project/model eligibility, quotas, billing-disabled controls, independent approval and spending restrictions. The existing free-evidence records expire within 24 hours and do not authorize plan/resource creation. No payment method, paid upgrade/add-on, domain purchase, student-credit dependency or automatic replacement provider is authorized. Static CDN hosting stores public built assets only; the API still requires an existing authorized persistent host, durable disk, power/capacity, pinned SSH identity and DNS/ACME prerequisites.

If credits/perks/free quotas end, follow the [exact local migration procedure](operations.md#free-service-exit-and-local-migration): disable remote calls first, quiesce and verify the matching image/DB/PDF/model snapshot, restore into a new protected local path and rerun offline readiness/own-scope/browser/restore checks. Preserve the previous state and reconcile writes after the recovery point; do not downgrade schema by guess or delete a user's volumes. An unavailable provider or static account never justifies moving SQLite to ephemeral functions or consenting to billing.

[5.5 exact commands and results](evidence/phase-5.md#prompt-55-operator-documentation-and-disposable-walkthrough) distinguish dev-server browser proof from the historical built-Caddy 5.4 suite and remote/hosted verification. No workflow, SSH, webhook registration or deployment was executed in 5.5. **Prompt 5.5 documentation Gate PASS; stop. LOCAL RELEASE FAIL pending 5.6 final audit; PUBLIC LAUNCH FAIL pending authorized external prerequisites and hosted proof.**


## Final Phase 5 delivery boundary

**LOCAL RELEASE PASS for the reviewed working tree; PUBLIC LAUNCH FAIL.** The [final audit](evidence/phase-5.md#prompt-56-final-cross-phase-audit-and-local-delivery) reruns the complete local Python, model, advisory, workflow, browser, Docker, persistence and restore gates and records the remaining external blockers. Both CI actionlint invocations now validate the API workflow alongside CI/web; the regression verifies all three workflows retain their pinned read-only trust boundary. No public run, account/plan/domain change, webhook registration, commit or push occurred. Operator deployment remains a separately authorized manual action; no Phase 6 exists.
