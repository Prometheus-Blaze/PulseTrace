# PulseTrace Enterprise

> Enterprise Operations Intelligence, Observability, Incident Management, and Root-Cause Investigation Platform — built around the synthetic **Northstar Industrial Group** enterprise environment.

PulseTrace connects technical failures across services, databases, queues, and jobs to **business processes, transactions, and operational consequences** — instead of presenting isolated infrastructure alerts.

## Current Status (Milestone 1 — Phase 0 + Phase 1 Vertical Slice)

- **Implemented & Verified Locally:**
  - Repository foundation, modular architecture, ADRs, learning guides, and evaluation methodology.
  - PulseTrace backend skeleton (FastAPI, Pydantic v2, SQLAlchemy 2.0, Alembic migrations, structured JSON logging, consistent error envelope, append-only audit log, CMDB graph API, Business Process & transaction trace API, `TelemetryStore` adapter boundary).
  - Deterministic **Northstar Industrial Group** seed data (5 business units, 7 teams, 11 roles, 4 business process templates, CMDB topology with explicit upstream/downstream dependencies).
  - **Phase 1 Order-to-Cash multi-service vertical slice** — **6 genuinely separate FastAPI HTTP services** (`api_gateway`, `order_service`, `inventory_service`, `payment_service`, `warehouse_service`, `finance_service`) communicating over real HTTP with W3C `traceparent` context propagation, OpenTelemetry SDK spans, idempotent payment capture, atomic stock reservation, shipment creation, invoicing, and accounting reconciliation.
  - Deterministic seeded synthetic order generator (`simulator/traffic/order_generator.py`).
  - Phase 0 enterprise React + TypeScript + Vite + Tailwind CSS workspace shell with dark/light theme and live API-backed views (Command Centre overview, Business Process Explorer, CMDB Dependency Explorer, Audit Log).
  - Automated Pytest suites covering migrations, API contracts, error handling, CMDB graph traversal, transaction search, audit append-only enforcement, and real multi-process Order-to-Cash execution with trace-ID continuity.
- **Prepared for Docker Hosts (Not Runtime-Verified on Current Dev Host):**
  - `infra/docker/docker-compose.yml` + Dockerfiles + configs for PostgreSQL, OpenTelemetry Collector, Prometheus, Grafana Tempo, and Grafana Loki. (Docker and `psql` are not installed on the current Windows development host; local runs use SQLite WAL mode with Alembic parity.)
- **Planned in Upcoming Phases:**
  - Remaining 6 Northstar services (Customer Portal, Procurement, Integration Gateway, Notification, Scheduled Job Processor, Analytics), Scenario Laboratory (60+ definitions, 20+ executable faults, ground-truth isolation), anomaly detection, alert correlation, incident/problem/change workflows, explainable root-cause ranking, PulseQL typed investigation DSL + AI synthesis, RBAC authentication, and OpenTelemetry Demo external validation. See [ROADMAP.md](ROADMAP.md).

## Architecture at a Glance

See [ARCHITECTURE.md](ARCHITECTURE.md) for the full system and data-flow Mermaid diagrams.

```
PulseTrace/
├── backend/       # FastAPI control plane, CMDB, business processes, audit, TelemetryStore adapter
├── simulator/     # Independent Northstar Industrial Group microservices + seeded traffic generator
├── frontend/      # React + TypeScript + Vite + Tailwind enterprise workspace
├── analytics/     # (Phase 4/6) Deterministic anomaly detection, correlation, root-cause ranking
├── ai/            # (Phase 7) PulseQL typed DSL compiler, validator, planner, evidence synthesis
├── evaluation/    # (Phase 9) Ground-truth isolated scenario evaluator & benchmarks
├── infra/         # Docker Compose, Dockerfiles, OTel Collector, Prometheus, Tempo, Loki configs
├── scripts/       # Local DB init/seed and multi-process vertical-slice runner
└── docs/          # Architecture specs, ADRs, evaluation methodology, engineering learning guides
```

## Quick Start (Local, Without Docker)

> **Prerequisites:** Python 3.11+ (verified on 3.13.14), Node 20+ (verified on 22.19.0).

```powershell
# 1. Create virtual environment and install dependencies
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"

# 2. Initialize environment config
Copy-Item .env.example .env

# 3. Run Alembic migrations and seed Northstar Industrial Group
.\.venv\Scripts\python.exe scripts/init_local.py

# 4. Run the test suite (backend + real multi-process Order-to-Cash slice)
.\.venv\Scripts\python.exe -m pytest -v

# 5. Start the PulseTrace backend + 6 Order-to-Cash microservices locally
.\.venv\Scripts\python.exe scripts/run_local_slice.py --generate-orders 5

# 6. Start the frontend workspace (in a second terminal)
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173` for the PulseTrace workspace and `http://127.0.0.1:8000/docs` for the OpenAPI specification.

## Quick Start (Docker Compose — Full Observability Stack)

On a host with Docker Compose installed:

```bash
cp .env.example .env
docker compose -f infra/docker/docker-compose.yml up --build
```

## Documentation Index

- [ARCHITECTURE.md](ARCHITECTURE.md) — System design, diagrams, trust boundaries, module contracts
- [REQUIREMENTS.md](REQUIREMENTS.md) — Scoped functional & non-functional requirements checklist
- [ROADMAP.md](ROADMAP.md) — Phased implementation plan & live milestone status
- [SECURITY.md](SECURITY.md) — Security controls, secret hygiene, fault-injection guardrails, PulseQL constraints
- [docs/decisions/](docs/decisions/) — Architecture Decision Records (ADR-001 through ADR-006)
- [docs/architecture/](docs/architecture/) — Deep-dive component specifications
- [docs/evaluation/methodology.md](docs/evaluation/methodology.md) — Benchmark & ground-truth isolation design
- [docs/learning/00-reading-guide.md](docs/learning/00-reading-guide.md) — Guided study roadmap & key source files

## Important Engineering Honesty Notes

- All data in Northstar Industrial Group is **100% synthetic**. No real customer, financial, or credential data is used.
- Payment authorization/capture is simulated locally using deterministic rules and idempotency keys — never connected to real payment processors.
- Local SQLite mode exists to run and verify real code on constrained hosts without Docker/PostgreSQL; production/Docker deployment targets PostgreSQL.
