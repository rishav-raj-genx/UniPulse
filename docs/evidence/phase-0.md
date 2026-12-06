# Phase 0 evidence

Current status: **Phase 0 PASS / COMPLETE**, Prompt **0.6 PASS**; next is a **fresh chat for Prompt 1.1** only when requested. Local tracing is verified; real TraceGuard integration is **UNVERIFIED** (collector/storage interfaces absent). The final P0-A–P0-F audit and exact full-gate results are appended below. Original preflight evidence is retained as a historical snapshot; its unimplemented/missing-variable statements describe Prompt 0.1, not the current code.

## Archived Prompt 0.1 — kickoff and environment audit

Date: 2026-12-06 (Asia/Kolkata). Prerequisite audit: **PASS**. Phase 0 status: **IN PROGRESS**. This records environment preflight only; foundation, authentication, storage and telemetry remain unimplemented. Next prompt: **0.2**, not executed.

## Scope, instructions and Git baseline

Read `prompts.md:17` (C0), `:29` (C1), `:192` (C2), `:227` (C3), `:325` (C8), `:357` (C10), `:437` (Prompt 0.1), and `README.md:1`. Applicable on-disk ancestor instructions: `/Users/apple/Desktop/AGENTS.md`; no AGENTS.md at `/`, `/Users`, `/Users/apple`, or the repository root. User-supplied AGENTS instructions also apply. No code search/index or recursive repository scan was needed for this documentation-only task.

Initial root entries (`ls -la`): `.git/`, `README.md`, `prompts.md`. `pyproject.toml`, `.env.example`, `docs/PHASE_HANDOFF.md`, `docs/AGENTS.md`, and `docs/evidence/AGENTS.md` were absent. No secret files were read. Only the two authorized Markdown files were created.

| Exact command | Exit | Actual stdout / result |
| --- | --- | --- |
| `git status --short --branch` | 0 | `## main...origin/main` followed by `?? prompts.md` |
| `git log -1 --format='%h %s'` | 0 | `1bad43c first commit` |
| `git rev-list --left-right --count HEAD...@{upstream}` | 0 | `0\t0` (ahead 0, behind 0) |
| `git branch --show-current` | 0 | `main` |
| `git rev-parse HEAD` | 0 | `1bad43ccb3a2a70f9356a454a8e9a7cf6b784a73` |
| `git rev-parse --abbrev-ref --symbolic-full-name '@{upstream}'` | 0 | `origin/main` |
| `git merge-base HEAD '@{upstream}'` | 0 | `1bad43ccb3a2a70f9356a454a8e9a7cf6b784a73` |
| `git symbolic-ref --quiet refs/remotes/origin/HEAD` | 1 | No output; remote default-branch symbolic ref absent |

Base verified against configured upstream `origin/main`; remote default branch is not inferred. No fetch performed, so divergence describes existing local refs. Pre-existing untracked `prompts.md` preserved. No commit created.

## Tool availability

Each listed version/find command exited 0. Paths were obtained with `command -v` (each exited 0), except Python, resolved by `uv python find 3.12` and verified through `sys.executable`.

| Command | Exact output | Available executable path |
| --- | --- | --- |
| `uv --version` | `uv 0.12.4 (Homebrew 2026-08-13 aarch64-apple-darwin)` | `/opt/homebrew/bin/uv` |
| `uv python find 3.12` | `/Users/apple/.local/share/uv/python/cpython-3.12-macos-aarch64-none/bin/python3.12` | Same path; executed CPython `3.12.13` |
| `git --version` | `git version 2.50.1 (Apple Git-155)` | `/usr/bin/git` |
| `node --version` | `v24.19.0` | `/Users/apple/Library/pnpm/bin/node` |
| `pnpm --version` | `11.24.0` | `/Users/apple/.local/state/fnm_multishells/9984_1796502567172/bin/pnpm` |

Node/pnpm are available but optional at this stage; Phase 4 still owns version pinning. Python 3.12, uv, Git, SQLite WAL/FTS5 and timezone support are available: no required preflight blocker.

## Exact SQLite / timezone probe

Executed from the repository root, after `export UV_PYTHON_DOWNLOADS=never UV_OFFLINE=true` to prevent interpreter downloads/network access. No dependencies were installed and no project/virtual environment was created.

```sh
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
```

Exit 0. Actual output (stderr warning then stdout):

```text
WARN `--no-project` was provided, but no project was found
{'sqlite': '3.53.1', 'wal': True, 'fts5': True, 'timezone': 'Asia/Kolkata'}
```

All three assertions passed: file-backed WAL, FTS5 matching row count after insertion, and zoneinfo key. The connection closed in `finally`; TemporaryDirectory removed the database and any WAL/SHM files on exit. This is runtime capability evidence, not an implemented application database.

Supplemental compile/version/cleanup command (same offline/download guard):

```sh
uv run --python 3.12 --no-project python - <<'PY'
from pathlib import Path
import sqlite3
import sys
import tempfile
print({'python': sys.version.split()[0], 'executable': sys.executable})
with tempfile.TemporaryDirectory(prefix='unipulse-preflight-') as directory:
    probe_directory = Path(directory)
    connection = sqlite3.connect(probe_directory / 'probe.sqlite3')
    try:
        options = {row[0] for row in connection.execute('PRAGMA compile_options')}
        print({'sqlite': sqlite3.sqlite_version, 'compile_options_count': len(options), 'fts5_compiled': 'ENABLE_FTS5' in options, 'threadsafe': sorted(option for option in options if option.startswith('THREADSAFE=')), 'wal_omitted': 'OMIT_WAL' in options})
    finally:
        connection.close()
print({'disposable_directory_removed': not probe_directory.exists()})
PY
```

Exit 0. Actual output:

```text
WARN `--no-project` was provided, but no project was found
{'python': '3.12.13', 'executable': '/Users/apple/.local/share/uv/python/cpython-3.12-macos-aarch64-none/bin/python3.12'}
{'sqlite': '3.53.1', 'compile_options_count': 46, 'fts5_compiled': True, 'threadsafe': ['THREADSAFE=1'], 'wal_omitted': False}
{'disposable_directory_removed': True}
```

## TraceGuard implementation audit

Inspected direct directory entries only: `../traceguard`, `../traceguard/src`, `../traceguard/src/traceguard`; read `STATE.md`, `pyproject.toml`, package `__init__.py`, and searched only the three observed package Python files for public bridge symbols.

- `../traceguard/STATE.md:5–8`: current phase not started, last completed prompt none, next 0.1, NOT AUDITED. This status alone was not treated as runtime proof.
- `../traceguard/pyproject.toml:6–10`: project `traceguard`, version `0.1.0`, Python `>=3.11`; Hatch wheel targets `src/traceguard`.
- `../traceguard/src/traceguard/__init__.py:1`: only `__version__ = "0.1.0"`; no SDK exports.
- Observed package entries: `__init__.py`, `config.py`, `models.py`, `__pycache__/`. Configuration/models are real partial implementation; no Phase 1 tracing SDK module is present.
- Exact bounded symbol check: `rg -n 'trace_span|record_usage|configure_tracing|__all__' ../traceguard/src/traceguard/__init__.py ../traceguard/src/traceguard/config.py ../traceguard/src/traceguard/models.py` exited 1 (no matches).
- In the selected UniPulse Python 3.12 environment, `importlib.metadata.version('traceguard')` raised `PackageNotFoundError`; `importlib.util.find_spec('traceguard') is not None` returned `False`. No sibling import or execution was performed.

| Proposed public callable | Actual public signature |
| --- | --- |
| `trace_span` | ABSENT |
| `record_usage` | ABSENT |
| `configure_tracing` | ABSENT |

Verdict: **implemented Phase 1 package ABSENT**. Metadata/config/models do not establish a compatible telemetry SDK. Optional bridge unavailable; C8 requires visible local fallback when telemetry is implemented later. No sibling files modified, no dependency installed, no bridge runtime compatibility claim.

## C2 environment checklist

Checklist means each name/default/placeholder has been recorded; it does not mean configured or validated. All **44 names are MISSING** from the inherited process environment, checked with name membership only (`name in os.environ`); no environment values were read or printed. `.env.example` does not exist. Defaults below are C2 contracts, not active application settings. `EMPTY` means a missing placeholder to document later, never a generated secret. Production inputs with no C2 default remain unspecified.

- [x] `APP_ENV` — `development`; allowed development/test/production.
- [x] `DATABASE_PATH` — `./var/unipulse.sqlite3`; production absolute under `/data`.
- [x] `DOCUMENT_ROOT` — `./var/documents`; production absolute under `/data`.
- [x] `MODEL_CACHE_DIR` — `./var/models`; production absolute under `/data`.
- [x] `JWT_SECRET` — EMPTY; required outside isolated test fixtures, at least 32 random bytes; reject weak/example values. Missing application prerequisite, not a preflight blocker.
- [x] `JWT_ISSUER` — `unipulse`.
- [x] `JWT_AUDIENCE` — `unipulse-clients`; HS256 is fixed, no algorithm env knob.
- [x] `UNIPULSE_ACCESS_TOKEN` — EMPTY; optional CLI bearer only, never browser input/logged.
- [x] `CR_PASSCODE_HASH` — EMPTY; Argon2id, empty disables CR login.
- [x] `FACULTY_PASSCODE_HASH` — EMPTY; Argon2id, empty disables faculty login.
- [x] `CORS_ORIGINS` — `["http://localhost:5173"]`; exact JSON origins, no production wildcard.
- [x] `ALLOWED_HOSTS` — local JSON list restricted to localhost/127.0.0.1/testserver; explicit production hostnames.
- [x] `TRUSTED_PROXY_CIDRS` — `[]`; only internal Caddy address/subnet when configured.
- [x] `SEARCH_BACKEND` — `local`; optional azure retains canonical local index.
- [x] `AZURE_SEARCH_ENDPOINT` — EMPTY; optional HTTPS service.
- [x] `AZURE_SEARCH_INDEX` — `unipulse-chunks`.
- [x] `AZURE_SEARCH_API_KEY` — EMPTY; separate query/CLI-index privileges where available.
- [x] `AZURE_SEARCH_SEMANTIC` — `off`; optional free only, no billed semantic/agentic retrieval.
- [x] `LLM_MODE` — `extractive`; optional live only after eligibility checks.
- [x] `GEMINI_API_KEY` — EMPTY; optional secret.
- [x] `GEMINI_CHAT_MODEL` — EMPTY; discover/verify before live use.
- [x] `GEMINI_EMBEDDING_MODEL` — EMPTY; discover/verify before live use.
- [x] `GROQ_API_KEY` — EMPTY; optional secret.
- [x] `GROQ_CHAT_MODEL` — requested fallback `llama-3.3-70b-versatile`; account access/free eligibility UNVERIFIED.
- [x] `EMBEDDING_PROVIDER` — `local`; optional gemini retains offline local embeddings.
- [x] `LOCAL_EMBEDDING_MODEL` — `BAAI/bge-small-en-v1.5`, 384 dimensions; revision/checksums unresolved until real model preparation.
- [x] `ALLOW_REMOTE_AI` — `false`; live calls also require eligibility evidence.
- [x] `FREE_TIER_CONFIRMED` — `false`; not eligibility proof by itself.
- [x] `TELEMETRY_BACKEND` — `auto`; local/traceguard alternatives, visible local degradation required.
- [x] `TRACEGUARD_PATH` — resolved sibling `/Users/apple/Desktop/traceguard`; operator-controlled only, never HTTP/MCP input.
- [x] `TELEGRAM_BOT_TOKEN` — EMPTY; disabled with empty webhook secret.
- [x] `TELEGRAM_WEBHOOK_SECRET` — EMPTY; enabled secret must be 32–256 allowed Telegram secret characters.
- [x] `PUBLIC_API_URL` — EMPTY; explicit production HTTPS, development loopback permitted; no specific default in C2.
- [x] `PUBLIC_WEB_URL` — EMPTY; explicit production HTTPS, development loopback permitted; no specific default in C2.
- [x] `VITE_API_BASE_URL` — EMPTY; only browser env value, validated API origin; no specific default in C2.
- [x] `API_DOMAIN` — EMPTY; production DNS/reachable ports required.
- [x] `ACME_EMAIL` — EMPTY; production Caddy input.
- [x] `CLOUDFLARE_ACCOUNT_ID` — EMPTY; deployment environment only.
- [x] `CLOUDFLARE_API_TOKEN` — EMPTY; least-privilege deployment secret, never app/bundle.
- [x] `CLOUDFLARE_PAGES_PROJECT` — EMPTY; deployment environment only.
- [x] `DEPLOY_HOST` — EMPTY; protected deployment environment.
- [x] `DEPLOY_USER` — EMPTY; protected deployment environment.
- [x] `DEPLOY_SSH_KEY` — EMPTY; protected deployment secret.
- [x] `DEPLOY_HOST_KEY` — EMPTY; pinned SSH host key, never disable checking.

Missing optional cloud/Telegram/deployment inputs do not block local preflight. No provider requests, quota/free-tier verification, hosting validation, model download, authentication setup or secret generation occurred.

## Requirement mapping and verification boundary

| Requirement | Evidence path / command | Result | Limitation |
| --- | --- | --- | --- |
| P0-A (preflight subset) | `prompts.md:192`; tool commands and C2 checklist above | Required tools/runtime PASS; configuration inventory recorded | Locked setup and Settings not implemented; full P0-A pending |
| P0-B (capability subset) | `prompts.md:227`; exact SQLite/zoneinfo probe above | WAL/FTS5/timezone PASS | Application transactions/schema/seed pending |
| P0-C | `prompts.md:227`; no implementation authorized | NOT EXECUTED | JWT/session/RBAC work belongs to later prompts |
| P0-D (inspection subset) | `prompts.md:325`; bounded sibling checks above | Optional SDK absent, correctly classified | Local W3C telemetry and bridge implementation pending |
| P0-E | `prompts.md:357`; current prompt's preflight commands | Prompt 0.1 checks complete | Lint/types/unit/security/concurrency gates not applicable yet; no tests collected |
| P0-F (kickoff subset) | `docs/PHASE_HANDOFF.md:1`; final Git/whitespace checks | Handoff IN PROGRESS; next 0.2; only authorized paths created | Full Phase 0 exit audit pending |

Final verification: `git diff --check` exit 0, no output. Because both new files are untracked, supplemental `git diff --no-index --check /dev/null docs/PHASE_HANDOFF.md` and `git diff --no-index --check /dev/null docs/evidence/phase-0.md` cover each document: each exits 1 (new-file differences), with no whitespace diagnostics. Final `git status --short --branch`: `## main...origin/main`, `?? docs/`, `?? prompts.md`. No tracked modifications; `git ls-files --others --exclude-standard docs` lists only the two authorized files. Handoff is 59 lines, below the 120-line limit. A stdlib-only comparison of C2 table names with checklist names exited 0: 44 expected, 44 recorded, no missing/extra names.

Required Prompt 0.1 checks not executed: **none**. Required missing prerequisites: **none**. Optional capabilities: TraceGuard unavailable; cloud/Telegram/deployment DISABLED/UNVERIFIED. Gaps: all later foundation implementation remains pending; no repairs were needed for this preflight. **Prerequisite PASS; full Phase 0 completion not claimed. Stop before Prompt 0.2.**

## Prompt 0.5 — local telemetry, isolation and optional bridge audit

Date: 2026-12-06 (Asia/Kolkata). Gate: **PASS for Prompt 0.5**. Full Phase 0 exit audit remains pending. Prerequisite handoff recorded 0.4 PASS (208 auth/DB/config cases); this prompt does not relabel those prior results as freshly rerun. Git remains main at `1bad43ccb3a2a70f9356a454a8e9a7cf6b784a73`, upstream origin/main, ahead/behind 0/0. Existing user/untracked files are preserved; no commits, dependency changes or operator database access.

### Actual TraceGuard availability

Bounded source inspection commands: `ls -la ../traceguard`, `cat ../traceguard/pyproject.toml`, `ls -la ../traceguard/src/traceguard`, `cat ../traceguard/src/traceguard/__init__.py`, and symbol-only `rg -n` against the observed config/models/scrubber files. No recursive indexing, sibling modification or sibling import was performed. The direct package listing was rechecked after implementation and still contained only `__init__.py`, `config.py`, `models.py`, `scrubber.py`, and pre-existing `__pycache__/`.

- Metadata: project traceguard 0.1.0, Python >=3.11; src/traceguard wheel target; no declared UniPulse adapter entry point.
- `__init__.py:1` exports only `__version__ = "0.1.0"`.
- `models.py:258` defines `Span`: trace_id, span_id, parent_span_id, name, kind, started_at, optional ended_at, status, input_payload, output_payload, attributes, input_tokens, output_tokens, latency_ms. This is a schema, not a capture/storage API.
- `scrubber.py:260` exposes `scrub(value: object, *, max_depth: int = SCRUB_MAX_DEPTH) -> JsonValue`. This is sanitization, not a collector or storage interface.
- Public collector, storage reader/writer and tracing SDK callable signatures: **ABSENT** in the observed package. No planned symbols were treated as implemented.
- Selected UniPulse environment probe, exit 0: `importlib.metadata.distribution('traceguard')` raised PackageNotFoundError; `importlib.util.find_spec('traceguard') is not None` returned False. Actual stdout: `installed_traceguard=ABSENT`, `import_spec_present=False`.

The source sibling is present but has no usable tracing SDK. **Actual SDK capture/readback: UNVERIFIED / unavailable**, not replaced with bridge-double evidence. A real configured-sibling attempt therefore proves local fallback only:

```sh
uv run --no-sync python - <<'PY'
from pathlib import Path
import tempfile
from unipulse.db import Database
from unipulse.repositories import SpanRepository
from unipulse.telemetry import Telemetry
with tempfile.TemporaryDirectory(prefix='unipulse-telemetry-real-probe-') as directory:
    database = Database(Path(directory) / 'probe.sqlite3')
    database.initialize()
    telemetry = Telemetry(database, traceguard_path=Path('../traceguard').resolve())
    with telemetry.start_span('preflight.capture') as context:
        telemetry.record_usage(input_tokens=2, output_tokens=1)
    rows = SpanRepository(database, context='local-telemetry').trace(context.trace_id)
    print({'configured_sibling_present': Path('../traceguard').is_dir(),
           'local_rows': len(rows), 'usage_readback': rows[0].attributes['input_tokens'],
           'bridge_available': telemetry.bridge_available,
           'diagnostics': [code.value for code in telemetry.diagnostics]})
print({'disposable_directory_removed': not Path(directory).exists()})
PY
```

Exit 0; actual stderr followed by stdout:

```text
UniPulse telemetry: bridge_unavailable
{'configured_sibling_present': True, 'local_rows': 1, 'usage_readback': 2, 'bridge_available': False, 'diagnostics': ['bridge_unavailable']}
{'disposable_directory_removed': True}
```

No real SDK readback was possible because there was no capture/storage implementation to call. No entry point or method name was invented as a TraceGuard interface. The implemented `SpanBridge.export_span(*, span)` protocol and optional `unipulse.telemetry` metadata registration are UniPulse-owned adapter contracts; injected and temporary declared-entrypoint doubles exercise only that boundary. They do not prove a TraceGuard SDK integration.

### Requirement-to-evidence map

| Requirement | Implementation / exact verification | Actual result | Boundary |
| --- | --- | --- | --- |
| P0-D local writer/context isolation | telemetry.py Telemetry.start_span/astart_span; repositories.py SpanRepository; required pytest command below | PASS: local SQLite capture/readback, nested/independent roots, parent/child IDs, async task isolation and finally reset | No global telemetry singleton; explicit DB lifecycle |
| P0-D W3C context | telemetry.py SpanContext/parse_traceparent/resolve_parent; malformed/zero/flag/version/conflict tests | PASS: nonzero IDs, new child ID, sampled-bit propagation/reserved-bit clearing, invalid context starts fresh, valid conflicts 400 before work | Only traceparent; no baggage/tracestate or transport routes |
| P0-D sync/async decorators | telemetry.py trace_call; signature/type-shape tests and bounded worker test | PASS: sync/async callable shape preserved; async I/O runs off event loop; peak 4 workers | No feature wiring yet; operation names are static code identifiers |
| P0-D failure isolation | writer/logger/import/export/closed-DB/cancellation/BaseException tests | PASS: ordinary operational errors preserve result/original exception; context always resets; cancellation/SystemExit/KeyboardInterrupt propagate | A broken DB cannot persist records; storage_failed remains visible |
| P0-D optional bridge | discover_bridge + checked protocol/result; actual availability probe above | Declared/injected doubles PASS; actual SDK UNVERIFIED | No installed SDK, collector or storage API; fallback diagnostic once |
| P0-D metadata/privacy | SpanRecord/BridgeCorrelation; canaries, usage bounds, attribute filtering and copy-mutation tests | PASS: no payload/args/results/exception logging, safe mapping retains authoritative W3C IDs | Trusted adapters/names must not disguise secrets as identifiers |
| P0-D retention | SpanRepository.purge_expired; bounded backlog/FK tests | PASS: seven-day eligibility, bounded detach/delete and FK integrity | One batch per completion; larger backlog needs repeated batches; no idle scheduler |
| P0-A/P0-B/P0-C preservation | unchanged config/auth/db/package metadata/lock; required DB regression subset | 48 DB cases PASS; schema v1 unchanged | Auth/config/seed suites not rerun in this atomic prompt |
| P0-E current strict/security checks | exact commands below | PASS: 103 cases, strict mypy/Ruff/format | Full Phase 0 audit pending 0.6 |
| P0-F scope/handoff | allowlist-only writes; compact PHASE_HANDOFF and supplemental whitespace check | PASS | No later-phase scaffold/commit/full-foundation claim |

Traceparent parsing/flags/version handling was checked against [W3C Trace Context](https://www.w3.org/TR/trace-context/); the contracts document the supported parsing and propagation behavior. Implementation and tests are the evidence for this code's behavior, not a standards conformance certification.

### Exact commands and actual final results

All commands below ran from the repository root:

| Command | Exit | Actual result |
| --- | --- | --- |
| `uv run --no-sync ruff check src tests` | 0 | All checks passed |
| `uv run --no-sync ruff format --check src tests` | 0 | 15 files already formatted |
| `uv run --no-sync mypy --strict src` | 0 | No issues in 9 source files |
| `uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests/test_telemetry.py tests/test_db.py` | 0 | 103 passed in 0.57s; 0 failed/skipped/deselected; no warnings |
| `git diff --check` | 0 | No output |

Current runtime version probe, exit 0: `{'python': '3.12.13', 'sqlite': '3.53.1'}`. pyproject.toml and uv.lock were not modified; TraceGuard is not a required dependency. Test split: 55 telemetry cases and 48 DB cases. Local DB, cryptographic trace IDs and async contexts are real; declared adapter import tests and injected bridges are doubles, explicitly separate from the real unavailable SDK.

Isolation test `test_absent_sibling_in_isolated_subprocess` launches the current interpreter with `-I`, cwd=pytest temp directory and forced absence of installed TraceGuard metadata. Actual asserted child stdout is:

```json
{"rows": 1, "bridge": false, "traceguard_imported": false, "diagnostics": ["bridge_unavailable"]}
```

The child exits 0 and emits exactly one safe bridge_unavailable warning. Its disposable SQLite row is read back in the child. Additional tests prove no sys.path mutation; trusted declared-adapter discovery/signatures, rejection before import of an untrusted origin; sanitized import errors; incompatible signatures never invoked; failing adapters disabled; and different backend IDs stored as correlation attributes rather than replacing W3C IDs.

Iteration repairs: two typed boundary errors (metadata path conversion and Literal usage-key mapping), formatting, and a missing ModuleType test import (1 failed/100 passed before repair) were corrected. No tests were weakened, disabled or silently skipped. The async writer was made explicitly thread-bound with a four-operation semaphore; a real scheduling test proves event-loop progress, worker thread use and the concurrency limit.

Supplemental whitespace checks cover the seven allowlisted files including untracked additions; the handoff remains <=120 lines. Existing preflight evidence above is preserved as historical evidence. Required Prompt 0.5 checks not executed: **none**. Optional native TraceGuard integration: **UNVERIFIED**, reason: missing collector/storage interfaces. Next is Prompt **0.6** only when requested; Phase 0 stays **IN PROGRESS**.

## Prompt 0.6 — audit findings and targeted completion plan (executed)

Initial full gate baseline: `uv sync --frozen --group dev` exited 0 (26 packages checked); complete existing suite exited 0, **272 passed in 1.68s**. These green results did not establish complete foundation invariants. Source review plus an ephemeral runtime probe demonstrated:

1. P0-A / immutable settings: `Settings.cors_origins.append('*')` succeeds despite frozen=True, bypassing validated CORS. Replace the three mutable validated configuration lists with immutable tuples while retaining JSON-array input; test caller-list aliasing and mutation rejection.
2. P0-A / origin and Host validation: `https://bad\x00host.example` is accepted as a CORS origin; `bad..example` is accepted as an allowed host. Validate actual DNS/IP host syntax, reject URL controls and canonical loopback production variants; add negative cases without echoing values or secrets.
3. P0-B / schema rejection: a disposable database with user_version=-1 passes initialize without creating the supported schema. Reject every unknown version before WAL changes, preserve bytes, and test negative as well as future versions.
4. P0-A / frozen build reproducibility: build-system requires a floating `hatchling>=1.27,<2`, outside the runtime lock. Resolve the currently used build dependency (actual result: hatchling 1.33.0), pin it, refresh/check lock, and prove a clean frozen installation into a disposable environment.
5. P0-B/P0-E / fresh FTS5 evidence: the initial preflight proves FTS5 historically, but the current DB suite has no FTS5 runtime regression. Add a file-backed disposable probe test alongside current WAL/foreign-key/transaction/concurrency checks.

After these repairs: rerun targeted cases, audit all Phase 0 source/test/artifact inventories and secret-free diff coverage, refresh actual optional SDK availability/local capture evidence, then execute every exact full gate. Keep all previous tests and no skip-as-pass. No Phase 1+ feature, operator DB mutation, secret dump, sibling edit or commit is authorized by this completion plan.

Additional P0-A/P0-C gap found during the same audit: a 32-character key composed of two repetitions of a 16-character hexadecimal example passes the prior distinct-character heuristic. The safe reproduction printed only `repeated_example_signing_key_accepted=True`, never the key value. Extend weak-secret rejection to periodic/repeated patterns and retain a regression case. This remains a heuristic; cryptographic randomness must come from the documented secrets generator, not a validator's entropy claim.

## Final Phase 0 audit — P0-A through P0-F

**Verdict: PASS. Phase 0 COMPLETE.** Date: 2026-12-06 (Asia/Kolkata). Next: **fresh chat for Prompt 1.1**, only on operator request. No Phase 1+ implementation, commit, staging, push, deployment or provider call occurred. Branch main/base `1bad43ccb3a2a70f9356a454a8e9a7cf6b784a73`, upstream origin/main, divergence 0/0 against existing local refs. The final audit uses actual source/tests and current commands rather than earlier handoff assertions.

### Reviewed scope, diff and repaired gaps

Reviewed all 25 public Phase 0 files from Prompts 0.2–0.5: `.gitignore`, `.env.example`, `.python-version`, `pyproject.toml`, `uv.lock`; all nine current src/unipulse modules; conftest and all five current test modules; seed/empty official manifest; contracts/evidence/handoff. README and the requested prompt contracts were also read. The existing ignored `.env` was checked only for ignore status and mode, preserving secret values unread. Direct imports are standard library plus the four used runtime dependencies; no native SDK dependency is hidden in a feature module.

The Git baseline tracks README only. `git diff HEAD --` and staged diff are empty; the 25 Phase 0 files and pre-existing prompts.md are untracked. Accordingly the current implementation diff is each reviewed public file as an addition against /dev/null, not an empty-implementation claim from a tracked-only diff. No file was staged to manufacture a diff. A stdlib audit parsed every Python/TOML/JSON owning file, inspected the untracked inventory and scanned all 25 texts for complete JWT literals, private keys and common credential prefixes; it reported no matches, with no matched text/secret values printed. Runtime secret fields/example placeholders were reviewed separately; literal weak keys in negative tests are rejected examples, not credentials.

All demonstrated gaps from the completion plan were repaired:

| Gap | Repair and regression evidence |
| --- | --- |
| Frozen settings retained mutable lists | config.py uses tuple fields/defaults for CORS/Host/proxy collections; tests/test_config.py:315 proves detached caller lists and forbidden reassignment/in-place mutation |
| Invalid DNS/control-bearing origins/hosts accepted | config.py:68 host validator and URL control checks; tests/test_config.py:349/:360/:365 reject malformed/control/ambiguous numeric/canonical loopback inputs; :373 preserves valid named/IP cases |
| Unknown negative schema silently accepted | db.py rejects versions not in {0,1} before WAL setup; tests/test_db.py:470 proves rejection with unchanged bytes, complementing :85 future-version preservation |
| Floating isolated build resolution | pyproject.toml pins Hatchling 1.33.0 and constrains its used Python-3.12 build dependency versions; uv.lock manifest records six exact build constraints; fresh frozen environment smoke below passed |
| Historical-only FTS5 evidence | tests/test_db.py:481 now creates/inserts/queries FTS5 on the real file-backed WAL connection; current independent probe also returned one match |
| Repeated weak example key accepted | config.py:189 rejects periodic/repeated patterns; expanded test_weak_secret and full auth/config suite passed; no entropy-proof claim made |

The sanitized error test now places the actual ephemeral secret into the rejected URL, rather than a SecretStr's already masked formatting. No assertions were weakened or required tests skipped. Targeted config/DB run after the main repairs: 146 passed; after repeated-key repair: 147 passed. Three positive host cases were subsequently added; the complete final suite below is authoritative.

### Final P0 requirement map

All results below are exercised by `uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests --ignore=tests/integration` (exit 0, **291 passed in 1.85s**) unless a separate exact command/probe is named.

| ID / invariant | Exact implementation paths | Current commands and actual result | Limitations |
| --- | --- | --- | --- |
| **P0-A — PASS** locked setup/config | pyproject.toml:1, uv.lock:1, .python-version:1, .env.example:1, config.py:111/:189/:231; test_config.py | `uv sync --frozen --group dev`: exit 0, 26 packages checked; fresh temp-environment invocation of the same command: exit 0, 26 installed; current config regression cases included in 291 PASS | Randomness cannot be proven from an arbitrary key; use secrets generator. Only current macOS arm64 environment verified |
| **P0-B — PASS** WAL/transactions/seed | db.py:161/:173/:181/:212, repositories.py:113/:186/:276/:368, seed.py:51/:55/:67, data/seed.json, data/official/manifest.json; test_db.py/test_seed.py | WAL/FK/busy/sync, FTS5, migration rerun/rejection/rollback, two reader snapshots with writer, two competing versioned writers, SQL constraints, scoped access, idempotent seed, preserved edits and independent-process durability PASS; probe integrity=ok | Four v1 tables only; no future retrieval/cache/Telegram tables; one local persistent volume/worker deployment contract |
| **P0-C — PASS** server-authoritative identity | auth.py:128/:139/:173/:223, models.py:40/:253/:258/:271/:305, repositories.py:113; test_auth.py | Real PyJWT/Argon2 and SQLite tests cover signature/none/wrong-alg/payload/claim attacks, UUID/role/cohort/time/session equality, disabled/wrong/role-specific hashes, revocation/deletion/tampering, unique guest identities and real attendance owner isolation; all included cases PASS | No HTTP/CLI/SSO/identity verification. JWT 30-second clock tolerance does not extend the persisted session's absolute expiry |
| **P0-D — PASS, local-only** isolated telemetry | telemetry.py:63/:203/:308/:427/:446/:464/:467, models.py SpanRecord/BridgeCorrelation, repositories.py:422; test_telemetry.py | Current local readback=1 span/input_tokens=2, native bridge unavailable diagnostic once; real nested async/sync context and bounded-four-worker tests, cancellation/original exception/BaseException handling, closed DB/log failures, safe canaries/retention/FKs and isolated sibling-free subprocess PASS | Native TraceGuard integration UNVERIFIED: no installed SDK or collector/storage interfaces. Declared/injected adapter doubles prove only the UniPulse boundary |
| **P0-E — PASS** full strict/security/concurrency tests | pyproject.toml Ruff/mypy/pytest settings; all five test modules + conftest | Ruff check exit 0; format 15 files clean; strict mypy 9 source files clean; complete pytest **291 passed**, no failures/skips/deselections/warnings | Unit/security/local integrations share this single real suite total; no separate fabricated category counts; UI/container/live-provider gates not applicable yet |
| **P0-F — PASS** accurate handoff and scope | docs/contracts.md, docs/evidence/phase-0.md, docs/PHASE_HANDOFF.md; explicit file inventory + .gitignore | `git diff --check` exit 0; `git status --short` exit 0 (intended untracked paths below); all public Phase 0 files covered by supplemental whitespace/credential-pattern checks; handoff <=120 lines | No commit requested; all intended changes remain untracked/uncommitted, prompts preserved. No later modules/routes/workflows/scaffold present |

### Exact final full gates

| Exact command from repository root | Exit | Actual final output/result |
| --- | --- | --- |
| `uv sync --frozen --group dev` | 0 | `Checked 26 packages in 7ms` |
| `uv run --no-sync ruff check src tests` | 0 | `All checks passed!` |
| `uv run --no-sync ruff format --check src tests` | 0 | `15 files already formatted` |
| `uv run --no-sync mypy --strict src` | 0 | `Success: no issues found in 9 source files` |
| `uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests --ignore=tests/integration` | 0 | `291 passed in 1.85s` |
| `git diff --check` | 0 | No output |
| `git status --short` | 0 | Intended untracked root files and data/docs/src/tests groups, listed below |

```text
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

Full pytest: 291 passed, 0 failed, 0 skipped, 0 deselected, no warnings. All existing 272 cases retained; 19 config/DB regression cases added. Exact gates were repeated after all code repairs. Final documentation edits are followed by whitespace/status verification; no further code changes require retesting.

### Frozen install and sibling-free import proof

A stdlib subprocess harness created a TemporaryDirectory, set UV_PROJECT_ENVIRONMENT to its `environment` child and UV_PYTHON_DOWNLOADS=never, then ran exactly `uv sync --frozen --group dev` from the repository root. Exit 0; **26 packages installed** into the new environment. It then executed that environment's `bin/python -I -B -c <smoke>` from the temporary directory. The smoke imported unipulse plus config/models/errors/db/repositories/seed/auth/telemetry, asserted no newly created current-directory files, no TraceGuard import, and no installed TraceGuard distribution. Exit 0, actual stdout:

```json
{"imported_modules": 9, "import_side_effect_files": 0, "traceguard_imported": false, "python": "3.12.13", "sqlite": "3.53.1", "pyjwt": "2.15.1"}
```

The harness then reported `{"temporary_environment_removed": true}`. uv printed an informational warning that the inherited VIRTUAL_ENV did not match the explicitly selected disposable project environment and would be ignored; it created/used the requested new environment. The real `.venv` was not replaced. This proves a fresh src-layout installation/import path independent of repository cwd, `.env`, sibling source or cached application configuration. It is not wheel-release, container or other-OS evidence.

Hatchling's actual Python-3.12 requirements were inspected: packaging>=24.2, pathspec>=0.10.1, pluggy>=1.0.0, tomlkit>=0.11.1, trove-classifiers (tomli applies only to Python <3.11). The six exact backend/build constraints are recorded in uv.lock: Hatchling 1.33.0, packaging 26.4, pathspec 1.1.1, pluggy 1.7.0, tomlkit 0.15.3 and trove-classifiers 2026.9.21.13. This uses uv's documented [build constraint setting](https://docs.astral.sh/uv/reference/settings/#build-constraint-dependencies); it does not install unused runtime packages.

### Current capability/metadata probes

A second disposable local probe explicitly initialized schema v1, checked a file-backed WAL connection, created/queried a temporary FTS5 table, checked integrity and zoneinfo, then captured/read a local telemetry span with the actual configured sibling path. Exit 0; one safe stderr warning `UniPulse telemetry: bridge_unavailable`, followed by actual stdout:

```text
{'sqlite': '3.53.1', 'wal': 'wal', 'fts5_matches': 1, 'zoneinfo': 'Asia/Kolkata', 'integrity': 'ok', 'installed_traceguard': False, 'traceguard_import_spec': False, 'local_span_rows': 1, 'input_tokens_readback': 2, 'bridge_available': False, 'diagnostics': ['bridge_unavailable']}
{'disposable_directory_removed': True}
```

Direct sibling entries were rechecked: version/config/models/scrubber and existing cache only. No collector/storage implementation appeared; no sibling file was executed/modified. Local-only capability is the verified result; actual native SDK readback is UNVERIFIED and cannot be substituted with a passing compatible double. No provider/Telegram/hosting capability was enabled or called.

Metadata/diff audit exit 0 reported:

```json
{"phase0_files_reviewed":25,"credential_pattern_findings":0,"tracked_diff_paths":0,"untracked_paths_reviewed":26,"C2_names":44,"locked_packages":27,"verified_artifact_hash_entries":171,"ignored_env_mode":"0600","explicit_Any_type_ignores_or_source_debug_prints":0}
```

The audit parsed all uv.lock records and verified HTTPS artifact/source URLs without embedded credentials/query tokens plus SHA256 artifact hash syntax. All 44 C2 names are present in the example with empty secret placeholders. No explicit Any, type-ignore comments or debug print calls exist in application source. Pattern scanning is an additional check, not a claim of a universal secret detector. Synthetic seed labels/provenance and empty official manifest are validated by actual tests. Existing `.env` is ignored and mode 0600; its values were not read.

### Versions, remaining gaps and permitted next step

Current verified runtime: macOS/Darwin arm64, Python 3.12.13, SQLite 3.53.1, uv 0.12.4, Git 2.50.1 (Apple Git-155), unipulse 0.1.0. Runtime: Pydantic 2.14.4, pydantic-settings 2.16.4, argon2-cffi 25.1.0, PyJWT 2.15.1. Dev: Ruff 0.17.6, mypy 2.4.1, pytest 9.2.0, pytest-asyncio 1.5.0, pytest-socket 0.8.1. Schema version 1; no API/MCP protocol implementation/version is advertised.

**Required Phase 0 gaps remaining: none. Required full checks not executed: none.** Native TraceGuard is optional/UNVERIFIED, while local tracing is verified. Cloud/provider/Telegram/deployment modes are disabled by default and unverified; no billing/free-eligibility or public-uptime claim is made. Other OSes, containers, remote CI, HTTP/CLI transports, browser UI, domain engines, ingestion and model preparation belong to their later prompts. Those deferred features are not Phase 0 completion claims. Next: a **fresh chat for Prompt 1.1**, only on this PASS; stop here with no commit.
