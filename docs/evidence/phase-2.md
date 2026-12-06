# Phase 2 evidence

**Current: Phase 2 PASS, Prompt2.6 final audit — 2026-12-06 (Asia/Kolkata).** The final audit below supersedes the historical kickoff-only status, schema and preparation statements. Next: fresh Phase3 chat, Prompt3.1 only. No API/frontend implementation, commit, push or deployment.

## Prompt 2.1 — prior-phase audit

Date: **2026-12-06 (Asia/Kolkata)**. **Kickoff PASS**; Phase 2 implementation is pending. Only this file and `docs/PHASE_HANDOFF.md` changed. No RAG code, dependency additions, index migration, model preparation, provider API request, paid call, staging, commit or push.

### Scope and current baseline

Read prompts.md C0/C3–C6/C10, P1-A–P1-F and Prompt 2.1; handoff, contracts and Phase 1 evidence; actual attendance/schedule/calendar modules, owning models, repositories, seed/config/auth/DB/telemetry boundaries and corresponding test scopes; actual JSON fixtures/seed/empty official manifest; pyproject.toml and lock metadata. Prior PASS statements were checked against current execution. Ancestor AGENTS.md was read. No recursive repository indexing was performed; no unfamiliar application code was written.

`git status --short --branch` returned main tracking origin/main, with existing untracked `.env.example`, `.gitignore`, `.python-version`, `data/`, `docs/`, `prompts.md`, `pyproject.toml`, `src/`, `tests/`, `uv.lock`. HEAD `1bad43ccb3a2a70f9356a454a8e9a7cf6b784a73`; local-ref divergence 0/0; no fetch. Implementation remains untracked, so an empty tracked diff alone proves little. A SHA256 inventory of all 35 existing public files was captured before documentation edits and compared afterwards. Operator `.env` values were never read; probes remove application environment names in their own process and generate ephemeral secrets in memory.

Current runtime: Python 3.12.13, SQLite 3.53.1; Pydantic 2.14.4, pydantic-settings 2.16.4, argon2-cffi 25.1.0, PyJWT 2.15.1; Ruff 0.17.6, mypy 2.4.1, pytest 9.2.0, icalendar 7.3.2. Lock contains 30 package records. Runtime dependencies remain only argon2-cffi/Pydantic/pydantic-settings/PyJWT; icalendar is a development parser. FastEmbed, provider SDKs and the preparation CLI are not installed/implemented by this prompt. Schema remains version 1, four foundation tables.

### Exact prerequisite gates

All gates executed before documentation edits; no feature code was written.

| Exact command | Exit | Actual result |
| --- | --- | --- |
| `git status --short --branch` | 0 | Existing untracked implementation as described above |
| `uv sync --frozen --group dev` | 0 | Checked 29 packages in 18ms |
| `uv run --no-sync ruff check src tests` | 0 | All checks passed! |
| `uv run --no-sync ruff format --check src tests` | 0 | 21 files already formatted |
| `uv run --no-sync mypy --strict src` | 0 | No issues in 12 source files |
| `uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests --ignore=tests/integration` | 0 | 547 passed in 2.92s |
| `git diff --check` | 0 | No output; repeated after documentation edits |

No tests skipped/failed/deselected in the full run. Focused verification below additionally returned **72 passed in 0.44s**, not 72 additional distinct tests:

```sh
uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests/test_attendance.py::test_golden_fixture_independent_integer_decimal_oracle tests/test_schedule.py::test_half_open_adjacent_and_overlap tests/test_schedule.py::test_holidays_do_not_cancel_exam_or_each_other tests/test_schedule.py::test_source_authorization_and_revocation_rechecked tests/test_auth.py::test_student_roundtrip_owner_isolation tests/test_auth.py::test_claims_match_session_and_revocation tests/test_telemetry.py::test_secret_canaries_and_attribute_bounds tests/test_telemetry.py::test_concurrent_roots_do_not_leak tests/test_calendar.py
```

### Requirement / implementation / verification map

Full gate command above applies to every row; focused node IDs above and the readback probes below provide additional evidence.

| Requirement | Implementation and tests | Current result / limitation |
| --- | --- | --- |
| P1-A | `src/unipulse/attendance.py:13`, `:42`; `models.py:62`; `tests/test_attendance.py:352`; `tests/fixtures/attendance.json` | PASS: exact Fraction denominator 1-target; 16 base + 5 scenario expected records match output; independent integer/Decimal oracle tests pass. Configured 75% is not official policy. |
| P1-B | `src/unipulse/schedule.py:24`, `:49`; `tests/test_schedule.py:85`, `:141`, `:205`, `:648` | PASS: IST half-open adjacency, exclusive all-day ends, bounded recurrence, overnight/fold/gap cases. No inferred cancellation. |
| P1-C | `src/unipulse/schedule.py:129`; `tests/test_schedule.py:103`, `:228`, `:707` | PASS: complete typed pairs, scope filter before expansion, deterministic IDs/order and independent UTC oracle. Pure conflict API consumes authorized occurrences. |
| P1-D | `src/unipulse/calendar_export.py:53`; `tests/test_calendar.py:98`, `:114` and full calendar module | PASS: actual serialized bytes independently parsed; UTC/date boundaries, stable UIDs, escaping/folding/injection guards; empty export has minimal VFREEBUSY. Client/HTTP interoperability unverified. |
| P1-E | `pyproject.toml`; all eight existing test modules | PASS: all 547 tests plus all exact prerequisite gates. Existing tests cover strict inputs, finite/count bounds, crypto forgery, ACL, concurrency, persistence and telemetry canaries. |
| P1-F | `docs/contracts.md`; existing Phase 1 evidence; updated handoff | PASS: contracts retained, fresh evidence and provider/cache preparation boundaries recorded. Canonical document resolver binding remains future work. |
| P0 dependencies | `src/unipulse/auth.py:94`; `repositories.py:114`, `:187`, `:333`; `db.py`; `config.py:111`; `telemetry.py:204`; auth/config/db/seed/telemetry tests | PASS: real signed role/session verification and scoped storage/local spans read back; entire prior suite passes. Source resolver metadata and native bridge compatibility tests use doubles; native bridge is unavailable, not verified. |

### Fresh deterministic and real local readbacks

Executed temporary `uv run --no-sync python -` probes against actual modules/fixtures; no application files created. Independently recomputed required recoveries with Fraction and checked that recovery meets the target and one fewer class fails:

| Held / attended / target | Expected recovery | Actual recovery | Minimality |
| --- | ---: | ---: | --- |
| 40 / 29 / 75% | 4 | 4 | 33/44 = 75%; 32/43 < 75% |
| 1 / 0 / 99.9% | 999 | 999 | 999/1000 = 99.9%; 998/999 < 99.9% |

All 21 golden full result records matched the unchanged fixture (16 base, 5 scenario); the focused test also checks their expectations against an independent integer inequality/Decimal display oracle. A supplemental harness initially used nonexistent key `scenarios`; corrected to actual `scenario_cases` and reran successfully. This was a disposable harness error, not an application defect or skipped gate.

Real Argon2id/PyJWT/SQLite probe: generated credentials in memory; issued and verified student, CR and faculty tokens; created a second independent student; seeded 5 events then 0 on rerun and 3 owner-only personal courses. Other student and faculty attendance lists were empty. Faculty-only event was visible to faculty (6 events) and excluded for student (5). Student token revocation was enforced by verification. No crypto/session check mocked.

Window 2030-01-07 through exclusive 2030-01-10 yielded 4 authorized occurrences, class_overlap and exam_lab. Exported **1200 bytes**, independently parsed **4 VEVENTs**; every UID/start/end equalled the originating occurrence (UTC for timed, DATE for all-day). Maximum physical line was **75 octets**. Empty export independently parsed one VFREEBUSY. Attendance rows were equal before/after scheduling/export.

Separate explicit IST probe: 09:00–10:00 and 10:00–11:00 produced **0 conflicts**; one all-day holiday [Jan7,Jan8) plus an exam produced **2 retained occurrences, 1 holiday_overlap, blocking**, and unchanged event inputs. Full calendar tests also parse exclusive all-day dates and injection payloads.

Disposable file-backed DB readback: user_version=1, journal_mode=wal, foreign_keys=1, busy_timeout=5000, synchronous=1 (NORMAL), integrity_check=ok; temporary FTS5 match count=1. One real local span retained input_tokens=2; active context cleared after exit; bridge_available=False and one safe bridge_unavailable diagnostic. Native TraceGuard capture/readback **UNVERIFIED/unavailable**. Secret-canary and concurrent-root tests pass. Probe TemporaryDirectory removed successfully; operator database untouched.

No demonstrated prerequisite defect required source/test/dependency repair. No formulas or expectations changed.

### Provider documentation research — 2026-12-06

Documentation-only HTTPS reads; **no authenticated model listing, generation, embedding, Azure query/index write, account creation, billing action or provider credential access**. Documentation is evidence of published behavior, not account access. **API model listings do not prove free eligibility.** No account quota/model is declared verified; disabled defaults remain appropriate.

| Provider / current published observation | Source and implementation consequence |
| --- | --- |
| FastEmbed tutorial still documents BAAI/bge-small-en-v1.5 and 384 dimensions; normal construction triggers a model download. | [C5 getting started](https://qdrant.github.io/fastembed/Getting%20Started/). Explicit prepare-only networking; lazy runtime loading must enforce cache-only mode. |
| Upstream TextEmbedding accepts cache_dir and local_files_only (default False); default cache is temporary. | [Current upstream constructor](https://raw.githubusercontent.com/qdrant/fastembed/main/fastembed/text/text_embedding.py). Pin a release and verify its API before implementation; upstream main is not an installed-version guarantee. |
| Azure limits page now uses Foundry IQ (Azure AI Search) branding. Published Free limits include one service/subscription, 50MB storage, 3 indexes and 4096 dimensions/vector field; service creation/region affects other limits. | [C5 limits](https://learn.microsoft.com/en-us/azure/search/search-limits-quotas-capacity). Probe actual F0 capacity/capabilities later; never upgrade. Published limits are not proof this account has a service. |
| Semantic ranker docs now describe a default free allowance on all tiers, billing error after exhaustion, and separate semantic/agentic billing controls from data API 2026-04-01. | [C5 semantic billing](https://learn.microsoft.com/en-us/azure/search/semantic-how-to-enable-disable). Keep semantic OFF by default; never consent to standard billing; retain once-only nonsemantic retry and local fallback. No numeric semantic allowance guessed. |
| Azure Python SDK documentation currently describes azure-search-documents 12.1.0 targeting GA API 2026-10-01. | [Python SDK](https://learn.microsoft.com/en-us/python/api/overview/azure/search-documents-readme?view=azure-python). Recheck/pin actual release and async filtering/vector APIs in Prompt2.2; do not assume old 11.x request shapes or silently select preview features. |
| Gemini model discovery redirects to AI Studio docs; metadata describes supported methods and limits, not price. Free pricing is limited to certain models. | [C5 discovery](https://ai.google.dev/api/models), [pricing](https://ai.google.dev/gemini-api/docs/pricing). Keep Gemini model IDs blank until capability AND account free eligibility are verified independently. |
| Current google-genai documentation retains explicit Client/async APIs and HttpOptions timeout/retry_options with HttpRetryOptions.attempts. | [SDK reference](https://googleapis.github.io/python-genai/). Verify exact retry semantics against the release pinned later; enforce one request/8-second budget and 18-second total independently. No SDK installed here. |
| Requested llama-3.3-70b-versatile is now marked Enterprise / Contact Sales on the model page; absent from the retrieved free-limit table. | [C5 models](https://console.groq.com/docs/models), [rate limits](https://console.groq.com/docs/rate-limits). **Free fallback eligibility unverified; do not enable it or substitute another model.** Future capability failure must use the local extractive route. |
| Groq Python SDK documents 2 automatic retries and a 1-minute default timeout. | [SDK retries/timeouts](https://github.com/groq/groq-python#retries). Later adapter must explicitly disable retries and bound timeout. Account-specific limits require separate evidence. |

These observations amend readiness assumptions, not pinned application contracts: no protocol, model ID, defaults, dependency or prompts were changed. One guessed secondary FastEmbed supported-model URL and a Google SDK deep link were inaccessible; primary C5 pages and current upstream source were readable. No SDK compatibility is claimed from documentation alone.

### Local embedding preparation prerequisites

Actual inspection: `fastembed` import spec absent; Settings default model `BAAI/bge-small-en-v1.5`, MODEL_CACHE_DIR `./var/models`; project cache does not exist, nor does the default temp `fastembed_cache`. Other user-wide caches were not scanned; no usable cache is claimed. No weights downloaded, no real embedding smoke test executed in this kickoff.

Before enabling semantic local retrieval in its owning prompts:

1. Add/pin FastEmbed and compatible CPU ONNX Runtime dependencies using uv; confirm Python3.12/macOS arm64 wheels, imports and CPU inference. Current frozen environment intentionally contains neither.
2. Implement explicit `models prepare-local` with a persistent, writable MODEL_CACHE_DIR (absolute /data path in production), bounded network setup and recorded model revision/artifact hashes. Never rely on the temporary default cache.
3. Permit setup-time HTTPS to the pinned registry/model artifact hosts. Current [ONNX registry](https://raw.githubusercontent.com/qdrant/fastembed/main/fastembed/text/onnx_embedding.py) maps BGE-small-v1.5 CPU weights to `Qdrant/bge-small-en-v1.5-onnx-Q`, `model_optimized.onnx`, advertised size0.067GB; actual tokenizer/config/weights size, revision, licenses and SHA256 must be verified for the pinned release. Allow disk space for dependencies, complete snapshot and download staging; do not treat advertised weight size as total disk usage. Hugging Face redirects/CDN/Xet hosts depend on the actual snapshot. No credentials normally needed for public weights; do not print tokens.
4. Store full tokenizer/config/ONNX artifacts, checksum every required artifact, fingerprint model/revision/dimension/preprocessing, and test corrupt/incomplete cache errors. No random/fixed-vector production substitute or vector padding/truncation.
5. Runtime must load lazily with explicit cache_dir and local_files_only=True (verified for the selected release), CPU provider and bounded concurrency. HF offline mode may supplement this, never replace a socket-denied real smoke test. Missing cache returns LOCAL_MODEL_UNAVAILABLE with disclosed lexical/extractive degradation.
6. After CLI/real weights exist, run C10 `uv run --no-sync unipulse models prepare-local`, then `uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests/integration/test_local_embeddings.py`; assert real finite nonzero 384-dimensional vectors, reproducibility/fingerprint and query/document behavior offline. CI must restore the exact cache before that gate. These later implementation gates are deferred by Prompt2.1 scope, not silently skipped prerequisite checks or a Phase2 completion claim.

### PASS / FAIL Gate Summary

```text
Phase: 2 — Prompt 2.1 kickoff only
Prerequisite audit: PASS
Requirements: PASS — P1-A/P1-B/P1-C/P1-D/P1-E/P1-F and Phase0 dependencies reverified; P2-A–P2-F implementation pending
Lint / types / unit / integration / security / UI: Ruff + strict mypy PASS; 547 combined tests PASS; real local signed-auth/storage/ICS/telemetry probes PASS; UI NOT APPLICABLE
Required checks not executed: none for Prompt2.1; LOCAL-EMBED belongs to later preparation/implementation
Optional live capabilities: local telemetry VERIFIED; native TraceGuard UNVERIFIED/unavailable; cloud model/account/free eligibility UNVERIFIED, defaults DISABLED
Gaps and completed repairs: no prerequisite defect; no source repairs; local weights/SDKs not prepared; requested Groq free eligibility cannot be assumed
Handoff: docs/PHASE_HANDOFF.md
Gate: PASS — kickoff only
Next: Prompt2.2 only when requested. Stop before implementation; no commit.
```

## Prompt 2.6 — final Phase 2 audit, demonstrated repairs and acceptance

Date: **2026-12-06, Asia/Kolkata**. Scope: prompts.md C0/C3/C5/C6/C8/C10 and P2-A–P2-F, all current rag modules/CLI, their actual tests/fixtures and direct config/auth/repository/telemetry/DB dependencies. Earlier evidence in this file is historical. No API/frontend/transport/deployment code was created. Requirements were not relaxed and no L1 or real-model gate was disabled.

### Independently verified starting state

- main, HEAD/local origin/main **1bad43ccb3a2a70f9356a454a8e9a7cf6b784a73**, divergence0/0, no fetch. Existing implementation is untracked; tracked `git diff` alone is insufficient. Captured SHA256 baseline of60 public files before repairs; private .env/model-cache/operator data excluded from that inventory. Final comparison:17 intended files changed (seven rag owners, six tests, rag_cases.json, three docs), no additions/removals; all43 other public files unchanged. Lock/config/models/manifests/CI/auth/storage/ingest/embedding/CLI owners preserved.
- Before repairs, all ten required commands ran: frozen sync79 packages; Ruff PASS;41 formatted files; strict mypy23 sources; **961 ordinary tests passed18.47s**; **48 named L1 passed,6 deselected0.30s**; **2 real local tests passed2.14s**; offline doctor/schema3/fingerprint PASS; diff check clean; expected untracked status. No required local gate failed or was skipped.
- Runtime re-read: Python3.12.13/macOS arm64, SQLite3.53.1, uv0.12.4, lock82 package records/environment79. Installed FastEmbed0.9.1/ONNX Runtime1.32.0/azure-search-documents12.1.0/google-genai3.7.0/groq1.7.0/Typer0.29.3; Ruff0.17.6/mypy2.4.1/pytest9.2.0. No dependency/lock/model snapshot change in this audit.
- Ancestor-required XERJ lookup attempted with feedback explicitly disabled: `XERJ_DISABLE_FEEDBACK=true xerj search 'authorized search generation citation response cache' --prefix unipulse` exited2, localhost:9200 unavailable. Direct scoped source reads used; no indexing/server startup/source submission.

### Gaps, reproduction and completed plan

Plan executed: add adversarial regressions against actual boundaries → confirm red behavior → repair only demonstrated owning paths → rerun affected tests → strengthen real CLI DB readbacks → run every exact full gate → write this matrix and compact handoff.

| Demonstrated gap | Repair / durable regression |
| --- | --- |
| Leading indentation bypassed bullet rejection; Unicode en/em-dash bullets also passed L1. | `src/unipulse/rag/citations.py:35` checks markers after lstrip, including Unicode list markers. Four added cases in rag_cases.json remain part of the named `test_noUncitedPolicyClaim` CI target. |
| Citation excerpts copied entire chunks, including unfinished tails; a clipped substring could validate as an excerpt. | `src/unipulse/rag/citations.py:51`,`:65`,`:119` chooses only a complete copied bounded sentence (preferring an exactly copied output body), skips incomplete chunk references and rejects fragment-only cited pages with NO_COMPLETE_EXCERPT. Metadata validation requires an actual complete source sentence. Two new citation tests prove tail removal/fragment rejection and multi-chunk page handling. |
| Invalid generated text plus no safe extractive sentence raised503 instead of the C6 exact abstention. | `src/unipulse/rag/service.py:134` distinguishes actual provider failure from discarded invalid generation. Invalid text is discarded and can produce exact uncached abstention; genuine all-provider failure with no safe evidence still503. New RAG regression asserts no unchecked text/citations/cache row. |
| A previously healthy cache hit concealed current lexical degradation after model unavailability. | `src/unipulse/rag/service.py:186` carries current retrieval degradation into the checked output. Existing valid cache row/TTL is not rewritten with degraded output; new RAG regression proves cache_hit plus LOCAL_MODEL_UNAVAILABLE. |
| Azure query could return azure_hybrid after a sync disabled cloud during the outstanding request without changing the local generation. | `src/unipulse/rag/azure_search.py:180` rechecks complete corpus state after the response/canonical ACL lookup. New real-SDK RequestsTransport boundary test flips azure_generation=-1 during the request and proves current local fallback/AZURE_STALE. |
| Local health did not disclose that loaded embeddings differed from the active corpus space. | `src/unipulse/rag/local_search.py:92` compares fingerprint/dimension; lexical availability stays true with explicit EMBEDDING_MISMATCH. New search regression proves that behavior. |

The initial adversarial selection below reproduced **10 failures,208 deselected in0.81s** before source changes. These were new failing acceptance probes, not omissions from the initial passing baseline:

```sh
uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests/test_citations.py tests/test_rag.py tests/test_search.py -k 'indented or dash-bullet or excerpts_are_complete or page_tags_skip or without_safe_excerpt or cache_hit_discloses or inflight_sync or health_discloses'
```

Citation rule version advanced **1→2** (`CITATION_RULE_VERSION` in citations.py; CacheKey default in cache.py). Prompt version1, model manifest1/preprocessingv1 and DB schema3 remain unchanged. Version1 cache keys cannot hit version2 service keys; all restored entries still run the current checker. The pre-existing version-isolation test's literal2 would equal the new default2, so its alternate version now uses `key.citation_version + 1`, retaining both original different-digest/miss assertions. No assertion or requirement was removed/weakened.

Affected command `uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests/test_search.py tests/test_citations.py tests/test_rag.py tests/test_cache.py`: **257 passed4.08s**. Real-model integration passed again after stronger snapshot assertions (**2 passed2.66s**), before the final gates below.

### P2-A–P2-F requirement → implementation → exact command → result → limit

The exact full ordinary command in the final-gates table executes every named ordinary test below; counts are actual collected cases, not extra distinct tests added to973. The explicit integration command is separate and mandatory.

| Requirement | Implementation / durable tests (path:line) | Exact verification command | Actual result / limitation |
| --- | --- | --- | --- |
| **P2-A** scoped local/Azure protocols | `src/unipulse/rag/contracts.py:264`; `src/unipulse/rag/local_search.py:207`,`:240`; `src/unipulse/rag/azure_search.py:66`,`:135`,`:180`; `tests/test_search.py:65`,`:81`,`:98`,`:110`,`:285`,`:305`,`:462`,`:648` | `uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests --ignore=tests/integration` | PASS;104 search cases include all24 role/semester combinations, pre-top-k ACL, known BM25/cosine/RRF/ties, strict OData compilation/preFilter, canonical recheck, zero visibility, timeout/once-only semantic downgrade and partial/in-flight sync fencing. Azure wire uses actual pinned SDK plus HTTP double, not a live F0/index/account test. |
| **P2-B** safe atomic PDF/version indexing | `src/unipulse/rag/ingest.py:168`,`:223`,`:307`,`:436`,`:590`,`:626`; `src/unipulse/rag/embeddings.py:50`; `src/unipulse/db.py:131`; `tests/test_ingest.py:120`,`:181`,`:269`,`:345`,`:463`,`:521`,`:549`,`:625`,`:709`,`:743`,`:902` | `uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests --ignore=tests/integration` | PASS;45 ingest/44 embedding/54 DB cases cover actual PDF subprocess extraction, pages/scan warnings, bounded batches/retries/deadline, failed staging/transaction rollback, idempotency, longer→shorter stale deletion, ACL/cache invalidation, locked read/delete and sync acknowledgements. Generated PDFs are explicitly synthetic/temp-only; remote failures are doubles. |
| **P2-C** real local embeddings, bounded chat/cache | `src/unipulse/rag/embeddings.py:93`,`:122`,`:221`; `src/unipulse/rag/contracts.py:202`,`:243`; `src/unipulse/rag/providers.py:148`,`:183`,`:359`,`:486`; `src/unipulse/rag/cache.py:59`,`:121`,`:244`,`:316`; `tests/test_providers.py:211`,`:237`,`:439`,`:479`; `tests/test_cache.py:293`,`:375`,`:480`,`:509` | `uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests --ignore=tests/integration` **and** `uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests/integration/test_local_embeddings.py` | PASS;44 provider/39 cache cases plus2 real local tests. Actual weights/384-vectors/known semantic ranking/cache-only preparation verified. Typed ChatProvider discovery/checking plus SDK doubles verify one Gemini→Groq transient order,8/18/60 bounds, cancellation/no hidden retries, exact86400 expiry, scoped generation/config/version keys and single-flight races. No live provider failover claim. |
| **P2-D** mandatory sentence-level L1 | `src/unipulse/rag/citations.py:35`,`:51`,`:65`,`:119`,`:167`; `src/unipulse/rag/service.py:134`; `tests/test_citations.py:28`,`:116`; `tests/fixtures/rag_cases.json`; `.github/workflows/ci.yml:43` | `uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests/test_citations.py -k noUncitedPolicyClaim` | PASS;52 named candidate cases,8 other citation tests deselected here and run in full suite. Reject uncited policy/numbers/dates, trailing-only multi-sentence tags, inline/fake/foreign/page-zero tags, fenced citations, partial abstention, Unicode controls/bullets. Exact abstention/multi-citation/decimals/dates/Dr./e.g./Unicode punctuation valid. Deliberately wrong-but-cited generation documents that L1 is not entailment/truth. |
| **P2-E** real CLI/offline round trip and security | `src/unipulse/cli.py:118`,`:138`,`:153`,`:355`,`:445`,`:473`,`:518`; `src/unipulse/rag/service.py:79`,`:85`,`:93`; `tests/test_cli.py:83`,`:101`,`:165`,`:190`,`:302`; `tests/test_rag.py:159`,`:227`,`:293`,`:485`; `tests/integration/test_local_embeddings.py:59` | `uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests/integration/test_local_embeddings.py` **and** full ordinary command above | PASS;32 CLI/54 RAG/2 real integrations. All help paths, private0600 no-clobber token files, hidden staff passcode, signed JWT/server session, revocation/expiry, no role option, operator-only local ingest, real cache/replacement/delete snapshots, cross-role/cohort provider-payload and leak probes. No API/frontend/channel implemented. |
| **P2-F** honest capability evidence/handoff | `data/models.lock.json:1`; `src/unipulse/config.py:111`; `src/unipulse/cli.py:230`,`:259`,`:422`; `.github/workflows/ci.yml:1`; current provider section below; `docs/PHASE_HANDOFF.md:1` | `uv run --no-sync unipulse doctor`; exact final command set below; public documentation and pinned Action metadata inspection | PASS for local readiness/evidence. Cloud generation/search/free account eligibility and native TraceGuard/remote CI remain UNVERIFIED; flags/credentials disabled/absent. All required local commands completed; handoff<=120 lines points to fresh Prompt3.1. |

### Actual ranking, injection, scope and retry evidence

- Local known ranking: lexical alpha favors A, query-vector cosine favors B; merged A score is `1/61 + 1/62`, B is `1/61`; exact fused ties sort by chunk ID. Hidden40-row vector/FTS candidates include deliberately invalid payloads and are never deserialized/scored for a student, proving pre-branch ACL rather than postfilter-only top-k. Faculty is not an implicit super-role; all role/cohort combinations remain exact predicates.
- SQL/FTS query strings include quote/operator/DDL-like text (`alpha'); DROP TABLE documents;--`), NEAR/star/OR and OData-like role fragments. They are tokenized/quoted/bound as data. Azure predicates accept only strict Literal scope/positive generation/hex fingerprint; malformed roles/cohorts/identities fail before requests. Hidden/stale/mismatched remote rows are never used as source text.
- Provider request tests use the actual Groq SDK with MockTransport, all three roles and both hidden-role/other-cohort canaries. Only authorized evidence/question and fixed untrusted-evidence system instructions enter the payload; no tools/function executor/arbitrary fetch capability. PDF prompt instructions remain inert; canaries, raw errors, credentials and PDF/question text are absent from persisted spans/logging. JWT role/owner/cohort and expired/revoked session checks are exercised by real signed-auth/storage tests.
- Exact additional adversarial command:

```sh
uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests/test_search.py tests/test_rag.py tests/test_citations.py tests/test_cache.py -k 'query_is_data or hostile or injection or actual_sdk_wire or cache_payload_tampering or noUncitedPolicyClaim or inflight_sync or generation_or_acl_race'
```

Result: **72 passed,185 deselected in1.53s**. This subset is included in973; deselections are explicit, not skipped required gates.

- Batching uses67 injected document strings as32/32/3. With0/1/2 transient failures, calls are `[32,32,3]` / `[32,32,32,3]` / `[32,32,32,32,3]`, sleeps[]/[0.55]/[0.55,1.05] under injected time/jitter0.5. Exhaustion is exactly3 attempts/1.5seconds deterministic backoff; permanent error1 attempt; expired deadline cannot publish. No unbounded per-chunk calls.
- PDF limits20MiB/300 physical pages/5000 chunks;1200 chars/150 overlap within page;60-second staging/publication deadline; worker10-second wall/10–11s CPU,32MiB output,8MiB decoding buffers/32MiB decoding work/text6m. SCANNED_PAGE:p.N retains physical numbering, mixed pages warn, wholly scanned OCR_REQUIRED; empty EMPTY_DOCUMENT; invalid/encrypted/oversized/path/symlink/hardlink/FIFO/expansion attacks rejected without replacing active content. No OCR billing/network or URL source fetch.
- Local canonical commit precedes cloud sync; old doc chunks/FTS are deleted by doc_id transactionally, generations/cache update together, rollback retains old version. Managed hash PDFs remain0600 and reference-counted/locked against read/delete races. Azure delete/upload batch acknowledgements and unchanged generation are required before queryable; failures/partial sync keep local active/cloud disabled. New response-time fence covers sync started while a query is outstanding.

### Actual model and full CLI storage readbacks

Model snapshot remains **BAAI/bge-small-en-v1.5**, Qdrant/bge-small-en-v1.5-onnx-Q revision **aa8f8b060edb00e03bfdd08813a2949946c8ba55**, MIT, six files totaling **67,180,063 bytes**,384-dimensional CPU. data/models.lock.json retains each exact SHA256/size; ONNX SHA256 **51f1bd0addd6e859e42c2c8021a5e5461385bb676a649f4b269aa445449f2431**. Manifest1, preprocessing passage_embed/query_embed:v1, fingerprint includes FastEmbed0.9.1/ONNX Runtime1.32.0. Actual fingerprint:

`c496b8969915c68d5a11c1baac1f0e9fb894878ccd4963d30d6e9b6b199228aa`

Every fresh LocalEmbeddings load checks the cached manifest/artifact hashes before real CPU inference. Distinct finite/nonzero384 query/passage vectors and the expected semantic ranking/repeatability pass with sockets denied. Production has no fixed-vector substitute, padding/truncation or implicit model download. `models prepare-local` is the sole explicit public download setup; repeat preparation uses existing checksummed files and succeeds under socket denial. Initial setup still needs outbound HF/CDN access, writable snapshot/staging disk space and CPU/RAM. Missing weights fail the required test, never skip.

Real integration executes installed CLI callbacks **in the same pytest-socket-denied process**, actual signed student issuance and the real pypdf subprocess/ONNX encoder, with all credentials/temp documents/DB/token files owned by the test. Not an application-route stub or fixed-vector/no-op ingest test. The following expected **and actual asserted** snapshots use tuple `(generation, documents, chunks, FTS rows, cache rows)`:

| Step | Expected / actual snapshot | Additional actual observation |
| --- | --- | --- |
| init→explicit demo seed |(0,0,0,0,0)|(5 synthetic events inserted; never official data)|
| two-page synthetic PDF ingest |(1,1,2,2,0)|Document version1, physical cover page1 and policy text page2|
| verified student ask |(1,1,2,2,1)|Extractive synthetic75% text; citations page2; actual real384 vectors|
| same ask |(1,1,2,2,1)|cache_hit=true; original created/expires timestamps unchanged|
| replace with shorter one-page PDF |(2,1,1,1,0)|Version2, cache atomically cleared; old75% FTS text absent|
| changed ask |(2,1,1,1,1)|New synthetic80%/page1, cache_hit=false; stored fingerprint equals real loaded fingerprint; citation_version2|
| delete-doc |(3,0,0,0,0)|Managed PDF removed; authorized ask now exact abstention/no citations/no cache row|

DB **user_version3**,14 tables including FTS virtual/shadows. Migration tests execute0/1/2→3 preservation, idempotency and failed migration rollback; future4/negative leave existing data untouched. No new schema migration was needed for citation rule2. Prompt version1 and model/embedding identity remain unchanged. Existing cache guarantees86400 exact boundary, no TTL refresh, complete subject/role/cohort/gen/embedding/config/model/rule key, canonical current authorization, bounded64 keys/callers/20s producer/10000 rows/cleanup1..1000 and cancellation/race behavior pass39 cache cases. Actual provider/model labels remain independent of requested aliases.

### Current provider research, policy and CI boundary

Research date **2026-12-06 (Asia/Kolkata)**; public HTTPS documentation/GitHub metadata only, no authenticated provider data-plane or billable inference call. Safe configuration probe printed booleans only: local/extractive, allow_remote_ai=false, free_tier_confirmed=false, blank Gemini generation model, no Azure/Gemini/Groq key present. Official manifest count0. No provider is described as live-verified.

| Current published evidence | Consequence / limitation |
| --- | --- |
| [Google models](https://ai.google.dev/api/models) redirects to AI Studio; metadata covers versions, methods and token sizes. [Pricing](https://ai.google.dev/gemini-api/docs/pricing) limits free access to selected models. | Discovery is **not free eligibility proof**. Gemini IDs stay blank; require current independent model/operation/account/billing-disabled evidence plus C2 flags before calls. |
| [Groq models](https://console.groq.com/docs/models) currently labels requested llama-3.3-70b-versatile Enterprise/Contact Sales. | No account-specific free access verified, no replacement/paid model selected. Local cited extraction is the supported route. |
| [Azure limits](https://learn.microsoft.com/en-us/azure/search/search-limits-quotas-capacity), [semantic billing](https://learn.microsoft.com/en-us/azure/search/semantic-how-to-enable-disable) describe tier/service-dependent limits and billing errors after the free allowance. | Semantic remains off by default; only known quota/not-enabled codes retry once without semantic options; other failures use current local. No SKU upgrade/standard-billing consent; F0/index/schema/region/account capability UNVERIFIED. |
| [Google SDK](https://googleapis.github.io/python-genai/) and [Groq SDK retries](https://github.com/groq/groq-python#retries) | Actual locked SDK HTTP tests, not docs alone, verify Google attempts1/Groq max_retries0/native async timeouts. One Gemini then one Groq only429/503/timeout;401/403/model errors stop. Circuit60s, attempt8s,total18s. Live failover remains UNVERIFIED. |

.github/workflows/ci.yml remains intact: pull_request/main push, read-only contents, no privileged trigger/provider keys, frozen dependencies/strict Python/full ordinary suite/named L1 gate; explicit preparation setup followed by mandatory socket-denied real integration. Model/dependency setup may use network; required test processes do not make unconditional live provider requests. The local integration's repeat prepare also proves its cache-hit path performs no networking. No skip masks missing weights.

Re-fetched exact commit metadata and pinned action.yml from public GitHub during this audit: checkout **3d3c42e5aac5ba805825da76410c181273ba90b1** and setup-uv **36300bab3f61b84e19f32b6bd26b7897f3c7e951**, both exist and specify Node24. Workflow YAML/permissions/pin/required-command assertions pass. **Remote Actions run UNVERIFIED**; no stage/commit/push happened.

### Final clean closure — typed capability contract

A final C5 contract check found that actual adapters exposed listing/checking, but ChatProvider declared only generation. A temporary typed consumer calling list_models/check_capability failed strict mypy with four errors (two missing attributes and consequent no-any-return errors). This was a demonstrated public-contract gap, separate from the earlier ten behavioral regressions.

Moved provider-neutral Operation and ModelCapability to **src/unipulse/rag/contracts.py:199/:202** and declared async **ChatProvider.list_models()->tuple[ModelCapability,...]** and **check_capability()->ModelCapability** at **:243**. providers.py explicitly re-exports the old names for compatibility; request payloads, capability/free-eligibility enforcement, budgets and model identities are unchanged. Shared callers no longer need SDK-owning types to express discovery/checking.

Added two real-SDK HTTP-double cases in **tests/test_providers.py:672**, one per adapter, consuming the ChatProvider interface and asserting exact metadata request counts. Targeted command `uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests/test_providers.py`: **44 passed1.42s**. The same temporary typed consumer now passes strict mypy (one source file, exit0); temporary files removed automatically. Full required gates were rerun after the fix, with the final **973 /52 /2** results below. No required local Phase2 gap remains; no commit was requested under prompts.md operator rule4, and no push/next phase was attempted.

### Exact final gates

All commands below executed after repairs; all exit0. No required command omitted. Tests were not skipped; named/subset deselections are explicitly counted.

| Exact command | Exit | Actual result |
| --- | --- | --- |
| `uv sync --frozen --group dev` |0|Checked79 packages15ms; existing82-record lock unchanged|
| `uv run --no-sync ruff check src tests` |0|All checks passed!|
| `uv run --no-sync ruff format --check src tests` |0|41 files already formatted|
| `uv run --no-sync mypy --strict src` |0|23 source files clean|
| `uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests --ignore=tests/integration` |0|**973 passed19.44s**, no skips/deselections/warnings/failures|
| `uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests/test_citations.py -k noUncitedPolicyClaim` |0|**52 passed,8 deselected0.37s**|
| `uv run --no-sync pytest --disable-socket --allow-unix-socket -q tests/integration/test_local_embeddings.py` |0|**2 passed2.41s**, no skips/deselections, real weights and full state-mutating CLI|
| `uv run --no-sync unipulse doctor` |0|Schema3/real model fingerprint ready; offline/extractive available; remote unverified|
| `git diff --check` |0|No output; repeated after evidence/handoff edits, direct untracked whitespace checks supplement|
| `git status --short` |0|Existing untracked .env.example/.github/.gitignore/.python-version/data/docs/prompts.md/pyproject.toml/src/tests/uv.lock; no staged/tracked edits|

Collected ordinary counts: attendance130/auth77/cache39/calendar43/citations60/CLI32/config100/DB54/embeddings44/ingest45/providers44/RAG54/schedule82/search104/seed10/telemetry55 =973. The separate2 integration tests are real local evidence; provider HTTP doubles are included in ordinary counts. A shared green unit run does not establish cloud deployment or real provider availability.

### Remaining limits and strict gate

No unresolved required local Phase2 gap. Optional Azure/Gemini/Groq account/free eligibility and native TraceGuard remain UNVERIFIED/DISABLED; no paid use. Local spans/W3C forwarding and sanitized counts are verified, bridge compatibility doubles are not a native bridge integration. Linux worker1GiB address cap is implemented but not executed on this macOS machine; macOS hard address-space cap is not claimed. SQLite/managed file publication is not a power-loss co-commit/orphan-GC guarantee. No API/REST/MCP/Telegram/UI/public hosting/browser/production claim; those phases retain their own gates. L1 membership never establishes truth or institutional policy. Initial model setup depends on public artifact availability; runtime verified offline.

```text
PASS / FAIL Gate Summary
Phase: 2 — Prompt2.6 final audit
Prerequisite audit: PASS — fresh961 ordinary/48 named L1/2 real local tests before repairs
Requirements: PASS — P2-A/P2-B/P2-C/P2-D/P2-E/P2-F; path/command/result/limit matrix above
Lint / types / unit / integration / security / UI: Ruff/format/mypy PASS;973 ordinary tests PASS;52 named L1 PASS (8 other citation tests deselected here, run in full suite);2 real local integrations PASS;72 adversarial subset PASS; UI NOT APPLICABLE
Required checks not executed: none
Optional live capabilities: Azure/Gemini/Groq/free eligibility/native TraceGuard/remote CI UNVERIFIED; remote defaults DISABLED; real local weights/storage/CLI/telemetry VERIFIED
Gaps and completed repairs: indented/Unicode bullets, complete source excerpts, invalid-generation abstention, cached degradation visibility, Azure in-flight sync fence, local fingerprint health; citation rule2, stronger real DB snapshots and complete typed ChatProvider capability API
Handoff: docs/PHASE_HANDOFF.md
Gate: PASS — local Phase2 completion, no production/cloud claim
Next: fresh Phase3 chat, Prompt3.1 only. Stop; no API/frontend, commit/push/deployment.
```
