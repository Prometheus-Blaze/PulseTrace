# Data Model Specification (Phase 0 + Phase 1a)

## Design Goals
- Multi-tenant ready: core entities carry `organization_id` so additional fictional organisations beyond Northstar Industrial Group can be added without schema rewrites.
- Portable across PostgreSQL 16 and SQLite 3.x (WAL mode + `PRAGMA foreign_keys=ON`).
- Separate transactional business data (`northstar_sim.db`) from PulseTrace operational metadata (`pulsetrace.db`).

## Control-Plane Schema (`backend/app/db/models.py`)

### Organisation & Governance
- `organizations` (`id`, `slug` unique, `name`, `industry`, `description`, `created_at`)
- `business_units` (`id`, `organization_id` FK, `code`, `name`, `region`, `description`)
- `teams` (`id`, `organization_id` FK, `business_unit_id` FK nullable, `code`, `name`, `on_call_email_synthetic`)
- `users` (`id`, `organization_id` FK, `team_id` FK nullable, `email_synthetic` unique, `display_name`, `role`, `is_active`, `created_at`) — **no password column in Phase 0/1**; Phase 5 introduces Argon2id auth credentials cleanly via migration.

### CMDB & Dependency Graph
- `config_items` (`id`, `organization_id` FK, `ci_key` unique per org, `name`, `ci_type`, `layer`, `criticality`, `environment`, `status`, `owner_team_id` FK nullable, `business_unit_id` FK nullable, `endpoint_url`, `metadata_json`, `created_at`, `updated_at`)
  - Supported `ci_type`: `business_process`, `business_service`, `technical_service`, `application`, `api`, `microservice`, `database`, `queue`, `external_integration`, `infrastructure`
- `ci_relationships` (`id`, `organization_id` FK, `source_ci_id` FK, `target_ci_id` FK, `relationship_type`, `criticality`, `metadata_json`, `created_at`)
  - Directed semantic: `source` **depends on / invokes / contains** `target` (e.g., `order-to-cash` → `calls/uses` → `api-gateway` → `calls` → `order-service` → `uses_db` → `northstar-orders-db`).

### Business Processes & End-to-End Transactions
- `business_processes` (`id`, `organization_id` FK, `business_unit_id` FK nullable, `owner_team_id` FK nullable, `code`, `name`, `template_type`, `description`, `is_live`, `sla_target_seconds`)
- `process_stages` (`id`, `process_id` FK, `stage_order`, `stage_code`, `name`, `responsible_ci_id` FK nullable, `description`)
- `process_transactions` (`id`, `organization_id` FK, `process_id` FK, `transaction_key` unique, `order_id`, `invoice_id`, `payment_id`, `shipment_id`, `purchase_order_id`, `integration_message_id`, `trace_id`, `customer_ref`, `currency`, `amount_cents`, `status`, `current_stage_code`, `failure_reason`, `started_at`, `completed_at`, `updated_at`)
- `process_stage_events` (`id`, `transaction_id` FK, `stage_code`, `ci_key`, `status`, `trace_id`, `span_id`, `duration_ms`, `message`, `payload_json`, `occurred_at`)

### Telemetry Summary (Local Adapter Store Only)
- `telemetry_spans` (`id`, `organization_id` FK, `trace_id` indexed, `span_id`, `parent_span_id`, `service_name` indexed, `operation_name`, `status_code`, `duration_ms`, `attributes_json`, `started_at`)
  - Used strictly behind `LocalTelemetryStore` when `TELEMETRY_MODE=local`. High-volume production telemetry belongs in Tempo/Loki/Prometheus (Phase 2).

### Append-Only Audit Log
- `audit_events` (`id`, `organization_id` FK nullable, `actor_type`, `actor_id`, `action`, `resource_type`, `resource_id`, `request_id`, `details_json`, `occurred_at`)
  - Indexed on `(occurred_at)`, `(resource_type, resource_id)`, `(action)`.

## Simulator Transactional Schema (`simulator/common/db.py`)
Logical ownership by service (same SQLite file locally for low RAM; separate PostgreSQL databases/schemas in Docker):
- `order_service`: `sim_orders`, `sim_order_items`
- `inventory_service`: `sim_skus`, `sim_inventory_reservations`
- `payment_service`: `sim_payments` (unique `idempotency_key`!)
- `warehouse_service`: `sim_shipments`
- `finance_service`: `sim_invoices`, `sim_journal_entries`
