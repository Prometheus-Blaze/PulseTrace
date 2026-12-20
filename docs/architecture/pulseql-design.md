# PulseQL — Typed Investigation DSL Design (Scheduled for Phase 7)

## Pipeline Architecture

```
Natural-language request
  → Model-generated structured JSON specification
  → Pydantic strict schema validation (closed enums, no extra fields)
  → Policy enforcement (allowlist, depth <= 5, row limit <= 500, time window cap, read-only)
  → Deterministic query planner (AST → parameterised SQLAlchemy select / TelemetryStore call)
  → Evidence retrieval (returns rows + stable evidence IDs)
  → Answer synthesis (distinguishes facts, derived findings, hypotheses; abstains if sparse)
```

## Non-Negotiable Constraints
1. **Never generate or execute raw SQL from an LLM.**
2. **Maximum expression nesting depth = 5** (`PULSEQL_MAX_EXPRESSION_DEPTH`).
3. **Closed allowlists** for:
   - Entities: `process_transactions`, `process_stage_events`, `config_items`, `ci_relationships`, `telemetry_spans`, `audit_events` (plus `incidents`, `alerts`, `changes`, `jobs` once added in Phases 4–5).
   - Operators: `eq`, `neq`, `gt`, `gte`, `lt`, `lte`, `in`, `contains`, `between`, `is_null`, logical `and`/`or`/`not`.
   - Aggregations: `count`, `avg`, `min`, `max`, `sum`, `p50`, `p95`, `p99`.
4. **Hard caps:** max rows 500, max lookback window 7 days (configurable), query timeout 5 seconds.
5. **Audit trail:** every PulseQL execution logs actor, validated AST JSON, execution duration, row count, and evidence IDs to `audit_events`.
6. **Test target:** >= 15 compiler and security tests covering SQL injection payloads, unknown fields, excessive depth, disallowed operators, missing bounds, and oversized result caps.
