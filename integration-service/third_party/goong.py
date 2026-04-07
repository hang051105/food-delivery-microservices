"""
Goong Maps API Integration
Docs: https://docs.goong.io
"""
import os
from typing import Optional

import httpx

GOONG_BASE = "https://rsapi.goong.io"
API_KEY = os.getenv("GOONG_API_KEY", "")


async def geocode(address: str) -> Optional[dict]:
    """
    Chuyển địa chỉ văn bản thành tọa độ lat/lng.
    Ví dụ: '144 Xuân Thủy, Cầu Giấy, Hà Nội' → {lat, lng}
    """
    async with httpx.AsyncClient(timeout=10) as client:
        resp = await client.get(
            f"{GOONG_BASE}/geocode",
            params={"address": address, "api_key": API_KEY},
        )
    data = resp.json()
    results = data.get("results", [])
    if not results:
        return None
    loc = results[0]["geometry"]["location"]
    return {
        "lat": loc["lat"],
        "lng": loc["lng"],
        "formatted_address": results[0].get("formatted_address", address),
    }


async def reverse_geocode(lat: float, lng: float) -> Optional[str]:
    """Chuyển tọa độ thành địa chỉ văn bản."""
    async with httpx.AsyncClient(timeout=10) as client:
        resp = await client.get(
            f"{GOONG_BASE}/geocode",
            params={"latlng": f"{lat},{lng}", "api_key": API_KEY},
        )
    data = resp.json()
    results = data.get("results", [])
    if not results:
        return None
    return results[0].get("formatted_address")


async def calculate_distance(
    origin_lat: float, origin_lng: float,
    dest_lat: float, dest_lng: float,
    vehicle: str = "bike",  # bike | car | taxi | truck
) -> Optional[dict]:
    """
    Tính khoảng cách và thời gian di chuyển giữa 2 điểm.
    Trả về: {distance_km, duration_minutes}
    """
    async with httpx.AsyncClient(timeout=10) as client:
        resp = await client.get(
            f"{GOONG_BASE}/DistanceMatrix",
            params={
                "origins":       f"{origin_lat},{origin_lng}",
                "destinations":  f"{dest_lat},{dest_lng}",
                "vehicle":       vehicle,
                "api_key":       API_KEY,
            },
        )
    data = resp.json()
    try:
        row = data["rows"][0]["elements"][0]
        return {
            "distance_km":      round(row["distance"]["value"] / 1000, 2),
            "duration_minutes": round(row["duration"]["value"] / 60, 1),
            "distance_text":    row["distance"]["text"],
            "duration_text":    row["duration"]["text"],
        }
    except (KeyError, IndexError):
        return None


async def place_autocomplete(input_text: str, location: str = "21.0245,105.8412") -> list:
    """
    Gợi ý địa chỉ khi user đang gõ (autocomplete).
    location: tọa độ trung tâm để ưu tiên kết quả gần đó (mặc định: Hà Nội)
    """
    async with httpx.AsyncClient(timeout=10) as client:
        resp = await client.get(
            f"{GOONG_BASE}/Place/AutoComplete",
            params={
                "input":    input_text,
                "api_key":  API_KEY,
                "location": location,
                "radius":   50000,  # 50km
            },
        )
    data = resp.json()
    return [
        {
            "place_id":    p["place_id"],
            "description": p["description"],
        }
        for p in data.get("predictions", [])
    ]


def _decode_polyline(encoded: str) -> list[dict]:
    coordinates = []
    index = lat = lng = 0
    length = len(encoded or "")
    while index < length:
        shift = result = 0
        while True:
            b = ord(encoded[index]) - 63
            index += 1
            result |= (b & 0x1F) << shift
            shift += 5
            if b < 0x20:
                break
        dlat = ~(result >> 1) if (result & 1) else (result >> 1)
        lat += dlat

        shift = result = 0
        while True:
            b = ord(encoded[index]) - 63
            index += 1
            result |= (b & 0x1F) << shift
            shift += 5
            if b < 0x20:
                break
        dlng = ~(result >> 1) if (result & 1) else (result >> 1)
        lng += dlng

        coordinates.append({"lat": lat / 1e5, "lng": lng / 1e5})
    return coordinates


async def get_directions(
    origin_lat: float, origin_lng: float,
    dest_lat: float, dest_lng: float,
    vehicle: str = "bike",
) -> Optional[dict]:
    """Lấy tuyến đường Goong Directions và decode polyline thành danh sách tọa độ."""
    async with httpx.AsyncClient(timeout=12) as client:
        resp = await client.get(
            f"{GOONG_BASE}/Direction",
            params={
                "origin": f"{origin_lat},{origin_lng}",
                "destination": f"{dest_lat},{dest_lng}",
                "vehicle": vehicle,
                "api_key": API_KEY,
            },
        )
    data = resp.json()
    try:
        route = data["routes"][0]
        leg = route["legs"][0]
        encoded = route.get("overview_polyline", {}).get("points", "")
        return {
            "distance_km": round(leg["distance"]["value"] / 1000, 2),
            "duration_minutes": round(leg["duration"]["value"] / 60, 1),
            "distance_text": leg["distance"].get("text"),
            "duration_text": leg["duration"].get("text"),
            "polyline": encoded,
            "points": _decode_polyline(encoded) if encoded else [],
        }
    except (KeyError, IndexError, TypeError):
        return None
