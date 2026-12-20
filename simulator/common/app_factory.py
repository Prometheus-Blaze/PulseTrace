"""Shared FastAPI factory for independent Northstar microservices."""

import logging
import time
import uuid
from collections.abc import Awaitable, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from opentelemetry import propagate, trace
from opentelemetry.trace import Status, StatusCode
from pydantic import BaseModel, Field

from backend.app.core.logging import configure_logging
from simulator.common.config import get_sim_settings
from simulator.common.db import init_sim_db
from simulator.common.errors import ServiceError, register_service_error_handlers
from simulator.common.fault_hooks import (
    clear_runtime_faults,
    deactivate_runtime_fault,
    list_runtime_faults,
    maybe_apply_sandbox_fault,
    register_runtime_fault,
)
from simulator.common.telemetry import (
    configure_service_tracing,
    force_flush_telemetry,
    get_telemetry_stats,
    shutdown_tracing,
)


def create_simulator_app(
    *,
    service_name: str,
    title: str,
    description: str,
    seed_skus: bool = False,
    init_hook: Callable[[], None] | None = None,
) -> tuple[FastAPI, trace.Tracer]:
    settings = get_sim_settings()
    configure_logging(service_name, settings.pulsetrace_log_level)
    tracer = configure_service_tracing(service_name)
    logger = logging.getLogger(service_name)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        if init_hook is not None:
            init_hook()
        else:
            init_sim_db(
                settings.simulator_database_url,
                seed_skus=seed_skus,
                service_name=service_name,
            )
        try:
            yield
        finally:
            force_flush_telemetry()
            shutdown_tracing()

    app = FastAPI(title=title, version="0.1.0", description=description, lifespan=lifespan)

    @app.middleware("http")
    async def otel_http_middleware(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        # Skip noisy span emission for probe and control-plane fault endpoints
        if request.url.path in {"/health", "/telemetry/stats"} or request.url.path.startswith(
            "/admin/faults"
        ):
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
            try:
                maybe_apply_sandbox_fault(request, target_service=service_name)
                response = await call_next(request)
            except ServiceError as exc:
                from fastapi.responses import JSONResponse

                span.set_status(Status(StatusCode.ERROR))
                response = JSONResponse(
                    status_code=exc.status_code,
                    content={
                        "error": {
                            "code": exc.code,
                            "message": exc.message,
                            "request_id": request_id,
                            **({"details": exc.details} if exc.details else {}),
                        }
                    },
                )
            duration_ms = round((time.perf_counter() - start) * 1000, 2)
            span.set_attribute("http.status_code", response.status_code)
            if response.status_code >= 500:
                span.set_status(Status(StatusCode.ERROR))
            elif response.status_code < 400:
                span.set_status(Status(StatusCode.OK))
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

    @app.get("/telemetry/stats")
    def telemetry_stats() -> dict[str, object]:
        return {"service": service_name, **get_telemetry_stats()}

    class RuntimeFaultCreate(BaseModel):
        fault_id: str = Field(..., min_length=3, max_length=80)
        fault_type: str = Field(..., min_length=2, max_length=60)
        intensity: float = Field(default=500.0, ge=0.0, le=10000.0)
        ttl_seconds: int = Field(default=120, ge=5, le=900)
        params: dict[str, object] = Field(default_factory=dict)

    @app.get("/admin/faults")
    def get_runtime_faults() -> dict[str, object]:
        entries = list_runtime_faults(service_name)
        return {
            "service": service_name,
            "faults": [
                {
                    "fault_id": e.fault_id,
                    "target_service": e.target_service,
                    "fault_type": e.fault_type,
                    "intensity": e.intensity,
                    "started_at": e.started_at.isoformat(),
                    "expires_at": e.expires_at.isoformat(),
                    "params": e.params,
                }
                for e in entries
            ],
        }

    @app.post("/admin/faults")
    def create_runtime_fault(payload: RuntimeFaultCreate) -> dict[str, object]:
        entry = register_runtime_fault(
            fault_id=payload.fault_id,
            target_service=service_name,
            fault_type=payload.fault_type,
            intensity=payload.intensity,
            ttl_seconds=payload.ttl_seconds,
            params=dict(payload.params),
        )
        return {
            "fault_id": entry.fault_id,
            "target_service": entry.target_service,
            "fault_type": entry.fault_type,
            "intensity": entry.intensity,
            "started_at": entry.started_at.isoformat(),
            "expires_at": entry.expires_at.isoformat(),
        }

    @app.delete("/admin/faults/{fault_id}")
    def delete_runtime_fault(fault_id: str) -> dict[str, object]:
        removed = deactivate_runtime_fault(fault_id, target_service=service_name)
        return {"removed": removed, "fault_id": fault_id}

    @app.delete("/admin/faults")
    def reset_runtime_faults() -> dict[str, object]:
        cleared = clear_runtime_faults(service_name)
        return {"cleared": cleared, "service": service_name}

    return app, tracer
