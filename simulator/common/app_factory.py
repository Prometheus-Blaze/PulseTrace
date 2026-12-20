"""Shared FastAPI factory for independent Northstar microservices."""

import logging
import time
import uuid
from collections.abc import Awaitable, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from opentelemetry import propagate, trace
from opentelemetry.trace import Status, StatusCode

from backend.app.core.logging import configure_logging
from simulator.common.config import get_sim_settings
from simulator.common.db import init_sim_db
from simulator.common.errors import register_service_error_handlers
from simulator.common.telemetry import configure_service_tracing


def create_simulator_app(
    *,
    service_name: str,
    title: str,
    description: str,
    seed_skus: bool = False,
) -> tuple[FastAPI, trace.Tracer]:
    settings = get_sim_settings()
    configure_logging(service_name, settings.pulsetrace_log_level)
    tracer = configure_service_tracing(service_name)
    logger = logging.getLogger(service_name)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        init_sim_db(settings.simulator_database_url, seed_skus=seed_skus)
        yield

    app = FastAPI(title=title, version="0.1.0", description=description, lifespan=lifespan)

    @app.middleware("http")
    async def otel_http_middleware(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        # Skip noisy span emission for health probes
        if request.url.path == "/health":
            return await call_next(request)

        request_id = request.headers.get("X-Request-ID") or f"sim-{uuid.uuid4().hex[:12]}"
        request.state.request_id = request_id
        parent_ctx = propagate.extract(dict(request.headers))
        start = time.perf_counter()
        with tracer.start_as_current_span(
            f"{request.method} {request.url.path}",
            context=parent_ctx,
            kind=trace.SpanKind.SERVER,
            attributes={"http.method": request.method, "http.target": request.url.path},
        ) as span:
            response = await call_next(request)
            duration_ms = round((time.perf_counter() - start) * 1000, 2)
            span.set_attribute("http.status_code", response.status_code)
            if response.status_code >= 500:
                span.set_status(Status(StatusCode.ERROR))
            ctx = span.get_span_context()
            trace_id = format(ctx.trace_id, "032x") if ctx.is_valid else None
            span_id = format(ctx.span_id, "016x") if ctx.is_valid else None
            response.headers["X-Request-ID"] = request_id
            response.headers["X-Service-Name"] = service_name
            if trace_id:
                response.headers["X-Trace-ID"] = trace_id
            if span_id:
                response.headers["X-Span-ID"] = span_id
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

    register_service_error_handlers(app)

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "service": service_name}

    return app, tracer
