import re
from typing import Optional

def parse_sepay_payload(data: dict) -> Optional[dict]:
    try:
        if data.get("transferType") != "in":
            return None

        amount = int(data.get("transferAmount", 0) or 0)
        if amount <= 0:
            return None

        raw_code = (data.get("code") or "").strip().upper()
        content = (data.get("content") or "").strip().upper()

        text = raw_code if raw_code else content
        if not text:
            return None

        # 🔥 tìm mã kiểu ORDxxxxx trong content
        match = re.search(r'(ORD[0-9A-Z]+)', text)
        if not match:
            return None

        payment_code = match.group(1)

        # lấy order_id từ ORDxx
        order_match = re.match(r'ORD(\d+)', payment_code)
        if not order_match:
            return None

        order_id = int(order_match.group(1))

        return {
            "order_id": order_id,
            "payment_code": payment_code,
            "amount": amount,
            "gateway": data.get("gateway", ""),
            "transaction_id": str(data.get("id", "")),
            "reference_code": data.get("referenceCode", ""),
            "transaction_date": data.get("transactionDate", ""),
        }

    except Exception:
        return None