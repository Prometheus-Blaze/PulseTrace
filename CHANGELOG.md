# Changelog — PulseTrace Enterprise

All notable changes are documented following Keep a Changelog conventions.

## [1.0.0] — 2026-12-23

### Added
- **Frontend Visual Baseline Restoration (`2b0716f` + Track 7 Architecture):** Restored canonical deep-navy `#080d14` / light surfaces, flat pill status badges, solid rounded sidebar pill, spacious 4×2 Command Centre KPI grid, and responsive root scale (`16px` `<1440px`, `18px` `>=1440px`, `20px` `>=1720px`) while preserving reusable `DataTable`, `ConfirmDialog`, `ToastProvider`, responsive drawer, keyboard focus rings, and zero nested vertical scroll on the Scenario Catalogue. Documented in `docs/design-system.md`.
- **Self-Observability & Platform Health (`/platform-health`):** Thread-safe ring-buffer telemetry store (`backend/app/core/self_telemetry.py`) and endpoints (`GET /api/v1/platform/health`, dev-only `POST /api/v1/platform/self-check`) strictly isolating `pulsetrace_internal` control-plane health from `northstar_enterprise` spans and `external_otlp` (`ext-*`) ingestion.
- **Production Security Hardening:**
  - `HttpOnly` session cookie (`pt_session`) + double-submit CSRF cookie (`pt_csrf` / `X-CSRF-Token`) + `Origin` validation for cookie-authenticated mutations while preserving `Authorization: Bearer` for CLI/API clients.
  - Safe cookie-based SSE streaming (`EventSource(..., { withCredentials: true })`) with zero `?token=` query leakage.
  - Pluggable sliding-window rate limiter (`backend/app/core/rate_limiter.py`) with atomic Redis ZSET backend (`REDIS_URL`) and strict production guard refusing silent in-memory fallback when `ALLOW_IN_MEMORY_RATE_LIMIT=false`, wired across login, admin user management, simulation/fault control, PulseQL, and AI investigation endpoints.
  - Cryptographic audit export (`GET /api/v1/audit/export` returning `application/x-ndjson` with `X-Audit-Chain-Verified`, `X-Audit-Latest-Hash`, `X-Audit-Payload-SHA256`, and `X-Audit-Exported-Count` headers) + `"Export NDJSON"` action on the Audit Log page.
- **Expanded Incident Scenario Catalogue (`v2.0`):** Promoted 18 additional scenarios onto genuine sandbox fault hooks, raising coverage from **29 → 47 EXECUTABLE** scenarios (out of **68 total**, **10 compound**, **21 honestly `DOCUMENTED_ONLY`** for kernel/OS/hardware/browser-specific failures).
- **Benchmark v3 (`evaluation/benchmark_v3.py`):** Explicit Benchmark v2 recall reconciliation, dual generalisation evaluation (`param_generalisation` vs withheld-family `scenario_generalisation`), periodic traffic & missing telemetry controls, **8-tier RCA ablation** including `perturbed_cmdb_graph` (50% CMDB edge drop), confusion matrices, 95% Wilson confidence intervals, and reproducibility manifest. Wired into `POST /api/v1/benchmarks/run` (`suite="v3"`) and Analytics UI.
- **Operational Readiness & Data Lifecycle:**
  - Online SQLite `.backup()` / SHA-256 manifest / restore / `PRAGMA integrity_check` utility (`scripts/backup_restore.py`).
  - Configurable retention policy service (`backend/app/services/retention_service.py`) defaulting to dry-run and strictly preserving immutable SHA-256 hash-chained `audit_events`.
  - Load profiles (`infra/load/locustfile.py`, `infra/load/k6_smoke.js`) and lightweight local Python `httpx` smoke benchmark (`scripts/local_load_smoke.py`).
- **Release Documentation:** `docs/design-system.md`, `docs/data-lifecycle.md`, `docs/demo-script.md`, `RELEASE_NOTES_v1.0.md`, and updated `README.md`.

### Changed
- `backend/app/core/config.py` / `main.py`: Updated application version to `1.0.0`, enabled `allow_credentials=True` for CORS origins, and added request latency/status self-telemetry middleware.
- `frontend/src/pages/SimulationLabPage.tsx`: Separated `Fault State` (`ACTIVE`/`EXPIRED`/`DEACTIVATED`) from live `Target Service Health (15m)` and displayed explicit observation units & counts in the stats bar.
- `frontend/src/lib/api.ts` & `auth.tsx`: Eliminated `localStorage` bearer token storage in favor of `HttpOnly` cookies + `X-CSRF-Token`.

## [0.3.0] — Phase 3 & Track 7 (`68b5faa`, `2b0716f`)
- Conformant OTLP/HTTP JSON & Protobuf receivers (`traces`, `metrics`, `logs`) and independent official OpenTelemetry SDK app (`scripts/independent_otel_app.py`).
- PulseQL static column typing, resilient OpenAI provider adapter with fallback/cost tracking, and Benchmark v2 (101 cases, 4 detector comparisons, 4-tier ablation).
- Security review (`SECURITY_REVIEW.md`), PostgreSQL dialect/Docker profiles/CI workflow, SHA-256 append-only audit chain, and reusable Track 7 UI components.

## [0.2.0] — Phase 2
- 11-role RBAC + Scrypt auth, 68-scenario catalogue (29 executable), Problem/Change/Runbook/SLO workflows, PulseQL v1.0 AST compiler, multi-signal anomaly detector, explainable RCA, and React enterprise workspace.

## [0.1.0] — Phase 0 + Phase 1
- Northstar Industrial Group simulation (13 microservices across O2C, P2P, R2R, Plan-to-Produce), W3C trace propagation, transactional outbox, batched OTel span export, SQLite WAL + Alembic parity.
