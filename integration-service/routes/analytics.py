"""
routes/analytics.py — Sprint 2
Cung cấp dữ liệu chart cho admin dashboard:
  - Doanh thu 7 ngày gần nhất
  - Phân bố trạng thái đơn hàng
  - Top nhà hàng theo số đơn
  - Giờ cao điểm trong ngày
"""
from fastapi import APIRouter, Depends
from middleware.auth import require_admin
from middleware import service_client as svc
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
VN_TZ = ZoneInfo("Asia/Ho_Chi_Minh")

def db_time_to_vn(raw: str):
    if not raw:
        return None
    try:
        normalized = raw.replace(" ", "T")
        dt = datetime.fromisoformat(normalized)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(VN_TZ)
    except Exception:
        return None
router = APIRouter()


def _admin_visible_orders(orders: list[dict]) -> list[dict]:
    # Đơn bank transfer chưa thanh toán vẫn ở PENDING nên chưa hiển thị cho admin.
    return [o for o in orders if o.get("status") != "PENDING"]


@router.get("/revenue/daily", summary="Doanh thu 7 ngày")
async def revenue_daily(payload: dict = Depends(require_admin)):
    """Tổng doanh thu theo ngày, 7 ngày gần nhất (từ delivered orders)."""
    orders = _admin_visible_orders(await svc.get("order", "/orders"))

    from collections import defaultdict
    from datetime import datetime, timedelta

    today  = datetime.now().date()
    days   = [(today - timedelta(days=i)).isoformat() for i in range(6, -1, -1)]
    rev    = defaultdict(float)
    cnt    = defaultdict(int)

    for o in orders:
        if o.get("status") != "DELIVERED":
            continue
        date_str = o.get("created_at", "")[:10]
        if date_str in days:
            rev[date_str] += o.get("total_amount", 0)
            cnt[date_str] += 1

    return {
        "labels":   [d[5:] for d in days],          # MM-DD
        "revenue":  [round(rev[d], 0) for d in days],
        "orders":   [cnt[d] for d in days],
    }


@router.get("/status/distribution", summary="Phân bố trạng thái")
async def status_distribution(payload: dict = Depends(require_admin)):
    orders = _admin_visible_orders(await svc.get("order", "/orders"))
    from collections import Counter
    counts = Counter(o.get("status", "UNKNOWN") for o in orders)
    status_labels = {
        "PENDING":    "Chờ xác nhận",
        "CONFIRMED":  "Đã xác nhận",
        "PREPARING":  "Đang chuẩn bị",
        "READY":      "Sẵn sàng",
        "DELIVERING": "Đang giao",
        "DELIVERED":  "Đã giao",
        "CANCELLED":  "Đã hủy",
    }
    return [
        {"status": k, "label": status_labels.get(k, k), "count": v}
        for k, v in counts.most_common()
    ]


@router.get("/restaurants/top", summary="Top nhà hàng")
async def top_restaurants(payload: dict = Depends(require_admin)):
    orders      = _admin_visible_orders(await svc.get("order", "/orders"))
    restaurants = await svc.get("restaurant", "/restaurants")
    r_map       = {r["id"]: r["name"] for r in restaurants}

    from collections import defaultdict
    counts  = defaultdict(int)
    revenue = defaultdict(float)
    for o in orders:
        rid = o.get("restaurant_id")
        if rid:
            counts[rid]  += 1
            if o.get("status") == "DELIVERED":
                revenue[rid] += o.get("total_amount", 0)

    top = sorted(counts.items(), key=lambda x: x[1], reverse=True)[:5]
    return [
        {
            "restaurant_id":   rid,
            "name":            r_map.get(rid, f"Nhà hàng #{rid}"),
            "order_count":     cnt,
            "total_revenue":   round(revenue[rid], 0),
        }
        for rid, cnt in top
    ]


@router.get("/hourly/orders", summary="Đơn theo giờ trong ngày")
async def hourly_orders(payload: dict = Depends(require_admin)):
    """Phân bố đơn hàng theo giờ (0–23) theo giờ Việt Nam."""
    orders = _admin_visible_orders(await svc.get("order", "/orders"))
    counts = [0] * 24

    for o in orders:
        dt_vn = db_time_to_vn(o.get("created_at", ""))
        if dt_vn is not None:
            counts[dt_vn.hour] += 1

    return {
        "hours": list(range(24)),
        "counts": counts,
        "peak_hour": counts.index(max(counts)) if any(counts) else 12,
    }


@router.get("/summary", summary="Tổng hợp dashboard")
async def full_summary(payload: dict = Depends(require_admin)):
    """Gọi một lần, trả về toàn bộ dữ liệu dashboard."""
    orders      = _admin_visible_orders(await svc.get("order", "/orders"))
    restaurants = await svc.get("restaurant", "/restaurants")
    users_data  = await svc.get("user", "/users")

    total_orders    = len(orders)
    total_revenue   = sum(o.get("total_amount", 0) for o in orders if o.get("status") == "DELIVERED")
    pending_orders  = sum(1 for o in orders if o.get("status") in ("CONFIRMED", "PREPARING"))
    delivering      = sum(1 for o in orders if o.get("status") == "DELIVERING")
    total_customers = sum(1 for u in users_data if u.get("role") == "customer")
    total_shippers  = sum(1 for u in users_data if u.get("role") == "shipper")

    from datetime import datetime
    today_str = datetime.now().date().isoformat()
    today_orders = sum(1 for o in orders if o.get("created_at", "").startswith(today_str))

    from collections import Counter
    status_dist = dict(Counter(o.get("status") for o in orders))

    return {
        "total_orders":    total_orders,
        "total_revenue":   round(total_revenue, 0),
        "pending_orders":  pending_orders,
        "delivering":      delivering,
        "today_orders":    today_orders,
        "total_customers": total_customers,
        "total_shippers":  total_shippers,
        "total_restaurants": len(restaurants),
        "status_distribution": status_dist,
    }
