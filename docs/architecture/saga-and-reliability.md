# Saga Compensation & Transactional Reliability Specification

## 1. Saga Choreography & Compensation Semantics (Order-to-Cash)

Because each Northstar service owns its own database boundary, Order-to-Cash uses **orchestrated saga execution** inside `api-gateway` with explicit compensations rather than distributed 2-phase commit:

| Step | Service | Operation | Compensatable? | Compensation Action |
| --- | --- | --- | --- | --- |
| 1 | `api-gateway` | Record gateway idempotency key (`IN_PROGRESS`) | Yes | Transition to `FAILED` / `COMPENSATED` |
| 2 | `order-service` | `POST /orders/validate` | Yes | `PATCH /orders/{id}/status` → `FAILED` or `COMPENSATED` |
| 3 | `inventory-service` | `POST /reservations` (atomic `available_qty >= qty`) | **Yes** | `POST /reservations/{id}/release` (atomic `RESERVED → RELEASED`) |
| 4 | `payment-service` | `POST /payments/authorize` (unique `idempotency_key`) | **Yes** | `POST /payments/{id}/refund` (`AUTHORIZED → VOIDED`) |
| 5 | `payment-service` | `POST /payments/{id}/capture` | **Yes** | `POST /payments/{id}/refund` (`CAPTURED → REFUNDED`) |
| 6 | `warehouse-service` | `POST /shipments` | Conditional | Fails before dispatch → triggers Payment refund + Inventory release |
| 7 | `finance-service` | `POST /invoices` (balanced double-entry journal) | Post-fulfilment | Not created if any upstream step fails; reversal journal if ever disputed |

## 2. Hard Invariants Enforced

1. **No duplicate business transaction on retry:** `api-gateway` stores `idempotency_key` in `sim_gateway_idempotency` and `order-service` enforces unique `order_id`. Replaying a completed `idempotency_key` returns the cached `SubmitOrderOut` (`idempotent_replay=True`) without calling downstream services again; submitting while `IN_PROGRESS` returns `409 DUPLICATE_ORDER_IN_FLIGHT`.
2. **No duplicate payment capture:** `payment-service` enforces `UNIQUE(idempotency_key)` on `sim_payments` and idempotent capture (`CAPTURED` replay returns existing record with `idempotent_replay=True`).
3. **No overselling under concurrency:** `inventory-service` performs conditional atomic `UPDATE sim_skus SET available_qty = available_qty - qty WHERE sku = :sku AND available_qty >= qty`.
4. **No double compensation:** `inventory-service` executes `UPDATE sim_inventory_reservations SET status = 'RELEASED' WHERE reservation_id = :rid AND status = 'RESERVED'` before incrementing stock. Only `rowcount == 1` restores stock; repeated calls return `already_released=True` with zero stock inflation.
5. **Failed transactions never create financial invoices/journals:** `finance-service` is invoked only after shipment succeeds; any failure in steps 1–6 aborts before `finance-service` and compensates prior steps.
6. **Every financial journal balances:** Debits equal credits (`sum(debits) == sum(credits)`) on every committed journal.
