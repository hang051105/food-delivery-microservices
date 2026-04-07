"""
Service client - httpx async wrapper để integration-service gọi các service khác.
"""
import os
from typing import Any, Optional

import httpx

# Service URLs từ environment
SERVICE_URLS = {
    "user":         os.getenv("USER_SERVICE_URL",         "http://localhost:8001"),
    "restaurant":   os.getenv("RESTAURANT_SERVICE_URL",   "http://localhost:8002"),
    "order":        os.getenv("ORDER_SERVICE_URL",         "http://localhost:8003"),
    "delivery":     os.getenv("DELIVERY_SERVICE_URL",      "http://localhost:8004"),
    "payment":      os.getenv("PAYMENT_SERVICE_URL",       "http://localhost:8005"),
    "review":       os.getenv("REVIEW_SERVICE_URL",        "http://localhost:8006"),
    "notification": os.getenv("NOTIFICATION_SERVICE_URL",  "http://localhost:8007"),
}

TIMEOUT = httpx.Timeout(10.0)


async def call(
    service: str,
    method: str,
    path: str,
    *,
    json: Optional[dict] = None,
    params: Optional[dict] = None,
    headers: Optional[dict] = None,
) -> Any:
    """
    Gọi một service nội bộ và trả về JSON response.
    Ném HTTPException nếu service trả lỗi.
    """
    from fastapi import HTTPException

    base = SERVICE_URLS[service]
    url = f"{base}{path}"

    async with httpx.AsyncClient(timeout=TIMEOUT) as client:
        resp = await client.request(
            method.upper(),
            url,
            json=json,
            params=params,
            headers=headers or {},
        )

    if resp.status_code >= 400:
        try:
            detail = resp.json().get("detail", resp.text)
        except Exception:
            detail = resp.text
        raise HTTPException(status_code=resp.status_code, detail=detail)

    return resp.json()


# Convenience shortcuts
async def get(service: str, path: str, **kw):
    return await call(service, "GET", path, **kw)

async def post(service: str, path: str, body: dict, **kw):
    return await call(service, "POST", path, json=body, **kw)

async def put(service: str, path: str, body: dict, **kw):
    return await call(service, "PUT", path, json=body, **kw)

async def delete(service: str, path: str, **kw):
    return await call(service, "DELETE", path, **kw)
