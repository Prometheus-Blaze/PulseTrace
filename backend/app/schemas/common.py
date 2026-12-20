from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict


class HealthResponse(BaseModel):
    status: str
    service: str
    environment: str
    telemetry_mode: str
    database_ready: bool
    timestamp: datetime


class BusinessUnitOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str
    region: str
    description: str


class TeamOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str
    on_call_email_synthetic: str


class UserSummaryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email_synthetic: str
    display_name: str
    role: str
    is_active: bool


class OrganizationSummaryOut(BaseModel):
    id: int
    slug: str
    name: str
    industry: str
    description: str
    business_units: list[BusinessUnitOut]
    teams: list[TeamOut]
    users: list[UserSummaryOut]
    counts: dict[str, int]
    phase_status: dict[str, Any]
