from shared.events.schemas import StockUpdatedPayload, StreamEvent
from shared.models.enums import EventType


def test_stock_updated_event_schema_round_trip() -> None:
    payload = StockUpdatedPayload(
        medicine="Dolo650",
        pharmacy_id="ph_000001",
        old_stock=54,
        new_stock=47,
    )
    event = StreamEvent(
        type=EventType.STOCK_UPDATED,
        aggregate_id="ph_000001:dolo650",
        producer="inventory-service",
        payload=payload.model_dump(),
    )
    decoded = StreamEvent.model_validate_json(event.model_dump_json())
    assert decoded.type == EventType.STOCK_UPDATED
    assert decoded.payload["new_stock"] == 47

