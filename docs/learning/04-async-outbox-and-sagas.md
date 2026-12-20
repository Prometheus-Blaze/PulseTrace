# Learning Guide 04 — Transactional Outbox, Idempotency & Sagas

## Why Dual Writes Fail
If a service commits an order to its database and then tries to publish an HTTP event directly to `notification-service`, a crash or network glitch between the two leaves the order committed without ever notifying downstream subscribers.

## Transactional Outbox + Idempotent Consumer Inbox
1. Write the domain change (`SimPurchaseOrder` / `SimGatewayIdempotency`) and `SimOutboxEvent(status="PENDING")` inside **one single ACID `db.commit()`**.
2. Dispatch pending rows best-effort to `integration-gateway`; if `integration-gateway` is temporarily down, `job-scheduler`'s `outbox_sweep` retries later.
3. Because retries can deliver the same `message_id` more than once, `notification-service` inserts `(message_id, consumer_service)` into `sim_inbox_consumed` (`PRIMARY KEY`) so duplicate deliveries become harmless no-ops.

## Saga Compensation Invariants
- Never credit inventory twice on repeated compensation: use atomic SQL conditional transition `WHERE reservation_id = :id AND status = 'RESERVED'`.
- Refunds and voids (`POST /payments/{id}/refund`) are equally idempotent, transitioning `CAPTURED → REFUNDED` or `AUTHORIZED → VOIDED` at most once.
- When `warehouse-service` fails or `finance-service` crashes mid-workflow, compensation unwinds payment first, then inventory reservation, then order status — guaranteeing zero orphaned captured payments or leaked stock holds.
