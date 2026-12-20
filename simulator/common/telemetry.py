"""Batched OpenTelemetry SDK setup, persistent connection pooling, and W3C propagation."""

import threading
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from typing import Any

import httpx
from opentelemetry import propagate, trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import ReadableSpan, SpanProcessor, TracerProvider
from opentelemetry.sdk.trace.export import (
    BatchSpanProcessor,
    SpanExporter,
    SpanExportResult,
)

from simulator.common.config import get_sim_settings

# FastAPI 0.168+ emits internal micro-spans for DI, endpoint wrapping, and JSON serialization.
# Filtering only these three internal spans + probe paths keeps queue pressure low while
# preserving every HTTP request span and every business-domain span.
FILTERED_FASTAPI_INTERNAL_SPANS = frozenset(
    {
        "fastapi.dependencies",
        "fastapi.endpoint",
        "fastapi.serialization",
    }
)
FILTERED_PROBE_PATHS = frozenset({"/health", "/api/v1/health", "/telemetry/stats"})


@dataclass
class TelemetryExporterStats:
    spans_enqueued: int = 0
    spans_filtered: int = 0
    spans_exported: int = 0
    batches_exported: int = 0
    failed_batches: int = 0
    dropped_spans: int = 0
    last_error: str | None = None


class TelemetryStatsTracker:
    """Thread-safe counters tracking batch exporter health, failures, and dropped spans."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._stats = TelemetryExporterStats()

    def inc_filtered(self, count: int = 1) -> None:
        with self._lock:
            self._stats.spans_filtered += count

    def inc_enqueued(self, count: int = 1) -> None:
        with self._lock:
            self._stats.spans_enqueued += count

    def record_success(self, span_count: int) -> None:
        with self._lock:
            self._stats.spans_exported += span_count
            self._stats.batches_exported += 1

    def record_failure(self, dropped_count: int, error_message: str) -> None:
        with self._lock:
            self._stats.failed_batches += 1
            self._stats.dropped_spans += dropped_count
            self._stats.last_error = error_message[:240]

    def record_queue_drop(self, dropped_count: int = 1, reason: str = "queue_overflow") -> None:
        with self._lock:
            self._stats.dropped_spans += dropped_count
            self._stats.last_error = reason

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return asdict(self._stats)

    def reset(self) -> None:
        with self._lock:
            self._stats = TelemetryExporterStats()


_stats_tracker = TelemetryStatsTracker()


def get_telemetry_stats() -> dict[str, Any]:
    return _stats_tracker.snapshot()


def should_skip_span(span: ReadableSpan) -> bool:
    """Filter probe requests and FastAPI internal micro-spans without dropping domain telemetry."""
    name = span.name or ""
    if name in FILTERED_FASTAPI_INTERNAL_SPANS:
        return True
    for probe_path in FILTERED_PROBE_PATHS:
        if name == f"GET {probe_path}":
            return True
    attrs = span.attributes or {}
    if attrs.get("url.path") in FILTERED_PROBE_PATHS:
        return True
    if attrs.get("http.route") in FILTERED_PROBE_PATHS:
        return True
    return False


class PulseTraceBackendSpanExporter(SpanExporter):
    """OTel SpanExporter posting batches via a persistent pooled HTTP client."""

    def __init__(
        self,
        backend_url: str,
        service_name: str,
        *,
        timeout_seconds: float = 2.0,
        tracker: TelemetryStatsTracker | None = None,
        client: httpx.Client | None = None,
    ) -> None:
        self.endpoint = f"{backend_url.rstrip('/')}/api/v1/telemetry/ingest"
        self.service_name = service_name
        self._tracker = tracker or _stats_tracker
        self._closed = False
        self._lock = threading.Lock()
        self._client = client or httpx.Client(
            timeout=httpx.Timeout(
                connect=min(1.0, timeout_seconds),
                read=timeout_seconds,
                write=timeout_seconds,
                pool=1.0,
            ),
            limits=httpx.Limits(max_connections=10, max_keepalive_connections=5),
        )

    def _serialize_span(self, span: ReadableSpan) -> dict[str, Any] | None:
        ctx = span.get_span_context()
        if not ctx or not ctx.is_valid:
            return None
        parent_id = format(span.parent.span_id, "016x") if span.parent else None
        start_ns = span.start_time or 0
        end_ns = span.end_time or start_ns
        duration_ms = round(max(end_ns - start_ns, 0) / 1_000_000, 3)
        started_at = datetime.fromtimestamp(start_ns / 1_000_000_000, tz=UTC).isoformat()
        attrs = {
            str(k): (v if isinstance(v, (str, int, float, bool)) else str(v))
            for k, v in (span.attributes or {}).items()
        }
        return {
            "trace_id": format(ctx.trace_id, "032x"),
            "span_id": format(ctx.span_id, "016x"),
            "parent_span_id": parent_id,
            "service_name": self.service_name,
            "operation_name": span.name,
            "status_code": span.status.status_code.name,
            "duration_ms": duration_ms,
            "attributes": attrs,
            "started_at": started_at,
        }

    def export(self, spans: Sequence[ReadableSpan]) -> SpanExportResult:
        if self._closed:
            return SpanExportResult.FAILURE
        payload_spans = [
            serialized
            for span in spans
            if not should_skip_span(span) and (serialized := self._serialize_span(span)) is not None
        ]
        if not payload_spans:
            return SpanExportResult.SUCCESS
        try:
            with self._lock:
                if self._closed:
                    self._tracker.record_failure(len(payload_spans), "exporter_closed")
                    return SpanExportResult.FAILURE
                resp = self._client.post(self.endpoint, json={"spans": payload_spans})
            if resp.status_code >= 400:
                self._tracker.record_failure(len(payload_spans), f"ingest_http_{resp.status_code}")
                return SpanExportResult.FAILURE
            self._tracker.record_success(len(payload_spans))
            return SpanExportResult.SUCCESS
        except httpx.HTTPError as exc:
            self._tracker.record_failure(len(payload_spans), type(exc).__name__)
            return SpanExportResult.FAILURE

    def shutdown(self) -> None:
        with self._lock:
            if not self._closed:
                self._closed = True
                self._client.close()

    def force_flush(self, timeout_millis: int = 30000) -> bool:
        return not self._closed


class FilteringBatchSpanProcessor(SpanProcessor):
    """Pre-filters noisy spans before enqueueing into OTel's bounded BatchSpanProcessor."""

    def __init__(
        self,
        exporter: SpanExporter,
        *,
        max_queue_size: int = 2048,
        schedule_delay_millis: float = 150,
        max_export_batch_size: int = 128,
        export_timeout_millis: float = 3000,
        tracker: TelemetryStatsTracker | None = None,
    ) -> None:
        self._max_queue_size = max_queue_size
        self._tracker = tracker or _stats_tracker
        self._bsp = BatchSpanProcessor(
            exporter,
            max_queue_size=max_queue_size,
            schedule_delay_millis=schedule_delay_millis,
            max_export_batch_size=max_export_batch_size,
            export_timeout_millis=export_timeout_millis,
        )

    def on_start(self, span: Any, parent_context: Any = None) -> None:
        self._bsp.on_start(span, parent_context)

    def on_end(self, span: ReadableSpan) -> None:
        if not (span.context and span.context.trace_flags.sampled):
            return
        if should_skip_span(span):
            self._tracker.inc_filtered()
            return
        bp = getattr(self._bsp, "_batch_processor", None)
        if bp is not None:
            if getattr(bp, "_shutdown", False):
                self._tracker.record_queue_drop(1, "processor_shutdown")
                return
            queue = getattr(bp, "_queue", None)
            if queue is not None and len(queue) >= self._max_queue_size:
                self._tracker.record_queue_drop(1, "queue_full")
        self._tracker.inc_enqueued()
        self._bsp.on_end(span)

    def force_flush(self, timeout_millis: int = 30000) -> bool:
        return self._bsp.force_flush(timeout_millis)

    def shutdown(self) -> None:
        self._bsp.shutdown()


def configure_service_tracing(service_name: str) -> trace.Tracer:
    settings = get_sim_settings()
    current_provider = trace.get_tracer_provider()
    if not isinstance(current_provider, TracerProvider):
        resource = Resource.create(
            {
                "service.name": service_name,
                "deployment.environment": settings.simulator_environment_tag,
                "organization.slug": "northstar-industrial",
            }
        )
        provider = TracerProvider(resource=resource)
        if settings.otel_exporter_otlp_endpoint:
            otlp_exporter = OTLPSpanExporter(endpoint=settings.otel_exporter_otlp_endpoint)
            provider.add_span_processor(
                FilteringBatchSpanProcessor(
                    otlp_exporter,
                    max_queue_size=settings.telemetry_max_queue_size,
                    schedule_delay_millis=settings.telemetry_schedule_delay_millis,
                    max_export_batch_size=settings.telemetry_max_export_batch_size,
                    export_timeout_millis=int(settings.telemetry_export_timeout_seconds * 1000),
                )
            )
        if settings.report_telemetry_to_backend and settings.pulsetrace_api_url:
            backend_exporter = PulseTraceBackendSpanExporter(
                settings.pulsetrace_api_url,
                service_name,
                timeout_seconds=settings.telemetry_export_timeout_seconds,
            )
            provider.add_span_processor(
                FilteringBatchSpanProcessor(
                    backend_exporter,
                    max_queue_size=settings.telemetry_max_queue_size,
                    schedule_delay_millis=settings.telemetry_schedule_delay_millis,
                    max_export_batch_size=settings.telemetry_max_export_batch_size,
                    export_timeout_millis=int(settings.telemetry_export_timeout_seconds * 1000),
                )
            )
        trace.set_tracer_provider(provider)
    return trace.get_tracer(service_name)


def force_flush_telemetry(timeout_millis: int = 5000) -> bool:
    provider = trace.get_tracer_provider()
    if isinstance(provider, TracerProvider):
        return provider.force_flush(timeout_millis=timeout_millis)
    return True


def shutdown_tracing() -> None:
    provider = trace.get_tracer_provider()
    if isinstance(provider, TracerProvider):
        provider.force_flush(timeout_millis=5000)
        provider.shutdown()


def inject_trace_headers(headers: dict[str, str] | None = None) -> dict[str, str]:
    """Inject W3C traceparent/tracestate headers from the active OpenTelemetry span context."""
    carrier = dict(headers or {})
    propagate.inject(carrier)
    return carrier


def current_trace_ids() -> tuple[str | None, str | None]:
    span = trace.get_current_span()
    ctx = span.get_span_context() if span else None
    if ctx and ctx.is_valid:
        return format(ctx.trace_id, "032x"), format(ctx.span_id, "016x")
    return None, None
