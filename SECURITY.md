# PulseTrace Enterprise — Security Policy & Architecture Controls

## 1. Core Security Principles

1. **No secrets in source control:** `.env` is gitignored. `.env.example` contains only non-sensitive placeholders and local development URIs. Production deployments must inject secrets via environment/secret manager.
2. **Synthetic data only:** Northstar Industrial Group uses strictly synthetic orders, SKUs, payments, invoices, teams, and users. No real PII, cardholder data, or external credentials exist anywhere in the repository.
3. **Browser boundary:** Database URLs, internal service tokens, and LLM provider API keys are strictly server-side and never exposed via `VITE_*` variables or API responses.
4. **Defensive error handling:** Internal stack traces, SQL queries, and filesystem paths are never returned in HTTP error responses. Errors follow a structured envelope with a request correlation ID.
5. **Input validation at every boundary:** All API payloads, query parameters, and cross-service HTTP responses are validated with Pydantic v2 schemas.

## 2. Fault-Injection Safety Guardrails (Phase 3+)

Fault injection in the Scenario Laboratory is strictly constrained:
- Disabled by default (`SIMULATOR_FAULT_INJECTION_ENABLED=false`).
- Requires explicit `SIMULATOR_ENVIRONMENT_TAG=local-sandbox` opt-in.
- Refuses to operate against arbitrary URLs or non-loopback/non-compose targets.
- Every fault requires a bounded TTL (automatic rollback timer) and bounded severity parameters.
- All fault invocations and recoveries will emit immutable audit events.

## 3. PulseQL & AI Security Boundaries (Phase 7+)

- **Zero raw LLM-generated SQL:** Models output only a typed PulseQL specification validated against a strict Pydantic schema.
- **Closed allowlist:** Permitted entities, columns, aggregations, and operators are explicitly enumerated in code.
- **Complexity & resource bounds:** Initial max AST expression depth = 5, max returned rows = 500, bounded time windows, per-query timeout = 5s.
- **Parameterised read-only execution:** All predicates compile to bound SQL parameters against read-only interfaces.
- **Human-in-the-loop:** Any state-changing remediation or operational action requires explicit authenticated human approval.
- **Prompt-injection hygiene:** Logs, incident comments, and external telemetry strings are treated as untrusted data — never concatenated into executable instructions or SQL.

## 4. Auditability

- `audit_events` is append-only through the application API (only `GET` list endpoints are exposed; no `PUT`, `PATCH`, or `DELETE` routes exist).
- Structured logs redact known credential keys (`password`, `token`, `secret`, `api_key`, `authorization`, `cookie`).

## 5. Authentication & RBAC Roadmap

- Phase 0/1 seeds the 11 organisational roles and synthetic user records **without storing plaintext passwords or fake active credentials**.
- Phase 5 adds Argon2id password hashing, signed short-lived access tokens, server-side RBAC enforcement at org/team/resource boundaries, and login audit events.
- Until Phase 5 auth is active, bind local servers strictly to `127.0.0.1` — **do not expose Phase 0/1 dev servers to the public internet**.
