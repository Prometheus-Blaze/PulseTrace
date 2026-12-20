# PulseTrace Enterprise — Requirements Traceability

Status legend: `[x]` Implemented & verified · `[~]` Partially implemented / skeleton ready · `[ ]` Planned in later phase.

## Part I–II: Product Vision & Enterprise Workspace
- [x] Fictional organisation **Northstar Industrial Group** with 5 business units (Commerce, Manufacturing, Supply Chain, Finance, Corporate Services)
- [~] Persistent enterprise navigation covering all 13 modules (4 live in Phase 0/1; remaining honestly labeled with planned phase)
- [~] Enterprise Command Centre (live org, CMDB, Order-to-Cash, and DB readiness summaries; incident/SLO panels arrive in Phases 4–5)
- [~] Business Process Explorer (4 templates seeded; Order-to-Cash wired end-to-end with live transactions, stage events, and ID search)
- [~] CMDB & Service Dependency Explorer (nodes, typed directed relationships, upstream/downstream BFS traversal, interactive SVG dependency view)
- [ ] Observability Explorer (metrics/logs/traces unified UI — Phase 2/8)
- [ ] Alert Management (dedup, grouping, suppression, correlation — Phase 4)
- [ ] Incident Management (full 9-state lifecycle, P1–P4, tasks, comments, SLAs — Phase 5)
- [ ] Problem Management (known errors, workarounds, recurrence links — Phase 5)
- [ ] Change & Release Management (approvals, risk, deployment correlation — Phase 5)
- [ ] Job & Automation Monitoring (baselines, missed/delayed/overlapping jobs — Phase 5)
- [ ] Integration & Exception Monitoring (DLQ, retries, schema mismatch — Phase 5)
- [ ] Knowledge & Runbook Management (SOPs, prerequisites, approvals — Phase 5)
- [ ] Scenario Laboratory (UI + runner + evaluation — Phase 3/8)
- [ ] Analytics & Executive Reporting (MTTD/MTTA/MTTR/error budget — Phase 5/8)

## Part III: Controlled Enterprise Environment
- [x] Phase 1 vertical slice: 6 independently running FastAPI services (`api_gateway`, `order_service`, `inventory_service`, `payment_service`, `warehouse_service`, `finance_service`)
- [x] Real cross-service HTTP calls with W3C `traceparent` context propagation & OpenTelemetry SDK spans
- [x] Transactional Order-to-Cash data persistence (orders, SKU stock reservations, idempotent payments, shipments, invoices, accounting journal entries)
- [x] Seeded deterministic synthetic order generator
- [ ] Remaining 6 Northstar services (Customer Portal, Procurement, Integration Gateway, Notification, Scheduled Job Processor, Analytics) — Phase 1b/2
- [x] Docker Compose manifest for PostgreSQL + OTel Collector + Prometheus + Tempo + Loki + services *(prepared; pending Docker host runtime check)*

## Part IV–VI: Incident Intelligence, Analytics & AI
- [ ] Scenario catalogue (>=60 definitions, >=20 executable fault scenarios) — Phase 3
- [ ] Ground-truth isolation from detection/RCA/AI subsystems — Phase 3 (ADR-005 defined)
- [ ] Deterministic anomaly detection, event correlation, blast-radius scoring — Phase 4
- [ ] Explainable root-cause ranking distinguishing facts/findings/hypotheses — Phase 6
- [ ] PulseQL typed investigation DSL (depth <= 5, allowlist, parameterised, >=15 security tests) — Phase 7 (design & ADR-004 defined)
- [ ] Evidence-first AI assistant with abstention, human approval, cost controls, graceful fallback — Phase 7

## Part VII–XV: Governance, Quality & Validation
- [x] Consistent API error envelope & boundary validation (Pydantic v2)
- [x] Append-only audit events table & API (no mutation/delete endpoints)
- [x] Alembic database migrations tested from empty DB
- [x] Structured JSON logging with correlation/trace IDs and no secret leakage
- [ ] RBAC authentication & 11 organisational roles enforcement — Phase 5 (role taxonomy seeded)
- [ ] SLA/SLO & error-budget calculation engine — Phase 5
- [ ] Independent OpenTelemetry Demo integration — Phase 9
- [ ] Reproducible benchmark report (static vs statistical vs correlation vs combined) — Phase 9
- [ ] Full Playwright E2E tests, load testing & CI pipeline — Phase 10

## Environment Constraints Identified (Initial Audit)
- Host OS: Windows 11 Home Single Language, 8 GB RAM (~480 MB free during initial audit), 124 GB free disk.
- Installed: Python 3.13.14, Node 22.19.0, npm 10.9.3, Git.
- **Not installed**: Docker, Docker Compose, PostgreSQL (`psql`), `uv`, `pnpm`.
- Mitigation: ADR-002 (dual PostgreSQL/SQLite WAL support via SQLAlchemy 2.0 + Alembic) and ADR-006 (lightweight local multi-process runner using real separate FastAPI OS processes).
