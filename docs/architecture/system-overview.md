# System Overview — Module Boundaries & Contracts

## Top-Level Subsystems

| Directory | Responsibility | Current Phase |
| --- | --- | --- |
| `backend/` | Control-plane FastAPI app, CMDB graph, business process tracking, append-only audit log, `TelemetryStore` adapter | Phase 0 (implemented) |
| `simulator/` | Independent Northstar Industrial Group microservices communicating via HTTP + W3C `traceparent` + seeded traffic generator | Phase 1a (6 services implemented) |
| `frontend/` | React + TypeScript + Vite + Tailwind CSS enterprise workspace | Phase 0 shell + 4 live views |
| `analytics/` | Deterministic anomaly detection, alert correlation, blast-radius scoring, explainable root-cause ranking | Phase 4 / 6 |
| `ai/` | PulseQL typed investigation DSL, validator, planner, evidence synthesis, approval gate | Phase 7 |
| `evaluation/` | Scenario catalogue evaluation, isolated ground-truth store, benchmark runner | Phase 3 / 9 |
| `infra/` | Docker Compose, Dockerfiles, OTel Collector, Prometheus, Tempo, Loki configs | Phase 0 (prepared) |
| `scripts/` | Local database init/seed and multi-process vertical slice launcher | Phase 0 / 1a |

## Backend Internal Layering

```
api/v1/*.py        → HTTP routing, query/body validation (Pydantic), status codes
   ↓
services/*.py      → Domain logic, invariants, graph traversal, state transitions
   ↓
adapters/*.py      → External/pluggable system boundaries (TelemetryStore, future AIProvider)
   ↓
db/models.py       → SQLAlchemy 2.0 ORM entities (PostgreSQL + SQLite compatible)
db/session.py      → Engine & request-scoped session management
```

Rules:
- Routers never write raw SQL or embed domain rules.
- Services accept a SQLAlchemy `Session` (easy to unit test cleanly).
- Every domain mutation that matters writes an `AuditEvent` in the **same database transaction**.
- Errors raise typed subclasses of `PulseTraceError` from `core/errors.py`, which centralized FastAPI exception handlers translate into the consistent JSON error envelope.
