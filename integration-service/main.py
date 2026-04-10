"""
Integration Service — Sprint 2
Port: 8000
Thêm: health check aggregator, Redis cache stats, request logging middleware.
"""
import os
import time
import logging
from contextlib import asynccontextmanager
import json
from fastapi.responses import JSONResponse
import redis.asyncio as aioredis
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from routes import auth, users, restaurants, orders, delivery, payments, reviews, notifications
from routes.webhooks   import router as webhook_router
from routes.sse        import router as sse_router
from routes.analytics  import router as analytics_router

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("integration")

SERVICE_URLS = {
    "user":         os.getenv("USER_SERVICE_URL",         "http://user-service:8001"),
    "restaurant":   os.getenv("RESTAURANT_SERVICE_URL",   "http://restaurant-service:8002"),
    "order":        os.getenv("ORDER_SERVICE_URL",         "http://order-service:8003"),
    "delivery":     os.getenv("DELIVERY_SERVICE_URL",      "http://delivery-service:8004"),
    "payment":      os.getenv("PAYMENT_SERVICE_URL",       "http://payment-service:8005"),
    "review":       os.getenv("REVIEW_SERVICE_URL",        "http://review-service:8006"),
    "notification": os.getenv("NOTIFICATION_SERVICE_URL",  "http://notification-service:8007"),
}


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.redis = aioredis.from_url(
        os.getenv("REDIS_URL", "redis://localhost:6379"),
        encoding="utf-8", decode_responses=True,
    )
    try:
        await app.state.redis.ping()
        logger.info("✅ Redis connected")
    except Exception as e:
        logger.warning(f"⚠️  Redis unavailable: {e} — running without cache")
        app.state.redis = None
    yield
    if app.state.redis:
        await app.state.redis.aclose()


app = FastAPI(
    title="Food Delivery — Integration Service",
    description="ESB/Orchestrator — cổng duy nhất cho toàn bộ client",
    version="2.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ── Request logging middleware ────────────────────────────────────────
@app.middleware("http")
async def log_requests(request: Request, call_next):
    start = time.time()
    response = await call_next(request)
    dur = round((time.time() - start) * 1000, 1)
    logger.info(f"{request.method} {request.url.path} → {response.status_code} ({dur}ms)")
    return response


# ── Routes ────────────────────────────────────────────────────────────
app.include_router(auth.router,          prefix="/api/auth",          tags=["Auth"])
app.include_router(users.router,         prefix="/api/users",         tags=["Users"])
app.include_router(restaurants.router,   prefix="/api/restaurants",   tags=["Restaurants"])
app.include_router(orders.router,        prefix="/api/orders",        tags=["Orders"])
app.include_router(delivery.router,      prefix="/api/delivery",      tags=["Delivery"])
app.include_router(payments.router,      prefix="/api/payments",      tags=["Payments"])
app.include_router(reviews.router,       prefix="/api/reviews",       tags=["Reviews"])
app.include_router(notifications.router, prefix="/api/notifications", tags=["Notifications"])
app.include_router(webhook_router,       prefix="/webhooks",          tags=["Webhooks"])
app.include_router(sse_router,           prefix="/api/sse",           tags=["SSE"])
app.include_router(analytics_router,     prefix="/api/analytics",     tags=["Analytics"])


# ── Health aggregator ─────────────────────────────────────────────────
@app.get("/health", tags=["System"])
async def health():
    import httpx
    results = {"integration-service": "ok", "redis": "unknown", "services": {}}

    # Redis
    redis = getattr(app.state, "redis", None)
    if redis:
        try:
            await redis.ping()
            results["redis"] = "ok"
        except Exception:
            results["redis"] = "error"
    else:
        results["redis"] = "disabled"

    # Downstream services
    async with httpx.AsyncClient(timeout=2.0) as client:
        for name, base_url in SERVICE_URLS.items():
            try:
                r = await client.get(f"{base_url}/health")
                results["services"][name] = "ok" if r.status_code == 200 else f"http_{r.status_code}"
            except Exception:
                results["services"][name] = "unreachable"

    overall = "ok" if all(v == "ok" for v in results["services"].values()) else "degraded"
    results["overall"] = overall
    status_code = 200 if overall == "ok" else 207
    return JSONResponse(content=results, status_code=status_code)


@app.get("/api/config/maps", tags=["Config"])
async def get_maps_config():
    """Trả về đủ key cho backend REST và frontend hiển thị bản đồ."""
    api_key = os.getenv("GOONG_API_KEY", "")
    maptiles_key = os.getenv("GOONG_MAPTILES_KEY", "")
    return {
        "goong_api_key": api_key,
        "goong_maptiles_key": maptiles_key,
        "goong_js_key": maptiles_key,
    }


@app.get("/api/config/firebase", tags=["Config"])
async def get_firebase_config():
    """Trả về Firebase config public cho frontend, ưu tiên env tách riêng."""
    import json

    config = {
        "apiKey": os.getenv("FIREBASE_API_KEY", ""),
        "authDomain": os.getenv("FIREBASE_AUTH_DOMAIN", ""),
        "databaseURL": os.getenv("FIREBASE_DATABASE_URL", os.getenv("FIREBASE_URL", "")),
        "projectId": os.getenv("FIREBASE_PROJECT_ID", ""),
        "storageBucket": os.getenv("FIREBASE_STORAGE_BUCKET", ""),
        "messagingSenderId": os.getenv("FIREBASE_MESSAGING_SENDER_ID", ""),
        "appId": os.getenv("FIREBASE_APP_ID", ""),
    }

    if not config["databaseURL"]:
        raw = os.getenv("FIREBASE_CONFIG", "")
        if raw:
            try:
                parsed = json.loads(raw)
                config.update({
                    k: parsed.get(k, config.get(k, ""))
                    for k in ("apiKey", "authDomain", "databaseURL", "projectId",
                              "storageBucket", "messagingSenderId", "appId")
                })
            except Exception:
                pass

    return {k: v for k, v in config.items() if v}


@app.get("/api/stats/redis", tags=["System"])
async def redis_stats():
    """Thống kê Redis: cache keys, memory."""
    redis = getattr(app.state, "redis", None)
    if not redis:
        return {"status": "Redis not connected"}
    info = await redis.info("memory")
    keys = await redis.dbsize()
    return {
        "total_keys":   keys,
        "used_memory":  info.get("used_memory_human"),
        "peak_memory":  info.get("used_memory_peak_human"),
    }
@app.get("/")
async def root():
    return {"service": "integration-service"}