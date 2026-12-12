# GradePulse

**Provider-independent grade monitoring and reliable notifications.**

GradePulse is a single-account monitoring platform built around a small, testable Python core. It detects grade changes, preserves an audit trail and reliably queues notifications, independently of a particular university portal.

**Status: v0.2.0-dev — runnable synthetic demo and opt-in SABİS read-only pilot.** Real SABİS authentication, live grade extraction, cloud deployment, and live Telegram delivery are not verified. No CAPTCHA solving or security-control bypass is included. The original `obs-takip` repository is separate and unchanged.

## Architecture

```mermaid
flowchart LR
  A[Authorized provider / demo JSON] --> B[Scheduled monitor]
  B --> C[Snapshot validation]
  C --> D[(SQLite transaction: grades + outbox)]
  D --> E[Retrying notifier]
  E --> F[Telegram / demo console]
  D --> G[FastAPI]
  G --> H[Authenticated dashboard]
```

## Quick start (Python 3.11+)

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install '.[dev]'
python -m pytest -q
python -m gradepulse demo-init
python -m gradepulse check --demo
python -m gradepulse demo-change
python -m gradepulse check --demo
```

The first check creates a silent baseline. The second creates one change event and delivers it to the **demo console**, not Telegram. Repeating the check produces no additional event. To see the dashboard:

```bash
export GRADEPULSE_PASSWORD="$(python -c 'import secrets; print(secrets.token_urlsafe(24))')"
printf '%s\n' "$GRADEPULSE_PASSWORD"
uvicorn gradepulse.api:create_app --factory --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000 and authenticate as `gradepulse` with your generated password. Never expose this HTTP server directly to the internet. Use a private network or SSH tunnel, or add HTTPS before remote deployment. Health checks are public and contain no personal data. Data endpoints require authentication and disable caching.

For continuous demo monitoring, run `python -m gradepulse worker --demo` instead of manual `check` commands. The default interval is 900 seconds; `--interval 15` can be used for a local demonstration. Run only one monitoring process per database; SQLite serializes writes but overlapping provider reads could otherwise apply older snapshots. Stop the worker before manual checks. A demo source can be changed while the worker runs using `demo-change`.

## Docker demo

Copy `.env.example` to `.env`, set a strong `GRADEPULSE_PASSWORD`, then:

```bash
docker compose up -d --build
docker compose exec worker python -m gradepulse demo-change
```

The worker checks immediately and then every 15 minutes. The API binds to localhost and both services share a persistent named volume. `docker compose down` stops the demo without deleting data. Do not use `down -v` unless you intend to erase the demo database. Docker configuration is included but the image build has not been executed in the initial development environment.

## Notifications and data sources

A provider implements `fetch() -> list[Grade]`, with stable course and assessment identifiers. The supplied JSON adapter accepts a complete, authorized export or synthetic fixture (see `gradepulse/providers.py`). It does **not** access SABİS. Blank grades use JSON `null`. Missing assessments, duplicate identities, empty snapshots and mass blanking are rejected to protect the state. Semester changes that remove courses need an explicit new baseline/database; there is no automatic destructive reset.

For optional Telegram delivery, configure `TG_TOKEN` and `TG_CHAT_ID` privately in your shell or deployment secret manager. Use a **separate** database from the demo, with a complete authorized JSON file:

```bash
python -m gradepulse check --telegram --source /private/export.json --db /private/grades.db
```

The API must use the same database through `GRADEPULSE_DB`. Never commit real grades, credentials, session files, or `.env`. Do not use a synthetic fixture with a real notification destination unless you intend to send a test message. Real Telegram delivery is not tested against an actual account in v0.1.0.

The engine atomically commits new grades and notification events in a transactional outbox. Failed sends stay pending and retry with exponential backoff. A lease prevents two notification workers from claiming the same event simultaneously. Delivery is **at least once**, not exactly once: a crash after Telegram accepts a message but before the database acknowledgment can cause duplicates. A snapshot may advance while a failed notification is safely retained in the outbox. The demo console does not print grade contents. The database is not encrypted by the application; use private storage and restrictive permissions.

## API

| Route | Description |
| --- | --- |
| GET `/health` | Process liveness |
| GET `/api/grades` | Current snapshot |
| GET `/api/events?limit=100` | Change history and delivery state |
| GET `/api/status` | Last successful check, failure type, pending count |
| GET `/` | Monitoring dashboard |

## Roadmap

- [x] Provider interface, synthetic data and validation
- [x] Transactional snapshot/outbox, retry and Telegram adapter
- [x] Read-only REST API and authenticated dashboard
- [x] Local tests and CI configuration
- [x] Verify CI in a separate GitHub repository
- [ ] Verify Docker image and deployment on a free or low-cost cloud VM
- [x] Implement read-only SABİS adapter and synthetic browser tests
- [ ] Verify actual SABİS login and session reuse; enable monitoring only after acceptance
- [ ] PostgreSQL migration, if a real multi-user requirement emerges
- [ ] Observability and documented real end-to-end acceptance test

See [SABİS pilot instructions](docs/SABIS_PILOT.md) and [design notes](docs/DESIGN.md) for boundaries and production acceptance criteria.
