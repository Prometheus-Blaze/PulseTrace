import logging
import time
import uuid
from collections.abc import Awaitable, Callable

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from opentelemetry import propagate, trace

from backend.app.api.v1.router import api_v1_router
from backend.app.core.config import get_settings
from backend.app.core.errors import register_exception_handlers
from backend.app.core.logging import configure_logging
from backend.app.core.self_telemetry import get_self_telemetry
from backend.app.core.telemetry import configure_tracing

logger = logging.getLogger("pulsetrace.backend")


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.pulsetrace_service_name, settings.pulsetrace_log_level)
    tracer = configure_tracing(
        settings.pulsetrace_service_name, settings.otel_exporter_otlp_endpoint
    )

    app = FastAPI(
        title="PulseTrace Enterprise API",
        version=settings.pulsetrace_version,
        description=(
            "Control-plane API for PulseTrace Enterprise Operations Intelligence, "
            "CMDB dependency mapping, business process correlation, and auditability."
        ),
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def request_context_middleware(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        request_id = request.headers.get("X-Request-ID") or f"req-{uuid.uuid4().hex[:12]}"
        request.state.request_id = request_id
        parent_ctx = propagate.extract(dict(request.headers))
        start = time.perf_counter()
        with tracer.start_as_current_span(
            f"{request.method} {request.url.path}",
            context=parent_ctx,
            kind=trace.SpanKind.SERVER,
        ) as span:
            response = await call_next(request)
            duration_ms = round((time.perf_counter() - start) * 1000, 2)
            get_self_telemetry().record_api_request(
                request.url.path, response.status_code, duration_ms
            )
            span_ctx = span.get_span_context()
            trace_id = format(span_ctx.trace_id, "032x") if span_ctx.is_valid else None
            span_id = format(span_ctx.span_id, "016x") if span_ctx.is_valid else None
            response.headers["X-Request-ID"] = request_id
            if trace_id:
                response.headers["X-Trace-ID"] = trace_id
            logger.info(
                "http_request",
                extra={
                    "request_id": request_id,
                    "trace_id": trace_id,
                    "span_id": span_id,
                    "method": request.method,
                    "path": request.url.path,
                    "status_code": response.status_code,
                    "duration_ms": duration_ms,
                },
            )
            return response

    register_exception_handlers(app)
    app.include_router(api_v1_router)

    @app.get("/")
    def root() -> dict[str, str]:
        return {
            "service": "PulseTrace Enterprise API",
            "version": settings.pulsetrace_version,
            "docs": "/docs",
            "health": "/api/v1/health",
        }

    return app


app = create_app()
