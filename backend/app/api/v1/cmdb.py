from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.orm import Session

from backend.app.api.deps import get_default_org
from backend.app.core.rbac import get_current_user, require_permission
from backend.app.db.models import Organization, User
from backend.app.db.session import get_db
from backend.app.schemas.cmdb import (
    CMDBGraphOut,
    ConfigItemCreateIn,
    ConfigItemDependenciesOut,
    ConfigItemOut,
)
from backend.app.services import cmdb_service

router = APIRouter(prefix="/cmdb", tags=["cmdb"])


@router.get("/items", response_model=list[ConfigItemOut])
def list_items(
    ci_type: str | None = Query(default=None, max_length=50),
    layer: str | None = Query(default=None, max_length=40),
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    org: Organization = Depends(get_default_org),
) -> list[ConfigItemOut]:
    items = cmdb_service.list_config_items(db, organization_id=org.id, ci_type=ci_type, layer=layer)
    return [ConfigItemOut.model_validate(item) for item in items]


@router.post("/items", response_model=ConfigItemOut, status_code=status.HTTP_201_CREATED)
def create_item(
    payload: ConfigItemCreateIn,
    request: Request,
    _user: User = Depends(require_permission("cmdb:write")),
    db: Session = Depends(get_db),
    org: Organization = Depends(get_default_org),
) -> ConfigItemOut:
    item = cmdb_service.create_config_item(
        db,
        organization_id=org.id,
        payload=payload,
        request_id=getattr(request.state, "request_id", None),
    )
    return ConfigItemOut.model_validate(item)


@router.get("/graph", response_model=CMDBGraphOut)
def get_graph(
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    org: Organization = Depends(get_default_org),
) -> CMDBGraphOut:
    return cmdb_service.get_cmdb_graph(db, org=org)


@router.get("/items/{ci_key}/dependencies", response_model=ConfigItemDependenciesOut)
def get_dependencies(
    ci_key: str,
    _user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    org: Organization = Depends(get_default_org),
) -> ConfigItemDependenciesOut:
    return cmdb_service.get_ci_dependencies(db, organization_id=org.id, ci_key=ci_key)
