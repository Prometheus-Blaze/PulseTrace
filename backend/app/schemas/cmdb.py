from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ConfigItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    ci_key: str
    name: str
    ci_type: str
    layer: str
    criticality: str
    environment: str
    status: str
    owner_team_id: int | None = None
    business_unit_id: int | None = None
    endpoint_url: str | None = None
    metadata_json: dict[str, Any]
    updated_at: datetime


class CIRelationshipOut(BaseModel):
    id: int
    source_ci_key: str
    target_ci_key: str
    relationship_type: str
    criticality: str


class CMDBGraphOut(BaseModel):
    organization_slug: str
    nodes: list[ConfigItemOut]
    edges: list[CIRelationshipOut]


class ConfigItemDependenciesOut(BaseModel):
    item: ConfigItemOut
    upstream: list[ConfigItemOut]
    downstream: list[ConfigItemOut]


class ConfigItemCreateIn(BaseModel):
    ci_key: str = Field(min_length=2, max_length=100, pattern=r"^[a-z0-9][a-z0-9\-_]*$")
    name: str = Field(min_length=2, max_length=160)
    ci_type: str = Field(min_length=2, max_length=50)
    layer: str = Field(min_length=2, max_length=40)
    criticality: str = Field(default="medium", pattern=r"^(critical|high|medium|low)$")
    environment: str = Field(default="local-sandbox", max_length=40)
    endpoint_url: str | None = Field(default=None, max_length=255)
    metadata_json: dict[str, Any] = Field(default_factory=dict)
