import asyncio
import logging

from app.consumers.inventory_events import InventoryEventConsumer
from app.consumers.webhook_deliveries import WebhookDeliveryConsumer


async def main() -> None:
    await asyncio.gather(
        InventoryEventConsumer().run(),
        WebhookDeliveryConsumer().run(),
    )


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(main())
