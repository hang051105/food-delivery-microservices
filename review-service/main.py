"""
Review Service — Port 8006  (Sprint 3)
Thêm: sau khi tạo review, tính lại avg rating và call restaurant-service để sync.
"""
import os, sqlite3
from contextlib import contextmanager
from typing import Optional
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import httpx

DB_PATH         = os.getenv("DB_PATH", "/data/review.db")
RESTAURANT_URL  = os.getenv("RESTAURANT_SERVICE_URL", "http://restaurant-service:8002")

def init_db():
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS reviews (
                id            INTEGER PRIMARY KEY AUTOINCREMENT,
                order_id      INTEGER NOT NULL,
                customer_id   INTEGER NOT NULL,
                restaurant_id INTEGER NOT NULL,
                rating        INTEGER NOT NULL CHECK(rating BETWEEN 1 AND 5),
                comment       TEXT,
                created_at    TEXT NOT NULL DEFAULT (datetime('now')),
                updated_at    TEXT NOT NULL DEFAULT (datetime('now')),
                UNIQUE(order_id, customer_id)
            )
        """)
        try:
            conn.execute("ALTER TABLE reviews ADD COLUMN updated_at TEXT NOT NULL DEFAULT (datetime('now'))")
        except sqlite3.OperationalError:
            pass
        conn.commit()

@contextmanager
def get_db():
    conn = sqlite3.connect(DB_PATH); conn.row_factory = sqlite3.Row
    try: yield conn
    finally: conn.close()

app = FastAPI(title="Review Service", version="3.0.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

@app.on_event("startup")
def startup(): init_db(); print(f"✅ Review Service v3 — DB: {DB_PATH}")

@app.get("/health")
def health(): return {"status": "ok", "service": "review-service", "version": "3.0.0"}

class CreateReview(BaseModel):
    order_id: int; customer_id: int; restaurant_id: int
    rating: int; comment: Optional[str] = ""

@app.post("/reviews", status_code=201)
async def create_review(body: CreateReview):
    if not 1 <= body.rating <= 5:
        raise HTTPException(400, "Rating phải từ 1-5")

    with get_db() as conn:
        # Kiểm tra đã review chưa
        existing = conn.execute(
            "SELECT id FROM reviews WHERE order_id=? AND customer_id=?",
            (body.order_id, body.customer_id)).fetchone()
        if existing:
            raise HTTPException(409, "Bạn đã đánh giá đơn hàng này rồi")

        cur = conn.execute(
            "INSERT INTO reviews (order_id,customer_id,restaurant_id,rating,comment) VALUES (?,?,?,?,?)",
            (body.order_id, body.customer_id, body.restaurant_id, body.rating, body.comment))
        conn.commit()
        review = dict(conn.execute("SELECT * FROM reviews WHERE id=?", (cur.lastrowid,)).fetchone())

        # Tính avg rating cho nhà hàng này
        agg = conn.execute(
            "SELECT AVG(rating) as avg, COUNT(*) as cnt FROM reviews WHERE restaurant_id=?",
            (body.restaurant_id,)).fetchone()

    # Sync rating về restaurant-service (fire-and-forget)
    try:
        async with httpx.AsyncClient(timeout=3) as client:
            await client.put(
                f"{RESTAURANT_URL}/restaurants/{body.restaurant_id}/rating",
                json={"rating": round(agg["avg"], 1), "review_count": agg["cnt"]}
            )
    except Exception as e:
        print(f"[WARN] Could not sync rating to restaurant-service: {e}")

    return review

@app.get("/reviews")
def list_reviews(customer_id: int=None, restaurant_id: int=None):
    conditions, values = [], []
    if customer_id:   conditions.append("customer_id=?");   values.append(customer_id)
    if restaurant_id: conditions.append("restaurant_id=?"); values.append(restaurant_id)
    where = f"WHERE {' AND '.join(conditions)}" if conditions else ""
    with get_db() as conn:
        return [dict(r) for r in conn.execute(
            f"SELECT * FROM reviews {where} ORDER BY created_at DESC", values).fetchall()]

@app.get("/reviews/restaurant/{restaurant_id}")
def restaurant_reviews(restaurant_id: int):
    with get_db() as conn:
        rows = conn.execute(
            "SELECT * FROM reviews WHERE restaurant_id=? ORDER BY created_at DESC",
            (restaurant_id,)).fetchall()
        agg = conn.execute(
            "SELECT AVG(rating) as avg, COUNT(*) as cnt FROM reviews WHERE restaurant_id=?",
            (restaurant_id,)).fetchone()
    return {
        "reviews":    [dict(r) for r in rows],
        "avg_rating": round(agg["avg"] or 0, 1),
        "total":      agg["cnt"]
    }

@app.get("/reviews/check/{order_id}/{customer_id}")
def check_reviewed(order_id: int, customer_id: int):
    with get_db() as conn:
        row = conn.execute(
            "SELECT id FROM reviews WHERE order_id=? AND customer_id=?",
            (order_id, customer_id)).fetchone()
    return {"reviewed": row is not None, "review": dict(row) if row else None}


@app.get("/reviews/order/{order_id}/customer/{customer_id}")
def get_review_by_order(order_id: int, customer_id: int):
    with get_db() as conn:
        row = conn.execute(
            "SELECT * FROM reviews WHERE order_id=? AND customer_id=?",
            (order_id, customer_id)).fetchone()
    if not row:
        raise HTTPException(404, "Chưa có đánh giá cho đơn hàng này")
    return dict(row)


@app.put("/reviews/order/{order_id}/customer/{customer_id}")
async def upsert_review(order_id: int, customer_id: int, body: dict):
    rating = int(body.get("rating", 0) or 0)
    comment = body.get("comment", "")
    restaurant_id = body.get("restaurant_id")
    if not 1 <= rating <= 5:
        raise HTTPException(400, "Rating phải từ 1-5")

    with get_db() as conn:
        existing = conn.execute(
            "SELECT * FROM reviews WHERE order_id=? AND customer_id=?",
            (order_id, customer_id)).fetchone()
        if not existing:
            raise HTTPException(404, "Chưa có đánh giá để cập nhật")

        restaurant_id = restaurant_id or existing["restaurant_id"]
        conn.execute(
            "UPDATE reviews SET rating=?, comment=?, restaurant_id=?, updated_at=datetime('now') WHERE order_id=? AND customer_id=?",
            (rating, comment, restaurant_id, order_id, customer_id)
        )
        conn.commit()
        review = dict(conn.execute(
            "SELECT * FROM reviews WHERE order_id=? AND customer_id=?",
            (order_id, customer_id)).fetchone())
        agg = conn.execute(
            "SELECT AVG(rating) as avg, COUNT(*) as cnt FROM reviews WHERE restaurant_id=?",
            (restaurant_id,)).fetchone()

    try:
        async with httpx.AsyncClient(timeout=3) as client:
            await client.put(
                f"{RESTAURANT_URL}/restaurants/{restaurant_id}/rating",
                json={"rating": round(agg["avg"], 1), "review_count": agg["cnt"]}
            )
    except Exception as e:
        print(f"[WARN] Could not sync rating to restaurant-service: {e}")

    return review
