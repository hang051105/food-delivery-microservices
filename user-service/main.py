"""
User Service — Port 8001
Database: /data/user.db (SQLite riêng, không share)
Trách nhiệm: đăng ký, đăng nhập, quản lý profile.
"""
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

from fastapi import FastAPI, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from jose import jwt
from passlib.context import CryptContext
from pydantic import BaseModel, EmailStr

# ── Config ────────────────────────────────────────────────────────────
DB_PATH    = os.getenv("DB_PATH", "/data/user.db")
JWT_SECRET = os.getenv("JWT_SECRET", "supersecretkey_change_in_prod")
ALGORITHM  = "HS256"
TOKEN_EXPIRE_HOURS = 24

pwd_ctx = CryptContext(schemes=["bcrypt"], deprecated="auto")

# ── Database ──────────────────────────────────────────────────────────
def init_db():
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                name       TEXT    NOT NULL,
                email      TEXT    UNIQUE NOT NULL,
                password   TEXT    NOT NULL,
                phone      TEXT,
                role       TEXT    NOT NULL DEFAULT 'customer',
                avatar_url TEXT,
                is_active  INTEGER NOT NULL DEFAULT 1,
                created_at TEXT    NOT NULL DEFAULT (datetime('now')),
                updated_at TEXT    NOT NULL DEFAULT (datetime('now'))
            )
        """)
        conn.commit()

    # Seed admin nếu chưa có
    with sqlite3.connect(DB_PATH) as conn:
        admin = conn.execute("SELECT id FROM users WHERE role='admin' LIMIT 1").fetchone()
        if not admin:
            conn.execute(
                "INSERT INTO users (name, email, password, phone, role) VALUES (?,?,?,?,?)",
                ("Admin", "admin@food.vn", pwd_ctx.hash("admin123"), "0900000000", "admin"),
            )
            conn.commit()
            print("✅ Seeded admin: admin@food.vn / admin123")


@contextmanager
def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        conn.close()


def row_to_dict(row) -> dict:
    if row is None:
        return None
    d = dict(row)
    d.pop("password", None)  # Không bao giờ trả password
    return d


# ── JWT ───────────────────────────────────────────────────────────────
def create_token(user: dict) -> str:
    expire = datetime.now(timezone.utc) + timedelta(hours=TOKEN_EXPIRE_HOURS)
    payload = {
        "sub":   str(user["id"]),
        "email": user["email"],
        "name":  user["name"],
        "role":  user["role"],
        "exp":   expire,
    }
    return jwt.encode(payload, JWT_SECRET, algorithm=ALGORITHM)


# ── App ───────────────────────────────────────────────────────────────
app = FastAPI(title="User Service", version="1.0.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"],
                   allow_methods=["*"], allow_headers=["*"])


@app.on_event("startup")
def startup():
    init_db()
    print(f"✅ User Service started — DB: {DB_PATH}")


# ── Schemas ───────────────────────────────────────────────────────────
class RegisterRequest(BaseModel):
    name:     str
    email:    EmailStr
    password: str
    phone:    str = ""
    role:     str = "customer"


class LoginRequest(BaseModel):
    email:    EmailStr
    password: str


class UpdateUserRequest(BaseModel):
    name:       str = None
    phone:      str = None
    avatar_url: str = None


# ── Endpoints ─────────────────────────────────────────────────────────
@app.get("/health")
def health():
    return {"status": "ok", "service": "user-service"}


@app.post("/users/register", status_code=status.HTTP_201_CREATED)
def register(body: RegisterRequest):
    if body.role not in ("customer", "shipper", "admin"):
        raise HTTPException(400, "Role không hợp lệ")

    with get_db() as conn:
        existing = conn.execute(
            "SELECT id FROM users WHERE email=?", (body.email,)
        ).fetchone()
        if existing:
            raise HTTPException(409, "Email đã được đăng ký")

        hashed = pwd_ctx.hash(body.password)
        cursor = conn.execute(
            "INSERT INTO users (name, email, password, phone, role) VALUES (?,?,?,?,?)",
            (body.name, body.email, hashed, body.phone, body.role),
        )
        conn.commit()
        user_id = cursor.lastrowid

    with get_db() as conn:
        user = row_to_dict(
            conn.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
        )

    token = create_token(user)
    return {
        "access_token": token,
        "token_type":   "bearer",
        "user":         user,
    }


@app.post("/users/login")
def login(body: LoginRequest):
    with get_db() as conn:
        row = conn.execute(
            "SELECT * FROM users WHERE email=? AND is_active=1", (body.email,)
        ).fetchone()

    if not row or not pwd_ctx.verify(body.password, row["password"]):
        raise HTTPException(401, "Email hoặc mật khẩu không đúng")

    user  = row_to_dict(row)
    token = create_token(user)
    return {
        "access_token": token,
        "token_type":   "bearer",
        "user":         user,
    }


@app.get("/users")
def list_users():
    with get_db() as conn:
        rows = conn.execute(
            "SELECT * FROM users ORDER BY created_at DESC"
        ).fetchall()
    return [row_to_dict(r) for r in rows]


@app.get("/users/{user_id}")
def get_user(user_id: int):
    with get_db() as conn:
        row = conn.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Không tìm thấy user")
    return row_to_dict(row)


@app.put("/users/{user_id}")
def update_user(user_id: int, body: UpdateUserRequest):
    fields, values = [], []
    if body.name       is not None: fields.append("name=?");       values.append(body.name)
    if body.phone      is not None: fields.append("phone=?");      values.append(body.phone)
    if body.avatar_url is not None: fields.append("avatar_url=?"); values.append(body.avatar_url)
    if not fields:
        raise HTTPException(400, "Không có dữ liệu cập nhật")

    fields.append("updated_at=datetime('now')")
    values.append(user_id)

    with get_db() as conn:
        conn.execute(
            f"UPDATE users SET {', '.join(fields)} WHERE id=?", values
        )
        conn.commit()
        row = conn.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
    return row_to_dict(row)


@app.get("/users/shippers/list")
def list_shippers():
    with get_db() as conn:
        rows = conn.execute(
            "SELECT * FROM users WHERE role='shipper' AND is_active=1"
        ).fetchall()
    return [row_to_dict(r) for r in rows]
