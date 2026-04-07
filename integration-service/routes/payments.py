"""routes/payments.py — hỗ trợ bank transfer + COD"""
import os
from fastapi import APIRouter, Depends, HTTPException
from middleware.auth import verify_token, require_admin
from middleware import service_client as svc

router = APIRouter()

BANK_NAME    = os.getenv("BANK_NAME",    "Vietcombank")
BANK_ACCOUNT = os.getenv("BANK_ACCOUNT", "1234567890")
BANK_OWNER   = os.getenv("BANK_OWNER",   "CONG TY FOOD DELIVERY")
BANK_BIN     = os.getenv("BANK_BIN",     "Vietcombank")

@router.get("/")
async def list_payments(payload: dict = Depends(require_admin)):
    return await svc.get("payment", "/payments")


@router.get("/bank-info/{order_id}")
async def get_bank_info(order_id: int, payload: dict = Depends(verify_token)):
    payment = await svc.get("payment", f"/payments/{order_id}")
    if payment.get("method") == "cod":
        raise HTTPException(400, "Đơn này dùng hình thức thanh toán khi nhận hàng, không cần chuyển khoản")

    amount = int(payment["amount"])
    payment_code = (payment.get("payment_code") or f"ORD{order_id}").strip()
    transfer_content = f"SEVQR {payment_code}"

    return {
        "bank_name": BANK_NAME,
        "account_number": BANK_ACCOUNT,
        "account_name": BANK_OWNER,
        "amount": amount,
        "transfer_content": transfer_content,
        "qr_url": (
            f"https://qr.sepay.vn/img?acc={BANK_ACCOUNT}"
            f"&bank={BANK_BIN}&amount={amount}&des={transfer_content}&template=compact"
        ),
        "payment_status": payment.get("status", "PENDING"),
        "payment_method": payment.get("method", "bank_transfer"),
        "payment_code": payment_code,
    }

@router.get("/{order_id}")
async def get_payment(order_id: int, payload: dict = Depends(verify_token)):
    return await svc.get("payment", f"/payments/{order_id}")
