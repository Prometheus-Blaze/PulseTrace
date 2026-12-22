"""Independent OpenTelemetry SDK application validating genuine external OTLP export.

Deliberately contains ZERO imports from backend, simulator, analytics, evaluation, or ai.
Uses ONLY official OpenTelemetry API/SDK & OTLP/HTTP exporters:
  - TracerProvider + BatchSpanProcessor + OTLPSpanExporter -> /api/v1/telemetry/otlp/v1/traces
  - MeterProvider + PeriodicExportingMetricReader + OTLPMetricExporter -> /otlp/v1/metrics
  - LoggerProvider + BatchLogRecordProcessor + OTLPLogExporter -> /api/v1/telemetry/otlp/v1/logs
"""

from __future__ import annotations

import argparse
import os
import time

from opentelemetry.exporter.otlp.proto.http.log_exporter import OTLPLogExporter
from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.logs import SeverityNumber
from opentelemetry.sdk.logs import LoggerProvider
from opentelemetry.sdk.logs.export import BatchLogRecordProcessor
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.trace import SpanKind, Status, StatusCode


def run_independent_workload(
    *,
    base_url: str,
    service_name: str = "ext-catalog-api",
    count: int = 5,
    degraded: bool = False,
    ingest_token: str = "",
) -> dict[str, int | str | bool]:
    base = base_url.rstrip("/")
    headers = {"X-PulseTrace-Ingest-Token": ingest_token} if ingest_token else {}

    resource = Resource.create(
        {
            "service.name": service_name,
            "service.namespace": "independent-sdk-demo",
            "service.version": "1.2.0",
            "deployment.environment": "local-external-test",
        }
    )

    span_exporter = OTLPSpanExporter(
        endpoint=f"{base}/api/v1/telemetry/otlp/v1/traces",
        headers=headers,
        timeout=5.0,
    )
    tracer_provider = TracerProvider(resource=resource)
    tracer_provider.add_span_processor(BatchSpanProcessor(span_exporter))

    metric_exporter = OTLPMetricExporter(
        endpoint=f"{base}/api/v1/telemetry/otlp/v1/metrics",
        headers=headers,
        timeout=5.0,
    )
    metric_reader = PeriodicExportingMetricReader(metric_exporter, export_interval_millis=60000)
    meter_provider = MeterProvider(resource=resource, metric_readers=[metric_reader])

    log_exporter = OTLPLogExporter(
        endpoint=f"{base}/api/v1/telemetry/otlp/v1/logs",
        headers=headers,
        timeout=5.0,
    )
    logger_provider = LoggerProvider(resource=resource)
    logger_provider.add_log_record_processor(BatchLogRecordProcessor(log_exporter))

    # Avoid overriding global providers irreversibly if invoked inside pytest by instantiating
    # scoped tracer/meter/logger straight from these SDK providers.
    tracer = tracer_provider.get_tracer("independent.catalog", "1.2.0")
    meter = meter_provider.get_meter("independent.catalog", "1.2.0")
    otel_logger = logger_provider.get_logger("independent.catalog", "1.2.0")

    req_counter = meter.create_counter(
        "http.server.request.count",
        unit="1",
        description="External catalog HTTP requests processed",
    )
    latency_hist = meter.create_histogram(
        "http.server.duration",
        unit="ms",
        description="External catalog request duration",
    )

    emitted_traces: list[str] = []
    for idx in range(count):
        with tracer.start_as_current_span(
            "GET /v2/catalog/items",
            kind=SpanKind.SERVER,
            attributes={
                "http.request.method": "GET",
                "url.path": "/v2/catalog/items",
                "http.response.status_code": 500 if (degraded and idx % 2 == 0) else 200,
            },
        ) as parent:
            tid = format(parent.get_span_context().trace_id, "032x")
            emitted_traces.append(tid)
            with tracer.start_as_current_span(
                "SELECT catalog_skus",
                kind=SpanKind.CLIENT,
                attributes={"db.system": "postgresql", "db.operation.name": "SELECT"},
            ) as db_span:
                sleep_s = 0.085 if degraded else 0.012
                time.sleep(sleep_s)
                if degraded and idx % 2 == 0:
                    db_span.set_status(Status(StatusCode.ERROR, "query timeout"))
                    parent.set_status(Status(StatusCode.ERROR, "catalog backend error"))
                    otel_logger.emit(
                        body=f"Catalog DB query timed out on request {idx}",
                        severity_text="ERROR",
                        severity_number=SeverityNumber.ERROR,
                        attributes={"request.index": idx, "db.system": "postgresql"},
                    )
                else:
                    otel_logger.emit(
                        body=f"Catalog items served cleanly on request {idx}",
                        severity_text="INFO",
                        severity_number=SeverityNumber.INFO,
                        attributes={"request.index": idx},
                    )

            elapsed_ms = 92.0 if degraded else 15.0
            req_counter.add(1, {"route": "/v2/catalog/items", "degraded": str(degraded).lower()})
            latency_hist.record(elapsed_ms, {"route": "/v2/catalog/items"})

    tracer_provider.force_flush()
    meter_provider.force_flush()
    logger_provider.force_flush()
    tracer_provider.shutdown()
    meter_provider.shutdown()
    logger_provider.shutdown()

    return {
        "service_name": service_name,
        "traces_emitted": len(emitted_traces),
        "last_trace_id": emitted_traces[-1] if emitted_traces else "",
        "degraded": degraded,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Official OpenTelemetry SDK external app.")
    parser.add_argument(
        "--base-url",
        default=os.getenv("PULSETRACE_API_URL", "http://127.0.0.1:8000"),
    )
    parser.add_argument("--service", default="ext-catalog-api")
    parser.add_argument("--count", type=int, default=4)
    parser.add_argument("--degraded", action="store_true")
    parser.add_argument("--ingest-token", default=os.getenv("PULSETRACE_INGEST_TOKEN", ""))
    args = parser.parse_args()

    res = run_independent_workload(
        base_url=args.base_url,
        service_name=args.service,
        count=args.count,
        degraded=args.degraded,
        ingest_token=args.ingest_token,
    )
    print(f"Official OpenTelemetry SDK export summary: {res}")


if __name__ == "__main__":
    main()
