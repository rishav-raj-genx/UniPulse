# UniPulse

A local campus assistant: exact attendance calculations, timetable conflicts and calendar export, plus cited answers from authorized PDFs. One Python API owns SQLite; a separate React SPA calls it. Default cohort is CSE_AIML, semester 3. A guest session proves no enrollment. **75% is a configurable calculator target, not an AKTU policy claim.**

Local/model/CLI/browser/container recovery flows have measured evidence. **Local release PASS for the reviewed checkout; public launch FAIL for missing authorized hosting/account and hosted evidence.** Hosted API/CDN, enabled cloud providers and live Telegram remain unverified. [GitHub Actions](https://github.com/rishav-raj-genx/UniPulse/actions/workflows/ci.yml) records remote CI for each published revision. The evidence identifies the tested source revision and separates local checks from remote CI and hosted verification. See [evidence](docs/evidence/phase-5.md) and [handoff](docs/PHASE_HANDOFF.md).

## How it works

Attendance and schedule calculations use deterministic Python services; the browser uses the same exact attendance contract for hypothetical scenarios. JWT claims and active server sessions determine owner, role and cohort before data access.

PDF questions use authorized FTS5/vector retrieval, then cited extraction by default. Every returned sentence passes the L1 coverage/evidence-membership gate before caching. Optional provider SDKs and Telegram have explicit qualification and delivery boundaries; their local fixtures do not prove live access. Local W3C spans remain available without a compatible TraceGuard bridge.

The [architecture diagram](docs/architecture.md) and [processing contracts](docs/contracts.md) describe the actual modules and request paths. Persistent API storage and the separate static CDN have distinct deployment prerequisites.

## Local quick start

Use Python 3.12.13/uv 0.12.4, Node 24.19.0 and pnpm 11.24.0 (the repository pins the Python/Node/pnpm versions). Install tools from their [official uv](https://docs.astral.sh/uv/getting-started/installation/) and [pnpm](https://pnpm.io/installation) instructions. Docker is needed only for the separate packaged profile. No cloud account or provider key is needed. First model preparation explicitly fetches public pinned weights; subsequent runtime use is offline.

```sh
git clone https://github.com/rishav-raj-genx/UniPulse.git
cd UniPulse
uv sync --frozen --group dev
pnpm --dir web install --frozen-lockfile
```

From the repository root, create private configuration once. This refuses to overwrite an existing `.env`, generates the signing key without printing it, and optionally enables faculty login using a hidden, confirmed 12–128-character passcode. Blank keeps faculty disabled; CR stays disabled. Do not source or print `.env`.

```sh
umask 077
mkdir -p var
uv run --no-sync python - <<'PY'
import getpass
import os
import secrets
from pathlib import Path
from argon2 import PasswordHasher

path = Path('.env')
if path.exists() or path.is_symlink():
    raise SystemExit('Existing configuration preserved; use the rotation procedure.')
values = {'JWT_SECRET': secrets.token_urlsafe(48)}
passcode = getpass.getpass('Optional faculty passcode (blank disables): ')
if passcode:
    if not 12 <= len(passcode) <= 128:
        raise SystemExit('Passcode must contain 12–128 characters.')
    if getpass.getpass('Confirm faculty passcode: ') != passcode:
        raise SystemExit('Passcodes differ; configuration was not created.')
    values['FACULTY_PASSCODE_HASH'] = PasswordHasher().hash(passcode)
text = '\n'.join(
    line.split('=', 1)[0] + '=' + values[line.split('=', 1)[0]]
    if line.split('=', 1)[0] in values else line
    for line in Path('.env.example').read_text().splitlines()
) + '\n'
fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
with os.fdopen(fd, 'w') as output:
    output.write(text)
PY
uv run --no-sync unipulse models prepare-local
uv run --no-sync unipulse models verify
uv run --no-sync unipulse db init
uv run --no-sync unipulse seed --demo
uv run --no-sync unipulse doctor
```

The demo seed inserts **five synthetic 2030 event definitions** (six occurrences in the demonstrated calendar window), not attendance or official policy. To exercise retrieval, create a synthetic PDF and its manifest. The deliberately synthetic 73% sentence is separate from the calculator's default 75%.

```sh
uv run --no-sync python - <<'PY'
import json
from pathlib import Path
from reportlab.pdfgen.canvas import Canvas

folder = Path('var/demo')
folder.mkdir(parents=True, exist_ok=True)
pdf = Canvas(str(folder / 'circular.pdf'))
pdf.drawString(40, 700, 'Synthetic demonstration cover; not an official circular.')
pdf.showPage()
pdf.drawString(40, 700, 'Synthetic: the laboratory attendance target is 73%.')
pdf.save()
entry = dict(doc_id='DEMO_PUBLIC', path='circular.pdf',
             title='Synthetic: laboratory example; not institutional policy',
             branch='CSE_AIML', semester=3,
             allowed_roles=['student', 'cr', 'faculty'], provenance='synthetic')
(folder / 'manifest.json').write_text(json.dumps([entry], indent=2) + '\n')
PY
uv run --no-sync unipulse ingest --manifest var/demo/manifest.json
uv run --no-sync unipulse auth student --token-file var/student.token
uv run --no-sync unipulse ask --token-file var/student.token --question 'What target appears in the synthetic laboratory example?'
```

Expect an extractive answer with a physical page 2 citation, not a claim of official policy. Token output is a new 0600 file and is never overwritten. CLI exit codes are0 success,2 invalid input/auth/configuration and3 unavailable capability. [Manifest rules, OCR and cloud limits](docs/operations.md#documents-and-models) apply to real PDFs; the official manifest starts empty.

Start the backend in one terminal and leave it running:

```sh
uv run --no-sync unipulse serve --host 127.0.0.1 --port 8000
```

In a second terminal at the same repository root:

```sh
pnpm --dir web dev
```

Open **http://localhost:5173**. Start a student session, open attendance/schedule, enter a course with 40 held/29 attended/target 75, then explicitly save; recovery is 4. Select2030-01-07 through 2030-01-12(exclusive) to see three synthetic conflicts and download the six-event ICS. Open cited chat, ask about the synthetic laboratory target, and inspect source page 2/private PDF. Faculty login works only if you set its passcode above. Browser and CLI guest issuance create different owners; their attendance is intentionally separate. Expiry/loss of a guest session does not recover the old owner's records.

With the backend running, this native REST example uses the CLI identity and writes its own versioned record, then independently parses the authenticated calendar. It never prints a bearer token:

```sh
uv run --no-sync python - <<'PY'
from pathlib import Path
import httpx
from icalendar import Calendar

token = Path('var/student.token').read_text().strip()
with httpx.Client(base_url='http://127.0.0.1:8000', timeout=15,
                  trust_env=False, headers={'Authorization': 'Bearer ' + token}) as client:
    response = client.put('/api/v1/attendance/CLI_DEMO', json={
        'classes_held': 40, 'classes_attended': 29,
        'min_required_pct': 75, 'expected_version': 0})
    response.raise_for_status()
    assert response.json()['calculation']['recovery_classes'] == 4
    response = client.get('/api/v1/calendar.ics', params={
        'from': '2030-01-07', 'to': '2030-01-12'})
    response.raise_for_status()
    assert response.headers['content-type'].startswith('text/calendar')
    events = Calendar.from_ical(response.content).walk('VEVENT')
    assert len(events) == 6
    Path('var/demo.ics').write_bytes(response.content)
    print('Saved CLI_DEMO; parsed six synthetic calendar events.')
PY
uv run --no-sync unipulse maintenance --limit 100
```

Run the save example once per new identity. A repeat with expected_version0 correctly returns409; read the current version and explicitly reapply your intended edit. Ctrl-C each owned server to stop it; keep `var/` private. Do not delete a live SQLite/WAL file or reuse test secrets for a public service.

## Reference and operation

- [Architecture and trust boundaries](docs/architecture.md), [current REST/MCP/calculator contracts](docs/contracts.md), [generated OpenAPI](docs/openapi.json).
- [All settings/defaults, passcodes, revocation, documents, retention and optional providers](docs/operations.md).
- [Local Docker/Caddy, exact backups/restores and manual free-only deployment prerequisites](docs/deployment.md). SQLite/documents/models require persistent single-instance storage; a static CDN cannot host them.
- [Verification and evidence boundaries](docs/operations.md#verification). No invented badges or hosted screenshots: measured test counts, bundle sizes and browser artifacts are in the dated evidence.

No automatic spending, subscription upgrades, student-credit dependency or paid fallback is supported. If free access ends, disable the optional integration and keep local search/embeddings/extractive answers; migrate persistent state using a verified matching snapshot. Public compute, power, domains and future free quotas are operator prerequisites, not a perpetual-free promise.
