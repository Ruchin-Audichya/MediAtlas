from datetime import datetime
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, Field

from shared.models.enums import EventType
from shared.schemas.common import utc_now


class StreamEvent(BaseModel):
    event_id: str = Field(default_factory=lambda: str(uuid4()))
    type: EventType
    aggregate_id: str
    occurred_at: datetime = Field(default_factory=utc_now)
    producer: str
    payload: dict[str, Any]
    schema_version: int = 1
    attempt: int = 0


class StockUpdatedPayload(BaseModel):
    medicine: str
    pharmacy_id: str
    old_stock: int
    new_stock: int


class LowStockAlertPayload(BaseModel):
    medicine: str
    pharmacy_id: str
    current_stock: int
    threshold: int

