# Operator guide

Use the [README quick start](../README.md#local-quick-start) for a fresh, isolated local installation. This guide describes the built implementation, not future integrations. Never overwrite an existing configuration/database to repair a failed command. Keep provider/Telegram channels off until independently authorized and qualified; no subscription/SKU upgrade, paid add-on or credit-backed fallback is implicit consent.

## Configuration reference

CLI explicitly reads `.env` in its working directory. `Settings()` itself reads no dotenv by default. Explicit values override process environment, then the selected dotenv, then defaults. Unknown explicit/dotenv application keys fail; unrelated process environment keys are ignored. JSON lists must be valid JSON, not shell arrays. Never `source .env`, dump Settings, run value-printing Compose config or put keys in browser env/URLs/logs. [Settings source](../src/unipulse/config.py#L114).

All **35 runtime names** are in [.env.example](../.env.example). Empty below means an empty string; JWT_SECRET is required, not a usable default.

| Names | Actual defaults / constraints |
| --- | --- |
| APP_ENV | development; also test/production |
| DATABASE_PATH, DOCUMENT_ROOT, MODEL_CACHE_DIR | ./var/unipulse.sqlite3, ./var/documents, ./var/models; production absolute strictly below/data |
| JWT_SECRET | required random signing secret, at least32UTF8 bytes; use the README generator, never an example/password |
| JWT_ISSUER, JWT_AUDIENCE | unipulse, unipulse-clients; HS256 is fixed |
| UNIPULSE_ACCESS_TOKEN | empty; CLI-only private bearer alternative; prefer0600 --token-file |
| CR_PASSCODE_HASH, FACULTY_PASSCODE_HASH | empty disables each role; Argon2id-v19 encoding required |
| CORS_ORIGINS | ["http://localhost:5173"]; exact origins only, no wildcard/cookie credentials |
| ALLOWED_HOSTS | ["localhost","127.0.0.1","testserver"]; hostname/IP only, no port/scheme; production nonloopback |
| TRUSTED_PROXY_CIDRS | []; only internal CIDRs; packaged profiles fix exact Caddy/32, not trust-all |
| SEARCH_BACKEND | local; azure requires an existing qualified endpoint/index/key |
| AZURE_SEARCH_ENDPOINT, AZURE_SEARCH_INDEX, AZURE_SEARCH_API_KEY | empty, unipulse-chunks, empty |
| AZURE_SEARCH_SEMANTIC | off; free is opt-in only with independently verified entitlement |
| LLM_MODE | extractive; live is an explicitly qualified optional mode |
| GEMINI_API_KEY, GEMINI_CHAT_MODEL, GEMINI_EMBEDDING_MODEL | all empty; discover exact current supported models, never guess IDs |
| GROQ_API_KEY, GROQ_CHAT_MODEL | empty, llama-3.3-70b-versatile; requested identifier is not a free-access guarantee |
| EMBEDDING_PROVIDER, LOCAL_EMBEDDING_MODEL | local, BAAI/bge-small-en-v1.5; real384-D CPU weights required |
| ALLOW_REMOTE_AI, FREE_TIER_CONFIRMED | false,false; both required for remote use, neither proves account eligibility |
| TELEMETRY_BACKEND, TRACEGUARD_PATH | auto, resolved sibling../traceguard; local/traceguard are alternatives; trusted operator path only |
| TELEGRAM_BOT_TOKEN, TELEGRAM_WEBHOOK_SECRET | both empty disables channel; partial config fails; webhook secret32–256 A–Z/a–z/0–9/_/- |
| PUBLIC_API_URL, PUBLIC_WEB_URL, VITE_API_BASE_URL | empty; production requires exact nonloopback HTTPS origins. Only VITE_API_BASE_URL may enter browser code. |

The browser's development fallback is http://localhost:8000. The web build explicitly reads VITE_API_BASE_URL from its environment/web dotenv; it never reads backend `.env` or spreads process.env into JS. Normal production builds require HTTPS. Only the explicit local-loopback build selector may resolve to an actual HTTP localhost/127.0.0.1/::1 browser origin; it fails on public origins. [Vite/API boundary](../web/vite.config.ts), [origin guard](../web/src/api.ts).

Deployment inputs are separate from runtime Settings. Nine legacy names may be blank in the combined backend example and are explicitly ignored there: API_DOMAIN,ACME_EMAIL,CLOUDFLARE_ACCOUNT_ID,CLOUDFLARE_API_TOKEN,CLOUDFLARE_PAGES_PROJECT,DEPLOY_HOST,DEPLOY_USER,DEPLOY_SSH_KEY,DEPLOY_HOST_KEY. Configure actual deployment secrets in protected environments/files, not backend/browser dotenv. Additional workflow variables **DEPLOY_ROOT,DEPLOY_FREE_EVIDENCE,PUBLIC_API_ORIGIN,PAGES_FREE_EVIDENCE** belong only to their GitHub environments; **VITE_API_BASE_URL** for the web workflow is a repository variable. Do not add unrecognized workflow keys to backend dotenv. Free-evidence schemas and existing-host layout are in [deployment](deployment.md#manual-api-deployment-implementation-and-required-existing-host-layout).

Local tooling selectors, not Settings: COMPOSE_PROJECT_NAME(default from profile), UNIPULSE_RUNTIME_ENV_FILE(default../var/deploy/production.env), UNIPULSE_LOCAL_ENV_FILE(default../var/deploy/local.env), UNIPULSE_SMOKE_STATE(unset), E2E_BASE_URL/E2E_USE_EXISTING_SERVER(unset; paired owned-Caddy test mode), UNIPULSE_E2E_CERT_DIR(unset; owned HTTPS preview fixture), UNIPULSE_TEST_MODEL_CACHE(default repository var/models for the explicit integration gate), PLAYWRIGHT_BROWSERS_PATH/PLAYWRIGHT_DOWNLOAD_HOST(browser setup/cache selectors), CI/UV_CACHE_DIR/UV_PROJECT_ENVIRONMENT and WRANGLER_SEND_METRICS(tool/workflow inputs). Keep them outside backend dotenv. [Compose profiles](../deploy/compose.yaml), [smoke](../scripts/smoke.py), [browser harness](../web/playwright.config.ts).

## Identity, passcodes and revocation

The issuer permits only CSE_AIML/3. Students, CRs and faculty have no role hierarchy: attendance is always owner-only; events/documents require explicit cohort and allowed-role membership. Student guests have no staff mutation right or university identity proof. Staff login verifies the configured hidden passcode; an empty hash is an explicit disabled503. Tokens last3600seconds with30seconds clock leeway, require active session rows and are revoked by `/api/v1/auth/logout`. See the [matrix](contracts.md#identity-and-authorization).

For CR/faculty rotation or an all-identity signing-key incident, stop the backend, take a verified backup, then run this at the intended configuration root. It reads the role selection and confirmed staff input privately from the terminal (or generates a new signing key for all), updates only the selected credential and revokes the affected active sessions using parameterized SQLite. Do not run it against an unrelated/published configuration. Restart the API to reload settings; changing a hash alone would not revoke already-issued tokens.

```sh
uv run --no-sync python - <<'PY'
import getpass
import os
import secrets
from pathlib import Path
from argon2 import PasswordHasher
from unipulse.cli import settings, database
from unipulse.db import transaction, utc_text

role = getpass.getpass('Rotate cr, faculty, or all signing/session credentials: ').strip()
if role not in ('cr', 'faculty', 'all'):
    raise SystemExit('Invalid selection.')
if role != 'all':
    secret = getpass.getpass('New passcode: ')
    if not 12 <= len(secret) <= 128 or getpass.getpass('Confirm passcode: ') != secret:
        raise SystemExit('Invalid or mismatched passcodes.')
path = Path('.env')
if path.is_symlink() or path.stat().st_mode & 0o077:
    raise SystemExit('Private regular configuration required.')
key = 'JWT_SECRET' if role == 'all' else role.upper() + '_PASSCODE_HASH'
encoded = secrets.token_urlsafe(48) if role == 'all' else PasswordHasher().hash(secret)
lines = path.read_text().splitlines()
if sum(line.startswith(key + '=') for line in lines) != 1:
    raise SystemExit('Expected exactly one configured hash entry.')
store = database(settings())
with store.connect() as connection, transaction(connection):
    if role == 'all':
        cursor = connection.execute(
            'UPDATE auth_sessions SET revoked_at=? WHERE revoked_at IS NULL',
            (utc_text(store.clock()),))
    else:
        cursor = connection.execute(
            'UPDATE auth_sessions SET revoked_at=? WHERE role=? AND revoked_at IS NULL',
            (utc_text(store.clock()), role))
    count = cursor.rowcount
fd = os.open('.env.rotation', os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
with os.fdopen(fd, 'w') as output:
    output.write('\n'.join(key + '=' + encoded if line.startswith(key + '=') else line
                           for line in lines) + '\n')
os.replace('.env.rotation', path)
print('Role sessions revoked:', count)
PY
```

This fails closed if file update fails after revocation: leave the API stopped and repair/review the protected file, rather than undoing session revocation. For an incident affecting all identities, choose all in this stopped-server procedure, then restart; a fresh signing key is generated privately, all active sessions are revoked and old signatures fail. Preserve DB rows/verified backups. Never invent account recovery for lost guest sessions, store a passcode in a shell argument or print raw hashes/tokens. The CLI's `auth hash-passcode` also uses hidden confirmed input but prints a credential hash; use only a private terminal/capture, not CI logs.

## Documents and models

`data/official/manifest.json` is initially `[]`; it does not claim official ingestion. An operator reviews the document publisher/provenance, local file, cohort, explicit allowed roles and any approved public HTTPS source URL. Do not put signed/private URLs or credentials in source metadata. Official provenance requires a source URL, but that validator does not authenticate the institution or the truth of the PDF.

A manifest is a JSON list of [ManifestEntry](../src/unipulse/rag/ingest.py#L112): doc_id(uppercase safe ID), relative path beneath the manifest directory, title1–120, branch CSE_AIML, semester1–8, nonempty unique allowed_roles from student/cr/faculty, provenance synthetic/manual/official, optional source_url. Keep demo titles explicitly `Synthetic: `; the README demonstrates the exact runnable schema. IDs/path/ACLs are operator input, never accepted as caller-selected HTTP roles or arbitrary ingest URLs.

```sh
uv run --no-sync unipulse ingest --manifest data/official/manifest.json
uv run --no-sync unipulse delete-doc --doc-id DEMO_PUBLIC
```

The first command is an explicit no-op while the official manifest is empty. Delete removes the current canonical document/chunks, increments generation and invalidates relevant responses; use only for the intended document. Reingest stages/parses/embeds before atomically replacing active metadata/FTS/chunks by doc_id. Canonical commit precedes optional cloud synchronization; partial cloud acknowledgements keep cloud queries disabled. Existing authorized PDF reads recheck hash/version/ACL; narrowing ACLs invalidates old citations/cache.

Bounds:20MiB PDF,300 physical pages,5000 chunks/document; text chunks1200characters/150 overlap within a page; embedding batches32. Encryption, path/symlink escapes, invalid `%PDF` and unsafe/over-limit files are rejected. A wholly image-only PDF returns **OCR_REQUIRED**; mixed scans warn when text is sparse and an image is present. UniPulse performs no implicit/paid OCR. Obtain an approved OCRed text-bearing PDF through your institution's process, then review/reingest it; do not label unreviewed OCR output official. Covers retain physical page numbering.

`models prepare-local` is the only explicit local weight acquisition command; it downloads/checks the six public files at [the locked revision](../data/models.lock.json), records a private manifest and runs CPU inference. Model BAAI/bge-small-en-v1.5,384 dimensions,MIT,revision aa8f8b060edb00e03bfdd08813a2949946c8ba55. `models list` is local metadata; `models verify` and `doctor` actually load checksum-verified local weights, without downloads. Missing/corrupt weights are an unavailable capability with disclosed lexical/extractive degradation, not an invented semantic result. Model preparation needs artifact access once; runtime remains usable with the prepared cache. Before changing a pinned revision/model, review license/checksums/dimensions, reembed the canonical corpus and rerun retrieval/cache/backup/browser gates; do not replace weights under a running API.

## Optional providers and the no-paid-upgrade rule

**Never authorize billing by copying configuration.** Before enabling any remote service, independently inspect the actual account/project/region/model, current free quota and billing-disabled/spending controls, privacy/retention terms and the operator's approval. Set flags only after this review. Before any approved remote request, review whether restricted PDF excerpts may leave the machine; do not send attendance records, passcodes, bearer tokens or Telegram identifiers. Keys/listed models alone are not proof; do not rely on student/trial credits, add payment methods, upgrade SKU/subscription or silently select another model. Current primary terms checked2026-12-08:

| Service | Actual boundary and review |
| --- | --- |
| Gemini | Free tier is limited to selected models/quotas and may use content to improve products. Keep model IDs empty until discovered/qualified for the actual account. [Pricing/privacy](https://aistudio.google.com/docs/pricing), [model metadata](https://ai.google.dev/api/models). |
| Groq | Organization/model-specific rate limits; requested llama-3.3-70b-versatile public shutdown was listed2026-08-16 and enterprise-only availability was observed. It is not a verified free fallback. Preserve the identifier/disabled mode until an explicit model-contract amendment and account review. [Models](https://console.groq.com/docs/models), [deprecations](https://console.groq.com/docs/deprecations), [limits](https://console.groq.com/docs/rate-limits). |
| Azure Search | Use only an existing independently qualified dedicated F0 service/index; current shared Free storage50MB and possible inactivity deletion are documented. Serverless is consumption billed, not a replacement free tier. Recheck service creation/region/vector/index/semantic quotas before sync. [Limits](https://learn.microsoft.com/en-us/azure/search/search-limits-quotas-capacity), [semantic billing](https://learn.microsoft.com/en-us/azure/search/semantic-how-to-enable-disable). |

Provider CLI live checks (`models list --live --eligibility-file PRIVATE_FILE`, `models verify --live --eligibility-file PRIVATE_FILE`, `doctor --live --eligibility-file PRIVATE_FILE`, `ask --token-file PRIVATE_TOKEN --question TEXT --eligibility-file PRIVATE_FILE`) are explicit network actions, **not quick-start commands**. PRIVATE_FILE is an operator-created0600 JSON list of FreeTierEvidence, not a supplied credential example: provider(gemini/groq), exact model, operations, dimensions,64-hex account_hash, HTTPS source_url without credentials/query, aware verified_at/expires_at(no more than24h apart),free_eligible=true,billing_disabled=true. Match selected models/operations/dimensions and current time before use. These terms are a reviewed attestation, not a provider billing API proof. [Actual schema](../src/unipulse/rag/providers.py#L80).

The stock API constructs adapters without this CLI evidence file and reports remote_capability_verified=false. Environment flags alone do not qualify REST generation; it remains unavailable/degraded without valid evidence/capability injection. Do not claim a generic deployed live-provider configuration is implemented by an env edit. Gemini metadata listing proves capabilities, not free use; metadata access itself requires its explicit network policy. The stock CLI/API construct LocalEmbeddings for canonical vectors regardless of the metadata selector; the optional Gemini embedding adapter is not a documented runtime switch. Keep EMBEDDING_PROVIDER=local for this walkthrough.

Azure's canonical local index remains authoritative. Its existing index must have matching vector dimension/cosine/filterable scope/version/generation/fingerprint fields and Chunk metadata. The adapter uses pinned SDK12.1.0/API2026-10-01; it provisions no resource/index/SKU. Semantic off is default; known unavailable/quota semantic failures retry once as simple+vector with the same scope filter, then fall back locally if necessary. Other failures disclose configuration/unavailability rather than paid upgrade. Full sync is bounded5000 chunks/25MiB serialized corpus/8MiB request and batches32; account quota may be lower. [Adapter](../src/unipulse/rag/azure_search.py), [contracts](contracts.md#retrieval-and-provider-boundary).

When generation is qualified, there is at most one Gemini attempt then one Groq attempt for429/503/timeout,8seconds each/18seconds total, SDK retries disabled and60second circuit breaker.401/403/invalid model is a visible configuration failure. Failed generated text is discarded; validated extraction/abstention or explicit503 follows, never a paid-model substitution.

## Free-service exit and local migration

1. Stop remote calls first: set ALLOW_REMOTE_AI=false,FREE_TIER_CONFIRMED=false,LLM_MODE=extractive,SEARCH_BACKEND=local,EMBEDDING_PROVIDER=local,AZURE_SEARCH_SEMANTIC=off. Empty optional provider credentials/models as appropriate; preserve the reviewed local lock/cache. Restart the API and run offline doctor. Do not delete canonical SQLite/PDFs because a remote index disappears.
2. Before a hosting/perk deadline, quiesce writes/ingestion/Telegram and create/verify a matching image/DB/documents/models snapshot. Record the recovery point. Copy the protected snapshot and separately protected runtime secrets to existing authorized local storage, never a public artifact/CDN.
3. Restore into a new private path, verify integrity/FKs/hashes and start the matching compatible package/image against that state. For containers explicitly import restored state/models into a separate local project, exclude/regenerate store binding files and verify same-identity attendance/source/ACL behavior. Validate exact loopback CORS/Host/origins; never expose the API port publicly to work around DNS loss.
4. Run doctor and the local smoke/browser/restore gates from [deployment](deployment.md#prompt-54-local-system-verification). Keep the retained failed/remote state until the operator reconciles any post-snapshot writes. Disable unqualified public endpoints/webhooks through a separately authorized manual action. No student perks or automatic paid fallback are required for the local app; existing hardware/power/disk remain real costs.

## Telegram opt-in

Leave both Telegram fields empty for the local quick start. To enable on an authorized owned bot, obtain its token privately, generate `secrets.token_urlsafe(32)` directly into the protected env's TELEGRAM_WEBHOOK_SECRET, set the actual public HTTPS API origin and validate settings. Never put token URLs or plaintext keys in examples/logs. Only private human text messages are processed, always student-scoped; groups, bots, edits and nontext are ignored. No role/passcode command is accepted. Questions use the same500-code-point limit and10/60s verified-sender rate.

After a separate explicit deployment approval, the operator may manually run `uv run --no-sync unipulse webhook-register --live` or `uv run --no-sync unipulse webhook-remove --live` from the protected server configuration. These call Telegram; **do not execute them during docs/local walkthroughs**. Without --live both commands are disabled notices. This opt-in operator registration sets only message updates,max_connections1,retains pending updates and sends the configured secret; public TLS is required. [Telegram contract](https://core.telegram.org/bots/api#setwebhook).

Users initiate a private plain-text question or `/ask QUESTION`; other slash commands return help, without a staff/account registration or subscription flow. Never contact users unsolicited.

Wrong/missing secret is403 before JSON parse/queue; disabled channel503; bad schema422; oversized413. Durable inbox/update_id deduplication, bounded leases/outbox and at most3 send attempts survive restart. Remote send ambiguity can duplicate a reply: at-least-once, not remote exactly-once. Responses are private plain text, preserve citations, split below4096 and disable previews. Pending queue cap1000 returns503 without false acknowledgement. Terminal payloads are purged24h later by bounded maintenance; identity/delivery metadata is sensitive despite opaque subjects. Live bot ownership/webhook/delivery remains unverified here.

## Backup, restore and disaster recovery

Use [the executable backup/restore procedure](deployment.md#consistent-private-backups-and-restores) and [API operator layout](deployment.md#manual-api-deployment-implementation-and-required-existing-host-layout). Quiesce mutations/ingestion/model imports/Telegram; snapshot via SQLite backup API plus referenced PDFs/pinned model files and verify an isolated restore before migration. Never copy only an open WAL DB, overwrite existing restore destinations, downgrade schema by guess, share a volume between replicas or delete a user's volumes.

Scripts require actual paths/identities: `backup.py --data DATA_ROOT --output NEW_SNAPSHOT --source-sha SOURCE_SHA --image-digest IMAGE_ID --quiesced`; `verify_backup.py --snapshot SNAPSHOT --restore NEW_ROOT --expected-image MATCHING_IMAGE_ID`. These metavariables describe required operator inputs, not runnable secrets. Exact executed disposable commands and image identities are in [phase-5 evidence](evidence/phase-5.md#backuprestore-and-standalone-execution). Reuse the matching previous image and complete snapshot on rollback, retain failed state, disclose/reconcile the recovery point and rerun readiness/own-scope reads. Runtime credentials/SSH keys are backed up separately in protected operator storage.

The app does not automatically delete backups. Apply a reviewed retention policy only after verifying the selected restore and listing explicitly owned snapshots; keep at least the matching prior image/state until rollback is no longer needed. Do not use broad rm/glob/volume-prune commands. Existing unipulse-local/production volumes and older user backups are never test cleanup targets.

## Maintenance and file permissions

Run `uv run --no-sync unipulse maintenance --limit 100` at the intended isolated/protected configuration root. It bounds each cleanup batch to1–1000 and reports counts: expired response cache, expired sessions, spans older than7days plus detached links, and terminal Telegram payloads older than24h. Expired rate rows are boundedly cleaned during limiter admission, not by an invented maintenance flag. No attendance/document deletion is implied. [Maintenance](../src/unipulse/cli.py#L556), [limiter](../src/unipulse/api/rate_limit.py).

New DB/token/model manifests/configuration/snapshot files are private0600; sensitive directories0700. Existing file permissions are the operator's responsibility. Keep var/,env,model weights,PDFs,logs,reports,.venv,node_modules out of version control/artifacts. Restrict backup and Telegram-data access. Do not use real users' private corpus in screenshots/tests. Stop owned servers with Ctrl-C; Compose down retains volumes. For startup failure inspect sanitized readiness/configuration codes, disk/model hashes/permissions and schema compatibility; never delete a DB or relax Host/Origin/proxy checks as a repair.

## Telemetry and privacy

Local SQLite W3C spans work without TraceGuard. Names/timing/status/counts/hashes are logged, not prompt/PDF/token/passcode payloads. Valid HTTP traceparent and MCP params._meta.traceparent must agree if both supplied; malformed context starts a new root with a sanitized diagnostic. Contextvars preserve trace IDs across bounded workers; new child span IDs are generated and reset in finally.

Auto bridge discovery requires a real trusted installed distribution, declared unipulse.telemetry entry point and checked synchronous export_span(*,span) interface; a planned sibling API is not proof. If a bridge lacks W3C-native IDs, authoritative IDs remain in attributes and bridge IDs are mapped separately. Missing/incompatible bridge falls back visibly to local once; storage/bridge exceptions do not replace business results or cancellation. Native TraceGuard readback is unverified. [Bridge implementation](../src/unipulse/telemetry.py), [architecture](architecture.md#files-channels-and-privacy).

## Verification

Use frozen uv/pnpm installs. Required Python gates are Ruff lint/format, strict mypy(src/scripts), socket-denied ordinary pytest excluding integration, explicit loopback(system/MCP) tests, actual offline embeddings and OpenAPI drift. Frontend gates are lint/type/unit/build, the actual bundle checker and real browser tests. CI additionally requires isolated container smoke/browser/recovery and explicit network advisory checks; no provider secrets enter test jobs. [Exact current gate commands](../prompts.md#c10--verification-commands-evidence-and-handoff-gates), [CI source](../.github/workflows/ci.yml).

Historical5.4 evidence:1397 Python,62 system/packaging,226 frontend and15 Caddy browser cases;2 loopback and2 real local-embedding tests. Browser widths320/375/768/1440 and automated axe results are measured local evidence, not full accessibility or rendered PDF/cross-browser certification. Bundle ceilings remain initialJS180KiB,lazy160KiB each,CSS40KiB gzip9. No badges/screenshots in this guide claim remote CI or production readiness. New5.5 walkthrough results are in [phase-5 evidence](evidence/phase-5.md).

The [final Phase 5 audit](evidence/phase-5.md#prompt-56-final-cross-phase-audit-and-local-delivery) records current full-gate counts and the separate local/public release verdicts. Historical counts above remain dated evidence.
