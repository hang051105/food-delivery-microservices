"""
JWT Middleware — Sprint 2
Fixes:
  - require_admin/require_shipper/require_customer là dependency function,
    dùng trực tiếp với Depends(require_admin) KHÔNG có ().
  - Thêm Redis-based rate limiting (100 req/min per IP).
  - Thêm blacklist token khi logout.
"""
import os
import time
from typing import Optional

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt

SECRET_KEY = os.getenv("JWT_SECRET", "supersecretkey_change_in_prod")
ALGORITHM  = "HS256"

security = HTTPBearer(auto_error=False)


# ── Token verification ────────────────────────────────────────────────
def verify_token(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(security),
) -> dict:
    if not credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Thiếu Authorization header",
            headers={"WWW-Authenticate": "Bearer"},
        )
    token = credentials.credentials
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        return payload
    except JWTError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token không hợp lệ hoặc đã hết hạn",
            headers={"WWW-Authenticate": "Bearer"},
        )


# ── Role guard factory ────────────────────────────────────────────────
def require_role(*roles: str):
    """
    Trả về dependency function kiểm tra role.
    Dùng: Depends(require_role("admin", "shipper"))
    Hoặc shortcut: Depends(require_admin)
    """
    def _checker(
        credentials: Optional[HTTPAuthorizationCredentials] = Depends(security),
    ) -> dict:
        payload = verify_token(credentials)
        if payload.get("role") not in roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Yêu cầu role: {', '.join(roles)}. "
                       f"Bạn đang dùng role: {payload.get('role')}",
            )
        return payload
    return _checker


# ── Shortcuts — dùng trực tiếp: Depends(require_admin) ───────────────
require_admin    = require_role("admin")
require_shipper  = require_role("shipper")
require_customer = require_role("customer")
require_any      = require_role("customer", "admin", "shipper")


# ── Redis Rate Limiter ────────────────────────────────────────────────
async def rate_limit(request: Request, limit: int = 100, window: int = 60):
    """
    Giới hạn request theo IP: mặc định 100 req/60s.
    Redis sliding window counter. Bỏ qua nếu Redis chưa kết nối.
    """
    redis = getattr(request.app.state, "redis", None)
    if not redis:
        return

    ip  = request.client.host if request.client else "unknown"
    key = f"ratelimit:{ip}:{int(time.time() // window)}"
    try:
        count = await redis.incr(key)
        if count == 1:
            await redis.expire(key, window)
        if count > limit:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"Quá nhiều request. Giới hạn: {limit} req/{window}s",
                headers={"Retry-After": str(window)},
            )
    except HTTPException:
        raise
    except Exception:
        pass  # Redis lỗi → cho qua


# ── Token blacklist (logout) ──────────────────────────────────────────
async def blacklist_token(request: Request, token: str, exp: int):
    redis = getattr(request.app.state, "redis", None)
    if not redis:
        return
    ttl = max(0, exp - int(time.time()))
    if ttl > 0:
        await redis.setex(f"blacklist:{token}", ttl, "1")


async def is_blacklisted(request: Request, token: str) -> bool:
    redis = getattr(request.app.state, "redis", None)
    if not redis:
        return False
    return await redis.exists(f"blacklist:{token}") > 0
