from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from backend.app.api.deps import get_default_org
from backend.app.core.rbac import get_current_user
from backend.app.db.models import Organization, User
from backend.app.db.session import get_db
from backend.app.schemas.process import (
    BusinessProcessOut,
    ProcessTransactionDetailOut,
    ProcessTransactionOut,
    StageEventIn,
)
from backend.app.services import process_service

router = APIRouter(tags=["processes"])


@router.get("/processes", response_model=list[BusinessProcessOut])
def list_processes(
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    org: Organization = Depends(get_default_org),
) -> list[BusinessProcessOut]:
    return process_service.list_processes(db, organization_id=org.id)


@router.get("/processes/{process_code}/transactions", response_model=list[ProcessTransactionOut])
def list_process_transactions(
    process_code: str,
    status_filter: str | None = Query(default=None, alias="status", max_length=30),
    limit: int = Query(default=50, ge=1, le=200),
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    org: Organization = Depends(get_default_org),
) -> list[ProcessTransactionOut]:
    return process_service.list_transactions(
        db,
        organization_id=org.id,
        process_code=process_code,
        status=status_filter,
        limit=limit,
    )


@router.post(
    "/processes/events",
    response_model=ProcessTransactionDetailOut,
    status_code=status.HTTP_201_CREATED,
)
def ingest_stage_event(
    payload: StageEventIn,
    db: Session = Depends(get_db),
    org: Organization = Depends(get_default_org),
) -> ProcessTransactionDetailOut:
    return process_service.record_stage_event(db, organization_id=org.id, payload=payload)


@router.get("/transactions/search", response_model=list[ProcessTransactionOut])
def search_transactions(
    q: str = Query(min_length=1, max_length=100),
    limit: int = Query(default=25, ge=1, le=100),
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    org: Organization = Depends(get_default_org),
) -> list[ProcessTransactionOut]:
    return process_service.search_transactions(db, organization_id=org.id, query=q, limit=limit)


@router.get("/transactions/{transaction_key}", response_model=ProcessTransactionDetailOut)
def get_transaction(
    transaction_key: str,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    org: Organization = Depends(get_default_org),
) -> ProcessTransactionDetailOut:
    return process_service.get_transaction_detail(
        db, organization_id=org.id, transaction_key=transaction_key
    )
