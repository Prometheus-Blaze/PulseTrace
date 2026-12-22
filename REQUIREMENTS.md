# PulseTrace Enterprise — Requirements Traceability

Status legend: `[x]` Implemented & verified locally · `[~]` Implemented & partially verified locally (external infra/key required for full runtime run).

## Part I–II: Product Vision & Enterprise Workspace
- [x] Fictional organisation **Northstar Industrial Group** with 5 business units, 8 teams, and all 11 enterprise roles
- [x] Persistent full-workspace enterprise navigation across all active modules (with dark/light mode and keyboard-accessible controls)
- [x] Enterprise Command Centre with live health, process health, incidents, service matrix, audit feed, transactions, integrations, jobs, and simulation status
- [x] Business Process Explorer covering **Order-to-Cash**, **Procure-to-Pay**, **Record-to-Report**, and **Plan-to-Produce** with cross-ID search
- [x] Live Service Topology & CMDB (24 CIs, 50 typed edges, upstream/downstream BFS traversal + live runtime telemetry edges & incident overlay)
- [x] Live Observability Explorer (SSE real-time stream + time windows + trace waterfall inspection)
- [x] Alert Inbox (deduplication by fingerprint, severity, occurrence tracking, correlation to incidents)
- [x] Incident Management (9-state lifecycle `New -> Closed`, comments, timeline, evidence, RCA, contextual cross-links to Problems/Changes/Runbooks/PulseQL/Transactions)
- [x] Problem Management (`PRB-*`, known errors, workarounds, corrective actions, bidirectional recurring incident linking)
- [x] Change & Release Management (`CHG-*`, risk/category, `Change Manager` RBAC approval gate, deployment, rollback, incident hypothesis correlation)
- [x] Knowledge & Runbook Management (`RBK-*` versioned SOPs, allowlisted sandbox action catalog, human approval gate before mutating execution)
- [x] Analytics, SLOs & Error Budgets (MTTD, MTTA, MTTR, recurrence, severity dist, SLO attainment vs SLA compliance, error budget consumed %, CSV export, Executive vs Engineering view)

## Part III–IV: Simulation, Scenario Library & Isolation
- [x] **13 independently running FastAPI microservices** (`--group core|o2c|p2p|r2r|m2p|all`) + batched OTel span export + transactional outbox/DLQ
- [x] Validated JSON Scenario Catalogue containing **68 scenarios** across all **12 categories** (**29 `EXECUTABLE`** including **5 compound multi-fault scenarios**, **39 `DOCUMENTED_ONLY`**)
- [x] Strict ADR-005 ground-truth isolation (`analytics/` never accesses `FaultInjection` or `EvaluationGroundTruth`, verified statically & dynamically)
- [x] Recovery validation requiring `>= 2` consecutive healthy windows and minimum independent traces (`INSUFFICIENT_DATA` vs `PASS`, 95% bootstrap CIs)

## Part V–VII: Analytical Engine, Benchmarks, PulseQL & RBAC
- [x] Multi-signal anomaly detector (EWMA, rolling median/stddev, p95/error/traffic/job/integration/process signals, single-outlier noise suppression)
- [x] Explainable multi-signal RCA (temporal precedence, trace self-time attribution, observed+CMDB edges, DB delay evidence, `ChangeRequest` correlation hypotheses, observed vs CMDB blast radius)
- [x] Benchmark v2 (`101` runs across `dev` / `calibration` / `held_out_test` splits, 4 detection strategies, 4 progressive RCA ablation tiers, & SQLite WAL vs in-memory performance disclosure)
- [x] Security hardening (`SECURITY_REVIEW.md`): locked admin bootstrap, login rate limiting, password/session rotation, cross-tenant `403` isolation, SHA-256 hash-chained audit verification (`GET /audit/verify`), 11-role x 12-category test matrix
- [x] PulseQL v1.0 typed DSL compiler (strong SQLite/PostgreSQL type validation, depth `<= 5`, closed allowlists, immutable audit log, AI evaluation suite across 10 curated questions, mocked OpenAI timeout/429/401/cost harness)
- [~] External LLM provider integration (`AI_PROVIDER`/`AI_API_KEY` server-side adapter verified under mocked transport tests; live external key smoke test skipped when `AI_LIVE_TEST_KEY` unset)

## Part VIII–XI: Interoperability, Portability & Tests
- [x] Conformant OTLP/HTTP `application/x-protobuf` and `application/json` ingestion across **Traces, Metrics, and Logs** (`POST /api/v1/telemetry/otlp/v1/{traces,metrics,logs}`) with payload size bounds (`413`), media validation (`415`), optional ingest token auth, and standalone official `opentelemetry-sdk` verification (`scripts/independent_otel_app.py`)
- [~] PostgreSQL 16 & Docker Compose deployment profiles (`infra/docker/docker-compose.yml`, `nginx.conf`, `.github/workflows/ci.yml`, and `test_postgres_integration.py` authored and dialect-compiled locally; runtime PostgreSQL/container execution deferred to CI runner or Docker host because Docker and PostgreSQL are not installed locally)
