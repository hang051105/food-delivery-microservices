import os
import sqlite3
from contextlib import contextmanager
from typing import List, Optional

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

DB_PATH = os.getenv("DB_PATH", "/data/order.db")

VALID_STATUSES = {
    "PENDING", "CONFIRMED", "PREPARING", "READY",
    "DELIVERING", "DELIVERED", "CANCELLED"
}

VALID_TRANSITIONS = {
    "PENDING":    {"CONFIRMED", "CANCELLED"},
    "CONFIRMED":  {"PREPARING", "CANCELLED"},
    "PREPARING":  {"READY"},
    "READY":      {"DELIVERING"},
    "DELIVERING": {"DELIVERED"},
    "DELIVERED":  set(),
    "CANCELLED":  set(),
}


def init_db():
    with sqlite3.connect(DB_PATH) as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS orders (
                id               INTEGER PRIMARY KEY AUTOINCREMENT,
                customer_id      INTEGER NOT NULL,
                restaurant_id    INTEGER NOT NULL,
                status           TEXT    NOT NULL DEFAULT 'PENDING',
                delivery_address TEXT    NOT NULL,
                recipient_name   TEXT,
                recipient_phone  TEXT,
                delivery_lat     REAL,
                delivery_lng     REAL,
                total_amount     REAL    NOT NULL DEFAULT 0,
                distance_km      REAL,
                duration_minutes REAL,
                note             TEXT,
                shipper_id       INTEGER,
                created_at       TEXT    NOT NULL DEFAULT (datetime('now')),
                updated_at       TEXT    NOT NULL DEFAULT (datetime('now'))
            );

            CREATE TABLE IF NOT EXISTS order_items (
                id           INTEGER PRIMARY KEY AUTOINCREMENT,
                order_id     INTEGER NOT NULL,
                menu_item_id INTEGER NOT NULL,
                name         TEXT    NOT NULL,
                price        REAL    NOT NULL,
                quantity     INTEGER NOT NULL,
                subtotal     REAL    NOT NULL,
                FOREIGN KEY (order_id) REFERENCES orders(id)
            );
        """)
        for stmt in (
            "ALTER TABLE orders ADD COLUMN recipient_name TEXT",
            "ALTER TABLE orders ADD COLUMN recipient_phone TEXT",
        ):
            try:
                conn.execute(stmt)
            except sqlite3.OperationalError:
                pass
        conn.commit()


@contextmanager
def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        conn.close()


def get_order_with_items(conn, order_id: int) -> Optional[dict]:
    order = conn.execute("SELECT * FROM orders WHERE id=?", (order_id,)).fetchone()
    if not order:
        return None
    result = dict(order)
    items = conn.execute(
        "SELECT * FROM order_items WHERE order_id=?", (order_id,)
    ).fetchall()
    result["items"] = [dict(i) for i in items]
    return result


app = FastAPI(title="Order Service", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"]
)


@app.on_event("startup")
def startup():
    init_db()
    print(f"✅ Order Service started — DB: {DB_PATH}")


class OrderItemIn(BaseModel):
    menu_item_id: int
    quantity: int
    name: str = "Món ăn"
    price: float = 0.0


class CreateOrderRequest(BaseModel):
    customer_id: int
    restaurant_id: int
    items: List[OrderItemIn]
    delivery_address: str
    recipient_name: Optional[str] = ""
    recipient_phone: Optional[str] = ""
    delivery_lat: Optional[float] = None
    delivery_lng: Optional[float] = None
    note: Optional[str] = ""
    distance_km: Optional[float] = None
    duration_minutes: Optional[float] = None
    delivery_fee: Optional[float] = 0


@app.get("/health")
def health():
    return {"status": "ok", "service": "order-service"}


@app.post("/orders", status_code=201)
def create_order(body: CreateOrderRequest):
    if not body.items:
        raise HTTPException(400, "Đơn hàng phải có ít nhất 1 món")

    items_total = 0.0
    items_data = []

    for item in body.items:
        subtotal = item.price * item.quantity
        items_total += subtotal
        items_data.append({
            "menu_item_id": item.menu_item_id,
            "name": item.name,
            "price": item.price,
            "quantity": item.quantity,
            "subtotal": subtotal,
        })

    delivery_fee = float(body.delivery_fee or 0)
    total_amount = items_total + delivery_fee

    with get_db() as conn:
        cur = conn.execute(
            """INSERT INTO orders
               (customer_id, restaurant_id, delivery_address, recipient_name, recipient_phone,
                delivery_lat, delivery_lng, total_amount, distance_km, duration_minutes, note)
               VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
            (
                body.customer_id,
                body.restaurant_id,
                body.delivery_address,
                body.recipient_name,
                body.recipient_phone,
                body.delivery_lat,
                body.delivery_lng,
                total_amount,
                body.distance_km,
                body.duration_minutes,
                body.note,
            ),
        )
        order_id = cur.lastrowid

        for item in items_data:
            conn.execute(
                "INSERT INTO order_items (order_id, menu_item_id, name, price, quantity, subtotal) VALUES (?,?,?,?,?,?)",
                (
                    order_id,
                    item["menu_item_id"],
                    item["name"],
                    item["price"],
                    item["quantity"],
                    item["subtotal"],
                ),
            )

        conn.commit()
        return get_order_with_items(conn, order_id)


@app.get("/orders/stats/summary")
def stats_summary():
    with get_db() as conn:
        total = conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0]
        revenue = conn.execute(
            "SELECT COALESCE(SUM(total_amount),0) FROM orders WHERE status='DELIVERED'"
        ).fetchone()[0]
        by_status = conn.execute(
            "SELECT status, COUNT(*) as count FROM orders GROUP BY status"
        ).fetchall()
        today = conn.execute(
            "SELECT COUNT(*) FROM orders WHERE date(datetime(created_at, '+7 hours'))=date(datetime('now', '+7 hours'))"
        ).fetchone()[0]

    return {
        "total_orders": total,
        "total_revenue": revenue,
        "today_orders": today,
        "by_status": [dict(r) for r in by_status],
    }


@app.get("/orders")
def list_orders(customer_id: int = None, shipper_id: int = None, status: str = None):
    conditions, values = [], []
    if customer_id:
        conditions.append("customer_id=?")
        values.append(customer_id)
    if shipper_id:
        conditions.append("shipper_id=?")
        values.append(shipper_id)
    if status:
        conditions.append("status=?")
        values.append(status)

    where = f"WHERE {' AND '.join(conditions)}" if conditions else ""
    with get_db() as conn:
        rows = conn.execute(
            f"SELECT * FROM orders {where} ORDER BY created_at DESC", values
        ).fetchall()
        result = []
        for row in rows:
            order = dict(row)
            items = conn.execute(
                "SELECT * FROM order_items WHERE order_id=?", (order["id"],)
            ).fetchall()
            order["items"] = [dict(i) for i in items]
            result.append(order)
    return result


@app.get("/orders/{order_id}")
def get_order(order_id: int):
    with get_db() as conn:
        order = get_order_with_items(conn, order_id)
    if not order:
        raise HTTPException(404, "Không tìm thấy đơn hàng")
    return order


@app.put("/orders/{order_id}/status")
def update_status(order_id: int, body: dict):
    new_status = body.get("status", "").upper()
    if new_status not in VALID_STATUSES:
        raise HTTPException(400, f"Status không hợp lệ: {new_status}")

    with get_db() as conn:
        order = conn.execute(
            "SELECT id, status, shipper_id FROM orders WHERE id=?",
            (order_id,)
        ).fetchone()
        if not order:
            raise HTTPException(404, "Không tìm thấy đơn hàng")

        current = order["status"]
        shipper_id = order["shipper_id"]

        if new_status not in VALID_TRANSITIONS.get(current, set()):
            raise HTTPException(
                400,
                f"Không thể chuyển từ {current} → {new_status}. Cho phép: {VALID_TRANSITIONS.get(current, set())}"
            )

        # Chặn chuẩn bị khi chưa gán shipper
        if new_status in {"PREPARING", "READY", "DELIVERING", "DELIVERED"} and not shipper_id:
            raise HTTPException(
                400,
                "Đơn chưa được gán shipper, không thể chuyển sang trạng thái này"
            )

        conn.execute(
            "UPDATE orders SET status=?, updated_at=datetime('now') WHERE id=?",
            (new_status, order_id),
        )
        conn.commit()
        return get_order_with_items(conn, order_id)

@app.put("/orders/{order_id}/assign-shipper")
def assign_shipper(order_id: int, body: dict):
    shipper_id = body.get("shipper_id")
    if not shipper_id:
        raise HTTPException(400, "Thiếu shipper_id")

    with get_db() as conn:
        existing = conn.execute("SELECT id FROM orders WHERE id=?", (order_id,)).fetchone()
        if not existing:
            raise HTTPException(404, "Không tìm thấy đơn hàng")

        conn.execute(
            "UPDATE orders SET shipper_id=?, updated_at=datetime('now') WHERE id=?",
            (shipper_id, order_id),
        )
        conn.commit()
        return get_order_with_items(conn, order_id)