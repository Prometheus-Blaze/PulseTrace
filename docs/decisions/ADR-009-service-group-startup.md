# ADR-009: Service Groups & Selective Startup for Hardware-Constrained Hosts

- **Status:** Accepted
- **Date:** 2026-12-20

## Context
Spawning 14 Python/Uvicorn processes simultaneously consumes ~480–550 MB RAM, exceeding typical free memory on an 8 GB Windows host running an IDE and browser.

## Decision
Partition `scripts/run_local_slice.py` into functional `--group` profiles (`core`, `o2c`, `p2p`, `r2r`, `m2p`, `all`) so developers and automated test suites run only the processes required for the active enterprise flow (typically 5–9 processes), while `docker-compose.yml` defines the full 13-service topology for higher-memory hosts.

## Consequences
- Keeps local testing deterministic, fast, and swap-free on 8 GB hosts without compromising real multi-process separation.
