# Current contracts

This is the current implementation contract. Dated implementation history/test counts remain in [phase evidence](evidence/phase-0.md), [domain evidence](evidence/phase-1.md), [RAG evidence](evidence/phase-2.md), [transport evidence](evidence/phase-3.md), [browser evidence](evidence/phase-4.md) and [packaging/recovery evidence](evidence/phase-5.md). The generated [OpenAPI JSON](openapi.json) is the authoritative REST DTO/schema artifact; `scripts/export_openapi.py --check` must match it exactly.

Versions: SQLite schema 6; calculator 1; citation rule 2; REST v1; MCP 2025-11-25 and2026-07-28. Python 3.12, strict typed source, frozen uv/pnpm locks, one API worker/replica on persistent local storage. [Configuration/defaults](operations.md#configuration-reference), [architecture](architecture.md).

## Identity and authorization

`Principal(subject,role,branch,semester,jti,expires_at)` is supplied only by verified HS256 JWT claims **and an active server session**. Check issuer,audience,exp/iat/nbf,UUID claims,role/cohort and revocation. Token life3600seconds/clock leeway30seconds. Explicit token endpoints choose the role; no caller-selected owner/role override, OAuth, SSO or role hierarchy is implemented. Although typed Semester supports1–8, issuance currently permits only CSE_AIML/3.

| Capability | Student | CR | Faculty | Trusted local operator |
| --- | --- | --- | --- | --- |
| Own attendance read/write/calculate | yes | yes | yes | no impersonation by a role flag |
| Other owners' attendance | denied | denied | denied | protected DB administration only |
| Read cohort events/docs/source PDFs | only explicitly allowed roles/cohort | same rule | same rule; no implicit access | reviewed ingest/maintenance boundary |
| Create/update/delete permitted cohort events | denied | yes | yes | no remote operator endpoint |
| Select event allowed_roles | denied | denied | yes, cannot exceed cited source ACL | provenance review |
| Ingest/delete PDFs | denied over HTTP | denied over HTTP | denied over HTTP | explicit CLI only |
| Telegram | verified private sender maps to student | no staff escalation | no staff escalation | separate bot setup/approval |

Empty staff hashes disable their login503; wrong passcode401. Guest issuance proves no enrollment. Browser sessionStorage and CLI private token files represent separate issued identities; losing/expiring a guest token does not recover prior attendance. Logout revokes the current jti; passcode rotation needs explicit session revocation. [Rotation](operations.md#identity-passcodes-and-revocation).

## Exact calculator and schedule contracts

For held H, attended A and target fraction t=pct/100, `0<=A<=H<=100000`, target1.0–99.9 with at most3 decimal places:

- recovery=max(0,ceil((t*H-A)/(1-t))). The denominator is **1-t**, never t.
- safe_absences=max(0,floor(A/t-H)); margin=A-ceil(t*H).
- H=0 gives null current_pct and all integer results0/status no_classes. Otherwise current_pct=100*A/H rounded half-up to two decimal places; status met/below follows the exact unrounded target.
- Python Decimal/rational and frontend BigInt arithmetic preserve boundary results; display rounding does not change decisions. A scenario adds future attended and missed to held, and only future attended to attended. Scenarios do not write records.

| H/A/target | Recovery | Safe absences | Margin |
| --- | ---: | ---: | ---: |
|40/30/75 |0|0|0|
|40/29/75 |4|0|-1|
|40/32/75 |0|2|2|
|10/0/75 |30|0|-8|
|0/0/75 |0|0|0|
|1/0/99.9 |999|0|-1|

75 is a configured target, not institutional policy. Golden fixtures are [shared JSON](../tests/fixtures/attendance.json). Attendance saves use course IDs `[A-Z0-9_-]{1,32}` and expected_version0 for creation/current positive version for updates. Stale409 never silently overwrites; reload/reapply/save is explicit.

Campus semantics use Asia/Kolkata. Windows have inclusive from/exclusive to, at most366days/1000 occurrences. Events are timed aware intervals or exclusive-end all-day dates; weekly recurrence is finite/bounded. Half-open intervals do not clash when merely adjacent. Five conflict types: exam_exam,exam_lab,lab_lab,class_overlap,holiday_overlap; exam involvement blocks, others warn. Holidays do not cancel official events or alter attendance denominators. Event provenance and permitted source references remain attached.

ICS has stable UID,UTC DTSTAMP/timed DTSTART/DTEND, exclusive VALUE=DATE all-day end,CRLF,UTF8-safe75-octet folding/escaping and no fetched attachments/alarms/HTML. `/calendar.ics` returns authorized bytes with text/calendar UTF8 and attachment unipulse.ics. Physical PDF page numbering includes covers. [Domain sources](../src/unipulse/attendance.py), [calendar](../src/unipulse/calendar_export.py).

## REST surface and errors

Bearer headers only; no cookie credentials/token URLs. Native clients may omit Origin; a supplied disallowed/null Origin is403. Host and framing/size checks remain active. Protected responses/PDF/MCP use private,no-store; private responses are never immutable. Body limit64KiB; unknown DTO fields are forbidden; booleans/fractions are not integer counts. API performs no model generation on health/UI mount/unauthorized or empty-evidence paths.

| Method/path | Request/result and boundary |
| --- | --- |
|GET /health/live |Liveness(status ok), process only |
|GET /health/ready |Readiness;200 only DB/schema/local model ready, otherwise503 |
|POST /api/v1/auth/student |{branch,semester}→access_token/token_type/expires_in/principal; server student |
|POST /api/v1/auth/cr; POST /api/v1/auth/faculty |same cohort plus hidden12–128-character passcode; server role |
|GET /api/v1/auth/me; POST /api/v1/auth/logout |public verified principal; current-jti revoke204 |
|GET /api/v1/capabilities |actual supported modes/degradation; configured remote != verified |
|GET /api/v1/attendance |own AttendanceView list |
|PUT /api/v1/attendance/{course_id} |counts/target/expected_version→saved view/new version |
|POST /api/v1/attendance/calculate |counts/target→AttendanceResult; read-only |
|GET /api/v1/schedule; GET /api/v1/conflicts |from/to and optional kind→authorized occurrences/conflicts |
|POST /api/v1/schedule |typed event→201; staff-only; only faculty chooses audience |
|PATCH /api/v1/schedule/{event_id}; DELETE same path |typed expected version; actual role/cohort/source checks; stale409/delete204 |
|GET /api/v1/calendar.ics |same bounded window→private authorized calendar bytes |
|POST /api/v1/chat |{question} only,trimmed1–500 Unicode code points→closed Answer union |
|GET /api/v1/documents/{doc_id}/pages/{page} |authorized active physical page/title/provenance/version/PDF endpoint |
|GET /api/v1/documents/{doc_id}/file |authorized hash-safe PDF bytes; no permanent public URL |
|POST /mcp |the two profiles below; same verified bearer/services |
|GET /mcp; DELETE /mcp |405/Allow POST; no SSE/session endpoint |
|POST /webhooks/telegram |separate secret-first durable channel, no bearer required |

REST errors are `{error:{code,message,trace_id}}`, without raw validation/provider/credential payloads. Invalid/missing/expired identity401(+Bearer challenge),role/origin403,hidden/missing404,stale409,malformed JSON400,invalid schema422,too large413,unsupported media415,throttled429(+integer Retry-After),dependency503,sanitized500. Framework OpenAPI/CORS handling is separate from business routes; no HTTP PDF-ingest endpoint exists. Exact request/response objects and all22 operations/20 OpenAPI paths are in [openapi.json](openapi.json).

Sliding60second windows: auth5/IP across roles; ordinary60/subject AND120/IP; chat additionally10/subject AND30/IP; Telegram10/verified sender; health120/IP. Atomic SQLite admission uses an exact60second expiration boundary. Rotating guest identities/forged forwarding cannot bypass IP budgets. Only the configured internal Caddy peer is trusted. [Ingress/limiter](../src/unipulse/api/middleware.py), [rate source](../src/unipulse/api/rate_limit.py).

## MCP request examples

Run after the README backend/token setup. This executable native example reads a 0600 token file and verifies both profiles without putting a bearer in shell arguments/output. No unsupported OAuth negotiation, stream/session ID or cookie flow is assumed.

```sh
uv run --no-sync python - <<'PY'
from pathlib import Path
from uuid import uuid4
import httpx

token = Path('var/student.token').read_text().strip()
parent = '00-' + uuid4().hex + '-' + uuid4().hex[:16] + '-01'
with httpx.Client(base_url='http://127.0.0.1:8000', timeout=15, trust_env=False,
                  headers={'Authorization': 'Bearer ' + token,
                           'traceparent': parent,
                           'Accept': 'application/json, text/event-stream'}) as client:
    def call(body, headers=None, status=200):
        response = client.post('/mcp', json=body, headers=headers)
        assert response.status_code == status
        assert 'no-store' in response.headers['cache-control']
        assert 'mcp-session-id' not in response.headers
        return response.json() if status == 200 else None

    legacy = '2025-11-25'
    result = call({'jsonrpc': '2.0', 'id': 'init', 'method': 'initialize', 'params': {
        'protocolVersion': legacy, 'capabilities': {},
        'clientInfo': {'name': 'UniPulse docs', 'version': '1'}}})
    assert result['result']['protocolVersion'] == legacy
    headers = {'MCP-Protocol-Version': legacy}
    call({'jsonrpc': '2.0', 'method': 'notifications/initialized'}, headers, 202)
    result = call({'jsonrpc': '2.0', 'id': 'legacy', 'method': 'tools/call', 'params': {
        'name': 'attendance_calculate', 'arguments': {
            'classes_held': 40, 'classes_attended': 29}}}, headers)
    assert result['result']['structuredContent']['recovery_classes'] == 4

    modern = '2026-07-28'
    meta = {'io.modelcontextprotocol/protocolVersion': modern,
            'io.modelcontextprotocol/clientInfo': {'name': 'UniPulse docs', 'version': '1'},
            'io.modelcontextprotocol/clientCapabilities': {}}
    result = call({'jsonrpc': '2.0', 'id': 'list', 'method': 'tools/list',
                   'params': {'_meta': meta}},
                  {'MCP-Protocol-Version': modern, 'Mcp-Method': 'tools/list'})
    assert result['result']['resultType'] == 'complete'
    assert result['result']['ttlMs'] == 300000
    assert result['result']['cacheScope'] == 'private'
    result = call({'jsonrpc': '2.0', 'id': 'modern', 'method': 'tools/call', 'params': {
        '_meta': meta, 'name': 'attendance_calculate', 'arguments': {
            'classes_held': 40, 'classes_attended': 29}}},
        {'MCP-Protocol-Version': modern, 'Mcp-Method': 'tools/call',
         'Mcp-Name': 'attendance_calculate'})
    assert result['result']['resultType'] == 'complete'
    assert result['result']['structuredContent']['recovery_classes'] == 4
    print('Both MCP profiles passed with private cache and trace headers.')
PY
```

Legacy uses initialize→notifications/initialized, then its negotiated version header; stateless server, no minted session. Modern needs no initialization precondition: version/method/name headers must agree with body/namespaced metadata, with Mcp-Name required for tools/call. Documented Base64 name sentinel is decoded before comparison. Conflicting duplicate/missing/mismatched headers produce400/-32020; unsupported version400/-32022; unknown method404/-32601. Reject batches/unknown envelope fields/null IDs; modern unreadable error IDs are omitted, legacy parse errors use null. Complete modern results carry resultType complete.

`server/discover` and role-aware `tools/list` have ttlMs300000/cacheScope private; this is a client hint scoped by authorization/method/params/version, **not HTTP shared caching or a guaranteed five-minute grant**. Recheck auth/version on every call. Tools: attendance_calculate, schedule_conflicts, calendar_export, campus_ask; read-only/idempotent, closed-world except explicit provider-backed question generation. Call results expose content plus structuredContent/outputSchema and isError for business failure; tools/call has no discovery TTL. No sampling,subscriptions,prompts,resources,tasks,OAuth or server-initiated stream is advertised. Both profiles are pinned in [gateway](../src/unipulse/api/mcp.py); official legacy-client TCP and modern native HTTP/schema evidence are distinct from a modern official-SDK certification claim.

HTTP traceparent and params._meta.traceparent may supply W3C context. Matching values agree; conflicting valid values fail400 before work. Malformed context starts a new root with a sanitized diagnostic. New child spans preserve trace ID and parent link; no baggage/secret forwarding. Authoritative W3C IDs remain separate from any optional bridge's internal IDs.

## Retrieval and provider boundary

Local canonical ingest uses reviewed manifests/PDF bytes, authorization before FTS/vector selection, stable RRF60/top8 from30/channel and real pinned CPU embeddings. Canonical mutation is transactional; failed parsing/embedding leaves the old active version. Reingest/delete/ACL changes bump generation and invalidate cache. During cloud sync Azure reads remain disabled until every acknowledgement and current-generation check succeeds; stale/unauthorized cloud IDs fall back locally and remote text is not trusted. [Ingest rules](operations.md#documents-and-models), [cloud qualification](operations.md#optional-providers-and-the-no-paid-upgrade-rule).

A configured key/model does not prove free access or live support. Live CLI requires the independently reviewed private eligibility-file schema and capability checks; stock REST adapters do not load that file. Azure dedicated F0/index/quotas/semantic entitlement need separate review. No provisioning/upgrade/paid substitute is performed. Gemini/Groq failure budgets are one attempt each for transient errors,8seconds each/18total,60second circuit breaker; credential/model errors stay visible.

## Citation and cache contract

Answer shape: text,citations(doc_id,page,chunk_id,document_version,title,excerpt),mode generated/extractive/abstained,provider/model or null,cache_hit,corpus_generation,degraded_reason,trace_id. Citation objects refer only to retrieved authorized active versions. The only uncited answer is the exact whole answer **Not specified in indexed circulars.**

Each nonempty answer line is one bounded plain-text sentence whose punctuation immediately precedes one or more exact `[DOC_ID:p.X]` suffixes; IDs match `[A-Z0-9_-]{1,64}`, physical page>0. Reject foreign/unretrieved tags, headings/HTML/code-fences/bullets, extra claims after tags and uncovered earlier sentences. Tested decimal/date/abbreviation/Unicode handling can over-reject. Invalid generation is discarded, not repaired by appending tags. Extraction copies authorized complete sentences. **Coverage/membership is not entailment or a truth judge**; a wrong-but-cited claim can pass L1. Never present a configured target/demo as official policy.

Cache lifetime86400seconds with expiry at now>=expires_at. Keys include normalized question,subject/role/cohort,generation,embedding fingerprint,provider/model/config,prompt and citation versions. Hits recheck active document/ACL/version. Only validated successful generated/extractive results are cached; not auth/errors/transient degraded generation. Models/provenance are accurately labeled and duplicate requests use bounded single-flight. Invalidation on canonical changes is immediate, not delayed until24h. [Citation checker](../src/unipulse/rag/citations.py), [cache](../src/unipulse/rag/cache.py).

<a id="audited-phase-4-browser-boundary--prompt-46"></a>
## Browser boundary

Only validated VITE_API_BASE_URL enters emitted JS. SessionStorage bearer only; receiver-bound fetch; omit cookies/no-store; closed unknown-JSON guards and sanitized errors. Auth changes/expiry/logout abort and fence late requests and clear counts/chat/source/Blob state. Attendance writes are explicit/versioned; hypothetical sliders are debounced250ms checks and never persist. Native SVG radar includes an accessible text/table and does not invent polygons for fewer than3 measured courses.

Chat/source drawer are separate lazy chunks with cancellation,loading/empty/abstention/degraded/error/429 states. Text is escaped. Source version/ACL is checked before and after private bearer PDF loading; MIME/%PDF-/20MiB guards, short-lived Blob#page=X and revocation on close/auth changes. No source_url fallback or public PDF path is used. Focus is trapped/restored and dialogs support Escape/reduced motion. Local measured browser/axe coverage is not blanket certification.

Built hashed assets only receive immutable caching; HTML/config revalidate and private API/PDF never becomes immutable. CSP has self scripts/styles, exact configured API connect-src,Blob PDF frames and no unsafe-inline/eval/wildcard origin. Caddy reserved backend paths precede SPA fallback; missing backend/assets never become index.html. Separate Pages rules guard reserved prefixes and render exact per-emitted-hash cache policy. [Deployment policies](deployment.md#pages-build-and-routing).
