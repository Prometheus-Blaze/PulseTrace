from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from backend.app.core.config import get_settings
from backend.app.core.errors import PulseTraceError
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
