# PulseTrace Enterprise — v1.0.0

> Enterprise Operations Intelligence, Observability, Incident Management, and Explainable Root-Cause Investigation Platform — built around the synthetic **Northstar Industrial Group** enterprise environment.

PulseTrace connects technical failures across services, databases, queues, scheduled jobs, and integrations directly to **business processes, transactions, and operational consequences** rather than emitting isolated infrastructure alerts.

## Version 1.0.0 Highlights

- **13 Independent Simulated Services & 4 Executable Business Processes:** `Order-to-Cash`, `Procure-to-Pay`, `Record-to-Report`, and `Plan-to-Produce` running with W3C `traceparent` propagation, batched OTel export, transactional outbox, bounded retries, DLQ replay, and idempotent payment/inventory/ledger invariants.
- **68 Incident Scenarios (`47 EXECUTABLE` / `21 DOCUMENTED_ONLY` / `10 Compound`):** Validated JSON catalogue (`evaluation/scenarios/catalogue.json`, `v2.0`) backed by 12 sandbox runtime fault hooks and strict ground-truth isolation.
- **Explainable Detection, RCA & Benchmark v3:** Rolling MAD/EWMA/multi-signal anomaly detection, trace self-time + CMDB/observed dependency RCA, **Benchmark v3** (`param_generalisation` vs withheld-family `scenario_generalisation`, 8-tier RCA ablation incl. `perturbed_cmdb_graph`, confusion matrices, Wilson 95% CIs, reproducibility manifest).
- **Enterprise Governance & Security:** 11-role RBAC, Scrypt password hashing, **`HttpOnly` session cookies (`pt_session`) + double-submit `X-CSRF-Token` + `Origin` validation**, cookie-based SSE (no `?token=` query strings), Redis-ready shared sliding-window rate limiter (`REDIS_URL` + strict prod guard), and SHA-256 hash-chained append-only audit log with verified NDJSON export (`GET /api/v1/audit/export`).
- **PulseQL Typed DSL & AI Assistant:** Closed allowlisted AST compiler with static column typing, read-only SQLAlchemy compilation, prompt-injection tests, explicit `AI_PROVIDER` fallback accounting, and human-approved remediation proposals.
- **Control-Plane Self-Observability (`/platform-health`):** Isolated internal health telemetry separating `pulsetrace_internal`, `northstar_enterprise`, and `external_otlp` (`ext-*`).
- **OTLP/HTTP Interoperability:** Conformant JSON & Protobuf receivers for `traces`, `metrics`, and `logs` validated with an independent official OpenTelemetry SDK app (`scripts/independent_otel_app.py`).
- **Operational Readiness:** Online SQLite backup/restore + SHA-256 manifest verification (`scripts/backup_restore.py`), dry-run retention service, external Locust/k6 load profiles (`infra/load/`), and local `httpx` smoke runner (`scripts/local_load_smoke.py`).

## Quick Start (Local Windows 11, No Docker Required)

> **Prerequisites:** Python 3.11+ (verified on 3.13.14), Node 20+ (verified on 22.19.0).

```powershell
# 1. Create virtualenv & install dependencies
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"

# 2. Initialize config, run Alembic migrations (0005), & seed Northstar
Copy-Item .env.example .env
.\.venv\Scripts\python.exe scripts\init_local.py

# 3. Start backend control plane + O2C simulation services (local sandbox enabled)
$env:SIMULATOR_FAULT_INJECTION_ENABLED='true'
$env:SIMULATOR_ENVIRONMENT_TAG='local-sandbox'
.\.venv\Scripts\python.exe scripts\run_local_slice.py --group o2c

# 4. Start frontend workspace (in a second terminal)
Set-Location frontend
npm install
npm run dev -- --host 127.0.0.1 --port 5173
```

Open `http://127.0.0.1:5173` (or OpenAPI at `http://127.0.0.1:8000/docs`). Follow [docs/demo-script.md](docs/demo-script.md) for the full guided walkthrough.

## Verification & Quality Commands

```powershell
.\.venv\Scripts\python.exe -m ruff check backend simulator analytics evaluation ai scripts
.\.venv\Scripts\python.exe -m pytest -v
Set-Location frontend; npx tsc --noEmit; npm run build
# Browser E2E + Visual QA across 18 routes & 5 viewports (requires live stack):
$env:RUN_BROWSER_E2E='1'; .\.venv\Scripts\python.exe -m pytest backend\tests\test_browser_e2e.py backend\tests\test_ui_visual_qa.py -v
```

## External / Docker / PostgreSQL / Redis Setup

Docker Compose profiles (`core`, `sim`, `observability`, `full`), PostgreSQL 16 CI workflow, and Redis multi-worker rate limiting configuration are included under `infra/` and documented in [docs/deployment.md](docs/deployment.md) and [docs/data-lifecycle.md](docs/data-lifecycle.md).

## Documentation Index

- [RELEASE_NOTES_v1.0.md](RELEASE_NOTES_v1.0.md) & [CHANGELOG.md](CHANGELOG.md)
- [docs/design-system.md](docs/design-system.md) — Locked v1.0 visual baseline tokens & layout rules
- [docs/data-lifecycle.md](docs/data-lifecycle.md) — Retention policies, SQLite backup/restore, Postgres `pg_dump`/`pg_restore`
- [docs/demo-script.md](docs/demo-script.md) — 8-minute interactive demo script
- [docs/deployment.md](docs/deployment.md) — Docker Compose, PostgreSQL, Redis, migrations & operations guide
- [SECURITY_REVIEW.md](SECURITY_REVIEW.md) & [SECURITY.md](SECURITY.md) — Security review findings & hardened controls
- [ARCHITECTURE.md](ARCHITECTURE.md), [REQUIREMENTS.md](REQUIREMENTS.md), [ROADMAP.md](ROADMAP.md)

## Honest Environment & Engineering Boundaries

- All Northstar Industrial Group data is **100% synthetic**; payments and integrations never contact real processors.
- On the current Windows 11 development host (`8 GB RAM`), **Docker, PostgreSQL, Redis, Locust, and k6 are not installed**, and **`AI_LIVE_TEST_KEY` is unset**. PostgreSQL tests, live OpenAI smoke calls, and external Locust/k6 runs are therefore clearly gated/skipped rather than claimed as locally executed.
