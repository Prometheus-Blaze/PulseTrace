# `ai/` — PulseQL Typed Investigation DSL & AI Synthesis (Phase 7)

Reserved top-level boundary for:
- Closed typed PulseQL AST schema (Pydantic v2, max expression depth = 5).
- Policy enforcer & allowlist compiler → parameterised read-only execution plan.
- Provider-agnostic LLM adapter with timeouts, retry caps, cost tracking, and graceful disabled fallback.
- Evidence-first answer synthesizer with explicit abstention and human-approval gates.
- >= 15 compiler and security tests (including SQL injection attempts).

**Isolation rule (ADR-005):** Modules in `ai/` must **never** import from `evaluation/` or access ground-truth fault records.
