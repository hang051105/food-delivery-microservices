"""routes/notifications.py — Sprint 3: unread count, mark-all-read"""
from fastapi import APIRouter, Depends
from middleware.auth import verify_token
from middleware import service_client as svc

router = APIRouter()


@router.get("/my")
async def my_notifications(payload: dict = Depends(verify_token)):
    return await svc.get("notification", "/notifications",
                         params={"user_id": payload["sub"]})


@router.get("/my/unread-count")
async def unread_count(payload: dict = Depends(verify_token)):
    return await svc.get("notification", f"/notifications/unread-count/{payload['sub']}")


@router.put("/{notif_id}/read")
async def mark_read(notif_id: int, payload: dict = Depends(verify_token)):
    return await svc.put("notification", f"/notifications/{notif_id}/read", {})


@router.put("/my/read-all")
async def mark_all_read(payload: dict = Depends(verify_token)):
    notifs = await svc.get("notification", "/notifications",
                           params={"user_id": payload["sub"]})
    for n in notifs:
        if not n.get("is_read"):
            try:
                await svc.put("notification", f"/notifications/{n['id']}/read", {})
            except Exception:
                pass
    return {"message": f"Đã đánh dấu {len(notifs)} thông báo là đã đọc"}
