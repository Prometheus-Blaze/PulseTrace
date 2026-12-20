from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class SpanIngestItem(BaseModel):
    trace_id: str = Field(min_length=8, max_length=64)
    span_id: str = Field(min_length=4, max_length=32)
    parent_span_id: str | None = Field(default=None, max_length=32)
    service_name: str = Field(default="", max_length=100)
    operation_name: str = Field(min_length=1, max_length=160)
    status_code: str = Field(default="OK", max_length=30)
    duration_ms: float = Field(ge=0)
    attributes: dict[str, Any] = Field(default_factory=dict)
    resource_attributes: dict[str, Any] = Field(default_factory=dict)
    started_at: datetime


class SpanIngestBatch(BaseModel):
    resource_attributes: dict[str, Any] = Field(default_factory=dict)
    spans: list[SpanIngestItem] = Field(min_length=1, max_length=200)


class SpanOut(BaseModel):
    trace_id: str
    span_id: str
    parent_span_id: str | None
    service_name: str
    operation_name: str
    status_code: str
    duration_ms: float
    attributes: dict[str, Any]
    started_at: datetime
