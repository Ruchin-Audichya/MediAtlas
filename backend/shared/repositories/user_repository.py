from datetime import UTC, datetime
from uuid import uuid4

from motor.motor_asyncio import AsyncIOMotorDatabase
from pymongo import ASCENDING

from shared.models.enums import UserRole


class UserRepository:
    def __init__(self, db: AsyncIOMotorDatabase) -> None:
        self.collection = db.users

    async def ensure_indexes(self) -> None:
        await self.collection.create_index([("email", ASCENDING)], unique=True, name="users_email_uidx")

    async def create_user(
        self,
        email: str,
        password_hash: str,
        role: UserRole,
        pharmacy_id: str | None,
    ) -> dict:
        await self.ensure_indexes()
        now = datetime.now(UTC)
        doc = {
            "_id": f"user_{uuid4().hex}",
            "email": email.lower(),
            "password_hash": password_hash,
            "role": role.value,
            "pharmacy_id": pharmacy_id,
            "created_at": now,
            "updated_at": now,
            "active": True,
        }
        await self.collection.insert_one(doc)
        return doc

    async def find_by_email(self, email: str) -> dict | None:
        await self.ensure_indexes()
        return await self.collection.find_one({"email": email.lower(), "active": True})

    async def find_by_id(self, user_id: str) -> dict | None:
        return await self.collection.find_one({"_id": user_id, "active": True})

