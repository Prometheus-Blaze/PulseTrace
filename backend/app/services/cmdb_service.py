from collections import defaultdict, deque

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.core.errors import ConflictError, NotFoundError
from backend.app.db.models import CIRelationship, ConfigItem, Organization
from backend.app.schemas.cmdb import (
    CIRelationshipOut,
    CMDBGraphOut,
    ConfigItemCreateIn,
    ConfigItemDependenciesOut,
    ConfigItemOut,
)
from backend.app.services.audit_service import record_audit_event


def list_config_items(
    db: Session,
    *,
    organization_id: int,
    ci_type: str | None = None,
    layer: str | None = None,
) -> list[ConfigItem]:
    stmt = select(ConfigItem).where(ConfigItem.organization_id == organization_id)
    if ci_type:
        stmt = stmt.where(ConfigItem.ci_type == ci_type)
    if layer:
        stmt = stmt.where(ConfigItem.layer == layer)
    stmt = stmt.order_by(ConfigItem.layer, ConfigItem.ci_type, ConfigItem.ci_key)
    return list(db.scalars(stmt).all())


def get_config_item_by_key(db: Session, *, organization_id: int, ci_key: str) -> ConfigItem:
    item = db.scalar(
        select(ConfigItem).where(
            ConfigItem.organization_id == organization_id,
            ConfigItem.ci_key == ci_key,
        )
    )
    if item is None:
        raise NotFoundError("ConfigItem", ci_key)
    return item


def create_config_item(
    db: Session,
    *,
    organization_id: int,
    payload: ConfigItemCreateIn,
    request_id: str | None = None,
) -> ConfigItem:
    existing = db.scalar(
        select(ConfigItem).where(
            ConfigItem.organization_id == organization_id,
            ConfigItem.ci_key == payload.ci_key,
        )
    )
    if existing is not None:
        raise ConflictError(f"ConfigItem '{payload.ci_key}' already exists.")

    item = ConfigItem(
        organization_id=organization_id,
        ci_key=payload.ci_key,
        name=payload.name,
        ci_type=payload.ci_type,
        layer=payload.layer,
        criticality=payload.criticality,
        environment=payload.environment,
        status="operational",
        endpoint_url=payload.endpoint_url,
        metadata_json=payload.metadata_json,
    )
    db.add(item)
    db.flush()
    record_audit_event(
        db,
        organization_id=organization_id,
        actor_type="api",
        actor_id="anonymous-dev",
        action="cmdb.config_item.created",
        resource_type="config_item",
        resource_id=item.ci_key,
        request_id=request_id,
        details={"ci_type": item.ci_type, "layer": item.layer, "criticality": item.criticality},
    )
    db.commit()
    db.refresh(item)
    return item


def get_cmdb_graph(db: Session, *, org: Organization) -> CMDBGraphOut:
    items = list_config_items(db, organization_id=org.id)
    id_to_key = {item.id: item.ci_key for item in items}
    rels = db.scalars(select(CIRelationship).where(CIRelationship.organization_id == org.id)).all()
    edges = [
        CIRelationshipOut(
            id=rel.id,
            source_ci_key=id_to_key[rel.source_ci_id],
            target_ci_key=id_to_key[rel.target_ci_id],
            relationship_type=rel.relationship_type,
            criticality=rel.criticality,
        )
        for rel in rels
        if rel.source_ci_id in id_to_key and rel.target_ci_id in id_to_key
    ]
    return CMDBGraphOut(
        organization_slug=org.slug,
        nodes=[ConfigItemOut.model_validate(item) for item in items],
        edges=edges,
    )


def _bfs_traverse(start_id: int, adjacency: dict[int, list[int]]) -> list[int]:
    """Cycle-safe breadth-first traversal returning reachable node IDs excluding start."""
    visited: set[int] = {start_id}
    queue: deque[int] = deque([start_id])
    ordered: list[int] = []
    while queue:
        current = queue.popleft()
        for nxt in adjacency.get(current, ()):
            if nxt not in visited:
                visited.add(nxt)
                ordered.append(nxt)
                queue.append(nxt)
    return ordered


def get_ci_dependencies(
    db: Session, *, organization_id: int, ci_key: str
) -> ConfigItemDependenciesOut:
    """Return transitive upstream callers/impacts and downstream dependencies."""
    item = get_config_item_by_key(db, organization_id=organization_id, ci_key=ci_key)
    all_items = {
        ci.id: ci
        for ci in db.scalars(
            select(ConfigItem).where(ConfigItem.organization_id == organization_id)
        ).all()
    }
    rels = db.scalars(
        select(CIRelationship).where(CIRelationship.organization_id == organization_id)
    ).all()

    downstream_adj: dict[int, list[int]] = defaultdict(list)
    upstream_adj: dict[int, list[int]] = defaultdict(list)
    for rel in rels:
        downstream_adj[rel.source_ci_id].append(rel.target_ci_id)
        upstream_adj[rel.target_ci_id].append(rel.source_ci_id)

    upstream_ids = _bfs_traverse(item.id, upstream_adj)
    downstream_ids = _bfs_traverse(item.id, downstream_adj)

    return ConfigItemDependenciesOut(
        item=ConfigItemOut.model_validate(item),
        upstream=[
            ConfigItemOut.model_validate(all_items[i]) for i in upstream_ids if i in all_items
        ],
        downstream=[
            ConfigItemOut.model_validate(all_items[i]) for i in downstream_ids if i in all_items
        ],
    )
