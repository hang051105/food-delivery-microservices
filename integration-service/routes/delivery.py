"""routes/delivery.py — gán shipper đồng bộ + tự chọn shipper gần nhất theo GPS hiện tại"""
import math
from datetime import datetime

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from middleware.auth import verify_token, require_admin, require_shipper
from middleware import service_client as svc
from third_party import firebase, goong

router = APIRouter()


def _parse_utc_naive(value: str):
    if not value:
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%d %H:%M:%S")
    except Exception:
        return None


def _haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371.0
    p1 = math.radians(lat1)
    p2 = math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


async def _pick_nearest_shipper(order: dict) -> dict:
    shippers = await svc.get("user", "/users/shippers/list")
    if not shippers:
        raise HTTPException(400, "Không có shipper hoạt động")

    busy_info = await svc.get("delivery", "/deliveries/shippers/available")
    busy_ids = set(busy_info.get("busy_shipper_ids", []))

    available_shippers = [s for s in shippers if s.get("id") not in busy_ids]
    if not available_shippers:
        raise HTTPException(400, "Không còn shipper rảnh")

    restaurant = None
    target_lat = order.get("delivery_lat")
    target_lng = order.get("delivery_lng")

    try:
        restaurant = await svc.get("restaurant", f"/restaurants/{order['restaurant_id']}")
    except Exception:
        restaurant = None

    if restaurant and restaurant.get("lat") is not None and restaurant.get("lng") is not None:
        target_lat = restaurant.get("lat")
        target_lng = restaurant.get("lng")

    if target_lat is None or target_lng is None:
        raise HTTPException(400, "Đơn hàng chưa có toạ độ để tính khoảng cách")

    locations = await svc.get("delivery", "/deliveries/shippers/locations")
    location_by_shipper = {}
    for item in locations:
        shipper_id = item.get("shipper_id")
        if shipper_id not in location_by_shipper:
            location_by_shipper[shipper_id] = item

    now = datetime.utcnow()
    candidates = []
    for shipper in available_shippers:
        loc = location_by_shipper.get(shipper.get("id"))
        if not loc:
            continue

        updated_at = _parse_utc_naive(loc.get("updated_at"))
        freshness_minutes = None
        if updated_at:
            freshness_minutes = (now - updated_at).total_seconds() / 60.0
            if freshness_minutes > 30:
                continue

        try:
            distance_km = _haversine_km(
                float(loc["lat"]), float(loc["lng"]), float(target_lat), float(target_lng)
            )
        except Exception:
            continue

        candidates.append({
            "shipper": shipper,
            "location": loc,
            "distance_km": round(distance_km, 3),
            "freshness_minutes": round(freshness_minutes, 1) if freshness_minutes is not None else None,
        })

    if not candidates:
        raise HTTPException(400, "Không có shipper nào đang bật GPS gần đây để tự gán")

    candidates.sort(key=lambda x: (x["distance_km"], x["freshness_minutes"] or 999999))
    return {
        "target": {
            "lat": target_lat,
            "lng": target_lng,
            "mode": "restaurant" if restaurant and restaurant.get("lat") is not None and restaurant.get("lng") is not None else "delivery",
        },
        "best": candidates[0],
        "candidates": candidates,
    }


@router.get("/")
async def list_deliveries(payload: dict = Depends(require_admin)):
    return await svc.get("delivery", "/deliveries")


@router.get("/shippers/available")
async def available_shippers(payload: dict = Depends(require_admin)):
    return await svc.get("delivery", "/deliveries/shippers/available")


@router.get("/shippers/locations")
async def get_shipper_locations(payload: dict = Depends(require_admin)):
    return await svc.get("delivery", "/deliveries/shippers/locations")


@router.get("/{order_id}/track")
async def track_delivery(order_id: int, payload: dict = Depends(verify_token)):
    return await svc.get("delivery", f"/deliveries/{order_id}/track")


@router.get("/{order_id}/route")
async def get_delivery_route(order_id: int, payload: dict = Depends(verify_token)):
    return await svc.get("delivery", f"/deliveries/{order_id}/route")

@router.get("/{order_id}/directions")
async def get_delivery_directions(order_id: int, payload: dict = Depends(verify_token)):
    order = await svc.get("order", f"/orders/{order_id}")
    if not order.get("delivery_lat") or not order.get("delivery_lng"):
        raise HTTPException(400, "Đơn hàng chưa có tọa độ giao hàng")

    track = await svc.get("delivery", f"/deliveries/{order_id}/track")
    shipper_loc = track.get("shipper_location") if isinstance(track, dict) else None
    if not shipper_loc:
        raise HTTPException(404, "Chưa có vị trí shipper để vẽ đường đi")

    route = await goong.get_directions(
        float(shipper_loc["lat"]),
        float(shipper_loc["lng"]),
        float(order["delivery_lat"]),
        float(order["delivery_lng"]),
        vehicle="bike",
    )
    if not route:
        raise HTTPException(502, "Không lấy được chỉ đường từ Goong")

    return {
        "order_id": order_id,
        "origin": {"lat": float(shipper_loc["lat"]), "lng": float(shipper_loc["lng"])},
        "destination": {"lat": float(order["delivery_lat"]), "lng": float(order["delivery_lng"])},
        **route,
    }


@router.put("/location")
async def update_shipper_location(
    body: dict,
    background_tasks: BackgroundTasks,
    payload: dict = Depends(require_shipper),
):
    shipper_id = int(payload["sub"])
    body["shipper_id"] = shipper_id

    result = await svc.put("delivery", "/deliveries/location", body)

    lat = body.get("lat")
    lng = body.get("lng")
    order_id = body.get("order_id")
    speed = body.get("speed_kmh", 0)

    if lat and lng:
        background_tasks.add_task(
            firebase.update_shipper_location,
            shipper_id, lat, lng, order_id, speed
        )

    return {**result, "firebase_realtime": firebase._is_configured()}




@router.get("/nearest-candidates/{order_id}")
async def nearest_shipper_candidates(order_id: int, payload: dict = Depends(require_admin)):
    order = await svc.get("order", f"/orders/{order_id}")
    auto_pick = await _pick_nearest_shipper(order)
    return {
        "order_id": order_id,
        "target": auto_pick["target"],
        "candidates": [
            {
                "shipper": item["shipper"],
                "distance_km": item["distance_km"],
                "freshness_minutes": item["freshness_minutes"],
                "location_updated_at": item["location"].get("updated_at"),
            }
            for item in auto_pick["candidates"]
        ],
        "picked_shipper": auto_pick["best"]["shipper"],
    }

@router.post("/assign")
async def assign_shipper(
    body: dict,
    background_tasks: BackgroundTasks,
    payload: dict = Depends(require_admin),
):
    order_id = body.get("order_id")
    shipper_id = body.get("shipper_id")
    if not order_id:
        raise HTTPException(400, "Thiếu order_id")

    order = await svc.get("order", f"/orders/{order_id}")
    if order.get("status") in {"CANCELLED", "DELIVERED"}:
        raise HTTPException(400, "Không thể gán shipper cho đơn đã hủy hoặc hoàn tất")

    auto_pick = None
    if not shipper_id:
        auto_pick = await _pick_nearest_shipper(order)
        shipper_id = auto_pick["best"]["shipper"]["id"]

    try:
        shipper = await svc.get("user", f"/users/{int(shipper_id)}")
    except Exception:
        raise HTTPException(404, "Không tìm thấy shipper")
    if shipper.get("role") != "shipper":
        raise HTTPException(400, "Người được chọn không phải shipper")

    delivery_body = {"order_id": order_id, "shipper_id": int(shipper_id)}

    result = await svc.post("delivery", "/deliveries/assign", delivery_body)
    order = await svc.put("order", f"/orders/{order_id}/assign-shipper", {"shipper_id": shipper_id})

    background_tasks.add_task(_post_assign_tasks, order, shipper_id)

    response = {
        **order,
        "delivery_status": result.get("status"),
        "assigned_at": result.get("assigned_at"),
        "shipper_id": int(shipper_id),
    }

    if auto_pick:
        return {
            **response,
            "auto_assigned": True,
            "picked_shipper": auto_pick["best"]["shipper"],
            "distance_km": auto_pick["best"]["distance_km"],
            "location_updated_at": auto_pick["best"]["location"].get("updated_at"),
            "target": auto_pick["target"],
        }
    return response


@router.post("/assign/nearest")
async def assign_nearest_shipper(
    body: dict,
    background_tasks: BackgroundTasks,
    payload: dict = Depends(require_admin),
):
    return await assign_shipper(body, background_tasks, payload)


async def _post_assign_tasks(order: dict, shipper_id: int):
    order_id = order["id"]
    try:
        shipper = await svc.get("user", f"/users/{shipper_id}")

        await firebase.push_notification(
            shipper_id, "ORDER_ASSIGNED",
            f"Đơn #{order_id} được gán cho bạn",
            f"{order.get('recipient_name', 'Khách hàng')} · {order.get('recipient_phone', '---')} · {order.get('delivery_address', '')}",
        )

        await firebase.update_order_status(
            order_id, order.get("status", "CONFIRMED"), shipper_id
        )


        await svc.post("notification", "/notifications", {
            "user_id": shipper_id,
            "type": "ORDER_ASSIGNED",
            "title": f"Đơn #{order_id} được gán cho bạn",
            "body": f"{order.get('recipient_name', 'Khách hàng')} · {order.get('recipient_phone', '---')} · {order.get('delivery_address', '')}",
        })
    except Exception as e:
        print(f"[WARN] post_assign_tasks: {e}")
