from datetime import datetime
from uuid import uuid4

from pydantic import AnyHttpUrl, BaseModel, Field

from shared.models.enums import EventType
from shared.schemas.common import utc_now


WEBHOOK_EVENT_TYPES = (
    EventType.LOW_STOCK_ALERT,
    EventType.RESTOCK_COMPLETED,
    EventType.DISEASE_OUTBREAK,
    EventType.DEMAND_SPIKE_DETECTED,
    EventType.FORECAST_UPDATED,
)


class WebhookRegisterRequest(BaseModel):
    url: AnyHttpUrl
    events: list[EventType] = Field(default_factory=lambda: list(WEBHOOK_EVENT_TYPES))
    secret: str | None = Field(default=None, min_length=16, max_length=128)


class WebhookRegistration(BaseModel):
    id: str = Field(default_factory=lambda: f"wh_{uuid4().hex}")
    url: AnyHttpUrl
    events: list[EventType]
    active: bool = True
    created_at: datetime = Field(default_factory=utc_now)


class WebhookDelivery(BaseModel):
    id: str = Field(default_factory=lambda: f"delivery_{uuid4().hex}")
    webhook_id: str
    event_type: EventType
    payload: dict
    attempts: int = 0
    next_attempt_at: datetime = Field(default_factory=utc_now)
    status: str = "queued"
    created_at: datetime = Field(default_factory=utc_now)

