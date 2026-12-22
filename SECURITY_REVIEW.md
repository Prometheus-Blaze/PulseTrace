# PulseTrace Enterprise — Phase 3 Security Review & Hardening Report

## 1. Review Scope

This security review audited PulseTrace's control-plane authentication, session persistence, bootstrap mechanics, 11-role RBAC enforcement, multi-organization tenant boundaries, audit log integrity, PulseQL query compiler, runbook action catalog, OTLP ingestion boundary, and AI assistant tool gate.

---

## 2. Verified Findings, Severity, and Remediations Implemented

| ID | Severity | Finding in Phase 2 Baseline | Remediation Implemented in Phase 3 | Verification Status |
|---|---|---|---|---|
| **SEC-01** | High | `get_current_user` and `get_default_org` hardcoded `northstar-industrial`, preventing true multi-organization tenant isolation and failing to reject spoofed `X-Organization-Slug` headers when authenticated. | `backend/app/core/rbac.py` and `backend/app/api/deps.py` now bind authenticated requests dynamically to `user.organization_id`, verify `sess.organization_id == user.organization_id`, and return `HTTP 403` when `X-Organization-Slug` mismatches the token's tenant. | **Verified** (`test_cross_organization_tenant_isolation_and_spoof_rejection`) |
| **SEC-02** | High | Concurrent `POST /api/v1/auth/bootstrap` requests lacked atomicity (TOCTOU race could let two parallel requests bootstrap passwords). | Added thread serialization (`_BOOTSTRAP_LOCK`) plus PostgreSQL row locking (`SELECT ... FOR UPDATE` on `Organization`) prior to checking existing credentialed users inside `backend/app/api/v1/auth.py`. | **Verified** (`test_session_expiry_rotation_password_change_and_rate_limit`) |
| **SEC-03** | Medium | Missing login brute-force throttling, missing self-service password change / session rotation endpoints, and stale sessions remained valid after role downgrade or deactivation. | Added configurable sliding-window rate limiter (`AUTH_RATE_LIMIT_MAX_ATTEMPTS`, HTTP `429` + `Retry-After` + audit), `POST /auth/change-password`, `POST /auth/rotate-session`, automatic `revoke_user_sessions` on deactivation/role change, and self-demotion guard. | **Verified** (`test_session_expiry_rotation_password_change_and_rate_limit`) |
| **SEC-04** | Medium | `AuditEvent` lacked cryptographic tamper detection across rows and allowed ORM-level updates/deletes if bypassed outside API handlers. | Added migration `0005` (`sequence_no`, `prev_hash`, `event_hash`), automatic `Session.before_flush` SHA-256 hash chaining, `before_update`/`before_delete` ORM blocks, and `GET /api/v1/audit/verify`. | **Verified** (`test_audit_hash_chain_verification_runbook_injection_and_ai_prompt_safety`) |
| **SEC-05** | Medium | `Settings.pulsetrace_ingest_token` existed in config but `/telemetry/ingest` and `/telemetry/otlp/v1/*` did not validate ingest tokens or enforce strict OTLP payload size caps. | Wired token check when `PULSETRACE_INGEST_TOKEN` is set (`HTTP 401` on invalid/missing token) and bounded request size (`otlp_max_payload_bytes`, `HTTP 413`). | **Verified** (Track 3 conformance tests) |
| **SEC-06** | Low | `POST /api/v1/organizations` lacked explicit admin permission coverage (`organization:manage`) for configuring additional synthetic enterprises. | Added `GET /api/v1/organizations` and `POST /api/v1/organizations` gated strictly on `organization:manage` (`Enterprise Administrator` only). | **Verified** (`test_11_role_rbac_permission_matrix_across_12_categories`) |

---

## 3. Existing Controls Verified Sound

- **Password Storage:** Memory-hard `hashlib.scrypt` (`N=16384`, `r=8`, `p=1`) with per-password 16-byte random salt and `hmac.compare_digest` verification.
- **Token Storage:** 256-bit `secrets.token_urlsafe(32)` bearer tokens stored exclusively as SHA-256 digests in `auth_sessions`; raw tokens are never stored in DB or logged in audit entries.
- **PulseQL Security Boundaries:** Closed 13-entity allowlist, 10 explicitly blocked entities (`users`, `auth_sessions`, `fault_injections`, `evaluation_ground_truth`, `audit_events`, etc.), depth cap (`<= 5`), row cap (`<= 500`), parameterized SQLAlchemy Core statements, and complete `PulseQLAuditLog` persistence.
- **Runbooks & AI Action Proposals:** Shell commands and arbitrary SQL are rejected (`HTTP 422`); AI-proposed mitigations are queued as `PENDING_APPROVAL` and require `ai:approve_action` human approval.
- **Fault Injection Guard:** Disabled by default unless explicitly enabled for `local-sandbox`.

---

## 4. Remaining Risks & Deployment Guidance (Honest Limitations)

1. **Application-Layer Audit Chain vs. External WORM Storage:** While `event_hash` detects accidental edits or single-row SQL mutations via `GET /audit/verify`, a host/DBA attacker possessing direct DB superuser credentials could rewrite rows and recompute the entire SHA-256 chain. Production deployments must stream audit events synchronously to external immutable storage (e.g., S3 Object Lock, SIEM, or append-only syslog).
2. **In-Memory Sliding Window Rate Limiter:** Login attempt buckets (`_FAILED_LOGINS`) live per worker process. Multi-worker production deployments must back rate limiting with shared Redis counters.
3. **Browser Token Persistence:** The React SPA stores short-lived bearer tokens in `localStorage` for local sandbox inspection and SSE authentication (`?token=`). Hardened internet-facing deployments should transition web sessions to `HttpOnly; Secure; SameSite=Strict` cookies and avoid query-string bearer tokens on SSE streams.
4. **TLS Termination:** Uvicorn local processes serve plain HTTP on localhost; production deployments require TLS termination at the reverse proxy / ingress layer.

---

## 5. Version 1.0.0 Hardening Addendum

Two items listed in Section 4 above have been addressed in **v1.0.0**:

- **Browser Sessions & SSE Auth (Resolved):** Web sessions now use `HttpOnly` cookie `pt_session` + double-submit `pt_csrf` (`X-CSRF-Token`) + `Origin` validation on cookie-authenticated mutations. Raw bearer tokens are no longer stored in `localStorage` or passed via `?token=` on SSE streams (`EventSource(..., { withCredentials: true })`). `Authorization: Bearer` remains supported for CLI/API clients.
- **Shared Rate Limiting (Adapter Implemented; Redis External-Only):** `backend/app/core/rate_limiter.py` implements an atomic Redis ZSET sliding-window backend (`REDIS_URL`) across login, admin user management, simulation/fault control, PulseQL, and AI investigation endpoints. In strict production mode (`PULSETRACE_ENV=production`, `ALLOW_IN_MEMORY_RATE_LIMIT=false`), startup refuses silent in-memory fallback. (Redis server itself is not installed on the local Windows dev host; verified with unit tests against a fake Redis pipeline.)
- **Verified Audit Export:** `GET /api/v1/audit/export` streams `application/x-ndjson` with `X-Audit-Chain-Verified`, `X-Audit-Latest-Hash`, `X-Audit-Payload-SHA256`, and `X-Audit-Exported-Count` headers for periodic archival to external WORM storage.
