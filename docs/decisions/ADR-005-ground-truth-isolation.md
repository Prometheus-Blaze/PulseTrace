# ADR-005: Strict Ground-Truth Isolation for Scenario Benchmarking

- **Status:** Accepted
- **Date:** 2026-12-20

## Context
An incident detection or root-cause engine that can read the fault injector's metadata produces fraudulent, leaked benchmark accuracy.

## Decision
Store injected fault ground truth (`scenario_id`, exact fault parameters, target service, actual onset/recovery timestamps, random seed) exclusively inside the `evaluation/` boundary. Neither `analytics/` nor `ai/` may import from `evaluation/` or query ground-truth tables. Evaluation compares outputs *after* an experiment run completes.

## Consequences
- Benchmark precision, recall, F1, and Top-1/Top-3 RCA accuracy reflect genuine observational inference.
- CI/tests in Phase 3+ will verify no forbidden imports exist across subsystem boundaries.
