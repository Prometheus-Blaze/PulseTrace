# PulseTrace Enterprise — Engineering Roadmap

| Phase | Milestone | Status | Exit Criteria |
| --- | --- | --- | --- |
| **Phase 0** | Architecture & foundation | **Done (v0.1.0)** | Repo structure, ADRs, docs, FastAPI backend skeleton, Alembic migration `0001`, Northstar seed, `TelemetryStore` interface, Docker/OTel configs, React/TS/Vite shell, passing tests & build. |
| **Phase 1a** | Order-to-Cash vertical slice | **Done (v0.1.0)** | 6 independent FastAPI services (`api_gateway`, `order`, `inventory`, `payment`, `warehouse`, `finance`), real HTTP + W3C `traceparent`, DB persistence, idempotent payment, seeded generator, passing multi-process integration test. |
| **Phase 1a+1b** | Telemetry hardening & 13-service enterprise expansion | **Done (v0.2.0)** | `BatchSpanProcessor` + pooled HTTP export (measured 7.7x O2C speedup), 10 O2C reliability tests, per-service isolated DBs, transactional outbox + DLQ/replay (`integration-gateway`, `notification`, `customer-portal`), full **Procure-to-Pay**, **Record-to-Report**, and **Plan-to-Produce** workflows across all 13 services, migration `0002`, selective `--group` startup, opt-in Postgres test harness. |
| **Phase 2** | Telemetry infrastructure | Planned | Run OTel Collector + Prometheus + Tempo + Loki (via Docker host); implement real `PrometheusAdapter`, `TempoAdapter`, `LokiAdapter` behind `TelemetryStore`; trace-to-log & trace-to-metric correlation. |
| **Phase 3** | Scenario Laboratory | Planned | JSON/YAML catalogue of >=60 scenarios (12 categories + compound); >=20 executable isolated fault injectors with auto-recovery & hard TTL; immutable ground-truth store isolated from detection/AI. |
| **Phase 4** | Incident intelligence | Planned | Ingestion pipeline, static/rolling/EWMA/percentile anomaly detection, alert deduplication/grouping/suppression, automatic incident generation, CMDB blast-radius & affected-transaction linkage. |
| **Phase 5** | Enterprise workflow & governance | Planned | JWT/session auth + 11-role RBAC, 9-state incident workflow, P1–P4 SLA/SLO/error budgets, problem management, change management, job & integration monitors, runbooks, audit completion. |
| **Phase 6** | Root-cause investigation engine | Planned | Multi-signal explainable ranker (temporal precedence, dependency graph, trace latency share, error propagation, change proximity, history) separating facts, derived findings, suspected causes, hypotheses. |
| **Phase 7** | PulseQL & AI investigation | Planned | Typed PulseQL AST + Pydantic validator (max depth 5, closed allowlist, read-only parameterised planner), >=15 compiler/SQLi security tests, evidence-first synthesis, abstention, human approval gate, cost limits. |
| **Phase 8** | Full enterprise interface | Planned | Complete interactive views for all 13 modules (dependency graph explorer, trace waterfall, process flow diagram, alert inbox, incident war room, scenario lab, analytics dashboards). |
| **Phase 9** | Independent validation & benchmarks | Planned | Ingest official OpenTelemetry Demo without custom app rules; run baseline vs statistical vs correlation vs combined benchmarks; publish machine-readable JSON + report. |
| **Phase 10** | Quality, security & deployment | Planned | Playwright E2E suite, security audit, load/failure testing, GitHub Actions CI, clean-reset verification, portfolio demo walkthrough. |

## Milestone Log

### Milestone 1 (2026-12-20) — Phase 0 + Phase 1a
- Established monorepo layout, ADRs (`ADR-001`..`ADR-006`), architecture docs, learning guides, and evaluation methodology.
- Built PulseTrace backend control plane, Alembic migration `0001`, Northstar seed, CMDB graph API, Business Process Explorer, and 6-service Order-to-Cash multi-process slice.

### Milestone 2 (2026-12-20) — Phase 1a Hardening + Phase 1b Expansion
- Replaced synchronous per-span exporter with `FilteringBatchSpanProcessor` + OpenTelemetry `BatchSpanProcessor` + persistent pooled `httpx.Client` (mean O2C latency dropped from `6034.25 ms` to `782.04 ms` across 10 benchmark orders with 100% span completeness).
- Added 10 O2C reliability & invariant tests (duplicate order idempotency, double capture/compensation prevention, concurrency oversell prevention, payment timeout, inventory unavailability, warehouse failure + payment refund, mid-workflow process termination, ledger consistency).
- Expanded Northstar to **13 independent microservices** with per-service DB ownership boundaries (`ADR-007`), transactional outbox + durable `integration-gateway` with bounded retries/DLQ/replay (`ADR-008`), and selective `--group` startup (`ADR-009`).
- Implemented and verified **Order-to-Cash**, **Procure-to-Pay**, **Record-to-Report**, and **Plan-to-Produce** end-to-end across real OS subprocesses, Alembic migration `0002`, live frontend Integration & Jobs views, and opt-in PostgreSQL integration tests.
