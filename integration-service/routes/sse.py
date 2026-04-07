"""
routes/sse.py — Server-Sent Events  (Sprint 3 fix)
EventSource browser không gửi được Authorization header,
nên token phải truyền qua query param: ?token=<jwt>
"""
import asyncio
import json
from typing import Optional

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import StreamingResponse
from jose import JWTError, jwt
import os

from middleware import service_client as svc

router = APIRouter()

SECRET_KEY    = os.getenv("JWT_SECRET", "supersecretkey_change_in_prod")
ALGORITHM     = "HS256"
POLL_INTERVAL = 3
MAX_DURATION  = 1800   # 30 phút


def _verify_query_token(token: str) -> dict:
    """Verify JWT truyền qua query string."""
    try:
        return jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
    except JWTError:
        raise HTTPException(401, "Token không hợp lệ")


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@router.get("/track/{order_id}", summary="SSE — customer tracking shipper")
async def sse_track(
    order_id: int,
    token: str = Query(..., description="JWT access token"),
):
    """
    Browser kết nối: new EventSource(`/api/sse/track/${orderId}?token=${jwt}`)
    Push mỗi 3s: {status, shipper_location: {lat, lng}}
    """
    _verify_query_token(token)   # xác thực trước khi mở stream

    async def stream():
        elapsed   = 0
        last_snap = None
        yield _sse("connected", {"order_id": order_id})

        while elapsed < MAX_DURATION:
            await asyncio.sleep(POLL_INTERVAL)
            elapsed += POLL_INTERVAL
            try:
                delivery = await svc.get("delivery", f"/deliveries/{order_id}/track")
                order    = await svc.get("order",    f"/orders/{order_id}")
                snap = {
                    "order_id":         order_id,
                    "status":           order.get("status"),
                    "shipper_location": delivery.get("shipper_location"),
                    "delivery_status":  delivery.get("status"),
                }
                if snap != last_snap:
                    last_snap = snap
                    yield _sse("update", snap)
                if order.get("status") in ("DELIVERED", "CANCELLED"):
                    yield _sse("done", {"order_id": order_id, "status": order.get("status")})
                    return
            except Exception as e:
                yield _sse("error", {"message": str(e)})
                await asyncio.sleep(5)

        yield _sse("timeout", {"message": "Timeout 30 phút"})

    return StreamingResponse(stream(), media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no",
                 "Access-Control-Allow-Origin": "*"})


@router.get("/orders/live", summary="SSE — admin live order feed")
async def sse_orders_live(
    token: str = Query(..., description="JWT access token (admin only)"),
):
    payload = _verify_query_token(token)
    if payload.get("role") not in ("admin", "shipper"):
        raise HTTPException(403, "Chỉ admin/shipper mới dùng được")

    async def stream():
        last_signature = None
        last_ping  = asyncio.get_event_loop().time()
        yield _sse("connected", {"role": payload.get("role")})

        while True:
            await asyncio.sleep(4)
            try:
                # Shipper chỉ thấy đơn của mình; admin thấy tất cả
                if payload.get("role") == "shipper":
                    orders = await svc.get("order", "/orders",
                                           params={"shipper_id": payload["sub"]})
                else:
                    orders = await svc.get("order", "/orders")

                signature = [
                    {
                        "id": o.get("id"),
                        "status": o.get("status"),
                        "shipper_id": o.get("shipper_id"),
                        "updated_at": o.get("updated_at"),
                    }
                    for o in orders
                ]
                if signature != last_signature:
                    prev_count = len(last_signature or [])
                    count = len(orders)
                    diff = count - prev_count
                    yield _sse("new_orders", {
                        "total": count,
                        "new_count": diff,
                        "latest": orders[:min(3, max(abs(diff), 1))],
                    })
                    last_signature = signature

                # Heartbeat mỗi 25s để nginx / load balancer không cắt kết nối
                now = asyncio.get_event_loop().time()
                if now - last_ping >= 25:
                    yield _sse("ping", {"ts": int(now)})
                    last_ping = now

            except Exception as e:
                yield _sse("error", {"message": str(e)})
                await asyncio.sleep(5)

    return StreamingResponse(stream(), media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no",
                 "Access-Control-Allow-Origin": "*"})

