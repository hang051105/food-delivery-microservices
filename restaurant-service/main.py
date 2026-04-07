"""
Restaurant Service — Port 8002  (Sprint 3 — clean rewrite)
"""
import os
import sqlite3
from contextlib import contextmanager
from typing import Optional

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

DB_PATH = os.getenv("DB_PATH", "/data/restaurant.db")


def init_db():
    with sqlite3.connect(DB_PATH) as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS restaurants (
                id            INTEGER PRIMARY KEY AUTOINCREMENT,
                name          TEXT    NOT NULL,
                description   TEXT    DEFAULT \'\',
                address       TEXT    NOT NULL,
                lat           REAL,
                lng           REAL,
                phone         TEXT    DEFAULT \'\',
                image_url     TEXT    DEFAULT \'\',
                cuisine_type  TEXT    DEFAULT \'Do an\',
                is_open       INTEGER NOT NULL DEFAULT 1,
                rating        REAL    NOT NULL DEFAULT 0,
                review_count  INTEGER NOT NULL DEFAULT 0,
                min_order     REAL    DEFAULT 0,
                delivery_fee  REAL    DEFAULT 15000,
                created_at    TEXT    NOT NULL DEFAULT (datetime(\'now\'))
            );
            CREATE TABLE IF NOT EXISTS categories (
                id            INTEGER PRIMARY KEY AUTOINCREMENT,
                restaurant_id INTEGER NOT NULL,
                name          TEXT    NOT NULL
            );
            CREATE TABLE IF NOT EXISTS menu_items (
                id            INTEGER PRIMARY KEY AUTOINCREMENT,
                restaurant_id INTEGER NOT NULL,
                category_id   INTEGER,
                name          TEXT    NOT NULL,
                description   TEXT    DEFAULT \'\',
                price         REAL    NOT NULL,
                image_url     TEXT    DEFAULT \'\',
                is_available  INTEGER NOT NULL DEFAULT 1,
                is_popular    INTEGER NOT NULL DEFAULT 0,
                created_at    TEXT    NOT NULL DEFAULT (datetime(\'now\'))
            );
        """)
        conn.commit()

    with sqlite3.connect(DB_PATH) as conn:
        if conn.execute("SELECT COUNT(*) FROM restaurants").fetchone()[0] > 0:
            return
        restaurants = [
            ("Pho Ha Noi","Pho truyen thong nuoc dung ninh 12 tieng","144 Xuan Thuy, Cau Giay, HN",21.0380,105.7829,"0243456789","Pho & Bun",1,4.7,128,10000),
            ("Bun Bo Hue Ngon","Bun bo chuan vi mien Trung","22 Le Loi, Hoan Kiem, HN",21.0245,105.8412,"0243123456","Pho & Bun",1,4.5,96,10000),
            ("Pizza House","Pizza kieu Y - de mong gion","88 Tran Duy Hung, Cau Giay, HN",21.0035,105.7999,"0244567890","Pizza",1,4.3,64,20000),
            ("Com Tam Sai Gon","Com tam suon bi cha dac trung Nam Bo","55 Nguyen Chi Thanh, Dong Da, HN",21.0278,105.8300,"0245678901","Com",1,4.6,85,15000),
            ("Ga Ran Gion","Ga ran theo cong thuc bi truyen","100 Cau Giay, Cau Giay, HN",21.0310,105.7850,"0246789012","Ga",1,4.4,72,15000),
        ]
        conn.executemany(
            "INSERT INTO restaurants (name,description,address,lat,lng,phone,cuisine_type,is_open,rating,review_count,delivery_fee) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            restaurants
        )
        menu = [
            (1,"Pho bo tai","Tai chin nuoc dung trong",65000,1,1),
            (1,"Pho bo chin","Thit chin mem ngot",65000,1,0),
            (1,"Pho ga","Ga ta nuoc dung thanh",60000,1,1),
            (1,"Quay","Quay nong gion",10000,1,0),
            (2,"Bun bo dac biet","Cha cua gio heo",75000,1,1),
            (2,"Bun bo thuong","Thit bap gan",60000,1,0),
            (3,"Pizza Margherita","Pho mai mozzarella ca chua",150000,1,1),
            (3,"Pizza BBQ Chicken","Ga BBQ hanh tay ot chuong",180000,1,1),
            (3,"Pizza Hai san","Tom muc ngheu",200000,1,0),
            (4,"Com tam dac biet","Suon bi cha trung",75000,1,1),
            (4,"Com tam suon","Suon heo nuong",65000,1,0),
            (5,"Ga ran combo 1","2 mieng ga + khoai tay",89000,1,1),
            (5,"Ga ran combo 2","4 mieng ga + cole slaw",150000,1,1),
            (5,"Canh ga chien mam","6 canh gion thom",75000,1,0),
        ]
        conn.executemany(
            "INSERT INTO menu_items (restaurant_id,name,description,price,is_available,is_popular) VALUES (?,?,?,?,?,?)",
            menu
        )
        conn.commit()
        print("Seeded restaurant data")


@contextmanager
def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        conn.close()


app = FastAPI(title="Restaurant Service", version="3.0.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


@app.on_event("startup")
def startup():
    init_db()
    print(f"Restaurant Service v3 — DB: {DB_PATH}")


class RestaurantCreate(BaseModel):
    name: str
    description: Optional[str] = ""
    address: str
    lat: Optional[float] = None
    lng: Optional[float] = None
    phone: Optional[str] = ""
    image_url: Optional[str] = ""
    cuisine_type: Optional[str] = "Do an"
    delivery_fee: Optional[float] = 15000
    min_order: Optional[float] = 0


class MenuItemCreate(BaseModel):
    restaurant_id: int
    category_id: Optional[int] = None
    name: str
    description: Optional[str] = ""
    price: float
    image_url: Optional[str] = ""
    is_popular: Optional[int] = 0


@app.get("/health")
def health():
    return {"status": "ok", "service": "restaurant-service", "version": "3.0.0"}


@app.get("/restaurants/cuisine-types")
def cuisine_types():
    with get_db() as conn:
        rows = conn.execute(
            "SELECT cuisine_type, COUNT(*) as count FROM restaurants GROUP BY cuisine_type ORDER BY count DESC"
        ).fetchall()
    return [dict(r) for r in rows]


@app.get("/restaurants")
def list_restaurants(q: str = None, cuisine: str = None, is_open: int = None):
    conditions, values = [], []
    if q:
        conditions.append("(name LIKE ? OR description LIKE ? OR address LIKE ?)")
        values.extend([f"%{q}%", f"%{q}%", f"%{q}%"])
    if cuisine:
        conditions.append("cuisine_type = ?")
        values.append(cuisine)
    if is_open is not None:
        conditions.append("is_open = ?")
        values.append(is_open)
    where = ("WHERE " + " AND ".join(conditions)) if conditions else ""
    with get_db() as conn:
        rows = conn.execute(
            f"SELECT * FROM restaurants {where} ORDER BY rating DESC, review_count DESC",
            values
        ).fetchall()
    return [dict(r) for r in rows]


@app.get("/restaurants/{restaurant_id}")
def get_restaurant(restaurant_id: int):
    with get_db() as conn:
        row = conn.execute("SELECT * FROM restaurants WHERE id = ?", (restaurant_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Khong tim thay nha hang")
    return dict(row)


@app.get("/restaurants/{restaurant_id}/menu")
def get_menu(restaurant_id: int, popular_only: int = 0):
    conditions = ["restaurant_id = ?", "is_available = 1"]
    values: list = [restaurant_id]
    if popular_only:
        conditions.append("is_popular = 1")
    with get_db() as conn:
        rows = conn.execute(
            f"SELECT * FROM menu_items WHERE {' AND '.join(conditions)} ORDER BY is_popular DESC, name",
            values
        ).fetchall()
    return [dict(r) for r in rows]


@app.post("/restaurants", status_code=201)
def create_restaurant(body: RestaurantCreate):
    with get_db() as conn:
        cur = conn.execute(
            "INSERT INTO restaurants (name,description,address,lat,lng,phone,image_url,cuisine_type,delivery_fee,min_order) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (body.name,body.description,body.address,body.lat,body.lng,body.phone,body.image_url,body.cuisine_type,body.delivery_fee,body.min_order)
        )
        conn.commit()
        return dict(conn.execute("SELECT * FROM restaurants WHERE id = ?", (cur.lastrowid,)).fetchone())


@app.put("/restaurants/{restaurant_id}")
def update_restaurant(restaurant_id: int, body: dict):
    allowed = {"name","description","address","lat","lng","phone","image_url","cuisine_type","is_open","delivery_fee","min_order"}
    fields = [f"{k} = ?" for k in body if k in allowed]
    values = [v for k, v in body.items() if k in allowed]
    if not fields:
        raise HTTPException(400, "Khong co truong hop le")
    values.append(restaurant_id)
    with get_db() as conn:
        conn.execute(f"UPDATE restaurants SET {', '.join(fields)} WHERE id = ?", values)
        conn.commit()
        return dict(conn.execute("SELECT * FROM restaurants WHERE id = ?", (restaurant_id,)).fetchone())


@app.post("/menu", status_code=201)
def add_menu_item(body: MenuItemCreate):
    with get_db() as conn:
        cur = conn.execute(
            "INSERT INTO menu_items (restaurant_id,category_id,name,description,price,image_url,is_popular) VALUES (?,?,?,?,?,?,?)",
            (body.restaurant_id,body.category_id,body.name,body.description,body.price,body.image_url,body.is_popular)
        )
        conn.commit()
        return dict(conn.execute("SELECT * FROM menu_items WHERE id = ?", (cur.lastrowid,)).fetchone())


@app.put("/menu/{item_id}")
def update_menu_item(item_id: int, body: dict):
    allowed = {"name","description","price","image_url","is_available","category_id","is_popular"}
    fields = [f"{k} = ?" for k in body if k in allowed]
    values = [v for k, v in body.items() if k in allowed]
    if not fields:
        raise HTTPException(400, "Khong co truong hop le")
    values.append(item_id)
    with get_db() as conn:
        conn.execute(f"UPDATE menu_items SET {', '.join(fields)} WHERE id = ?", values)
        conn.commit()
        return dict(conn.execute("SELECT * FROM menu_items WHERE id = ?", (item_id,)).fetchone())


@app.delete("/menu/{item_id}")
def delete_menu_item(item_id: int):
    with get_db() as conn:
        conn.execute("UPDATE menu_items SET is_available = 0 WHERE id = ?", (item_id,))
        conn.commit()
    return {"message": "Da an mon an"}


@app.put("/restaurants/{restaurant_id}/rating")
def update_rating(restaurant_id: int, body: dict):
    rating = round(float(body.get("rating", 0)), 1)
    count  = int(body.get("review_count", 0))
    with get_db() as conn:
        conn.execute(
            "UPDATE restaurants SET rating = ?, review_count = ? WHERE id = ?",
            (rating, count, restaurant_id)
        )
        conn.commit()
    return {"message": "Rating updated", "rating": rating}


@app.get("/restaurants/{restaurant_id}/categories")
def get_categories(restaurant_id: int):
    with get_db() as conn:
        rows = conn.execute("SELECT * FROM categories WHERE restaurant_id = ?", (restaurant_id,)).fetchall()
    return [dict(r) for r in rows]
