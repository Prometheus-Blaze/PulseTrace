# PulseTrace Enterprise — Deployment & Operations Guide

## 1. Honest Environment Verification Status

| Target Topology | Verification Status | Evidence |
|---|---|---|
| **Local Lightweight Mode (Windows 11, 8 GB RAM, SQLite WAL)** | **Runtime-Verified** | Selective service groups (`scripts/run_local_slice.py`), `alembic upgrade head`, `73+` pytest checks, Playwright Chromium E2E, standalone OTLP SDK producer |
| **PostgreSQL 16 + Alembic 0001..0005 + Isolated Schemas** | **Dialect-Compiled Locally; CI Pipeline Authored (Not Yet Executed on CI Runner)** | Static PostgreSQL dialect DDL/query test passes locally; `.github/workflows/ci.yml` defines a `postgres:16-alpine` service job running `test_postgres_integration.py` |
| **Docker Compose Profiles (`core`, `simulator`, `observability`, `full`)** | **Configuration Authored; Docker Runtime Absent Locally** | `infra/docker/Dockerfile.{backend,frontend,simulator}`, `nginx.conf`, and `docker-compose.yml` prepared and validated in CI definition |

Do not claim PostgreSQL or Docker container runtime readiness on a host where those services have not been executed and observed healthy.

---

## 2. Mode A — Lightweight Local Development (8 GB Host)

```powershell
# Initialize database & Alembic head (SQLite WAL: data/pulsetrace.db)
.\.venv\Scripts\python.exe -m alembic -c backend\alembic.ini upgrade head
.\.venv\Scripts\python.exe scripts\init_local.py

# Start Order-to-Cash profile cleanly (Backend :8000 + O2C services :8101-:8110)
$env:SIMULATOR_FAULT_INJECTION_ENABLED = "true"
$env:SIMULATOR_ENVIRONMENT_TAG = "local-sandbox"
.\.venv\Scripts\python.exe scripts\run_local_slice.py --group o2c

# Start React UI (:5173)
Set-Location frontend; npm run dev -- --host 127.0.0.1 --port 5173
```

Available lightweight profiles in [run_local_slice.py](file:///C:/Users/adity/Desktop/AADI/PROJECTS/PulseTrace/scripts/run_local_slice.py): `core`, `o2c`, `p2p`, `r2r`, `m2p`, `all`.

---

## 3. Mode B — PostgreSQL-Backed Development

1. Configure PostgreSQL 16 and create database `pulsetrace` with user `pulsetrace`.
2. Export environment variables (never commit secrets):
   ```powershell
   $env:DATABASE_URL = "postgresql+psycopg://pulsetrace:<strong_pw>@localhost:5432/pulsetrace"
   $env:SIMULATOR_DATABASE_URL = $env:DATABASE_URL
   ```
3. Run Alembic migrations and seed Northstar:
   ```powershell
   alembic -c backend/alembic.ini upgrade head
   python scripts/init_local.py
   python scripts/bootstrap_admin.py --email admin@northstar.example
   ```
4. Execute PostgreSQL integration tests:
   ```powershell
   $env:POSTGRES_TEST_URL = $env:DATABASE_URL
   pytest -v -m postgres backend/tests/test_postgres_integration.py
   ```
   Simulated microservices automatically create isolated PostgreSQL schemas (`sim_inventory_service`, `sim_payment_service`, `sim_procurement_service`, etc.) via `service_db.py` `SET search_path` on connect & checkout.

---

## 4. Mode C — Docker Compose Profiles (Target CI / Linux / Docker Desktop)

Selective startup avoids exhausting low-RAM hosts:

```bash
# Core control plane + PostgreSQL + Nginx SPA frontend proxy (port 8080 -> /api proxy)
docker compose -f infra/docker/docker-compose.yml --profile core up --build -d

# Add external OpenTelemetry Collector + Prometheus + Tempo + Loki
docker compose -f infra/docker/docker-compose.yml --profile observability up -d

# Add all 13 simulated microservices
docker compose -f infra/docker/docker-compose.yml --profile simulator up --build -d

# Complete stack
docker compose -f infra/docker/docker-compose.yml --profile full up --build -d
```

### Health Checks & Startup Ordering
- `postgres` uses `pg_isready` (`5s` interval, `12` retries).
- `pulsetrace-backend` runs `alembic -c backend/alembic.ini upgrade head && python scripts/init_local.py` before serving `uvicorn`, probed on `/api/v1/health`.
- All simulator containers depend on `pulsetrace-backend` (`condition: service_healthy`) and expose `/health`.
- `frontend` bundles production Vite build behind Nginx (`infra/docker/nginx.conf`), proxying `/api/` (including SSE streams with buffering disabled) and rewriting client routes to `index.html`.

---

## 5. Secrets, Migrations, Backup & Recovery

- **Secrets:** Never bake `AI_API_KEY`, `POSTGRES_PASSWORD`, or `PULSETRACE_INGEST_TOKEN` into images or `.env` committed to Git. Inject via orchestrator secret manager or CI secrets.
- **Bootstrap:** After first migration/seed on a fresh environment, bootstrap the initial Enterprise Administrator via `POST /api/v1/auth/bootstrap` or `scripts/bootstrap_admin.py` (protected by DB locking so concurrent bootstraps yield HTTP `409`).
- **Backups:**
  - SQLite WAL (scripted & verified in `test_backup_restore.py`): `python scripts/backup_restore.py backup --source data/pulsetrace.db --out-dir data/backups` and `restore` with SHA-256 manifest parity verification (`docs/data-lifecycle.md`).
  - PostgreSQL: `pg_dump -Fc -U pulsetrace pulsetrace > pulsetrace.dump` and restore via `pg_restore -d pulsetrace pulsetrace.dump`, followed by `GET /api/v1/audit/verify`.
- **v1.0.0 Production Hardening Flags:**
  - Set `PULSETRACE_ENV=production`, `AUTH_COOKIE_SECURE=true`, `REDIS_URL=redis://...`, and `ALLOW_IN_MEMORY_RATE_LIMIT=false` in multi-worker production deployments.
  - External load profiles live in `infra/load/locustfile.py` and `infra/load/k6_smoke.js`; local lightweight smoke checks use `scripts/local_load_smoke.py`.
- **Troubleshooting:**
  - Verify control plane readiness: `curl http://127.0.0.1:8000/api/v1/health`
  - Verify audit integrity: authenticated `GET /api/v1/audit/verify`
  - Check Alembic current revision: `alembic -c backend/alembic.ini current`
