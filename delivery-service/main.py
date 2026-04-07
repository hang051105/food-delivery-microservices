"""
Delivery Service — Port 8004  (Sprint 2)
Thêm: location history, delivery status transitions, shipper stats, GPS trail.
"""
import os, sqlite3
from contextlib import contextmanager
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

DB_PATH = os.getenv("DB_PATH", "/data/delivery.db")

DELIVERY_TRANSITIONS = {
    "WAITING":    {"ASSIGNED"},
    "ASSIGNED":   {"PICKING_UP", "WAITING"},
    "PICKING_UP": {"DELIVERING"},
    "DELIVERING": {"DELIVERED"},
    "DELIVERED":  set(),
}

def init_db():
    with sqlite3.connect(DB_PATH) as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS deliveries (
                id           INTEGER PRIMARY KEY AUTOINCREMENT,
                order_id     INTEGER UNIQUE NOT NULL,
                shipper_id   INTEGER,
                status       TEXT NOT NULL DEFAULT 'WAITING',
                assigned_at  TEXT,
                picked_at    TEXT,
                delivered_at TEXT,
                created_at   TEXT NOT NULL DEFAULT (datetime('now'))
            );
            CREATE TABLE IF NOT EXISTS shipper_locations (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                shipper_id INTEGER NOT NULL UNIQUE,
                order_id   INTEGER,
                lat        REAL NOT NULL,
                lng        REAL NOT NULL,
                speed_kmh  REAL DEFAULT 0,
                heading    REAL DEFAULT 0,
                updated_at TEXT NOT NULL DEFAULT (datetime('now'))
            );
            CREATE TABLE IF NOT EXISTS location_history (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                shipper_id  INTEGER NOT NULL,
                order_id    INTEGER,
                lat         REAL NOT NULL,
                lng         REAL NOT NULL,
                recorded_at TEXT NOT NULL DEFAULT (datetime('now'))
            );
        """)
        conn.commit()

@contextmanager
def get_db():
    conn = sqlite3.connect(DB_PATH); conn.row_factory = sqlite3.Row
    try: yield conn
    finally: conn.close()

app = FastAPI(title="Delivery Service", version="2.0.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

@app.on_event("startup")
def startup(): init_db(); print(f"✅ Delivery Service v2 — DB: {DB_PATH}")

@app.get("/health")
def health(): return {"status": "ok", "service": "delivery-service", "version": "2.0.0"}

@app.get("/deliveries")
def list_deliveries(shipper_id: int = None):
    with get_db() as conn:
        if shipper_id:
            rows = conn.execute("SELECT * FROM deliveries WHERE shipper_id=? ORDER BY created_at DESC", (shipper_id,)).fetchall()
        else:
            rows = conn.execute("SELECT * FROM deliveries ORDER BY created_at DESC").fetchall()
    return [dict(r) for r in rows]

@app.post("/deliveries/assign", status_code=201)
def assign_shipper(body: dict):
    order_id = body["order_id"]; shipper_id = body["shipper_id"]
    with get_db() as conn:
        existing = conn.execute("SELECT id FROM deliveries WHERE order_id=?", (order_id,)).fetchone()
        if existing:
            conn.execute("UPDATE deliveries SET shipper_id=?, status='ASSIGNED', assigned_at=datetime('now') WHERE order_id=?", (shipper_id, order_id))
        else:
            conn.execute("INSERT INTO deliveries (order_id, shipper_id, status, assigned_at) VALUES (?,?,'ASSIGNED',datetime('now'))", (order_id, shipper_id))
        conn.commit()
        return dict(conn.execute("SELECT * FROM deliveries WHERE order_id=?", (order_id,)).fetchone())

# IMPORTANT: specific routes before parameterized ones
@app.get("/deliveries/shippers/available")
def available_shippers():
    with get_db() as conn:
        busy = [r[0] for r in conn.execute(
            "SELECT DISTINCT shipper_id FROM deliveries WHERE status IN ('ASSIGNED','PICKING_UP','DELIVERING')").fetchall()]
    return {"busy_shipper_ids": busy}


@app.get("/deliveries/shippers/locations")
def shipper_locations():
    with get_db() as conn:
        rows = conn.execute("""
            SELECT shipper_id, order_id, lat, lng, speed_kmh, heading, updated_at
            FROM shipper_locations
            ORDER BY updated_at DESC
        """).fetchall()
    return [dict(r) for r in rows]

@app.get("/deliveries/shippers/{shipper_id}/stats")
def shipper_stats(shipper_id: int):
    with get_db() as conn:
        total     = conn.execute("SELECT COUNT(*) FROM deliveries WHERE shipper_id=?", (shipper_id,)).fetchone()[0]
        delivered = conn.execute("SELECT COUNT(*) FROM deliveries WHERE shipper_id=? AND status='DELIVERED'", (shipper_id,)).fetchone()[0]
        active    = conn.execute("SELECT * FROM deliveries WHERE shipper_id=? AND status IN ('ASSIGNED','PICKING_UP','DELIVERING') LIMIT 1", (shipper_id,)).fetchone()
    return {"shipper_id": shipper_id, "total_deliveries": total, "delivered": delivered, "active_delivery": dict(active) if active else None}

@app.get("/deliveries/{order_id}/track")
def track_delivery(order_id: int):
    with get_db() as conn:
        delivery = conn.execute("SELECT * FROM deliveries WHERE order_id=?", (order_id,)).fetchone()
        if not delivery: raise HTTPException(404, f"Không tìm thấy delivery cho order #{order_id}")
        d = dict(delivery)
        if d.get("shipper_id"):
            loc = conn.execute("SELECT * FROM shipper_locations WHERE shipper_id=?", (d["shipper_id"],)).fetchone()
            d["shipper_location"] = dict(loc) if loc else None
            trail = conn.execute(
                "SELECT lat, lng, recorded_at FROM location_history WHERE shipper_id=? AND order_id=? ORDER BY recorded_at DESC LIMIT 5",
                (d["shipper_id"], order_id)).fetchall()
            d["location_trail"] = [dict(t) for t in trail]
        return d

@app.get("/deliveries/{order_id}/route")
def get_route(order_id: int):
    with get_db() as conn:
        trail = conn.execute("SELECT lat, lng, recorded_at FROM location_history WHERE order_id=? ORDER BY recorded_at ASC", (order_id,)).fetchall()
    return {"order_id": order_id, "points": [dict(p) for p in trail]}

@app.put("/deliveries/location")
def update_location(body: dict):
    shipper_id = body["shipper_id"]; lat = body["lat"]; lng = body["lng"]
    order_id = body.get("order_id"); speed = body.get("speed_kmh", 0); heading = body.get("heading", 0)
    with get_db() as conn:
        existing = conn.execute("SELECT id FROM shipper_locations WHERE shipper_id=?", (shipper_id,)).fetchone()
        if existing:
            conn.execute("UPDATE shipper_locations SET lat=?, lng=?, order_id=?, speed_kmh=?, heading=?, updated_at=datetime('now') WHERE shipper_id=?", (lat, lng, order_id, speed, heading, shipper_id))
        else:
            conn.execute("INSERT INTO shipper_locations (shipper_id, order_id, lat, lng, speed_kmh, heading) VALUES (?,?,?,?,?,?)", (shipper_id, order_id, lat, lng, speed, heading))
        if order_id:
            conn.execute("INSERT INTO location_history (shipper_id, order_id, lat, lng) VALUES (?,?,?,?)", (shipper_id, order_id, lat, lng))
            count = conn.execute("SELECT COUNT(*) FROM location_history WHERE shipper_id=? AND order_id=?", (shipper_id, order_id)).fetchone()[0]
            if count > 100:
                conn.execute("DELETE FROM location_history WHERE id IN (SELECT id FROM location_history WHERE shipper_id=? AND order_id=? ORDER BY recorded_at ASC LIMIT ?)", (shipper_id, order_id, count - 100))
        conn.commit()
    return {"status": "ok", "lat": lat, "lng": lng}

@app.put("/deliveries/{order_id}/status")
def update_delivery_status(order_id: int, body: dict):
    new_status = body.get("status", "").upper()
    with get_db() as conn:
        delivery = conn.execute("SELECT * FROM deliveries WHERE order_id=?", (order_id,)).fetchone()
        if not delivery: raise HTTPException(404, "Không tìm thấy delivery")
        current = delivery["status"]
        if new_status not in DELIVERY_TRANSITIONS.get(current, set()):
            raise HTTPException(400, f"Không thể chuyển delivery từ {current} → {new_status}")
        extra = ", picked_at=datetime('now')" if new_status == "PICKING_UP" else (", delivered_at=datetime('now')" if new_status == "DELIVERED" else "")
        conn.execute(f"UPDATE deliveries SET status=? {extra} WHERE order_id=?", (new_status, order_id))
        conn.commit()
        return dict(conn.execute("SELECT * FROM deliveries WHERE order_id=?", (order_id,)).fetchone())
