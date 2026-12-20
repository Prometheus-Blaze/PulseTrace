# ADR-007: Per-Service Database Ownership Boundaries

- **Status:** Accepted
- **Date:** 2026-12-20

## Context
Sharing one central database indiscriminately across 13 microservices encourages tight coupling, hidden cross-service table joins, and SQLite write-lock contention locally.

## Decision
Each Northstar microservice owns exclusively its own ORM tables (`DeclarativeBase`). In local development (`SIMULATOR_DATABASE_URL` unset), `simulator/common/service_db.py` assigns each service an independent SQLite WAL file (`data/sim/<service>.db`). In PostgreSQL deployments, each service targets its dedicated schema (`sim_<service>`). Explicit single-URL overrides remain supported for isolated integration test fixtures.

## Consequences
- Zero cross-service SQL joins are possible; services communicate strictly via HTTP APIs or durable Integration Gateway messages.
- Eliminates SQLite cross-service lock contention during multi-process local runs.
