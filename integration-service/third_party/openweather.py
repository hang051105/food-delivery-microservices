"""
OpenWeatherMap API — Sprint 4
Docs: https://openweathermap.org/api
Free tier: 1,000 calls/ngày mãi mãi
Đăng ký: https://home.openweathermap.org/users/sign_up

Dùng để: hiển thị thời tiết trên trang chủ customer
→ gợi ý món ăn phù hợp theo thời tiết
"""
import os
from typing import Optional
import httpx

API_KEY  = os.getenv("OPENWEATHER_API_KEY", "")
BASE_URL = "https://api.openweathermap.org/data/2.5"


async def get_weather(lat: float, lng: float) -> Optional[dict]:
    """
    Lấy thời tiết hiện tại theo tọa độ.
    Trả về dict hoặc None nếu không có API key / lỗi.
    """
    if not API_KEY or API_KEY in ("", "your_openweather_key_here"):
        # Dev mode: trả về dữ liệu mẫu
        return _mock_weather()

    try:
        async with httpx.AsyncClient(timeout=5) as client:
            resp = await client.get(
                f"{BASE_URL}/weather",
                params={
                    "lat":   lat,
                    "lon":   lng,
                    "appid": API_KEY,
                    "units": "metric",
                    "lang":  "vi",
                },
            )
        if resp.status_code != 200:
            return _mock_weather()

        data = resp.json()
        condition = data["weather"][0]["main"]
        temp      = round(data["main"]["temp"], 1)
        feels     = round(data["main"]["feels_like"], 1)
        humidity  = data["main"]["humidity"]
        desc      = data["weather"][0]["description"]

        return {
            "condition":   condition,
            "temp":        temp,
            "feels_like":  feels,
            "humidity":    humidity,
            "description": desc,
            "icon":        _condition_icon(condition),
            "suggestion":  _food_suggestion(condition, temp),
            "city":        data.get("name", ""),
        }
    except Exception as e:
        print(f"[OpenWeather] Error: {e}")
        return _mock_weather()


def _condition_icon(condition: str) -> str:
    icons = {
        "Clear":       "☀️",
        "Clouds":      "☁️",
        "Rain":        "🌧️",
        "Drizzle":     "🌦️",
        "Thunderstorm":"⛈️",
        "Snow":        "❄️",
        "Mist":        "🌫️",
        "Fog":         "🌫️",
        "Haze":        "🌁",
    }
    return icons.get(condition, "🌤️")


def _food_suggestion(condition: str, temp: float) -> str:
    """Gợi ý món ăn dựa trên thời tiết."""
    if condition in ("Rain", "Drizzle", "Thunderstorm"):
        return "🌧️ Trời mưa — Phở nóng, bún bò Huế hay mì quảng nghe tuyệt!"
    if condition == "Snow":
        return "❄️ Trời lạnh — Lẩu, cháo nóng để ấm bụng nhé!"
    if condition == "Clear" and temp >= 32:
        return "☀️ Trời nóng — Gỏi cuốn, bún bò hay đồ uống lạnh đây!"
    if condition == "Clear" and temp >= 25:
        return "☀️ Thời tiết đẹp — Pizza hay cơm tấm đều ngon!"
    if temp < 20:
        return "🥶 Trời se lạnh — Phở, bún bò hay cháo nóng thật hợp!"
    if condition == "Clouds":
        return "☁️ Trời nhiều mây — Bất cứ món nào cũng ngon hôm nay!"
    return "🍽️ Thời tiết dễ chịu — Chọn món yêu thích của bạn nào!"


def _mock_weather() -> dict:
    """Trả về dữ liệu mẫu khi không có API key (dev mode)."""
    return {
        "condition":   "Clear",
        "temp":        28.5,
        "feels_like":  30.0,
        "humidity":    75,
        "description": "trời quang đãng",
        "icon":        "☀️",
        "suggestion":  "☀️ Thời tiết đẹp — Pizza hay cơm tấm đều ngon!",
        "city":        "Hà Nội",
        "is_mock":     True,
    }
