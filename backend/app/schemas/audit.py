from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict


class AuditEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    sequence_no: int
    actor_type: str
    actor_id: str
    action: str
    resource_type: str
    resource_id: str
    request_id: str | None
    details_json: dict[str, Any]
    prev_hash: str
    event_hash: str
    occurred_at: datetime
