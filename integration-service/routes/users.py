"""routes/users.py — Sprint 2: fix require_admin, thêm profile cache invalidation"""
import json
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, EmailStr
from middleware.auth import verify_token, require_admin
from middleware import service_client as svc

router = APIRouter()


class CreateAdminRequest(BaseModel):
    name: str
    email: EmailStr
    password: str
    phone: str = ""



@router.get("/me")
async def get_me(request: Request, payload: dict = Depends(verify_token)):
    user_id = payload["sub"]
    redis = getattr(request.app.state, "redis", None)
    if redis:
        cached = await redis.get(f"user:{user_id}")
        if cached:
            try:
                return json.loads(cached)
            except Exception:
                pass
    return await svc.get("user", f"/users/{user_id}")


@router.put("/me")
async def update_me(request: Request, body: dict, payload: dict = Depends(verify_token)):
    user_id = payload["sub"]
    result = await svc.put("user", f"/users/{user_id}", body)
    # Invalidate cache
    redis = getattr(request.app.state, "redis", None)
    if redis:
        await redis.delete(f"user:{user_id}")
    return result


@router.get("/")
async def list_users(payload: dict = Depends(require_admin)):   # ← không có ()
    return await svc.get("user", "/users")


@router.get("/shippers")
async def list_shippers(payload: dict = Depends(require_admin)):
    return await svc.get("user", "/users/shippers/list")




@router.post("/admins")
async def create_admin(body: CreateAdminRequest, payload: dict = Depends(require_admin)):
    if len(body.password) < 6:
        raise HTTPException(400, "Mật khẩu tối thiểu 6 ký tự")
    result = await svc.post("user", "/users/register", {
        "name": body.name,
        "email": body.email,
        "password": body.password,
        "phone": body.phone,
        "role": "admin",
    })
    return {"user": result.get("user"), "message": "Tạo admin thành công"}

@router.get("/{user_id}")
async def get_user(user_id: int, payload: dict = Depends(verify_token)):
    return await svc.get("user", f"/users/{user_id}")
