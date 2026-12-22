# Production Environment Variable Reference

Never commit real secrets. Set values exclusively through the hosting dashboard or secrets manager.

## 1. Backend Control Plane (`pulsetrace-backend`)

| Variable | Required in Prod | Safe Example / Guidance |
|---|---|---|
| `PULSETRACE_ENV` | Yes | `production` |
| `DATABASE_URL` | Yes | `postgresql+psycopg://<user>:<password>@<host>:5432/<db>?sslmode=require` |
| `SIMULATOR_DATABASE_URL` | Yes | Same PostgreSQL URI (isolated per-service schemas created automatically) |
| `REDIS_URL` | Yes | `rediss://default:<token>@<host>:6379` |
| `ALLOW_IN_MEMORY_RATE_LIMIT` | Yes | `false` (strict guard fails startup if Redis is missing) |
| `AUTH_COOKIE_SECURE` | Yes | `true` (requires HTTPS termination) |
| `AUTH_COOKIE_SAMESITE` | Yes | `lax` (works with same-origin Vercel `/api` rewrite) |
| `PULSETRACE_CORS_ORIGINS` | Yes | `https://<your-vercel-domain>` (comma-separated, no trailing slash) |
| `PULSETRACE_INGEST_TOKEN` | Yes | 32+ random bytes (required on `/telemetry/ingest` & `/telemetry/otlp/v1/*`) |
| `SIMULATOR_FAULT_INJECTION_ENABLED` | Yes | `false` by default (enable only on an isolated demo sandbox) |
| `SIMULATOR_ENVIRONMENT_TAG` | Yes | `production` (fault hooks remain blocked unless explicitly sandboxed) |
| `AI_PROVIDER` | Optional | `disabled` (explicit deterministic fallback) or `openai` |
| `AI_API_KEY` | Optional | Provider secret (never logged or returned to clients) |
| `AI_MODEL` | Optional | e.g., `gpt-4o-mini` |

## 2. Internal Microservice URLs (Private Network)

Override every default `127.0.0.1:8101..8113` with internal DNS / private hostnames on your container platform:

`PULSETRACE_API_URL`, `API_GATEWAY_URL`, `ORDER_SERVICE_URL`, `INVENTORY_SERVICE_URL`, `PAYMENT_SERVICE_URL`, `WAREHOUSE_SERVICE_URL`, `FINANCE_SERVICE_URL`, `CUSTOMER_PORTAL_URL`, `PROCUREMENT_SERVICE_URL`, `INTEGRATION_GATEWAY_URL`, `NOTIFICATION_SERVICE_URL`, `JOB_SCHEDULER_URL`, `ANALYTICS_SERVICE_URL`, `MANUFACTURING_SERVICE_URL`.

## 3. Frontend (`frontend/` on Vercel)

| Variable | Value |
|---|---|
| `VITE_API_BASE_URL` | Leave **unset** or empty (`""`) when using a same-origin Vercel `/api/*` rewrite (zero `127.0.0.1` baked into `dist/`). |

Do **not** place any secrets, tokens, or `DATABASE_URL` in `VITE_*` variables — Vite bundles them into public browser JavaScript.
