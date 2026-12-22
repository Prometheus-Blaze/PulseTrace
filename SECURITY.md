# PulseTrace Enterprise — Security Policy & Architecture Controls

## 1. Core Security Principles

1. **No secrets in source control:** `.env` is gitignored. `.env.example` contains only non-sensitive placeholders and local development URIs. LLM API keys (`AI_API_KEY`) and database credentials remain strictly server-side.
2. **Synthetic data only:** Northstar Industrial Group uses strictly synthetic orders, SKUs, payments, invoices, teams, and users. No real PII, cardholder data, or external credentials exist anywhere in the repository.
3. **Browser boundary:** Database URLs, scrypt password hashes, session token hashes, and LLM provider API keys are never exposed via `VITE_*` variables or API responses.
4. **Defensive error handling:** Internal stack traces, SQL queries, and filesystem paths are never returned in HTTP error responses. Errors follow a structured envelope with a request correlation ID.
5. **Input validation at every boundary:** All API payloads, query parameters, and cross-service HTTP responses are validated with Pydantic v2 schemas.

## 2. Fault-Injection & Runbook Safety Guardrails

- Fault injection is disabled by default (`SIMULATOR_FAULT_INJECTION_ENABLED=false`) and requires explicit `SIMULATOR_ENVIRONMENT_TAG=local-sandbox` opt-in on loopback simulator targets with bounded TTL auto-rollback.
- Runbook execution rejects arbitrary shell or SQL strings and restricts steps to explicitly allowlisted local-sandbox actions (`ALLOWLISTED_RUNBOOK_ACTIONS`). High-impact runbooks (`requires_approval=true`) pause at `PendingApproval` until approved by an authorized SRE, Platform Operations Engineer, Incident Commander, or Enterprise Administrator.

## 3. PulseQL & AI Security Boundaries

- **Zero raw SQL from prompts or users:** Natural language and PulseQL text parse strictly into a typed Pydantic v2 `PulseQLQuerySpec` v1.0 AST.
- **Closed allowlists & ground-truth isolation:** Only approved entities (`services`, `incidents`, `alerts`, `traces`, `logs`, `metrics`, `processes`, `transactions`, `changes`, `jobs`, `integrations`, `problems`, `runbooks`) and approved columns may be referenced. `users`, `auth_sessions`, `fault_injections`, `evaluation_ground_truth`, and `audit_events` are blocked (`PULSEQL_SECURITY_VIOLATION`).
- **Complexity & resource bounds:** Max AST expression depth = `5`, max predicates = `20`, max returned rows = `500`, bounded time windows (`1..10080` min), query timeout check = `5s`, and mandatory `organization_id` tenant scoping.
- **Human-in-the-loop:** AI investigations never mutate state automatically; proposed mitigations persist as `AIActionProposal(status="PENDING_APPROVAL")` requiring `ai:approve_action` permission.
- **Audit trail:** Every `EXECUTED` and `BLOCKED` PulseQL compilation, AI investigation, and proposal decision is logged immutably (`pulseql_audit_logs` + `audit_events`).

## 4. Authentication & 11-Role RBAC

- **Zero default plaintext passwords:** `seed_northstar` seeds the 11 enterprise roles with `password_hash=None`. Initial admin password must be configured via `POST /api/v1/auth/bootstrap` (valid only once while zero users have passwords) or `scripts/bootstrap_admin.py`.
- **Memory-hard password hashing:** `hashlib.scrypt` (`n=16384, r=8, p=1`) with unique 16-byte random salts and `hmac.compare_digest` verification.
- **Hardened session lifecycle:** Cryptographic tokens (`ptk_*`) stored as SHA-256 hashes in `auth_sessions` (`expires_at` configurable, atomic bootstrap serialization, sliding-window login rate limiting returning HTTP `429`, `POST /auth/change-password` and `POST /auth/rotate-session` token revocation, and automatic invalidation on logout, role change, or deactivation).
- **Multi-organization tenant isolation:** Authenticated requests bind dynamically to the user's owning tenant (`Organization`) and reject cross-tenant `X-Organization-Slug` spoofing (`HTTP 403`).
- **SHA-256 Hash-Chained Audit Log:** Migration `0005` adds `sequence_no`, `prev_hash`, and `event_hash` verified via `GET /api/v1/audit/verify`, alongside ORM mutation/deletion blocks (`SECURITY_REVIEW.md`).
- **Optional OTLP Ingest Authentication:** Configuring `PULSETRACE_INGEST_TOKEN` requires `X-PulseTrace-Ingest-Token` or bearer auth on telemetry ingestion routes (`otlp_max_payload_bytes` defaults to `5 MiB`).
