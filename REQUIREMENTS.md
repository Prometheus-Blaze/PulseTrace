# PulseTrace Enterprise — Requirements Traceability

Status legend: `[x]` Implemented & verified · `[~]` Partially implemented / skeleton ready · `[ ]` Planned in later phase.

## Part I–II: Product Vision & Enterprise Workspace
- [x] Fictional organisation **Northstar Industrial Group** with 5 business units (Commerce, Manufacturing, Supply Chain, Finance, Corporate Services) and 8 teams
- [~] Persistent enterprise navigation covering all modules (6 live views in Milestone 2; future phases honestly marked)
- [~] Enterprise Command Centre (live org, CMDB, all 4 processes, async messages, and job run counts; incident/SLO panels arrive in Phases 4–5)
- [x] Business Process Explorer (all 4 processes — **Order-to-Cash, Procure-to-Pay, Record-to-Report, Plan-to-Produce** — live with stages, transactions, and cross-ID search including `PO-`, `PRD-`, period keys, and `trace_id`)
- [x] CMDB & Service Dependency Explorer (24 CIs across 13 services + external/DB nodes, 50 typed edges, upstream/downstream BFS traversal, interactive SVG view)
- [~] Integration & Job feeds live at `/integrations` and `/jobs` (anomaly/baseline alerting arrives in Phase 4/5)
- [ ] Observability Explorer (unified Prometheus/Tempo/Loki UI — Phase 2/8)
- [ ] Alert Management (dedup, grouping, suppression, correlation — Phase 4)
- [ ] Incident Management (full 9-state lifecycle, P1–P4, tasks, comments, SLAs — Phase 5)
- [ ] Problem Management, Change & Release Management, Runbooks & KB — Phase 5
- [ ] Scenario Laboratory (UI + 60+ catalog + ground-truth evaluation — Phase 3/8)
- [ ] Analytics & Executive Reporting (MTTD/MTTA/MTTR/error budget — Phase 5/8)

## Part III: Controlled Enterprise Environment (Phase 1a + 1b)
- [x] **13 independently running FastAPI microservices** with isolated per-service DB ownership (`ADR-007`)
- [x] Batched OpenTelemetry span export via `BatchSpanProcessor` + persistent connection pooling + graceful shutdown
- [x] Real cross-service HTTP calls & async Integration Gateway hops preserving W3C `traceparent`
- [x] Transactional outbox (`sim_outbox_events`), idempotent consumers (`sim_inbox_consumed`), bounded retries, DLQ, and replay
- [x] Complete executable **Order-to-Cash**, **Procure-to-Pay** (with 3-way match variance & recovery), **Record-to-Report** (with unbalanced/unposted guards & period close), and **Plan-to-Produce** (BOMs, shortages, partial yield, batch failure & recovery, costing)
- [x] Service-group selective startup (`--group core|o2c|p2p|r2r|m2p|all`) respecting 8 GB host RAM
- [x] Docker Compose manifest for all 13 services + PostgreSQL + OTel stack *(prepared; pending Docker host runtime check)*

## Part IV–XV: Upcoming Phases & Governance
- [ ] Scenario catalogue (>=60 definitions, >=20 executable fault scenarios) — Phase 3
- [ ] Ground-truth isolation from detection/RCA/AI subsystems — Phase 3 (`ADR-005`)
- [ ] Deterministic anomaly detection, event correlation, blast-radius scoring — Phase 4
- [ ] Explainable root-cause ranking — Phase 6
- [ ] PulseQL typed investigation DSL & AI synthesis — Phase 7 (`ADR-004`)
- [x] Consistent API error envelope, Pydantic validation, append-only audit API, Alembic `0001`+`0002` migrations
- [~] PostgreSQL integration test harness (`@pytest.mark.postgres` in `backend/tests/test_postgres_integration.py`; **not yet runtime-verified** against a live Postgres server on this host)
- [ ] RBAC authentication & 11-role enforcement — Phase 5
- [ ] Independent OpenTelemetry Demo validation & benchmark suite — Phase 9
