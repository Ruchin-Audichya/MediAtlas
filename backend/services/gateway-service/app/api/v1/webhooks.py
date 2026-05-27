from fastapi import APIRouter, Depends, status
from motor.motor_asyncio import AsyncIOMotorDatabase

from shared.db.mongo import get_mongo_db
from shared.models.enums import UserRole
from shared.security.auth import require_roles
from shared.webhooks.manager import WebhookManager
from shared.webhooks.schemas import WebhookRegisterRequest, WebhookRegistration

router = APIRouter(prefix="/webhooks", tags=["webhooks"])


@router.post(
    "/register",
    response_model=WebhookRegistration,
    status_code=status.HTTP_201_CREATED,
)
async def register_webhook(
    request: WebhookRegisterRequest,
    db: AsyncIOMotorDatabase = Depends(get_mongo_db),
    claims: dict = Depends(require_roles(UserRole.ADMIN)),
) -> WebhookRegistration:
    _ = claims
    return await WebhookManager(db).register(request)
