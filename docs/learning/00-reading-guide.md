# PulseTrace Engineering Learning Guide

This project is designed to be read, challenged, and understood — not just run.

## Reading Order
1. [01-backend-and-api-design.md](01-backend-and-api-design.md) — Layering, FastAPI dependencies, consistent error envelopes, boundary validation.
2. [02-distributed-systems-and-otel.md](02-distributed-systems-and-otel.md) — W3C `traceparent`, distributed context propagation, idempotency keys, saga compensation.
3. [03-database-modelling.md](03-database-modelling.md) — Multi-tenancy, CMDB directed graph tables, Alembic migrations, SQLite WAL vs PostgreSQL.
4. [04-async-outbox-and-sagas.md](04-async-outbox-and-sagas.md) — Transactional outbox, idempotent consumer inbox, bounded retries, DLQ/replay, saga invariants.
5. [05-accounting-and-erp-workflows.md](05-accounting-and-erp-workflows.md) — Three-way matching, balanced double-entry journals, period close gating, BOM production costing.

## Most Important Source Files to Review Manually
| File | Why It Matters |
| --- | --- |
| `simulator/common/telemetry.py` | `FilteringBatchSpanProcessor` + OTel `BatchSpanProcessor` + pooled HTTP export & drop tracking. |
| `simulator/common/service_db.py` | Per-service DB ownership boundary (isolated SQLite files locally, isolated schemas on Postgres). |
| `simulator/common/outbox.py` | Reusable Transactional Outbox + Idempotent Consumer Inbox pattern. |
| `simulator/services/api_gateway/main.py` | O2C saga orchestrator with idempotency keys, reverse compensations, and outbox publishing. |
| `simulator/services/integration_gateway/main.py` | Durable message bus, duplicate suppression, bounded retries, DLQ & replay recovery. |
| `simulator/services/finance_service/main.py` | AR, AP three-way match, double-entry balancing, reconciliation, and period-end close enforcement. |
| `simulator/services/procurement_service/main.py` | End-to-end Procure-to-Pay with approval enforcement and variance recovery. |
| `simulator/services/manufacturing_service/main.py` | BOM validation, raw-material reservation, partial/failed batch handling, and WIP costing. |
| `simulator/tests/test_o2c_reliability.py` | 10-scenario concurrency, timeout, crash, and saga invariant suite. |
