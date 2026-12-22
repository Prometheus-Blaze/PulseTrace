from fastapi import Depends, HTTPException, Query, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.adapters.telemetry_store import LocalTelemetryStore, TelemetryStore
from backend.app.core.errors import NotFoundError
from backend.app.core.rbac import resolve_authenticated_session
from backend.app.db.models import Organization
from backend.app.db.seed import NORTHSTAR_SLUG
from backend.app.db.session import get_db


def get_default_org(
    request: Request,
    token: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> Organization:
    """Resolve active tenant organization dynamically with strict cross-org boundary checks.

    - Authenticated requests bind directly to the token's owning Organization and reject
      mismatched `X-Organization-Slug` headers with HTTP 403.
    - Unauthenticated sandbox/ingestion routes honor `X-Organization-Slug` or fall back
      to Northstar (`northstar-industrial`).
    """
    auth_header = request.headers.get("Authorization", "")
    if auth_header.lower().startswith("bearer ") or token:
        try:
            resolved = resolve_authenticated_session(request, token, db)
            if resolved is not None:
                return resolved[1]
        except HTTPException as exc:
            # Propagate explicit 403 cross-tenant denials immediately; leave auth token validation
            # to auth dependencies on endpoints that allow fallback ingest tokens.
            if exc.status_code == status.HTTP_403_FORBIDDEN:
                raise

    requested_slug = request.headers.get("X-Organization-Slug", "").strip() or NORTHSTAR_SLUG
    org = db.scalar(select(Organization).where(Organization.slug == requested_slug))
    if org is None:
        raise NotFoundError("Organization", requested_slug)
    return org


def get_telemetry_store(db: Session = Depends(get_db)) -> TelemetryStore:
    """Return the configured TelemetryStore adapter."""
    return LocalTelemetryStore(db)
