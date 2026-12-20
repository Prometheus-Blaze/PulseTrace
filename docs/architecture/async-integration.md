# Asynchronous Integration Architecture & Trade-Offs

## Patterns Implemented

1. **Transactional Outbox (`sim_outbox_events`):**
   - Domain services (`api-gateway`, `procurement-service`, `manufacturing-service`, `finance-service`) write integration events into their *own* local `sim_outbox_events` table in the same database commit as the domain mutation.
   - Guarantees zero dual-write split-brain: if a commit rolls back, no phantom event exists; if the commit succeeds while `integration-gateway` is temporarily down, the outbox record persists with `status = "PENDING"` for immediate or scheduled flush.
2. **Idempotent Broker Publish (`POST /messages/publish`):**
   - Every message carries a deterministic `message_id` (`MSG-...`) and `correlation_id`. Publishing the same `message_id` twice returns `duplicate_suppressed = true` without re-delivering to consumers.
3. **Bounded Retries with Exponential Backoff & Dead-Letter Queue:**
   - `integration-gateway` attempts delivery to configured target subscribers up to `max_attempts` (default 3) with short bounded backoff (`50ms`, `150ms` locally).
   - If delivery still fails (HTTP 5xx, connection error, timeout, or explicit schema mismatch), the message moves to `sim_dead_letter_messages` with `status = "DEAD_LETTERED"` and exact `last_error`.
   - Operators or recovery tests call `POST /dlq/{message_id}/replay` to redeliver once the downstream consumer recovers.
4. **Idempotent Consumer Inbox (`sim_inbox_consumed`):**
   - Consumers (`notification-service`, `analytics-service`) record `(message_id, consumer_service)` as a primary/unique key before executing consumer side effects, ignoring duplicate deliveries cleanly.
5. **End-to-End W3C Trace Propagation Across Async Hops:**
   - Outbox rows persist the originating `traceparent` header and `trace_id`. When `integration-gateway` dispatches the message over HTTP to `notification-service`, it sends the stored `traceparent`, preserving one continuous distributed trace across synchronous and asynchronous boundaries!

## Broker Choice & Hardware Trade-Offs ([ADR-008](../decisions/ADR-008-lightweight-outbox-broker.md))

- **Chosen:** Lightweight Python/FastAPI `integration-gateway` backed by durable SQL tables (`sim_integration_messages`, `sim_delivery_attempts`, `sim_dead_letter_messages`) + per-service transactional outbox.
- **Deferred / Not Chosen Locally:** RabbitMQ / Kafka / Celery + Redis.
  - Why: Our target dev machine has 8 GB RAM (~300–480 MB free) and no Docker installed. Running a JVM Kafka broker or Erlang RabbitMQ natively would exceed available memory and block local verification.
  - Trade-off: Throughput is lower than Kafka/NATS and push delivery uses HTTP webhooks rather than AMQP/partitioned logs; however, **all enterprise semantics** (outbox atomicity, idempotent consumers, retries, DLQ, replay, trace continuity) are 100% genuine and testable.
