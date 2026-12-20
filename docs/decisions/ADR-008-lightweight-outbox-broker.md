# ADR-008: Lightweight Transactional Outbox & Integration Gateway Broker

- **Status:** Accepted
- **Date:** 2026-12-20

## Context
Objective 4 requires transactional outbox publishing, idempotent consumers, bounded retries, DLQ handling, duplicate prevention, and trace continuity under an 8 GB RAM / no-Docker constraint.

## Decision
Implement an HTTP-based durable `integration-gateway` (`:8109`) paired with per-service `sim_outbox_events` and consumer `sim_inbox_consumed` tables instead of embedding Kafka or RabbitMQ.

## Consequences
- Zero external broker RAM footprint (~35 MB Python process only when needed) while exercising real outbox durability, retries, DLQ, replay recovery, and async `traceparent` continuity.
- Swapping the dispatch transport to Redis Streams, RabbitMQ, or Kafka in a future containerized phase only touches `simulator/common/outbox.py` and `integration-gateway`.
