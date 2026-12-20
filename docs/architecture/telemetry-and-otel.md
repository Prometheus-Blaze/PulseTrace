# Telemetry & OpenTelemetry Strategy

## Standards-First Design
PulseTrace adopts **OpenTelemetry** (`opentelemetry-api`, `opentelemetry-sdk`, `opentelemetry-exporter-otlp-proto-http`) and **W3C Trace Context** (`traceparent` / `tracestate`) across all 13 services.

## Batched Export Architecture (Hardened in Milestone 2)
`simulator/common/telemetry.py` wraps OpenTelemetry's official `BatchSpanProcessor` inside `FilteringBatchSpanProcessor`:
- **Persistent connection pooling:** `PulseTraceBackendSpanExporter` maintains one pooled `httpx.Client` (`max_connections=10`, `max_keepalive_connections=5`) instead of opening a socket per span.
- **Bounded queue & non-blocking request path:** `max_queue_size=2048`, `schedule_delay_millis=150`, `max_export_batch_size=128`, `export_timeout_millis=2000`.
- **Graceful shutdown:** FastAPI lifespan `finally` flushes pending spans via `force_flush_telemetry()` and shuts down providers cleanly.
- **Self-observability:** Every service exposes `GET /telemetry/stats` reporting `spans_enqueued`, `spans_filtered`, `spans_exported`, `batches_exported`, `failed_batches`, `dropped_spans`, and `last_error`.

## Exact Span Filtering Rules
Only noisy framework micro-spans and health/stats probes are skipped (`should_skip_span`):
- **Filtered:** `fastapi.dependencies`, `fastapi.endpoint`, `fastapi.serialization`, and HTTP probes to `/health`, `/api/v1/health`, `/telemetry/stats`.
- **Preserved:** All HTTP endpoint spans (`POST /orders`, `POST /procure-to-pay/execute`, `POST /events/consume`, etc.) and all explicit business-domain spans (`order.validate_and_price`, `inventory.atomic_reserve`, `payment.authorize`, `finance.ap_three_way_match`, `manufacturing.execute_m2p`, `integration.publish_and_route`, `notification.consume_event`, etc.).

## Measured Latency Benchmark (10 Order-to-Cash Runs, 7 Processes)
- **Before (sync per-span `httpx.Client`):** mean `6034.25 ms`, median `5680.41 ms`, p95 `7912.52 ms` (`230/230` spans).
- **After (`BatchSpanProcessor` + pooled `httpx.Client`):** mean `782.04 ms`, median `783.04 ms`, p95 `822.52 ms` (`230/230` spans, zero drops).
