"""routes/reviews.py"""
from fastapi import APIRouter, Depends
from middleware.auth import verify_token
from middleware import service_client as svc

router = APIRouter()


@router.get("/restaurant/{restaurant_id}")
async def get_restaurant_reviews(restaurant_id: int):
    return await svc.get("review", f"/reviews/restaurant/{restaurant_id}")


@router.post("/")
async def create_review(body: dict, payload: dict = Depends(verify_token)):
    body["customer_id"] = int(payload["sub"])   # sub là string → ép int
    return await svc.post("review", "/reviews", body)


@router.get("/my")
async def my_reviews(payload: dict = Depends(verify_token)):
    return await svc.get("review", "/reviews", params={"customer_id": payload["sub"]})


@router.get("/order/{order_id}")
async def get_my_review_by_order(order_id: int, payload: dict = Depends(verify_token)):
    return await svc.get("review", f"/reviews/order/{order_id}/customer/{int(payload['sub'])}")


@router.put("/order/{order_id}")
async def update_my_review(order_id: int, body: dict, payload: dict = Depends(verify_token)):
    body["customer_id"] = int(payload["sub"])
    return await svc.put("review", f"/reviews/order/{order_id}/customer/{int(payload['sub'])}", body)
