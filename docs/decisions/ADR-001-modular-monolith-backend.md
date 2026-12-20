# ADR-001: Modular-Monolith Control Plane Backend

- **Status:** Accepted
- **Date:** 2026-12-20

## Context
PulseTrace Enterprise covers many operational domains (CMDB, business processes, telemetry queries, alerts, incidents, problems, changes, jobs, integrations, analytics, PulseQL AI, audit). Splitting the PulseTrace *control plane* into a dozen microservices from day one would multiply deployment overhead, distributed transaction bugs, network latency, and memory footprint — while the *simulated Northstar enterprise* already demonstrates real multi-service distributed architecture.

## Decision
Build the PulseTrace backend (`backend/`) as a **modular monolith** using FastAPI with strict internal layering (`api/` → `services/` → `adapters/` → `db/`). Future heavy components (`analytics/`, `ai/`, `evaluation/`) live in dedicated top-level packages with explicit Python interfaces so they can later be extracted into standalone workers if load justifies it.

## Alternatives Considered
- *Microservices for the control plane:* Rejected for Phase 0–10 — high operational complexity without scale justification on a portfolio/single-node deployment.
- *Single-file FastAPI app:* Rejected — unmaintainable, untestable, obscures domain boundaries.

## Consequences
- Simple local execution and strong ACID transactions (e.g., domain mutation + audit log in one commit).
- Requires discipline to keep cross-domain imports clean and avoid leaking ORM models across API boundaries.
