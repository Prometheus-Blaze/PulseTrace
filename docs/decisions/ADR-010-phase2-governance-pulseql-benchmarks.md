# ADR-010: Phase 2 Governance, Scrypt/Session RBAC, PulseQL Allowlist Compiler, and In-Memory Benchmark Harness

- **Status:** Accepted (2026-12-20)

## Context
Phase 2 required 11-role RBAC without third-party native-build fragility on Windows (`argon2-cffi`/`bcrypt` absent in `.venv`), a strict deterministic PulseQL DSL without arbitrary SQL or `EvaluationGroundTruth` leakage, allowlisted safe runbook execution, and a reproducible multi-scenario benchmark harness that neither pollutes the live `northstar-industrial` database nor stalls an 8 GB RAM host.

## Decisions
1. **Authentication & RBAC:** Use Python stdlib `hashlib.scrypt` (`n=16384, r=8, p=1`) + constant-time `hmac.compare_digest` + SHA-256 hashed DB session tokens (`auth_sessions`) with explicit admin password bootstrap (`POST /api/v1/auth/bootstrap` / `scripts/bootstrap_admin.py`) and zero default plaintext passwords.
2. **Typed PulseQL DSL (`ai/pulseql/`):** Compile validated Pydantic v2 ASTs and recursive-descent DSL statements strictly via SQLAlchemy Core bound parameters against closed entity/column allowlists (maximum nesting depth 5, row limit 500, tenant `organization_id` isolation, and immutable `pulseql_audit_logs`). `fault_injections`, `evaluation_ground_truth`, `users`, and `auth_sessions` are excluded from the allowlist.
3. **Provider Honesty:** When `AI_PROVIDER=disabled` or `AI_API_KEY` is unset, natural-language investigation explicitly labels its translator as `deterministic_rule_mapper` rather than masquerading as an LLM.
4. **Isolated Benchmark Runner (`evaluation/benchmark.py`):** Execute scenario benchmarks against ephemeral `sqlite:///:memory:` databases seeded with `seed_northstar`, keeping `EvaluationGroundTruth` isolated from `analytics/` and preserving clean live operational tables.
5. **External OTel JSON Ingestion (`POST /api/v1/telemetry/otlp/v1/traces`):** Accept official OTLP/HTTP JSON payloads and `resource_attributes` natively, extracting `service.name` dynamically without service-specific RCA rules.
