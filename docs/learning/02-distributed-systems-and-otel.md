# Learning Guide 02 — Distributed Systems & OpenTelemetry

## Context Propagation with W3C `traceparent`
When `api_gateway` invokes `order_service` over HTTP, OpenTelemetry calls `propagate.inject(headers)` which writes a standard header:
```
traceparent: 00-<32-hex-trace-id>-<16-hex-parent-span-id>-01
```
Each receiving service runs middleware that executes `propagate.extract(request.headers)`, starts a child span attached to that parent context, and preserves the exact same `trace_id` while minting a new `span_id`.

This is how real systems (Datadog, Tempo, Jaeger) reconstruct a single end-to-end waterfall across independent processes and hosts.

## Idempotency Keys (Payment Service)
Network timeouts happen *after* a server charges a payment. If the gateway retries blindly without an idempotency key, a customer is charged twice. `payment_service` stores `idempotency_key` with a `UNIQUE` constraint and returns the existing payment record on replay instead of executing a second charge.

## Compensation (Simple Saga Pattern)
There is no distributed ACID transaction across separate HTTP services. When `inventory_service` reserves stock and `payment_service` subsequently declines the charge, `api_gateway` sends a compensating `POST /reservations/{id}/release` request to return the units to available stock.

## Limitations of Phase 1a
- Orchestration is synchronous HTTP inside `api_gateway`. Phase 1b/2 adds asynchronous messaging/events and retries with exponential backoff + jitter.
- Circuit breakers and dead-letter queues are introduced with Integration Gateway and Scenario Laboratory scenarios.
