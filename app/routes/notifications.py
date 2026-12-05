from fastapi import APIRouter, Depends

from app.core.dependencies import get_current_user
from app.database.mongodb import get_database

router = APIRouter(tags=["Notifications"])


@router.get("/notifications")
async def notification_history(user=Depends(get_current_user)):
    query = {"recipient": user["email"]}
    items = []
    async for item in get_database().notifications.find(query).sort("created_at", -1).limit(100):
        item["id"] = str(item.pop("_id"))
        items.append(item)
    return items
