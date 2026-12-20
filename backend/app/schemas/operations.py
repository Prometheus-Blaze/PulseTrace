from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class IntegrationMessageIn(BaseModel):
    message_id: str = Field(min_length=2, max_length=80)
    correlation_id: str | None = Field(default=None, max_length=80)
    trace_id: str | None = Field(default=None, max_length=64)
    source_service: str = Field(min_length=2, max_length=80)
    target_service: str = Field(min_length=2, max_length=80)
    event_type: str = Field(min_length=2, max_length=80)
    business_key: str | None = Field(default=None, max_length=80)
    status: str = Field(min_length=2, max_length=40)
    attempt_count: int = Field(default=1, ge=0)
    last_error: str | None = None
    payload_json: dict[str, Any] = Field(default_factory=dict)


class IntegrationMessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    message_id: str
    correlation_id: str | None
    trace_id: str | None
    source_service: str
    target_service: str
    event_type: str
    business_key: str | None
    status: str
    attempt_count: int
    last_error: str | None
    payload_json: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class JobRunIn(BaseModel):
    job_run_id: str = Field(min_length=2, max_length=80)
    job_code: str = Field(min_length=2, max_length=80)
    job_name: str = Field(min_length=2, max_length=160)
    status: str = Field(min_length=2, max_length=30)
    scheduled_for: datetime | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    duration_ms: float | None = Field(default=None, ge=0)
    retry_count: int = Field(default=0, ge=0)
    summary_json: dict[str, Any] = Field(default_factory=dict)
    error_message: str | None = None


class JobRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    job_run_id: str
    job_code: str
    job_name: str
    status: str
    scheduled_for: datetime
    started_at: datetime
    completed_at: datetime | None
    duration_ms: float | None
    retry_count: int
    summary_json: dict[str, Any]
    error_message: str | None
