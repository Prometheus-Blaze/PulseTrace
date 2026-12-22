# PulseTrace Enterprise — Release Notes v1.0.0

**Release Date:** 2026-12-23  
**Tag:** `v1.0.0`  
**Organization Sandbox:** Northstar Industrial Group (100% synthetic data)

## Highlights

1. **Restored Preferred Visual Design + Modern Reusable UI:** Reinstated the clean deep-navy `#080d14` and crisp light themes, flat status pills, solid sidebar active pill, full-width canvas, and 4×2 Command Centre KPI grid (`docs/design-system.md`), keeping Track 7's `DataTable`, `ConfirmDialog`, `ToastProvider`, responsive mobile drawer, keyboard focus indicators, and unclipped Scenario Catalogue table.
2. **47 Executable Incident Scenarios & Benchmark v3:** Expanded the validated catalogue (`v2.0`) from 29 → **47 executable** scenarios (**68 total**, **10 compound**, **21 honestly `DOCUMENTED_ONLY`**) and added Benchmark v3 with Benchmark v2 recall reconciliation, Parameter vs Scenario (withheld-family) generalisation, **8-tier RCA ablation** (including 50%-perturbed CMDB graph), confusion matrices, Wilson 95% CIs, and a reproducibility manifest.
3. **Production-Grade Auth & Audit Controls:** Switched browser sessions to `HttpOnly` cookies (`pt_session`) + double-submit `X-CSRF-Token` + `Origin` checks, removed `?token=` from SSE streams, added a Redis-ready shared sliding-window rate limiter with strict prod guard, and introduced verified NDJSON SHA-256 audit exports (`GET /api/v1/audit/export`).
4. **Control-Plane Self-Observability (`/platform-health`):** Added isolated internal health telemetry (`API`, `DB`, `pipeline`, `intelligence`, `security/AI`) guaranteed never to pollute Northstar enterprise `telemetry_spans` or RCA rankings.
5. **Backup/Restore, Retention & Load Tooling:** Added online SQLite `.backup()` / SHA-256 manifest verification (`scripts/backup_restore.py`), dry-run-default retention cleanup (`retention_service.py`), external Locust/k6 profiles (`infra/load/`), and local `httpx` smoke runner (`scripts/local_load_smoke.py`).

## Verified Locally vs. External/CI-Only Boundaries

| Capability | Verification Status | Notes |
|---|---|---|
| FastAPI control plane + 13 Northstar services (O2C, P2P, R2R, Plan-to-Produce) | Runtime-verified (local Windows 11) | SQLite WAL + Alembic `0005` |
| 47 executable scenarios, fault injection, isolated evaluator, Benchmark v3 | Runtime-verified | Unit + integration suites |
| HttpOnly cookie auth, CSRF, Origin check, 11-role RBAC, NDJSON audit export | Runtime-verified | Pytest + Playwright Chrome E2E |
| Visual QA across 18 routes (`1920×1080` to `768×1024`, dark & light) | Runtime-verified | Automated Playwright suite |
| OTLP/HTTP JSON & Protobuf receivers + official OTel SDK sample app | Runtime-verified | Tested independently |
| Online SQLite backup/restore + SHA-256 integrity + retention dry-run | Runtime-verified | `test_backup_restore.py` |
| PostgreSQL 16 integration suite | **CI-only (skipped locally)** | `psql` / PostgreSQL not installed on dev host |
| Docker Compose full observability stack | **External host / CI-only** | `docker` not installed on dev host |
| Redis shared rate limiter (`REDIS_URL`) | **Unit-tested with fake Redis** | `redis-server` not installed on dev host |
| Locust / k6 load scripts | **Profiles committed; local `httpx` smoke run** | `locust` / `k6` not installed on dev host |
| Live OpenAI API evaluation | **Skipped (`AI_LIVE_TEST_KEY` unset)** | Mocked provider + fallback fully verified |

## Upgrade Notes
- Browsers now use `pt_session` (`HttpOnly`) + `pt_csrf` cookies automatically; legacy `localStorage` tokens (`pt-auth-token`) are purged on load.
- For production multi-worker deployments, set `PULSETRACE_ENV=production`, `ALLOW_IN_MEMORY_RATE_LIMIT=false`, `AUTH_COOKIE_SECURE=true`, and a valid `REDIS_URL`.
