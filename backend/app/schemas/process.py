from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ProcessStageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    stage_order: int
    stage_code: str
    name: str
    responsible_ci_key: str | None = None
    description: str


class BusinessProcessOut(BaseModel):
    code: str
    name: str
    template_type: str
    description: str
    is_live: bool
    sla_target_seconds: int
    stages: list[ProcessStageOut]
    transaction_counts: dict[str, int]


class StageEventIn(BaseModel):
    process_code: str = Field(min_length=2, max_length=60)
    transaction_key: str = Field(min_length=2, max_length=100)
    stage_code: str = Field(min_length=2, max_length=60)
    ci_key: str | None = Field(default=None, max_length=100)
    status: str = Field(pattern=r"^(STARTED|SUCCEEDED|FAILED|COMPENSATED|SKIPPED)$")
    transaction_status: str | None = Field(
        default=None, pattern=r"^(IN_PROGRESS|COMPLETED|FAILED|COMPENSATED)$"
    )
    order_id: str | None = Field(default=None, max_length=80)
    invoice_id: str | None = Field(default=None, max_length=80)
    payment_id: str | None = Field(default=None, max_length=80)
    shipment_id: str | None = Field(default=None, max_length=80)
    purchase_order_id: str | None = Field(default=None, max_length=80)
    production_order_id: str | None = Field(default=None, max_length=80)
    period_key: str | None = Field(default=None, max_length=40)
    integration_message_id: str | None = Field(default=None, max_length=80)
    trace_id: str | None = Field(default=None, max_length=64)
    span_id: str | None = Field(default=None, max_length=32)
    customer_ref: str | None = Field(default=None, max_length=80)
    currency: str = Field(default="USD", max_length=10)
    amount_cents: int | None = Field(default=None, ge=0)
    duration_ms: float | None = Field(default=None, ge=0)
    message: str = Field(default="", max_length=500)
    failure_reason: str | None = Field(default=None, max_length=500)
    payload_json: dict[str, Any] = Field(default_factory=dict)
    occurred_at: datetime | None = None


class StageEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    stage_code: str
    ci_key: str | None
    status: str
    trace_id: str | None
    span_id: str | None
    duration_ms: float | None
    message: str
    payload_json: dict[str, Any]
    occurred_at: datetime


class ProcessTransactionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    transaction_key: str
    order_id: str | None
    invoice_id: str | None
    payment_id: str | None
    shipment_id: str | None
    purchase_order_id: str | None
    production_order_id: str | None = None
    period_key: str | None = None
    integration_message_id: str | None
    trace_id: str | None
    customer_ref: str | None
    currency: str
    amount_cents: int
    status: str
    current_stage_code: str | None
    failure_reason: str | None
    started_at: datetime
    completed_at: datetime | None
    updated_at: datetime


class ProcessTransactionDetailOut(ProcessTransactionOut):
    process_code: str
    events: list[StageEventOut]
