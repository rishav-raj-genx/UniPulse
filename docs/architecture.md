# Architecture

UniPulse has one Python 3.12 API process/worker and one independently built React SPA. SQLite is authoritative for sessions, owner attendance, scoped events/documents/chunks/FTS, response cache, rate state, Telegram delivery state and local W3C spans. No Redis, hosted vector database, separate background service or sibling package is required. The ordinary path is local/extractive; optional cloud generation/search remain off unless independently qualified.

```mermaid
flowchart LR
  UI[React SPA: dev server or separate static CDN] -->|Exact API origin; bearer header| Edge[Caddy: sole packaged ingress]
  Edge -->|Exact trusted peer| API[One FastAPI process]
  Native[Native REST or MCP client] --> Edge
  Telegram[Optional Telegram webhook] --> Edge
  CLI[Trusted local operator CLI] --> Services[Shared domain and answer services]
  API --> Services
  API --> Dispatcher[Bounded in-process Telegram task]
  Services --> DB[(Persistent SQLite WAL)]
  Services --> Files[Private PDFs and verified CPU model cache]
  Dispatcher --> DB
  Services -. explicit policy and free evidence .-> Providers[Optional Azure / Gemini / Groq]
```

The diagram describes the packaged topology; development serves API127.0.0.1:8000 directly and UIlocalhost:5173. Production uses a separately qualified CDN and existing persistent Docker/Caddy host. Neither is publicly deployed/verified here. Local Caddy serves built assets on127.0.0.1:8080, without public ACME. Only Caddy publishes a port; API trusts its exact configured private/32 peer. Public80/443/DNS/ACME and durable certificate state are separate prerequisites. See [deployment](deployment.md).

## Request and data boundaries

`create_app` owns lifespan/readiness and bounded shutdown. `ApiServices` constructs DB/repositories, bounded blocking runners, real local embeddings, shared answer/cache services, limiter and telemetry. REST, both MCP profiles and Telegram use those same services; MCP does not call REST through a loopback proxy. CLI ingestion is an explicitly trusted operator boundary, never a public upload endpoint. Sources: [application](../src/unipulse/api/app.py), [services](../src/unipulse/api/dependencies.py#L65), [CLI](../src/unipulse/cli.py).

Middleware validates body framing/size, Host, exact Origin/CORS, forwarding trust and atomic rate budgets before protected work. JWT claims require signature/issuer/audience/time/UUID validation **and an active SQLite session**; only verified Principals reach repositories. Roles have explicit cohort/document predicates rather than a hierarchy. Students, CRs and faculty read only their own attendance. Staff may mutate permitted cohort events; only faculty may select an event audience. [Authorization contracts](contracts.md#identity-and-authorization).

Database schema 6 uses file-backed WAL, foreign keys, busy_timeout5000ms and synchronousNORMAL. Short transactions serialize writes; no embedding/network call holds a transaction. Migrations0–5→6 are transactional; unknown future schemas fail without repair. Every connection has explicit ownership/closure. Persistent/data contains the DB, referenced content-addressed PDFs and model cache; Caddy keeps separate ACME/config state. One worker/replica/local persistent filesystem is supported, not shared-volume replicas/NFS/ephemeral functions. [Database](../src/unipulse/db.py#L337), [backup/restore](operations.md#backup-restore-and-disaster-recovery).

## Retrieval and answer flow

1. Revalidate the subject/role/cohort and active corpus generation. Apply authorization before both FTS5 BM25 and local-vector candidate selection.
2. Load only checksum-verified, pinned BGE-small384-D CPU weights. Merge stable candidates with cosine/FTS scores using RRF60, deduplicate, and return up to8 from top30/channel. Missing weights are an explicit unavailable/degraded capability, never a fabricated embedding or implicit download.
3. Optional Azure results are rechecked against current canonical IDs/version/fingerprint/generation; returned text comes from SQLite. Canonical ingest commits first, bumps generation and invalidates cache. Failed/partial cloud sync disables cloud reads and retains local search.
4. A validated cache is subject/role/cohort/generation/model/config/prompt/citation-version scoped, expires after86400seconds and rechecks authorization/version. A hit is not fresh institutional verification.
5. Extractive mode copies bounded complete authorized sentences. Optional verified/free generation is bounded to Gemini once then Groq once for transient failures; generated failures fall back to cited extraction or explicit unavailability.
6. `noUncitedPolicyClaim` checks each sentence's exact authorized citation suffix before return/cache. This enforces coverage and evidence membership, **not semantic entailment or institutional truth**. Empty evidence returns exactly `Not specified in indexed circulars.` [Answer service](../src/unipulse/rag/service.py), [citation grammar](contracts.md#citation-and-cache-contract).

## Files, channels and privacy

PDF intake rejects unsafe paths, encryption, oversize/page/chunk limits and wholly image-only scans. Physical page numbers retain covers; mixed scans warn, with no implicit/paid OCR. Store path bindings/locks are local metadata and are regenerated after a verified portable restore. Manifests select provenance/ACLs, but marking a source official does not authenticate its publisher. [Document operations](operations.md#documents-and-models).

The browser keeps bearer tokens in sessionStorage only, uses receiver-bound native fetch and aborts/clears private state on role/session changes. It saves attendance explicitly with optimistic versions; sliders are hypothetical. Chat and source drawer are separate lazy chunks; source/PDF requests recheck authorization/version. PDF bytes become short-lived Blob URLs with physical-page targets and are revoked on close/auth changes. Text is rendered as text, not provider HTML. No provider key enters the SPA; only validated VITE_API_BASE_URL is public. [Browser contract](contracts.md#audited-phase-4-browser-boundary--prompt-46).

Telegram, when explicitly enabled, verifies its secret before JSON/queue work and derives an opaque student-only identity for private text chats. SQLite inbox/outbox/deduplication/leases survive restart; the in-process dispatcher drains on shutdown. Ambiguous remote sends permit duplicates: at-least-once, not remote exactly-once. No bot/channel live proof exists here.

Local SQLite spans preserve W3C trace/parent IDs across HTTP/MCP/provider boundaries without prompt/PDF/token payloads. A compatible optional TraceGuard bridge is discovered lazily from trusted installed metadata/signatures; a sibling directory alone is not an SDK. Unavailable/incompatible bridges disclose local fallback, and telemetry storage failures do not replace business results. Native bridge readback remains unverified. [Telemetry source](../src/unipulse/telemetry.py), [operations](operations.md#telemetry-and-privacy).

## Versions and proof

Current schema 6; calculator 1; citation rule 2; REST v1; MCP 2025-11-25 and2026-07-28. Model revision/license/checksums are authoritative in [models.lock.json](../data/models.lock.json); weights are explicitly prepared outside images. Exact dependencies are in [uv.lock](../uv.lock) and [pnpm-lock.yaml](../web/pnpm-lock.yaml); runtime image digests and CI action pins are in [deployment](deployment.md) and workflow source.

Local API/browser/restore evidence is distinct from simulated provider HTTP transports, live capabilities and hosted proof. Historical tests/screenshots are dated and linked in [phase evidence](evidence/phase-5.md); they are not uptime, accessibility-certification or institutional-policy guarantees. The final local release audit is recorded in phase-5 evidence; public launch remains blocked by the explicit external prerequisites.
