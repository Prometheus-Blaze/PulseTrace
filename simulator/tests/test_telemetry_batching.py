"""Unit tests for batched telemetry export, filtering, drop tracking, and graceful shutdown."""

import time

import httpx
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider

from simulator.common.telemetry import (
    FilteringBatchSpanProcessor,
    PulseTraceBackendSpanExporter,
    TelemetryStatsTracker,
)


def test_batch_exporter_filters_noisy_spans_and_flushes_on_shutdown() -> None:
    received_batches: list[list[dict]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        import json

        body = json.loads(request.content.decode("utf-8"))
        received_batches.append(body["spans"])
        return httpx.Response(202, json={"accepted": len(body["spans"])})

    mock_client = httpx.Client(transport=httpx.MockTransport(handler))
    tracker = TelemetryStatsTracker()
    exporter = PulseTraceBackendSpanExporter(
        "http://backend.local", "order-service", tracker=tracker, client=mock_client
    )
    processor = FilteringBatchSpanProcessor(
        exporter,
        max_queue_size=64,
        schedule_delay_millis=5000,  # Long delay proves shutdown() forces flush immediately
        max_export_batch_size=32,
        tracker=tracker,
    )
    provider = TracerProvider(resource=Resource.create({"service.name": "order-service"}))
    provider.add_span_processor(processor)
    tracer = provider.get_tracer("order-service")

    with tracer.start_as_current_span("POST /orders/validate") as parent:
        with tracer.start_as_current_span("fastapi.dependencies"):
            pass
        with tracer.start_as_current_span("fastapi.serialization"):
            pass
        with tracer.start_as_current_span("order.validate_and_price"):
            pass
        _ = parent
    with tracer.start_as_current_span("GET /health"):
        pass

    # Before flush, nothing should have blocked; shutdown must flush pending domain spans cleanly
    provider.shutdown()

    stats = tracker.snapshot()
    assert stats["spans_filtered"] == 3
    assert stats["spans_enqueued"] == 2
    assert stats["spans_exported"] == 2
    assert stats["failed_batches"] == 0
    assert stats["dropped_spans"] == 0
    exported_ops = {s["operation_name"] for batch in received_batches for s in batch}
    assert exported_ops == {"POST /orders/validate", "order.validate_and_price"}
    # Same trace_id preserved across parent and child domain span
    exported_traces = {s["trace_id"] for batch in received_batches for s in batch}
    assert len(exported_traces) == 1


def test_batch_exporter_tracks_failures_and_bounded_queue_drops() -> None:
    def failing_handler(_request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("simulated collector timeout")

    mock_client = httpx.Client(transport=httpx.MockTransport(failing_handler))
    tracker = TelemetryStatsTracker()
    exporter = PulseTraceBackendSpanExporter(
        "http://backend.local", "payment-service", tracker=tracker, client=mock_client
    )
    processor = FilteringBatchSpanProcessor(
        exporter,
        max_queue_size=4,
        schedule_delay_millis=50,
        max_export_batch_size=4,
        tracker=tracker,
    )
    provider = TracerProvider(resource=Resource.create({"service.name": "payment-service"}))
    provider.add_span_processor(processor)
    tracer = provider.get_tracer("payment-service")

    for i in range(12):
        with tracer.start_as_current_span(f"payment.op.{i}"):
            pass

    time.sleep(0.15)
    provider.shutdown()

    stats = tracker.snapshot()
    assert stats["failed_batches"] >= 1
    assert stats["dropped_spans"] >= 1
    assert stats["last_error"] is not None
