# ADR-004: PulseQL — Typed Investigation DSL Instead of LLM-Generated SQL

- **Status:** Accepted
- **Date:** 2026-12-20

## Context
Text-to-SQL systems are vulnerable to SQL injection, schema hallucination, unbounded table scans, data exfiltration, and non-deterministic execution.

## Decision
Route all AI-driven analytical queries through **PulseQL**, a closed typed AST validated by Pydantic v2 before passing through a policy enforcer (allowlisted entities/columns/operators, max expression depth = 5, max rows = 500, bounded lookback window, read-only execution) and a deterministic parameterised query planner.

## Consequences
- Eliminates raw SQL execution from untrusted prompts or model outputs.
- Narrower expressiveness than raw SQL — intentionally traded for verifiability, auditability, security, and predictable cost/latency.
