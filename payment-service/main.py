"""
Payment Service — Port 8005
"""
import os, sqlite3, secrets, string
from contextlib import contextmanager
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import Optional

DB_PATH = os.getenv("DB_PATH", "/data/payment.db")
VALID_METHODS = {"bank_transfer", "cod"}
VALID_STATUSES = {"PENDING", "PAID", "UNPAID", "FAILED", "CANCELLED"}
PAYMENT_CODE_PREFIX = os.getenv("PAYMENT_CODE_PREFIX", "ORD")

def generate_payment_code(order_id: int) -> str:
    suffix = ''.join(secrets.choice(string.ascii_uppercase + string.digits) for _ in range(6))
    return f"{PAYMENT_CODE_PREFIX}{order_id}{suffix}"
def init_db():
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS payments (
                id             INTEGER PRIMARY KEY AUTOINCREMENT,
                order_id       INTEGER UNIQUE NOT NULL,
                amount         REAL    NOT NULL,
                status         TEXT    NOT NULL DEFAULT 'PENDING',
                method         TEXT    NOT NULL DEFAULT 'bank_transfer',
                payment_code   TEXT    UNIQUE,
                transaction_id TEXT,
                paid_amount    REAL,
                gateway        TEXT,
                paid_at        TEXT,
                created_at     TEXT    NOT NULL DEFAULT (datetime('now')),
                updated_at     TEXT    NOT NULL DEFAULT (datetime('now'))
            )
        """)
        # migrate cho DB cũ
        cols = {row[1] for row in conn.execute("PRAGMA table_info(payments)").fetchall()}
        if "payment_code" not in cols:
            conn.execute("ALTER TABLE payments ADD COLUMN payment_code TEXT")
        if "paid_at" not in cols:
            conn.execute("ALTER TABLE payments ADD COLUMN paid_at TEXT")
        conn.commit()
@contextmanager
def get_db():
    conn = sqlite3.connect(DB_PATH); conn.row_factory = sqlite3.Row
    try: yield conn
    finally: conn.close()

app = FastAPI(title="Payment Service", version="1.0.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

@app.on_event("startup")
def startup(): init_db(); print(f"✅ Payment Service — DB: {DB_PATH}")

@app.get("/health")
def health(): return {"status": "ok", "service": "payment-service"}

class CreatePayment(BaseModel):
    order_id: int
    amount: float
    method: str = "bank_transfer"
    status: Optional[str] = None

@app.post("/payments", status_code=201)
def create_payment(body: CreatePayment):
    method = (body.method or 'bank_transfer').lower()
    if method not in VALID_METHODS:
        raise HTTPException(400, f"Phương thức thanh toán không hợp lệ: {method}")

    status = (body.status or ('UNPAID' if method == 'cod' else 'PENDING')).upper()
    if status not in VALID_STATUSES:
        raise HTTPException(400, f"Trạng thái thanh toán không hợp lệ: {status}")

    payment_code = None if method == "cod" else generate_payment_code(body.order_id)

    with get_db() as conn:
        try:
            cur = conn.execute(
                """
                INSERT INTO payments (order_id, amount, method, status, payment_code)
                VALUES (?,?,?,?,?)
                """,
                (body.order_id, body.amount, method, status, payment_code)
            )
            conn.commit()
            return dict(conn.execute("SELECT * FROM payments WHERE id=?", (cur.lastrowid,)).fetchone())
        except sqlite3.IntegrityError:
            raise HTTPException(409, "Payment cho đơn hàng này đã tồn tại")
@app.get("/payments")
def list_payments():
    with get_db() as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM payments ORDER BY created_at DESC").fetchall()]

@app.get("/payments/{order_id}")
def get_payment(order_id: int):
    with get_db() as conn:
        row = conn.execute("SELECT * FROM payments WHERE order_id=?", (order_id,)).fetchone()
    if not row: raise HTTPException(404, "Không tìm thấy payment")
    return dict(row)

@app.put("/payments/by-order/{order_id}")
def update_payment(order_id: int, body: dict):
    if 'method' in body and str(body['method']).lower() not in VALID_METHODS:
        raise HTTPException(400, "Method không hợp lệ")
    if 'status' in body and str(body['status']).upper() not in VALID_STATUSES:
        raise HTTPException(400, "Status không hợp lệ")

    allowed = {"status", "transaction_id", "paid_amount", "gateway", "method", "payment_code", "paid_at"}
    fields = [f"{k}=?" for k in body if k in allowed]
    values = [body[k].lower() if k == 'method' else body[k].upper() if k == 'status' else body[k] for k in body if k in allowed]
    if not fields: raise HTTPException(400, "Không có trường hợp lệ")
    fields.append("updated_at=datetime('now')"); values.append(order_id)
    with get_db() as conn:
        conn.execute(f"UPDATE payments SET {', '.join(fields)} WHERE order_id=?", values)
        conn.commit()
        row = conn.execute("SELECT * FROM payments WHERE order_id=?", (order_id,)).fetchone()
        if not row:
            raise HTTPException(404, "Không tìm thấy payment")
        return dict(row)
