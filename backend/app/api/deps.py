from fastapi import Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.adapters.telemetry_store import LocalTelemetryStore, TelemetryStore
from backend.app.core.errors import NotFoundError
from backend.app.db.models import Organization
from backend.app.db.seed import NORTHSTAR_SLUG
from backend.app.db.session import get_db


def get_default_org(db: Session = Depends(get_db)) -> Organization:
    """Resolve the active synthetic organisation (Northstar default in Phase 0/1)."""
    org = db.scalar(select(Organization).where(Organization.slug == NORTHSTAR_SLUG))
    if org is None:
        raise NotFoundError("Organization", NORTHSTAR_SLUG)
    return org


def get_telemetry_store(db: Session = Depends(get_db)) -> TelemetryStore:
    """Return the configured TelemetryStore adapter (LocalTelemetryStore in Phase 0/1)."""
    return LocalTelemetryStore(db)
