# UniPulse

**Role-gated campus academic copilot with deterministic attendance math, timetable clash detection, citation-verified hybrid RAG, an MCP HTTP gateway, and W3C distributed tracing—engineered to run at $0/month.**

![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.115+-009688?logo=fastapi&logoColor=white)
![React + TypeScript](https://img.shields.io/badge/React_19-TypeScript-61DAFB?logo=react&logoColor=black)
![Tailwind CSS v4](https://img.shields.io/badge/Tailwind-v4-06B6D4?logo=tailwindcss&logoColor=white)
![MCP](https://img.shields.io/badge/MCP-Streamable_HTTP-111827)
![CI](https://img.shields.io/badge/CI-Ruff_%2B_Pytest_Level_1_Gate-22C55E?logo=githubactions&logoColor=white)

> Built for **AKTU / MSOT-HIET (B.Tech CSE – AI & ML)** students, class representatives, and faculty, and wired directly into **[TraceGuard](../traceguard)** for end-to-end LLM span tracing and evaluation.

---

## Why UniPulse Exists

Generic campus chatbots fail in three predictable ways: they let LLMs guess attendance math, they leak restricted faculty circulars across student sessions, and they hallucinate exam dates when notices change.

UniPulse enforces a strict separation of responsibilities:

1. **Deterministic Python handles all math and schedules** — AKTU 75% attendance margins, safe bunk budgets, consecutive recovery classes, exam/holiday overlaps, and `.ics` calendar exports never touch an LLM.
2. **Access control happens inside the search engine, not the prompt** — Server-signed JWT roles (`student`, `cr`, `faculty`) compile into strict allowlisted search filters before a single document chunk enters context.
3. **Zero uncited policy claims** — Every substantive date, credit weight, or attendance rule must carry a verified inline `[DOC_ID:p.X]` citation mapped to an actual retrieved PDF page, enforced in CI by a deterministic Level 1 `pytest` gate.

---

## System Architecture

```mermaid
flowchart TD
    subgraph Clients["Client Channels"]
        Web["React + Tailwind v4 Web Dashboard<br/>(Edge CDN + Client-Side Simulator)"]
        TG["Telegram Bot<br/>(/ask & /attendance Webhook)"]
        MCPClient["External MCP Clients<br/>(IDE / Agent Tool Calls)"]
    end

    subgraph Edge["Edge & Security Layer"]
        Caddy["Caddy Reverse Proxy<br/>(Auto-HTTPS, HSTS, CSP)"]
        Auth["FastAPI Middleware<br/>(HMAC-SHA256 JWT RBAC + Rate Limiter)"]
    end

    subgraph Core["UniPulse Application Core"]
        Planner["Deterministic Planner Engine<br/>(AKTU 75% Math, Clash Detector, .ics Export)"]
        RAG["Role-Gated Hybrid RAG Engine<br/>(Cache -> Search -> Failover LLM -> Citation Gate)"]
        MCP["MCP HTTP Gateway (/mcp)<br/>(Streamable HTTP + Stateless Header Routing)"]
    end

    subgraph Data["Storage, Search & Inference ($0/mo)"]
        SQLite[("SQLite WAL<br/>Attendance, Events, 24h TTL Cache")]
        Search[("SearchProvider Abstraction<br/>Azure AI Search F0 / SQLite FTS5+Vector")]
        LLM["LLM Router<br/>Google AI Studio (Primary) -> Groq (Failover)"]
        TGDB[("TraceGuard Telemetry<br/>W3C traceparent Spans + Optional Datadog")]
    end

    Web --> Caddy
    TG -->|"X-Telegram-Bot-Api-Secret-Token"| Caddy
    MCPClient -->|"POST /mcp + traceparent"| Caddy
    Caddy --> Auth

    Auth --> Planner
    Auth --> RAG
    Auth --> MCP
    MCP --> Planner
    MCP --> RAG

    Planner <--> SQLite
    RAG <--> SQLite
    RAG <--> Search
    RAG --> LLM
    RAG -.->|"W3C Span Export"| TGDB
    MCP -.->|"W3C Span Export"| TGDB
```

---

## Stepwise Processing Flows

### 1. Role-Gated Cited RAG & LLM Failover Flow

Every campus policy query follows an audited, deterministic pipeline from authentication to verified response:

```mermaid
flowchart LR
    S1["1. Verify JWT & Role<br/>(student / cr / faculty)<br/>+ Rate Limit Check"]
    S2{"2. SQLite 24h<br/>TTL Cache Hit?"}
    S3["3. Role-Filtered Hybrid Search<br/>BM25 + Dense Vector + Semantic<br/>(Strict Role/Sem/Branch Filter)"]
    S4{"4. Chunks Found?"}
    S5["Safe Abstention<br/>(No indexed circular found)"]
    S6["5. Grounded Synthesis<br/>Gemini Primary (temp=0.0)<br/>Auto-Failover -> Groq on 429/503"]
    S7{"6. Sentence-Level<br/>Citation Gate<br/>Valid [DOC_ID:p.X]?"}
    S8["Return Cited Answer<br/>+ PDF Drawer Snippets<br/>+ Cache Write"]
    S9["Flag/Block Uncited Claim<br/>+ Log Eval Failure"]
    S10[("Export W3C Spans<br/>to TraceGuard")]

    S1 --> S2
    S2 -- Yes --> S8
    S2 -- No --> S3
    S3 --> S4
    S4 -- No --> S5
    S4 -- Yes --> S6
    S6 --> S7
    S7 -- Pass --> S8
    S7 -- Fail --> S9
    S8 -.-> S10
    S9 -.-> S10
    S5 -.-> S10
```

### 2. PDF Ingestion & Index Hygiene Flow

```mermaid
flowchart LR
    I1["Official AKTU / College PDF<br/>(CLI: unipulse ingest-pdf)"]
    I2["PyMuPDF Page Extraction<br/>(Detects & Warns on<br/>Image-Only Scanned PDFs)"]
    I3["Page-Aware Overlapping<br/>900-Char Chunking<br/>(Preserves Exact Page #)"]
    I4["Batched Embeddings<br/>with Exponential Backoff"]
    I5["Atomic Replace:<br/>Delete Stale doc_id Chunks<br/>& Upload Fresh Batch"]
    I6["Invalidate SQLite<br/>24h Response Cache"]

    I1 --> I2 --> I3 --> I4 --> I5 --> I6
```

### 3. Deterministic Attendance & Clash Detection Flow

```mermaid
flowchart LR
    A1["Subject Inputs<br/>(Held, Attended, Remaining,<br/>Target = 75.0%)"]
    A2["Pydantic Guard<br/>attended <= held<br/>1.0 <= target <= 99.9"]
    A3["Exact Margin Formulas<br/>Safe Bunks & Consecutive<br/>Recovery Classes"]
    A4["Verdict Classification<br/>SAFE / BORDERLINE / SHORTAGE<br/>+ [AKTU_ORDINANCE_3.1:p.1]"]

    E1["Academic Calendar Events<br/>(IST +05:30 ISO-8601)"]
    E2["3-Rule Clash Engine<br/>1. Direct Time Overlap<br/>2. Gazetted Holiday Collision<br/>3. Under-3h Same-Day Crunch"]
    E3["Conflict Alerts<br/>(CRITICAL / WARNING)<br/>+ One-Click .ics Export"]

    A1 --> A2 --> A3 --> A4
    E1 --> E2 --> E3
```

---

## Technical Deep Dive & Engineering Decisions

| Engineering Area | Design Choice | Why This Matters in Production |
| :--- | :--- | :--- |
| **Security & RBAC** | Server-side HMAC-SHA256 JWTs via FastAPI dependencies + strict Pydantic `Literal` allowlists before OData filter construction. | Eliminates client-side role spoofing and OData filter injection. Student sessions cannot query `faculty`-only chunks even if they craft raw API or `/mcp` payloads. |
| **Citation Integrity** | Sentence-level regex and tag-set verification against retrieved `CitedChunk` metadata (`test_no_uncited_policy_claim.py`). | Prevents the classic RAG loophole where a model attaches one valid citation to sentence 1 and hallucinates an unverified exam date in sentence 2. |
| **Dual-Backend Search** | `SearchProvider` protocol supporting **Azure AI Search F0** (BM25 + HNSW vector + semantic ranker) and **SQLite FTS5 + cosine vector**. | Runs cloud-grade hybrid search in production, automatically degrades from semantic reranking to hybrid search if Azure F0's monthly semantic quota is hit, and runs 100% offline in CI or post-student-pack without touching a line of business logic. |
| **LLM Resilience & Cost** | 24-hour SQLite WAL response cache (invalidated on PDF ingest) + Gemini primary with automatic Groq (`llama-3.3-70b-versatile`) failover. | Serves repeated batchmate queries (e.g., sessional dates) in `< 50 ms` at zero token cost, and survives free-tier `429` spikes without user-facing errors. |
| **MCP Gateway (`/mcp`)** | Dual-compatible Streamable HTTP supporting standard MCP handshakes (`initialize`, `tools/list`, `tools/call`) alongside stateless header validation (`Mcp-Method`, `Mcp-Name`, cacheable `ttlMs`). | Works seamlessly with standard MCP clients while supporting horizontally scalable stateless routing and strict header-to-body integrity checks. |
| **Decoupled Observability** | `telemetry.py` adapter bridging W3C `_meta.traceparent` into sibling Phase 1 `TraceGuard`, with a clean local SQLite fallback. | Preserves full distributed trace lineage from frontend/MCP call → retrieval → generation without breaking standalone Docker builds or GitHub Actions CI. |
| **Frontend UX** | React + TypeScript + Tailwind v4 with local-first attendance slider simulation synced to backend truth. | Students get zero-latency "what-if" bunk simulations, clickable `[DOC_ID:p.X]` citation pills opening a side drawer with exact PDF text, and one-click `.ics` calendar downloads. |

---

## Core Features

- **Attendance Margin Radar & What-If Simulator:** Tracks subject-wise percentages (`BCS301`, `BCS302`, `BCS303`, `BOE310`, `BAS303`) against AKTU's 75% threshold, computing exact safe bunks remaining and consecutive recovery classes required.
- **Timetable & Exam Clash Engine:** Flags direct exam/lab overlaps, holiday collisions, and same-day back-to-back assessments (`< 3h` buffer), with native `.ics` export for Google/Apple Calendar.
- **Cited Circular & Syllabus Copilot:** Hybrid semantic + keyword retrieval tuned for exact AKTU subject codes, paired with an interactive `CitationDrawer` showing source page numbers and verbatim PDF paragraphs.
- **MCP Tool Server (`/mcp`):** Exposes `search_circulars` and `get_attendance_budget` over HTTP with structured outputs and W3C `traceparent` propagation.
- **Secured Telegram Companion:** `/ask` and `/attendance` commands delivered via secret-token-verified FastAPI webhooks for zero-install use in batch groups.

---

## Zero-Cost Production Stack ($0/Month)

| Layer | Service / Technology | Cost & Sustainability Safeguard |
| :--- | :--- | :--- |
| **Frontend & Global CDN** | Cloudflare Pages / Azure Static Web Apps | **$0/mo** — Auto-HTTPS, global edge caching, immutable hashed Vite bundles |
| **Backend & MCP Server** | FastAPI + Uvicorn behind Caddy (Docker) | **$0/mo** — Runs on Azure for Students B1s VM (or any free-tier VPS); zero cold starts |
| **Database & Cache** | SQLite (WAL mode) | **$0/mo** — Persistent single-file storage for attendance, events, and 24h TTL cache |
| **Hybrid Vector Search** | Azure AI Search Free (F0) + SQLite FTS5 Fallback | **$0/mo** — 50 MB F0 tier + built-in local FTS5 fallback ensures permanence |
| **LLM & Embeddings** | Google AI Studio (`google-genai`) + Groq Failover | **$0/mo** — Free tiers protected by response caching + IP/user rate limiting |
| **Observability** | Phase 1 `TraceGuard` + Optional Datadog Pro | **$0/mo** — Local W3C span persistence + Student Pack telemetry forwarding |

---

## Repository Structure

```text
unipulse/
├── .github/workflows/unipulse-ci.yml   # Ruff + TypeScript check + Level 1 citation pytest gate
├── data/
│   ├── raw_pdfs/                       # Official AKTU / MSOT-HIET syllabi, circulars, timetables
│   └── seed/                           # Semester 3 subjects & academic calendar JSON seeds
├── docs/
│   └── PHASE_HANDOFF.md                # Verified architecture & phase contract log
├── src/unipulse/
│   ├── api.py                          # FastAPI app, JWT auth deps, rate limiter, REST + /mcp mount
│   ├── auth.py                         # Server-side HMAC-SHA256 JWT RBAC (student / cr / faculty)
│   ├── cli.py                          # Typer CLI (seed-db, ingest-pdf, check-clashes, serve)
│   ├── config.py                       # Pydantic v2 Settings (env-driven models & search backend)
│   ├── db.py                           # SQLite WAL store + 24h LLM response cache
│   ├── models.py                       # Strict domain schemas & Literal allowlists
│   ├── telemetry.py                    # W3C traceparent adapter for Phase 1 TraceGuard
│   ├── rag/                            # indexer.py, search_provider.py, retriever.py, generator.py
│   ├── planner/                        # attendance.py, scheduler.py, ics_export.py
│   ├── mcp_server/                     # gateway.py (Streamable HTTP + stateless header checks)
│   └── channels/                       # telegram_bot.py (webhook secret validation)
├── web/                                # Vite + React + TypeScript + Tailwind v4 dashboard
├── tests/                              # Boundary math, MCP contract, security & Level 1 CI gates
├── Dockerfile                          # Multi-stage production container
└── Caddyfile                           # Auto-HTTPS reverse proxy + security headers
```

---

## Quick Start (Local Development)

### Prerequisites
- Python **3.12+**
- Node.js **20+** and **pnpm**
- Optional: sibling `../traceguard` repository for Phase 1 tracing integration (falls back cleanly to local W3C span logging if absent)

### 1. Backend Setup
```bash
git clone [https://github.com/](https://github.com/)<your-username>/unipulse.git
cd unipulse

python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -e ".[dev]"

# Optional: link sibling Phase 1 TraceGuard if present
# pip install -e ../traceguard

cp .env.example .env
# Add GEMINI_API_KEY (and optional GROQ_API_KEY / AZURE_SEARCH_* keys)
# Set UNIPULSE_SEARCH_BACKEND=local for zero-cloud offline development
```

### 2. Seed Data, Ingest PDFs & Launch API
```bash
unipulse seed-db
unipulse ingest-pdf data/raw_pdfs/aktu_sem3_syllabus.pdf \
  --doc-id AKTU_SEM3_AIML_SYLLABUS_2026 \
  --doc-title "AKTU B.Tech CSE (AI & ML) Sem 3 Syllabus" \
  --doc-type syllabus

unipulse serve --reload
# API & Swagger docs live at http://localhost:8000/docs
```

### 3. Frontend Setup
```bash
cd web
pnpm install
pnpm dev
# Dashboard live at http://localhost:5173
```

---

## MCP Endpoint Verification

Test tool discovery directly over HTTP with W3C trace propagation:

```bash
curl -X POST http://localhost:8000/mcp \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer <STUDENT_JWT>" \
  -H "Mcp-Method: tools/list" \
  -H "traceparent: 00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01" \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/list","params":{}}'
```

---

## Testing & CI Quality Gates

Every push runs linting, type-checking, and deterministic verification in `.github/workflows/unipulse-ci.yml`:

```bash
ruff check src tests
pytest -v tests/
cd web && pnpm exec tsc --noEmit && pnpm build
```

| Test Suite | What It Enforces |
| :--- | :--- |
| `test_attendance_math.py` | Exact boundary math at `74.99%` / `75.00%`, zero-held classes, recovery counts, and invalid input rejection (`attended > held`). |
| `test_scheduler_and_ics.py` | Direct exam overlaps, gazetted holiday collisions, under-3h same-day crunch alerts, and RFC 5545 `.ics` output validity. |
| `test_no_uncited_policy_claim.py` | **Level 1 CI Gate** — Blocks uncited dates/rules, forged `[DOC_ID:p.X]` citations, and mixed cited/uncited multi-sentence hallucinations. |
| `test_mcp_gateway.py` | Protocol version checks, `Mcp-Method`/`Mcp-Name` header-body consistency, `ttlMs` caching metadata, and W3C `traceparent` echo. |
| `test_auth_and_security.py` | Rejects forged roles, unsigned JWTs, invalid Telegram webhook secrets, and OData injection strings. |

---

## License

MIT License — see [LICENSE](LICENSE) for details.
