# PulseTrace Engineering Learning Guide

This project is designed to be read, challenged, and understood — not just run.

## Reading Order for Milestone 1 (Phase 0 + Phase 1a)
1. [01-backend-and-api-design.md](01-backend-and-api-design.md) — Layering, FastAPI dependencies, consistent error envelopes, boundary validation.
2. [02-distributed-systems-and-otel.md](02-distributed-systems-and-otel.md) — W3C `traceparent`, distributed context propagation, idempotency keys, saga compensation.
3. [03-database-modelling.md](03-database-modelling.md) — Multi-tenancy, CMDB directed graph tables, Alembic migrations, SQLite WAL vs PostgreSQL.

## Most Important Source Files to Review Manually
| File | Why It Matters |
| --- | --- |
| `backend/app/core/errors.py` | Single unified error contract across every endpoint. |
| `backend/app/db/models.py` | Relational model connecting org → CMDB → business processes → transactions → audit. |
| `backend/app/services/cmdb_service.py` | BFS graph traversal for upstream/downstream dependencies (foundation of blast radius). |
| `backend/app/services/process_service.py` | Cross-identifier search (`order_id`, `invoice_id`, `payment_id`, etc.) and stage event recording. |
| `backend/app/adapters/telemetry_store.py` | Adapter boundary decoupling the product from specific telemetry backends. |
| `simulator/common/telemetry.py` | How OpenTelemetry injects/extracts W3C `traceparent` across real HTTP calls. |
| `simulator/services/api_gateway/main.py` | Order-to-Cash orchestrator with compensation when downstream steps fail. |
| `simulator/services/payment_service/main.py` | Idempotency-key pattern preventing double-charging on retries. |
| `simulator/services/inventory_service/main.py` | Atomic conditional stock reservation preventing overselling. |
| `simulator/tests/test_order_to_cash_slice.py` | Real multi-process integration test proving identical `trace_id` across 6 OS processes. |
