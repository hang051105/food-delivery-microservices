"""
third_party/firebase.py — Firebase Realtime Database
Sprint: Firebase Integration

Cách hoạt động:
  - Backend (integration-service) write vào Firebase REST API
  - Frontend (browser) dùng Firebase JS SDK để listen thay đổi real-time
  - Kết quả: push thật từ server → browser, không cần poll

Firebase DB structure:
  /locations/{shipper_id}      ← shipper GPS, shipper write khi di chuyển
  /orders/{order_id}           ← order status, backend write khi có thay đổi
  /notifications/{user_id}/   ← push notification realtime

Đăng ký Firebase:
  1. https://console.firebase.google.com → New project
  2. Build → Realtime Database → Create database
  3. Rules: set {"rules": {".read": true, ".write": true}} cho dev
  4. Project Settings → General → lấy firebaseConfig object
  5. Lấy Realtime Database URL (ưu tiên FIREBASE_DATABASE_URL / databaseURL trong firebaseConfig)
  6. Với môi trường dev có rules mở, backend có thể ghi trực tiếp không cần FIREBASE_SECRET
"""
import os
import time
from typing import Optional, Any
import httpx

TIMEOUT = httpx.Timeout(5.0)


def _firebase_url() -> str:
    url = os.getenv("FIREBASE_DATABASE_URL", "") or os.getenv("FIREBASE_URL", "")
    if url:
        return url.rstrip("/")

    raw = os.getenv("FIREBASE_CONFIG", "")
    if raw:
        try:
            import json
            return str(json.loads(raw).get("databaseURL", "")).rstrip("/")
        except Exception:
            return ""
    return ""


def _firebase_secret() -> str:
    return (os.getenv("FIREBASE_SECRET", "") or "").strip()


def _is_configured() -> bool:
    return bool(_firebase_url())


def _url(path: str) -> str:
    """Build Firebase REST URL. Hỗ trợ cả mode public rules lẫn auth secret cũ."""
    base = _firebase_url()
    suffix = f"{path}.json"
    secret = _firebase_secret()
    if secret:
        return f"{base}{suffix}?auth={secret}"
    return f"{base}{suffix}"


async def write(path: str, data: dict) -> bool:
    """
    PUT data vào Firebase path (ghi đè).
    path VD: '/locations/3'  →  set vị trí shipper id=3
    """
    if not _is_configured():
        return False  # Silent skip nếu chưa cấu hình
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT) as client:
            r = await client.put(_url(path), json=data)
        return r.status_code == 200
    except Exception as e:
        print(f"[Firebase] write error: {e}")
        return False


async def patch(path: str, data: dict) -> bool:
    """
    PATCH — merge data vào Firebase path (chỉ cập nhật các field được truyền).
    path VD: '/orders/5'  →  update 1 số field của order 5
    """
    if not _is_configured():
        return False
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT) as client:
            r = await client.patch(_url(path), json=data)
        return r.status_code == 200
    except Exception as e:
        print(f"[Firebase] patch error: {e}")
        return False


async def push(path: str, data: dict) -> Optional[str]:
    """
    POST — push item vào Firebase list (Firebase tự tạo push_id).
    path VD: '/notifications/3'  →  push notification cho user 3
    Trả về push_id hoặc None nếu lỗi.
    """
    if not _is_configured():
        return None
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT) as client:
            r = await client.post(_url(path), json=data)
        if r.status_code == 200:
            return r.json().get("name")  # Firebase push_id
        return None
    except Exception as e:
        print(f"[Firebase] push error: {e}")
        return None


async def delete(path: str) -> bool:
    """Xóa node tại path."""
    if not _is_configured():
        return False
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT) as client:
            r = await client.delete(_url(path))
        return r.status_code == 200
    except Exception as e:
        print(f"[Firebase] delete error: {e}")
        return False


# ── High-level helpers ────────────────────────────────────────────────

async def update_shipper_location(shipper_id: int, lat: float, lng: float,
                                   order_id: Optional[int] = None,
                                   speed_kmh: float = 0) -> bool:
    """
    Ghi vị trí shipper vào Firebase /locations/{shipper_id}.
    Frontend customer listen path này để update map realtime.
    """
    return await write(f"/locations/{shipper_id}", {
        "lat":        lat,
        "lng":        lng,
        "order_id":   order_id,
        "speed_kmh":  speed_kmh,
        "updated_at": int(time.time()),
        "shipper_id": shipper_id,
    })


async def update_order_status(order_id: int, status: str,
                               shipper_id: Optional[int] = None) -> bool:
    """
    Ghi status mới của order vào Firebase /orders/{order_id}.
    Frontend customer listen để cập nhật UI tức thì.
    """
    data = {
        "status":     status,
        "updated_at": int(time.time()),
    }
    if shipper_id is not None:
        data["shipper_id"] = shipper_id
    return await patch(f"/orders/{order_id}", data)


async def push_notification(user_id: int, notif_type: str,
                             title: str, body: str = "") -> Optional[str]:
    """
    Push notification realtime cho user qua Firebase /notifications/{user_id}.
    Frontend listen path này, hiện toast/badge tức thì.
    """
    return await push(f"/notifications/{user_id}", {
        "type":  notif_type,
        "title": title,
        "body":  body,
        "ts":    int(time.time()),
        "read":  False,
    })


async def clear_shipper_location(shipper_id: int) -> bool:
    """Xóa vị trí shipper khi offline hoặc giao xong."""
    return await delete(f"/locations/{shipper_id}")
