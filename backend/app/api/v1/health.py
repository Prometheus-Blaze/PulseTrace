from typing import Any

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.orm import Session

from backend.app.core.config import get_settings
from backend.app.core.errors import PulseTraceError
from backend.app.core.rate_limiter import get_rate_limiter
from backend.app.db.base import utc_now
from backend.app.db.session import check_db_ready, get_db
from backend.app.schemas.common import HealthResponse

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
def health_check(db: Session = Depends(get_db)) -> HealthResponse:
    settings = get_settings()
    try:
        ready = check_db_ready(db)
    except Exception as exc:
        raise PulseTraceError(
            status_code=503,
            code="DATABASE_UNAVAILABLE",
            message="Database connectivity check failed.",
        ) from exc

    return HealthResponse(
        status="ok",
        service=settings.pulsetrace_service_name,
        environment=settings.pulsetrace_env,
        telemetry_mode=settings.telemetry_mode,
        database_ready=ready,
        timestamp=utc_now(),
    )


@router.get("/ready")
def readiness_check(response: Response, db: Session = Depends(get_db)) -> dict[str, Any]:
    """Production readiness probe validating DB, Redis (when configured), and session posture."""
    settings = get_settings()
    checks: dict[str, Any] = {}
    degraded = False

    try:
        db_ok = check_db_ready(db)
    except Exception:
        db_ok = False
    checks["database"] = {"ready": db_ok, "dialect": db.bind.dialect.name if db.bind else "unknown"}
    if not db_ok:
        degraded = True

    redis_url = settings.redis_url.strip()
    if redis_url:
        try:
            import redis  # type: ignore[import-not-found]

            client = redis.Redis.from_url(redis_url, socket_timeout=2.0)
            redis_ok = bool(client.ping())
        except Exception:
            redis_ok = False
        checks["redis"] = {"configured": True, "ready": redis_ok}
        if not redis_ok:
            degraded = True
    else:
        checks["redis"] = {
            "configured": False,
            "ready": settings.pulsetrace_env != "production"
            or settings.allow_in_memory_rate_limit,
        }
        if settings.pulsetrace_env == "production" and not settings.allow_in_memory_rate_limit:
            degraded = True

    limiter = get_rate_limiter()
    checks["rate_limiter"] = {"backend": limiter.backend_name}
    checks["security_posture"] = {
        "cookie_secure": settings.auth_cookie_secure,
        "ingest_token_configured": bool(settings.pulsetrace_ingest_token.strip()),
        "ai_provider": settings.ai_provider,
    }

    if degraded:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return {
        "status": "degraded" if degraded else "ready",
        "service": settings.pulsetrace_service_name,
        "environment": settings.pulsetrace_env,
        "checks": checks,
        "timestamp": utc_now().isoformat(),
    }
