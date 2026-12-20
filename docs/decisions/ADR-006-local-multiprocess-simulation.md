# ADR-006: Local Multi-Process Simulation Runner

- **Status:** Accepted
- **Date:** 2026-12-20

## Context
The specification explicitly prohibits faking a distributed enterprise inside one Python process. Locally, Docker is unavailable.

## Decision
Implement every Northstar service as an independent FastAPI ASGI application module (`simulator/services/<service>/main.py`) with its own port, configuration, OpenTelemetry resource `service.name`, and HTTP contract. Provide `scripts/run_local_slice.py` (and subprocess fixtures in `simulator/tests/`) to spawn real separate OS processes communicating over loopback HTTP (`127.0.0.1:8101..8106`). The same service modules run unmodified inside separate Docker containers via `infra/docker/docker-compose.yml`.

## Consequences
- Proves genuine network serialization, HTTP error propagation, timeouts, compensation logic, and W3C `traceparent` header propagation locally.
- Consumes more memory than an in-process mock, so dependencies stay lean and subprocesses are shut down cleanly after test suites.
