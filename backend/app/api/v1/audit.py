from typing import Any

from fastapi import APIRouter, Depends, Query
from fastapi.responses import PlainTextResponse
from sqlalchemy.orm import Session

from backend.app.api.deps import get_default_org
from backend.app.core.rbac import require_permission
from backend.app.db.models import Organization, User
from backend.app.db.session import get_db
from backend.app.schemas.audit import AuditEventOut
from backend.app.services import audit_service

router = APIRouter(prefix="/audit", tags=["audit"])


@router.get("/events", response_model=list[AuditEventOut])
def list_audit_events(
    action: str | None = Query(default=None, max_length=80),
    resource_type: str | None = Query(default=None, max_length=60),
    limit: int = Query(default=100, ge=1, le=500),
    _user: User = Depends(require_permission("audit:read")),
    db: Session = Depends(get_db),
    org: Organization = Depends(get_default_org),
) -> list[AuditEventOut]:
    """Read-only append-only audit trail. Mutation/deletion endpoints are intentionally absent."""
    events = audit_service.list_audit_events(
        db,
        organization_id=org.id,
        action=action,
        resource_type=resource_type,
        limit=limit,
    )
    return [AuditEventOut.model_validate(ev) for ev in events]


@router.get("/verify")
def verify_audit_log_chain(
    _user: User = Depends(require_permission("audit:read")),
    db: Session = Depends(get_db),
    org: Organization = Depends(get_default_org),
) -> dict[str, Any]:
    """Verify cryptographic hash-chain integrity across append-only audit events."""
    return audit_service.verify_audit_chain(db, organization_id=org.id)


@router.get("/export")
def export_audit_log(
    _user: User = Depends(require_permission("audit:read")),
    db: Session = Depends(get_db),
    org: Organization = Depends(get_default_org),
) -> PlainTextResponse:
    """Export tenant audit log as NDJSON with SHA-256 chain manifest headers for WORM sinks."""
    ndjson, manifest = audit_service.export_audit_ndjson(db, organization_id=org.id)
    return PlainTextResponse(
        content=ndjson,
        media_type="application/x-ndjson",
        headers={
            "Content-Disposition": 'attachment; filename="pulsetrace-audit-export.ndjson"',
            "X-Audit-Chain-Verified": str(manifest["chain_verified"]).lower(),
            "X-Audit-Latest-Hash": str(manifest["latest_hash"] or ""),
            "X-Audit-Payload-SHA256": manifest["payload_sha256"],
            "X-Audit-Exported-Count": str(manifest["exported_count"]),
        },
    )
