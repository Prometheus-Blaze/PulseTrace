# Northstar Industrial Group — 13-Service Ownership & Contracts

## Service Matrix & Data Ownership Boundaries

Each Northstar microservice owns its own relational tables (isolated per-service SQLite files in local mode, or dedicated PostgreSQL schemas `sim_<service>` in Docker/Postgres mode). Cross-service data access occurs **exclusively** over HTTP APIs or durable Integration Gateway messages.

| # | Service | Port | Owned Tables / Entities | Primary Responsibilities | Dependencies (HTTP / Async) |
| --- | --- | --- | --- | --- | --- |
| 1 | `api-gateway` | 8101 | `sim_gateway_idempotency`, `sim_outbox_events` | Edge orchestration for Order-to-Cash, idempotency, saga compensation | `order`, `inventory`, `payment`, `warehouse`, `finance`, `integration-gateway` (async) |
| 2 | `order-service` | 8102 | `sim_orders`, `sim_order_items` | Order validation, totals, order lifecycle states | `inventory` (`GET /skus/{sku}`) |
| 3 | `inventory-service` | 8103 | `sim_skus`, `sim_inventory_reservations`, `sim_stock_movements` | SKU catalog (finished + raw materials), atomic stock holds, goods receipt & finished goods intake | None (leaf transactional owner) |
| 4 | `payment-service` | 8104 | `sim_payments`, `sim_ap_settlements` | Idempotent AR auth/capture/refund and AP supplier settlements | None (leaf transactional owner) |
| 5 | `warehouse-service` | 8105 | `sim_shipments`, `sim_goods_receipts` | Outbound dispatch & inbound PO goods receipt inspection | None (leaf transactional owner) |
| 6 | `finance-service` | 8106 | `sim_invoices`, `sim_supplier_invoices`, `sim_ap_payables`, `sim_journal_headers`, `sim_journal_lines`, `sim_journal_entries`, `sim_accounting_periods` | AR invoicing, AP 3-way match, double-entry ledger posting, account reconciliation, period-end close, reporting | `payment` (for AP payout via P2P) |
| 7 | `customer-portal` | 8107 | `sim_portal_sessions`, `sim_portal_orders` | Customer storefront order intake, status tracking, customer notification lookup | `api-gateway`, `order-service`, `notification-service` |
| 8 | `procurement-service` | 8108 | `sim_suppliers`, `sim_purchase_requisitions`, `sim_purchase_orders`, `sim_outbox_events` | Suppliers, requisitions, approvals, PO issuance, P2P workflow orchestration & discrepancy tracking | `warehouse` (goods receipt), `inventory` (stock intake), `finance` (AP 3-way match), `payment` (AP settlement), `integration-gateway` |
| 9 | `integration-gateway` | 8109 | `sim_integration_messages`, `sim_delivery_attempts`, `sim_dead_letter_messages` | Durable message bus, bounded retries, DLQ, replay recovery, duplicate suppression, W3C trace preservation | Registered HTTP subscribers (`notification`, `analytics`, etc.), PulseTrace backend |
| 10 | `notification-service` | 8110 | `sim_notifications`, `sim_inbox_consumed` | Idempotent async consumer generating customer & ops notifications | None (receives pushes from `integration-gateway`) |
| 11 | `job-scheduler` | 8111 | `sim_job_definitions`, `sim_job_runs` | Scheduled/triggered batch jobs: outbox flush, R2R ledger reconciliation, production batch sweeps | `integration-gateway`, `finance`, `manufacturing`, PulseTrace backend |
| 12 | `analytics-service` | 8112 | `sim_kpi_snapshots`, `sim_inbox_consumed` | Read-only enterprise KPI snapshots across Order/Finance/Procurement/Manufacturing/Integration | HTTP GET calls to `order`, `finance`, `procurement`, `manufacturing`, `integration-gateway` |
| 13 | `manufacturing-service` | 8113 | `sim_boms`, `sim_bom_items`, `sim_production_orders`, `sim_production_batches`, `sim_production_costing`, `sim_outbox_events` | Demand planning, BOM validation, raw-material reservation, production execution, partial/failed batches, costing | `inventory` (reserve raw / receive finished goods), `finance` (production costing journal), `integration-gateway` |

## Process-to-Service Event Contracts

- `order.completed` / `order.compensated` (`api-gateway` → `integration-gateway` → `notification-service`, `analytics-service`)
- `procurement.po_approved` / `procurement.variance_flagged` / `procurement.ap_settled` (`procurement-service` → `integration-gateway` → `notification-service`)
- `finance.period_closed` / `finance.reconciliation_exception` (`finance-service` / `job-scheduler` → `integration-gateway` → `notification-service`)
- `manufacturing.batch_completed` / `manufacturing.batch_failed` / `manufacturing.material_shortage` (`manufacturing-service` → `integration-gateway` → `notification-service`)
