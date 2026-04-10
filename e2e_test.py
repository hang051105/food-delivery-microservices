#!/usr/bin/env python3
"""
e2e_test.py — End-to-End Test Suite
Sprint 3: kiểm tra toàn bộ SOA flow tự động.

Chạy:
    python e2e_test.py

Yêu cầu:
    pip install httpx rich
    Hệ thống đang chạy
"""
import asyncio
import sys
import time
from typing import Optional, Any

try:
    import httpx
    from rich.console import Console
    from rich.table import Table
except ImportError:
    print("Cài thư viện: pip install httpx rich")
    sys.exit(1)

BASE = "http://localhost:8000"
console = Console()
results: list[dict] = []


# ── Helpers ───────────────────────────────────────────────────────────
async def req(
    client: httpx.AsyncClient,
    method: str,
    url: str,
    token: Optional[str] = None,
    **kwargs
) -> tuple[int, Any]:
    headers = kwargs.pop("headers", {})
    if token:
        headers["Authorization"] = f"Bearer {token}"

    try:
        r = await client.request(method, url, headers=headers, timeout=15, **kwargs)
    except Exception as e:
        return 0, {"detail": f"Request error: {e}"}

    try:
        body = r.json()
    except Exception:
        body = {"raw": r.text}

    return r.status_code, body


def check(name: str, condition: bool, detail: str = "") -> bool:
    status = "✅ PASS" if condition else "❌ FAIL"
    results.append({"name": name, "pass": condition, "detail": detail})
    color = "green" if condition else "red"
    console.print(f"  [{color}]{status}[/{color}]  {name}", end="")
    if detail and not condition:
        console.print(f"  → {detail}", style="dim")
    else:
        console.print()
    return condition


def as_list(body: Any, *keys: str) -> list:
    if isinstance(body, list):
        return body
    if isinstance(body, dict):
        for key in keys:
            value = body.get(key)
            if isinstance(value, list):
                return value
    return []


def detail_of(body: Any) -> str:
    if isinstance(body, dict):
        return str(body.get("detail") or body.get("message") or body)
    return str(body)


# ── Test suites ───────────────────────────────────────────────────────
async def test_health(client: httpx.AsyncClient):
    console.rule("[bold]1. Health Checks")

    status, body = await req(client, "GET", f"{BASE}/health")
    check("Integration service /health", status == 200, detail_of(body) if status != 200 else "")

    services = body.get("services", {}) if isinstance(body, dict) else {}
    for svc_name, svc_status in services.items():
        check(f"  {svc_name}", svc_status == "ok", f"status={svc_status}")

    for port, name in [
        (8001, "user"),
        (8002, "restaurant"),
        (8003, "order"),
        (8004, "delivery"),
        (8005, "payment"),
        (8006, "review"),
        (8007, "notification"),
    ]:
        s, b = await req(client, "GET", f"http://localhost:{port}/health")
        ok = s == 200 and isinstance(b, dict) and b.get("status") == "ok"
        check(f"  Direct: {name}-service :{port}", ok, detail_of(b) if not ok else "")


async def test_auth(client: httpx.AsyncClient) -> tuple[Optional[str], Optional[str], Optional[str], dict, dict, dict]:
    console.rule("[bold]2. Authentication")
    ts = int(time.time())

    # Register customer
    s, b = await req(client, "POST", f"{BASE}/api/auth/register", json={
        "name": f"Test Customer {ts}",
        "email": f"cust_{ts}@test.vn",
        "password": "pass123",
        "phone": f"09{ts % 100000000:08d}",
        "role": "customer"
    })
    check("Register customer", s in (200, 201), detail_of(b) if s not in (200, 201) else "")
    cust_token = b.get("access_token") if isinstance(b, dict) else None
    cust_user = b.get("user", {}) if isinstance(b, dict) else {}

    # Register shipper
    s, b = await req(client, "POST", f"{BASE}/api/auth/register", json={
        "name": f"Test Shipper {ts}",
        "email": f"ship_{ts}@test.vn",
        "password": "pass123",
        "phone": f"08{ts % 100000000:08d}",
        "role": "shipper"
    })
    check("Register shipper", s in (200, 201), detail_of(b) if s not in (200, 201) else "")
    ship_token = b.get("access_token") if isinstance(b, dict) else None
    ship_user = b.get("user", {}) if isinstance(b, dict) else {}

    # Login admin
    s, b = await req(client, "POST", f"{BASE}/api/auth/login", json={
        "email": "admin@food.vn",
        "password": "admin123"
    })
    check("Login admin", s == 200 and isinstance(b, dict) and "access_token" in b,
          f"status={s} detail={detail_of(b)}" if s != 200 else "")
    admin_token = b.get("access_token") if isinstance(b, dict) else None
    admin_user = b.get("user", {}) if isinstance(b, dict) else {}

    # /me endpoint
    if cust_token:
        s, b = await req(client, "GET", f"{BASE}/api/auth/me", token=cust_token)
        ok = s == 200 and isinstance(b, dict) and b.get("user", {}).get("role") == "customer"
        check("/me returns correct user", ok, detail_of(b) if not ok else "")
    else:
        check("/me returns correct user", False, "Không có customer token")

    # Wrong password
    s, b = await req(client, "POST", f"{BASE}/api/auth/login", json={
        "email": "admin@food.vn",
        "password": "wrongpass"
    })
    check("Login rejects wrong password", s == 401, detail_of(b) if s != 401 else "")

    return cust_token, ship_token, admin_token, cust_user, ship_user, admin_user


async def test_restaurants(client: httpx.AsyncClient, admin_token: Optional[str]):
    console.rule("[bold]3. Restaurants & Menu")

    # dùng dấu / ở cuối để tránh redirect
    s, b = await req(client, "GET", f"{BASE}/api/restaurants/")
    restaurants = as_list(b, "restaurants", "data", "items")

    ok = s == 200 and isinstance(restaurants, list)
    check("GET /api/restaurants", ok, f"status={s} body={detail_of(b)}" if not ok else "")

    rest_count = len(restaurants)
    check("At least 3 seeded restaurants", rest_count >= 3, f"found {rest_count}")

    if not restaurants:
        check("Restaurant data available", False, f"response={b}")
        return None, []

    first = restaurants[0]
    first_id = first.get("id")
    check("First restaurant has id", first_id is not None, str(first))

    if not first_id:
        return None, []

    # Get single restaurant
    s, b2 = await req(client, "GET", f"{BASE}/api/restaurants/{first_id}")
    ok = s == 200 and isinstance(b2, dict) and b2.get("id") == first_id
    check(f"GET /api/restaurants/{first_id}", ok, detail_of(b2) if not ok else "")

    # Get menu
    s, b3 = await req(client, "GET", f"{BASE}/api/restaurants/{first_id}/menu")
    menu_items = as_list(b3, "menu", "items", "data")
    ok = s == 200 and isinstance(menu_items, list)
    check(f"GET menu for restaurant {first_id}", ok, f"status={s} body={detail_of(b3)}" if not ok else "")

    menu_count = len(menu_items)
    check("Menu has items", menu_count > 0, f"found {menu_count}")

    return first_id, menu_items


async def test_orders(
    client: httpx.AsyncClient,
    cust_token: Optional[str],
    admin_token: Optional[str],
    restaurant_id: Optional[int],
    menu_items: list
):
    console.rule("[bold]4. Order Flow")

    if not cust_token:
        check("Order flow", False, "Không có customer token")
        return None

    if not restaurant_id or not menu_items:
        check("Order flow", False, "Thiếu restaurant hoặc menu")
        return None

    item = menu_items[0]
    item_id = item.get("id")
    if not item_id:
        check("Order flow", False, f"Menu item không có id: {item}")
        return None

    # Create order
    s, b = await req(client, "POST", f"{BASE}/api/orders", token=cust_token, json={
        "restaurant_id": restaurant_id,
        "items": [{"menu_item_id": item_id, "quantity": 2}],
        "delivery_address": "144 Xuân Thủy, Cầu Giấy, Hà Nội",
        "recipient_phone": "0901234567",
        "note": "Test order - không cay",
    })
    ok = s in (200, 201) and isinstance(b, dict) and b.get("order")
    check("POST /api/orders - create order", ok, detail_of(b) if not ok else "")

    if not ok:
        return None

    order = b.get("order", {})
    payment = b.get("payment", {})
    order_id = order.get("id")

    check("Order has id", order_id is not None, str(order))
    check("Order has correct items", len(order.get("items", [])) > 0)
    check("Order total_amount > 0", order.get("total_amount", 0) > 0, f"total={order.get('total_amount')}")
    check("Payment record created", payment.get("id") is not None, str(payment))
    check("Payment status PENDING", payment.get("status") == "PENDING", f"actual={payment.get('status')}")

    if not order_id:
        return None

    # Get order
    s, b = await req(client, "GET", f"{BASE}/api/orders/{order_id}", token=cust_token)
    ok = s == 200 and isinstance(b, dict) and b.get("id") == order_id
    check(f"GET /api/orders/{order_id}", ok, detail_of(b) if not ok else "")

    # List orders
    s, b = await req(client, "GET", f"{BASE}/api/orders", token=cust_token)
    order_list = as_list(b, "orders", "data", "items")
    if not order_list and isinstance(b, list):
        order_list = b
    ok = s == 200 and any(isinstance(o, dict) and o.get("id") == order_id for o in order_list)
    check("Customer sees own orders", ok, detail_of(b) if not ok else "")

    return order_id


async def test_payment_webhook(client: httpx.AsyncClient, order_id: Optional[int]):
    console.rule("[bold]5. Payment Webhook (SePay simulate)")

    if not order_id:
        check("Payment webhook", False, "No order_id")
        return False

    s, b = await req(client, "POST", f"{BASE}/webhooks/test-payment/{order_id}")
    check("POST /webhooks/test-payment → 200", s == 200, detail_of(b) if s != 200 else "")

    await asyncio.sleep(1.0)

    s, b = await req(client, "GET", f"http://localhost:8005/payments/{order_id}")
    ok = isinstance(b, dict) and b.get("status") == "PAID"
    check("Payment status → PAID", ok, f"actual={b.get('status') if isinstance(b, dict) else b}")

    s, b = await req(client, "GET", f"http://localhost:8003/orders/{order_id}")
    ok = isinstance(b, dict) and b.get("status") == "CONFIRMED"
    check("Order status → CONFIRMED", ok, f"actual={b.get('status') if isinstance(b, dict) else b}")

    return True


async def test_delivery(
    client: httpx.AsyncClient,
    admin_token: Optional[str],
    ship_token: Optional[str],
    ship_user: dict,
    order_id: Optional[int]
):
    console.rule("[bold]6. Delivery Flow")

    if not order_id:
        check("Delivery flow", False, "No order_id")
        return

    if not admin_token:
        check("Delivery flow", False, "Không có admin token")
        return

    if not ship_token:
        check("Delivery flow", False, "Không có shipper token")
        return

    ship_id = ship_user.get("id")
    if not ship_id:
        check("Delivery flow", False, f"ship_user không có id: {ship_user}")
        return

    # Admin assign shipper
    s, b = await req(
        client,
        "POST",
        f"{BASE}/api/delivery/assign",
        token=admin_token,
        json={"order_id": order_id, "shipper_id": ship_id}
    )
    check("Admin assigns shipper", s in (200, 201), detail_of(b) if s not in (200, 201) else "")

    # Admin update order to PREPARING → READY
    for status in ["PREPARING", "READY"]:
        s, b = await req(
            client,
            "PUT",
            f"{BASE}/api/orders/{order_id}/status",
            token=admin_token,
            json={"status": status}
        )
        ok = s == 200 and isinstance(b, dict) and b.get("status") == status
        check(f"Order status → {status}", ok, detail_of(b) if not ok else "")

    # Shipper updates location
    s, b = await req(
        client,
        "PUT",
        f"{BASE}/api/delivery/location",
        token=ship_token,
        json={"lat": 21.038, "lng": 105.783, "order_id": order_id, "speed_kmh": 25, "heading": 90}
    )
    check("Shipper updates GPS location", s == 200, detail_of(b) if s != 200 else "")

    # Track delivery
    s, b = await req(client, "GET", f"{BASE}/api/delivery/{order_id}/track", token=ship_token)
    check("GET /api/delivery/track returns location", s == 200, detail_of(b) if s != 200 else "")
    if s == 200 and isinstance(b, dict):
        check("Location data present", b.get("shipper_location") is not None, "shipper_location is None")
    else:
        check("Location data present", False, detail_of(b))

    # Shipper sets delivering
    s, b = await req(
        client,
        "PUT",
        f"{BASE}/api/orders/{order_id}/status",
        token=ship_token,
        json={"status": "DELIVERING"}
    )
    ok = s == 200 and isinstance(b, dict) and b.get("status") == "DELIVERING"
    check("Shipper sets DELIVERING", ok, detail_of(b) if not ok else "")

    # Shipper sets delivered
    s, b = await req(
        client,
        "PUT",
        f"{BASE}/api/orders/{order_id}/status",
        token=ship_token,
        json={"status": "DELIVERED"}
    )
    ok = s == 200 and isinstance(b, dict) and b.get("status") == "DELIVERED"
    check("Shipper sets DELIVERED", ok, detail_of(b) if not ok else "")

    # Verify delivery-service status too
    s, b = await req(client, "GET", f"http://localhost:8004/deliveries/{order_id}/track")
    if s == 200 and isinstance(b, dict):
        check("Delivery-service status → DELIVERED", b.get("status") == "DELIVERED",
              f"actual={b.get('status')}")
    else:
        check("Delivery-service status → DELIVERED", False, detail_of(b))


async def test_review(
    client: httpx.AsyncClient,
    cust_token: Optional[str],
    order_id: Optional[int],
    restaurant_id: Optional[int]
):
    console.rule("[bold]7. Review")

    if not cust_token:
        check("Review", False, "Không có customer token")
        return

    if not order_id or not restaurant_id:
        check("Review", False, "Thiếu order_id hoặc restaurant_id")
        return

    s, b = await req(client, "POST", f"{BASE}/api/reviews", token=cust_token, json={
        "order_id": order_id,
        "restaurant_id": restaurant_id,
        "rating": 5,
        "comment": "Test review - ngon tuyệt vời!"
    })
    check("POST /api/reviews", s in (200, 201), detail_of(b) if s not in (200, 201) else "")

    s, b = await req(client, "GET", f"{BASE}/api/reviews/restaurant/{restaurant_id}")
    check("GET reviews for restaurant", s == 200, detail_of(b) if s != 200 else "")

    reviews = as_list(b, "reviews", "data", "items")
    if not reviews and isinstance(b, list):
        reviews = b

    found = any(isinstance(r, dict) and r.get("order_id") == order_id for r in reviews)
    check("Review appears in list", found, f"total_reviews={len(reviews)}")


async def test_analytics(client: httpx.AsyncClient, admin_token: Optional[str]):
    console.rule("[bold]8. Analytics")

    if not admin_token:
        check("Analytics", False, "Không có admin token")
        return

    for path in [
        "/api/analytics/summary",
        "/api/analytics/revenue/daily",
        "/api/analytics/status/distribution",
        "/api/analytics/restaurants/top",
        "/api/analytics/hourly/orders",
    ]:
        s, b = await req(client, "GET", f"{BASE}{path}", token=admin_token)
        check(f"GET {path}", s == 200, detail_of(b) if s != 200 else "")


async def test_rbac(client: httpx.AsyncClient, cust_token: Optional[str], ship_token: Optional[str]):
    console.rule("[bold]9. Role-Based Access Control")

    if cust_token:
        s, b = await req(client, "GET", f"{BASE}/api/users", token=cust_token)
        check("Customer blocked from /api/users (admin only)", s == 403, detail_of(b) if s != 403 else "")
    else:
        check("Customer blocked from /api/users (admin only)", False, "Không có customer token")

    if ship_token:
        s, b = await req(
            client,
            "POST",
            f"{BASE}/api/delivery/assign",
            token=ship_token,
            json={"order_id": 999999, "shipper_id": 1}
        )
        check("Shipper blocked from /api/delivery/assign (admin only)", s == 403, detail_of(b) if s != 403 else "")
    else:
        check("Shipper blocked from /api/delivery/assign (admin only)", False, "Không có shipper token")

    s, b = await req(client, "GET", f"{BASE}/api/orders")
    check("No token → 401", s == 401, detail_of(b) if s != 401 else "")


# ── Main ──────────────────────────────────────────────────────────────
async def main():
    console.print("\n[bold cyan]🛵 Food Delivery SOA — End-to-End Test Suite[/bold cyan]")
    console.print(f"[dim]Target: {BASE}[/dim]\n")

    start = time.time()

    async with httpx.AsyncClient(follow_redirects=True) as client:
        try:
            await client.get(f"{BASE}/health", timeout=3)
        except Exception:
            console.print(f"[red]❌ Cannot reach {BASE} — is the system running?[/red]")
            sys.exit(1)

        await test_health(client)
        cust_tok, ship_tok, admin_tok, cust_user, ship_user, admin_user = await test_auth(client)
        rest_id, menu = await test_restaurants(client, admin_tok)
        order_id = await test_orders(client, cust_tok, admin_tok, rest_id, menu)
        paid = await test_payment_webhook(client, order_id)
        if paid:
            await test_delivery(client, admin_tok, ship_tok, ship_user, order_id)
        await test_review(client, cust_tok, order_id, rest_id)
        await test_analytics(client, admin_tok)
        await test_rbac(client, cust_tok, ship_tok)

    # ── Summary ───────────────────────────────────────────────────────
    elapsed = round(time.time() - start, 2)
    passed = sum(1 for r in results if r["pass"])
    failed = sum(1 for r in results if not r["pass"])
    total = len(results)

    console.print()
    table = Table(title=f"Results — {elapsed}s", show_header=True)
    table.add_column("Status", style="bold", width=10)
    table.add_column("Test", width=55)
    table.add_column("Detail", style="dim")

    for r in results:
        status = "[green]✅ PASS[/green]" if r["pass"] else "[red]❌ FAIL[/red]"
        table.add_row(status, r["name"], r["detail"] or "")

    console.print(table)

    color = "green" if failed == 0 else "red"
    console.print(
        f"\n[{color}]{'✅ ALL PASSED' if failed == 0 else '❌ SOME FAILED'} — "
        f"{passed}/{total} passed, {failed} failed[/{color}]\n"
    )

    sys.exit(0 if failed == 0 else 1)


if __name__ == "__main__":
    asyncio.run(main())