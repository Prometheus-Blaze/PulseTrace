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
- [x] Reproducible multi-scenario Benchmark Suite comparing static baseline vs statistical EWMA vs combined RCA (Precision, Recall, F1, FPR, Top-1, Top-3, MRR, Compound accuracy, JSON + Markdown reports)
- [x] Scrypt password hashing + revocable bearer sessions (`POST /api/v1/auth/bootstrap`, `login`, `logout`, `users`) enforcing all 11 enterprise roles authoritatively in FastAPI
- [x] Typed PulseQL v1.0 DSL compiler (max depth 5, max 20 predicates, 500 row cap, closed allowlist, bound SQLAlchemy parameters, tenant isolation, immutable audit log, 31 compiler/security/AI tests)
- [x] Evidence-first AI assistant with Facts/Findings/Hypotheses separation, automatic abstention on empty evidence, human-approved `AIActionProposal` gate, and honest `deterministic_rule_mapper` fallback
- [~] External LLM provider integration (`AI_PROVIDER`/`AI_API_KEY` server-side adapter implemented; runtime verification deferred until external provider API key supplied)

## Part VIII–XI: Interoperability, Portability & Tests
- [x] OTLP/HTTP JSON ingestion (`POST /api/v1/telemetry/otlp/v1/traces`) + `resource_attributes` `service.name` normalization + standalone `scripts/external_otel_producer.py` verified via generic detector/RCA
- [~] Official multi-container Docker OpenTelemetry Demo & PostgreSQL live verification (`test_postgres_integration.py` + `docs/interoperability.md` prepared; skipped locally because Docker & PostgreSQL are not installed on host)
