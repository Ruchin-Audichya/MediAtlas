from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase
from pymongo import ASCENDING, GEOSPHERE

from shared.core.config import Settings, get_settings


class MongoManager:
    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self.client: AsyncIOMotorClient | None = None

    def connect(self) -> None:
        if self.client is None:
            self.client = AsyncIOMotorClient(
                self.settings.mongo_uri,
                appname="mediatlas",
                serverSelectionTimeoutMS=5000,
            )

    async def close(self) -> None:
        if self.client is not None:
            self.client.close()
            self.client = None

    @property
    def db(self) -> AsyncIOMotorDatabase:
        self.connect()
        assert self.client is not None
        return self.client[self.settings.mongo_db]

    async def ensure_indexes(self) -> None:
        db = self.db
        await db.pharmacies.create_index([("location", GEOSPHERE)], name="pharmacies_location_2dsphere")
        await db.pharmacies.create_index([("city", ASCENDING)], name="pharmacies_city_idx")
        await db.pharmacies.create_index([("pharmacy_type", ASCENDING)], name="pharmacies_type_idx")
        await db.inventory.create_index(
            [("medicine_name_normalized", ASCENDING), ("pharmacy_id", ASCENDING)],
            unique=True,
            name="inventory_medicine_pharmacy_uidx",
        )
        await db.inventory.create_index([("pharmacy_id", ASCENDING)], name="inventory_pharmacy_idx")
        await db.inventory.create_index(
            [("availability_status", ASCENDING)], name="inventory_availability_idx"
        )
        await db.stock_alerts.create_index([("created_at", ASCENDING)], name="alerts_created_idx")
        await db.users.create_index([("email", ASCENDING)], unique=True, name="users_email_uidx")
        await db.tenants.create_index([("name", ASCENDING)], unique=True, name="tenants_name_uidx")
        await db.api_keys.create_index(
            [("fingerprint_hex", ASCENDING)],
            unique=True,
            name="api_keys_fingerprint_uidx",
        )
        await db.api_keys.create_index([("tenant_id", ASCENDING)], name="api_keys_tenant_idx")
        await db.api_keys.create_index([("active", ASCENDING)], name="api_keys_active_idx")
        await db.tenant_usage.create_index(
            [("tenant_id", ASCENDING), ("window_start", ASCENDING)],
            name="tenant_usage_window_idx",
        )
        await db.webhooks.create_index([("active", ASCENDING)], name="webhooks_active_idx")
        await db.webhooks.create_index([("events", ASCENDING)], name="webhooks_events_idx")
        await db.webhook_deliveries.create_index(
            [("status", ASCENDING), ("next_attempt_at", ASCENDING)],
            name="webhook_delivery_status_idx",
        )
        await db.disease_outbreaks.create_index(
            [("city", ASCENDING), ("ends_at", ASCENDING)],
            name="outbreak_city_window_idx",
        )
        await db.restock_orders.create_index(
            [("status", ASCENDING), ("expected_arrival", ASCENDING)],
            name="restock_due_idx",
        )
        await db.restock_orders.create_index(
            [("inventory_key", ASCENDING), ("status", ASCENDING)],
            name="restock_inventory_status_idx",
        )
        await db.drug_brands.create_index(
            [("canonical_name", ASCENDING)],
            unique=True,
            name="drug_brands_canonical_uidx",
        )
        await db.drug_brands.create_index(
            [("ingredient_keys", ASCENDING)], name="drug_brands_ingredient_idx"
        )
        await db.drug_brands.create_index(
            [("manufacturer", ASCENDING)], name="drug_brands_manufacturer_idx"
        )


mongo_manager = MongoManager()


@asynccontextmanager
async def mongo_lifespan() -> AsyncIterator[AsyncIOMotorDatabase]:
    mongo_manager.connect()
    await mongo_manager.ensure_indexes()
    try:
        yield mongo_manager.db
    finally:
        await mongo_manager.close()


def get_mongo_db() -> AsyncIOMotorDatabase:
    return mongo_manager.db
