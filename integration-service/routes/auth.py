"""
Auth routes — Sprint 2
Thêm: logout (blacklist token), /me với Redis cache.
"""
import time

from fastapi import APIRouter, HTTPException, Request, Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, EmailStr

from middleware import service_client as svc
from middleware.auth import verify_token, blacklist_token, is_blacklisted, security

router = APIRouter()


class RegisterRequest(BaseModel):
    name:     str
    email:    EmailStr
    password: str
    phone:    str = ""
    role:     str = "customer"


class LoginRequest(BaseModel):
    email:    EmailStr
    password: str


@router.post("/register", summary="Đăng ký tài khoản mới")
async def register(body: RegisterRequest):
    if body.role not in ("customer", "shipper", "admin"):
        raise HTTPException(400, "Role không hợp lệ: customer | shipper | admin")
    return await svc.post("user", "/users/register", body.model_dump())


@router.post("/login", summary="Đăng nhập")
async def login(request: Request, body: LoginRequest):
    result = await svc.post("user", "/users/login", body.model_dump())
    # Cache user profile vào Redis 5 phút
    redis = getattr(request.app.state, "redis", None)
    if redis and result.get("user"):
        user = result["user"]
        import json
        await redis.setex(f"user:{user['id']}", 300, json.dumps(user))
    return result


@router.post("/logout", summary="Đăng xuất — blacklist token")
async def logout(
    request: Request,
    credentials: HTTPAuthorizationCredentials = Depends(security),
):
    if not credentials:
        return {"message": "OK"}
    token   = credentials.credentials
    payload = verify_token(credentials)
    exp     = payload.get("exp", int(time.time()) + 86400)
    await blacklist_token(request, token, exp)
    return {"message": "Đăng xuất thành công"}


@router.get("/me", summary="Thông tin user hiện tại")
async def me(
    request: Request,
    credentials: HTTPAuthorizationCredentials = Depends(security),
):
    if credentials and await is_blacklisted(request, credentials.credentials):
        raise HTTPException(401, "Token đã bị thu hồi, vui lòng đăng nhập lại")

    payload = verify_token(credentials)
    user_id = payload["sub"]

    # Thử Redis cache trước
    redis = getattr(request.app.state, "redis", None)
    if redis:
        import json
        cached = await redis.get(f"user:{user_id}")
        if cached:
            try:
                return {"user": json.loads(cached), "cached": True}
            except Exception:
                pass

    user = await svc.get("user", f"/users/{user_id}")
    return {"user": user, "cached": False}
