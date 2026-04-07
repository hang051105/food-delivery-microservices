"""
Notification Service — Port 8007
Database: /data/notification.db
Lưu thông báo nội bộ cho frontend/admin/customer/shipper.
"""
import os, sqlite3
from contextlib import contextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import Optional

DB_PATH          = os.getenv("DB_PATH", "/data/notification.db")

def init_db():
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS notifications (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id    INTEGER NOT NULL,
                type       TEXT NOT NULL,
                title      TEXT NOT NULL,
                body       TEXT,
                is_read    INTEGER NOT NULL DEFAULT 0,
                created_at TEXT    NOT NULL DEFAULT (datetime('now'))
            )
        """); conn.commit()

@contextmanager
def get_db():
    conn = sqlite3.connect(DB_PATH); conn.row_factory = sqlite3.Row
    try: yield conn
    finally: conn.close()

app = FastAPI(title="Notification Service", version="1.0.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

@app.on_event("startup")
def startup(): init_db(); print(f"✅ Notification Service — DB: {DB_PATH}")

@app.get("/health")
def health(): return {"status": "ok", "service": "notification-service"}

class CreateNotif(BaseModel):
    user_id: int; type: str; title: str
    body: Optional[str] = ""

@app.post("/notifications", status_code=201)
async def create_notification(body: CreateNotif):
    # Lưu DB
    with get_db() as conn:
        cur = conn.execute(
            "INSERT INTO notifications (user_id, type, title, body) VALUES (?,?,?,?)",
            (body.user_id, body.type, body.title, body.body))
        conn.commit()
        notif = dict(conn.execute("SELECT * FROM notifications WHERE id=?", (cur.lastrowid,)).fetchone())




    return notif

@app.get("/notifications")
def list_notifications(user_id: int = None):
    with get_db() as conn:
        if user_id:
            rows = conn.execute(
                "SELECT * FROM notifications WHERE user_id=? ORDER BY created_at DESC LIMIT 50",
                (user_id,)).fetchall()
        else:
            rows = conn.execute("SELECT * FROM notifications ORDER BY created_at DESC LIMIT 100").fetchall()
    return [dict(r) for r in rows]

@app.put("/notifications/{notif_id}/read")
def mark_read(notif_id: int):
    with get_db() as conn:
        conn.execute("UPDATE notifications SET is_read=1 WHERE id=?", (notif_id,)); conn.commit()
    return {"status": "ok"}

@app.get("/notifications/unread-count/{user_id}")
def unread_count(user_id: int):
    with get_db() as conn:
        count = conn.execute(
            "SELECT COUNT(*) FROM notifications WHERE user_id=? AND is_read=0", (user_id,)).fetchone()[0]
    return {"count": count}
