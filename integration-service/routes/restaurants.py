"""routes/restaurants.py
QUAN TRỌNG - Thứ tự route:
  Tất cả route cụ thể (cuisine-types, weather, menu/...) phải đứng TRƯỚC
  route tham số (/{restaurant_id}) để tránh FastAPI match sai.
"""
from fastapi import APIRouter, Depends
from middleware.auth import require_admin
from middleware import service_client as svc
from third_party import goong

router = APIRouter()


# ── 1. Routes CỤ THỂ - phải đứng TRƯỚC /{restaurant_id} ─────────────

@router.get("/cuisine-types")
async def cuisine_types():
    return await svc.get("restaurant", "/restaurants/cuisine-types")


@router.get("/weather")
async def get_weather(lat: float = 21.0245, lng: float = 105.8412):
    from third_party.openweather import get_weather as _get_weather
    return await _get_weather(lat, lng)


@router.put("/menu/{item_id}")
async def update_menu_item(item_id: int, body: dict,
                           payload: dict = Depends(require_admin)):
    return await svc.put("restaurant", f"/menu/{item_id}", body)


@router.delete("/menu/{item_id}")
async def delete_menu_item(item_id: int,
                           payload: dict = Depends(require_admin)):
    return await svc.delete("restaurant", f"/menu/{item_id}")


# ── 2. Root route ─────────────────────────────────────────────────────

@router.get("/")
async def list_restaurants(q: str = None, cuisine: str = None,
                           is_open: int = None, lat: float = None,
                           lng: float = None):
    params = {}
    if q:              params["q"]       = q
    if cuisine:        params["cuisine"] = cuisine
    if is_open is not None: params["is_open"] = is_open

    restaurants = await svc.get("restaurant", "/restaurants", params=params)

    if lat and lng:
        for r in restaurants:
            if r.get("lat") and r.get("lng"):
                try:
                    dist = await goong.calculate_distance(lat, lng, r["lat"], r["lng"])
                except Exception:
                    dist = None

                if dist:
                    r["distance_km"] = dist["distance_km"]
                    r["duration_minutes"] = dist["duration_minutes"]

        restaurants.sort(key=lambda r: (r.get("distance_km") is None, r.get("distance_km") or 0))

    return restaurants


@router.post("/")
async def create_restaurant(body: dict, payload: dict = Depends(require_admin)):
    if body.get("address") and not body.get("lat"):
        coords = await goong.geocode(body["address"])
        if coords:
            body["lat"] = coords["lat"]
            body["lng"] = coords["lng"]
    return await svc.post("restaurant", "/restaurants", body)


# ── 3. Routes THAM SỐ /{restaurant_id} - phải đứng SAU ──────────────

@router.get("/{restaurant_id}")
async def get_restaurant(restaurant_id: int):
    return await svc.get("restaurant", f"/restaurants/{restaurant_id}")


@router.get("/{restaurant_id}/menu")
async def get_menu(restaurant_id: int, popular_only: int = 0):
    return await svc.get("restaurant", f"/restaurants/{restaurant_id}/menu",
                         params={"popular_only": popular_only})


@router.put("/{restaurant_id}")
async def update_restaurant(restaurant_id: int, body: dict,
                            payload: dict = Depends(require_admin)):
    return await svc.put("restaurant", f"/restaurants/{restaurant_id}", body)


@router.post("/{restaurant_id}/menu")
async def add_menu_item(restaurant_id: int, body: dict,
                        payload: dict = Depends(require_admin)):
    body["restaurant_id"] = restaurant_id
    return await svc.post("restaurant", "/menu", body)
