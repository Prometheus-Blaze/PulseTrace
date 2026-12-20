"""OpenTelemetry SDK setup, W3C traceparent helpers, and local span reporting."""

from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

import httpx
from opentelemetry import propagate, trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import ReadableSpan, SpanProcessor, TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor

from simulator.common.config import get_sim_settings


def _should_skip_span(span: ReadableSpan) -> bool:
    """Skip noisy health checks and FastAPI 0.168+ internal micro-spans."""
    name = span.name or ""
    if name.startswith("fastapi.") or name in {"GET /health", "GET /api/v1/health"}:
        return True
    attrs = span.attributes or {}
    if attrs.get("url.path") in {"/health", "/api/v1/health"}:
        return True
    if attrs.get("http.route") in {"/health", "/api/v1/health"}:
        return True
    return False


class PulseTraceBackendSpanExporter:
    """Best-effort exporter forwarding real OTel spans to PulseTrace /api/v1/telemetry/ingest."""

    def __init__(self, backend_url: str, service_name: str) -> None:
        self.endpoint = f"{backend_url.rstrip('/')}/api/v1/telemetry/ingest"
        self.service_name = service_name

    def export(self, spans: Sequence[ReadableSpan]) -> None:
        payload_spans = []
        for span in spans:
            if _should_skip_span(span):
                continue
            ctx = span.get_span_context()
            if not ctx or not ctx.is_valid:
                continue
            parent_id = format(span.parent.span_id, "016x") if span.parent else None
            start_ns = span.start_time or 0
            end_ns = span.end_time or start_ns
            duration_ms = round(max(end_ns - start_ns, 0) / 1_000_000, 3)
            started_at = datetime.fromtimestamp(start_ns / 1_000_000_000, tz=UTC).isoformat()
            attrs = {
                str(k): (v if isinstance(v, (str, int, float, bool)) else str(v))
                for k, v in (span.attributes or {}).items()
            }
            payload_spans.append(
                {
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
            )
        if not payload_spans:
            return
        try:
            with httpx.Client(timeout=2.0) as client:
                client.post(self.endpoint, json={"spans": payload_spans})
        except httpx.HTTPError:
            # Never break business workflows if telemetry backend is temporarily unreachable.
            return


class _LocalBackendSpanProcessor(SpanProcessor):
    def __init__(self, exporter: PulseTraceBackendSpanExporter) -> None:
        self._exporter = exporter

    def on_start(self, span: Any, parent_context: Any = None) -> None:
        pass

    def on_end(self, span: ReadableSpan) -> None:
        self._exporter.export([span])

    def shutdown(self) -> None:
        pass

    def force_flush(self, timeout_millis: int = 30000) -> bool:
        return True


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
            provider.add_span_processor(BatchSpanProcessor(otlp_exporter))
        if settings.report_telemetry_to_backend and settings.pulsetrace_api_url:
            provider.add_span_processor(
                _LocalBackendSpanProcessor(
                    PulseTraceBackendSpanExporter(settings.pulsetrace_api_url, service_name)
                )
            )
        trace.set_tracer_provider(provider)
    return trace.get_tracer(service_name)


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
