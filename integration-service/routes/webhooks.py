"""routes/webhooks.py — Fix: BackgroundTasks thay create_task"""
import json
import os
from datetime import datetime, timezone
from fastapi import APIRouter, BackgroundTasks, Header, HTTPException, Request
from middleware import service_client as svc
from third_party.sepay import parse_sepay_payload
from third_party import  firebase
from routes.orders import _try_auto_assign_nearest_shipper

router = APIRouter()
SEPAY_WEBHOOK_APIKEY = os.getenv("SEPAY_WEBHOOK_APIKEY", "").strip()
SEPAY_DEDUP_TTL = int(os.getenv("SEPAY_DEDUP_TTL", "21600"))  # 6 giờ

@router.post("/sepay")
async def sepay_webhook(
    request: Request,
    background_tasks: BackgroundTasks,
    authorization: str = Header(default=""),
):
    if SEPAY_WEBHOOK_APIKEY:
        expected = f"Apikey {SEPAY_WEBHOOK_APIKEY}"
        if authorization.strip() != expected:
            raise HTTPException(401, "Invalid webhook api key")

    raw_body = await request.body()

    try:
        data = json.loads(raw_body)
    except Exception:
        raise HTTPException(400, "Invalid JSON")

    parsed = parse_sepay_payload(data)
    if not parsed:
        return {"status": "ignored"}

    order_id = int(parsed["order_id"])
    amount = int(parsed["amount"])
    transaction_id = str(parsed["transaction_id"])
    payment_code = (parsed.get("payment_code") or "").strip()

    # chống trùng bằng Redis
    redis = getattr(request.app.state, "redis", None)
    dedup_key = f"sepay:txn:{transaction_id}"
    if redis:
        existed = await redis.get(dedup_key)
        if existed:
            return {"status": "duplicate", "transaction_id": transaction_id}

    payment = await svc.get("payment", f"/payments/{order_id}")
    if not payment:
        raise HTTPException(404, "Payment not found")

    expected_amount = int(payment.get("amount", 0) or 0)
    expected_code = (payment.get("payment_code") or "").strip()

    if expected_code and payment_code and expected_code != payment_code:
        return {"status": "ignored", "reason": "payment_code_mismatch"}

    if amount < expected_amount:
        return {"status": "ignored", "reason": "insufficient_amount"}

    try:
        await svc.put("payment", f"/payments/by-order/{order_id}", {
            "status":         "PAID",
            "transaction_id": transaction_id,
            "paid_amount":    amount,
            "gateway":        parsed["gateway"],
            "paid_at":        datetime.now(timezone.utc).isoformat(),
        })
    except Exception as e:
        print(f"[ERROR] payment update: {e}")
        raise HTTPException(500, "Payment update failed")

    try:
        order = await svc.put("order", f"/orders/{order_id}/status", {"status": "CONFIRMED"})
        if order and not order.get("shipper_id"):
            order = await _try_auto_assign_nearest_shipper(order, background_tasks)
    except Exception as e:
        print(f"[WARN] order status update: {e}")

    if redis:
        await redis.setex(dedup_key, SEPAY_DEDUP_TTL, "1")

    background_tasks.add_task(_post_payment_tasks, str(order_id), amount)

    return {"status": "ok", "order_id": order_id, "amount": amount}

async def _post_payment_tasks(order_id: str, amount: float):
    try:
        oid_int = int(order_id) if str(order_id).isdigit() else 0
        if oid_int:
            await firebase.update_order_status(oid_int, "CONFIRMED")
    except Exception as e:
        print(f"[WARN] firebase update: {e}")

    order = customer = None
    try:
        order    = await svc.get("order", f"/orders/{order_id}")
        customer = await svc.get("user",  f"/users/{order['customer_id']}")
    except Exception as e:
        print(f"[WARN] fetch order/customer: {e}")
        return


    if order and order.get("customer_id"):
        try:
            await firebase.push_notification(
                order["customer_id"], "PAYMENT_SUCCESS",
                f"Thanh toán thành công đơn #{order_id}",
                f"Đã nhận {int(amount):,}đ. Đơn đang xử lý.",
            )
            await firebase.push_notification(
                0, "NEW_PAID_ORDER",
                f"Đơn #{order_id} đã thanh toán",
                "Admin có thể bắt đầu xử lý đơn hàng.",
            )
            await svc.post("notification", "/notifications", {
                "user_id": order["customer_id"],
                "type":    "PAYMENT_SUCCESS",
                "title":   f"Thanh toán thành công đơn #{order_id}",
                "body":    f"Đã nhận {int(amount):,}đ.",
            })
            await svc.post("notification", "/notifications", {
                "user_id": 0,
                "type":    "NEW_PAID_ORDER",
                "title":   f"Đơn #{order_id} đã thanh toán",
                "body":    "Đơn đã được xác nhận; hệ thống sẽ tự gán shipper gần nhất nếu có GPS phù hợp.",
            })
        except Exception as e:
            print(f"[WARN] notification: {e}")


@router.post("/test-payment/{order_id}")
async def test_payment_webhook(
    order_id: str,
    background_tasks: BackgroundTasks,
):
    """Dev-only: giả lập SePay thanh toán thành công."""
    amount = 150000
    try:
        payment = await svc.get("payment", f"/payments/{order_id}")
        amount  = int(payment.get("amount", 150000))
    except Exception:
        pass

    try:
        await svc.put("payment", f"/payments/by-order/{order_id}", {
            "status":         "PAID",
            "transaction_id": f"DEV_TX_{order_id}",
            "paid_amount":    amount,
            "gateway":        "DEV",
        })
        order = await svc.put("order", f"/orders/{order_id}/status", {"status": "CONFIRMED"})
        if order and not order.get("shipper_id"):
            order = await _try_auto_assign_nearest_shipper(order, background_tasks)
    except Exception as e:
        return {"error": str(e)}

    background_tasks.add_task(_post_payment_tasks, order_id, amount)

    return {"status": "ok", "message": f"Dev: ORDER{order_id} PAID ({amount:,}đ)"}
@router.get("/test")
async def test_webhook():
    return {"webhook": "ok"}