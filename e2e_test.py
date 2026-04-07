#!/usr/bin/env python3
"""
e2e_test.py — End-to-End Test Suite
Sprint 3: kiểm tra toàn bộ SOA flow tự động.

Chạy: python3 e2e_test.py
Yêu cầu: pip install httpx rich  +  hệ thống đang chạy (make up)
"""
import asyncio
import sys
import time
from typing import Optional

try:
    import httpx
    from rich.console import Console
    from rich.table import Table
    from rich import print as rprint
except ImportError:
    print("Cài thư viện: pip install httpx rich")
    sys.exit(1)

BASE      = "http://localhost:8000"
USER_SVC  = "http://localhost:8001"
console   = Console()

results: list[dict] = []


# ── Helpers ───────────────────────────────────────────────────────────
async def req(client: httpx.AsyncClient, method: str, url: str,
              token: str = None, **kwargs) -> tuple[int, dict]:
    headers = kwargs.pop("headers", {})
    if token:
        headers["Authorization"] = f"Bearer {token}"
    r = await client.request(method, url, headers=headers, timeout=10, **kwargs)
    try:
        body = r.json()
    except Exception:
        body = {"raw": r.text}
    return r.status_code, body


def check(name: str, condition: bool, detail: str = ""):
    status = "✅ PASS" if condition else "❌ FAIL"
    results.append({"name": name, "pass": condition, "detail": detail})
    color = "green" if condition else "red"
    console.print(f"  [{color}]{status}[/{color}]  {name}", end="")
    if detail and not condition:
        console.print(f"  → {detail}", style="dim")
    else:
        console.print()
    return condition


# ── Test suites ───────────────────────────────────────────────────────
async def test_health(client):
    console.rule("[bold]1. Health Checks")
    status, body = await req(client, "GET", f"{BASE}/health")
    check("Integration service /health", status == 200)

    services = body.get("services", {})
    for svc_name, svc_status in services.items():
        check(f"  {svc_name}", svc_status == "ok", f"status={svc_status}")

    for port, name in [(8001,"user"),(8002,"restaurant"),(8003,"order"),
                       (8004,"delivery"),(8005,"payment"),(8006,"review"),(8007,"notification")]:
        s, b = await req(client, "GET", f"http://localhost:{port}/health")
        check(f"  Direct: {name}-service :{port}", s == 200 and b.get("status") == "ok")


async def test_auth(client) -> tuple[Optional[str], Optional[str], Optional[str], dict, dict, dict]:
    console.rule("[bold]2. Authentication")
    ts = int(time.time())

    # Register customer
    s, b = await req(client, "POST", f"{BASE}/api/auth/register", json={
        "name": f"Test Customer {ts}", "email": f"cust_{ts}@test.vn",
        "password": "pass123", "phone": "0900000001", "role": "customer"
    })
    check("Register customer", s == 201, str(b.get("detail","")))
    cust_token = b.get("access_token")
    cust_user  = b.get("user", {})

    # Register shipper
    s, b = await req(client, "POST", f"{BASE}/api/auth/register", json={
        "name": f"Test Shipper {ts}", "email": f"ship_{ts}@test.vn",
        "password": "pass123", "phone": "0900000002", "role": "shipper"
    })
    check("Register shipper", s == 201, str(b.get("detail","")))
    ship_token = b.get("access_token")
    ship_user  = b.get("user", {})

    # Login admin
    s, b = await req(client, "POST", f"{BASE}/api/auth/login", json={
        "email": "admin@food.vn", "password": "admin123"
    })
    check("Login admin", s == 200 and "access_token" in b,
          f"status={s} detail={b.get('detail','')}")
    admin_token = b.get("access_token")
    admin_user  = b.get("user", {})

    # /me endpoint
    s, b = await req(client, "GET", f"{BASE}/api/auth/me", token=cust_token)
    check("/me returns correct user", s == 200 and b.get("user", {}).get("role") == "customer")

    # Wrong password
    s, b = await req(client, "POST", f"{BASE}/api/auth/login", json={
        "email": "admin@food.vn", "password": "wrongpass"
    })
    check("Login rejects wrong password", s == 401)

    return cust_token, ship_token, admin_token, cust_user, ship_user, admin_user


async def test_restaurants(client, admin_token):
    console.rule("[bold]3. Restaurants & Menu")

    # List restaurants
    s, b = await req(client, "GET", f"{BASE}/api/restaurants")
    check("GET /api/restaurants", s == 200 and isinstance(b, list))
    rest_count = len(b)
    check(f"At least 3 seeded restaurants", rest_count >= 3, f"found {rest_count}")
    first_id = b[0]["id"] if b else None

    # Get single restaurant
    if first_id:
        s, b2 = await req(client, "GET", f"{BASE}/api/restaurants/{first_id}")
        check(f"GET /api/restaurants/{first_id}", s == 200 and b2.get("id") == first_id)

        # Get menu
        s, b3 = await req(client, "GET", f"{BASE}/api/restaurants/{first_id}/menu")
        check(f"GET menu for restaurant {first_id}", s == 200 and isinstance(b3, list))
        menu_count = len(b3)
        check(f"Menu has items", menu_count > 0, f"found {menu_count}")
        return first_id, b3
    return None, []


async def test_orders(client, cust_token, admin_token, restaurant_id, menu_items):
    console.rule("[bold]4. Order Flow")
    if not restaurant_id or not menu_items:
        check("Order flow (skipped - no restaurant/menu)", False, "Prerequisite failed")
        return None

    item = menu_items[0]

    # Create order
    s, b = await req(client, "POST", f"{BASE}/api/orders", token=cust_token, json={
        "restaurant_id":    restaurant_id,
        "items":            [{"menu_item_id": item["id"], "quantity": 2}],
        "delivery_address": "144 Xuân Thủy, Cầu Giấy, Hà Nội",
        "note":             "Test order - không cay",
    })
    check("POST /api/orders - create order", s == 201, str(b.get("detail","")))
    order    = b.get("order", {})
    payment  = b.get("payment", {})
    order_id = order.get("id")

    check("Order has correct items", len(order.get("items", [])) > 0)
    check("Order total_amount > 0", order.get("total_amount", 0) > 0,
          f"total={order.get('total_amount')}")
    check("Payment record created", payment.get("id") is not None)
    check("Payment status PENDING", payment.get("status") == "PENDING")

    # Get order
    s, b = await req(client, "GET", f"{BASE}/api/orders/{order_id}", token=cust_token)
    check(f"GET /api/orders/{order_id}", s == 200 and b.get("id") == order_id)

    # List orders (customer sees own orders)
    s, b = await req(client, "GET", f"{BASE}/api/orders", token=cust_token)
    check("Customer sees own orders", s == 200 and any(o["id"] == order_id for o in b))

    return order_id


async def test_payment_webhook(client, order_id):
    console.rule("[bold]5. Payment Webhook (SePay simulate)")
    if not order_id:
        check("Payment webhook (skipped)", False, "No order_id")
        return False

    # Dev simulate payment
    s, b = await req(client, "POST", f"{BASE}/webhooks/test-payment/ORDER{order_id}")
    check("POST /webhooks/test-payment → 200", s == 200, str(b))

    await asyncio.sleep(0.5)

    # Check payment updated
    s, b = await req(client, "GET", f"http://localhost:8005/payments/{order_id}")
    check("Payment status → PAID", b.get("status") == "PAID",
          f"actual={b.get('status')}")

    # Check order status updated
    s, b = await req(client, "GET", f"http://localhost:8003/orders/{order_id}")
    check("Order status → CONFIRMED", b.get("status") == "CONFIRMED",
          f"actual={b.get('status')}")
    return True


async def test_delivery(client, admin_token, ship_token, ship_user, order_id):
    console.rule("[bold]6. Delivery Flow")
    if not order_id:
        check("Delivery flow (skipped)", False); return

    ship_id = ship_user.get("id")

    # Admin assign shipper
    s, b = await req(client, "POST", f"{BASE}/api/delivery/assign", token=admin_token,
                     json={"order_id": order_id, "shipper_id": ship_id})
    check("Admin assigns shipper", s in (200, 201), str(b.get("detail","")))

    # Admin update order to PREPARING → READY
    for status in ["PREPARING", "READY"]:
        s, b = await req(client, "PUT", f"{BASE}/api/orders/{order_id}/status",
                         token=admin_token, json={"status": status})
        check(f"Order status → {status}", s == 200 and b.get("status") == status,
              str(b.get("detail","")))

    # Shipper updates location
    s, b = await req(client, "PUT", f"{BASE}/api/delivery/location", token=ship_token,
                     json={"lat": 21.038, "lng": 105.783, "order_id": order_id,
                           "speed_kmh": 25, "heading": 90})
    check("Shipper updates GPS location", s == 200, str(b.get("detail","")))

    # Track delivery
    s, b = await req(client, "GET", f"{BASE}/api/delivery/{order_id}/track",
                     token=ship_token)
    check("GET /api/delivery/track returns location", s == 200)
    check("Location data present", b.get("shipper_location") is not None,
          "shipper_location is None")

    # Shipper picks up → delivering
    s, b = await req(client, "PUT", f"{BASE}/api/orders/{order_id}/status",
                     token=ship_token, json={"status": "DELIVERING"})
    check("Shipper sets DELIVERING", s == 200 and b.get("status") == "DELIVERING",
          str(b.get("detail","")))

    # Shipper delivers
    s, b = await req(client, "PUT", f"{BASE}/api/orders/{order_id}/status",
                     token=ship_token, json={"status": "DELIVERED"})
    check("Shipper sets DELIVERED", s == 200 and b.get("status") == "DELIVERED",
          str(b.get("detail","")))


async def test_review(client, cust_token, order_id, restaurant_id):
    console.rule("[bold]7. Review")
    if not order_id:
        check("Review (skipped)", False); return

    s, b = await req(client, "POST", f"{BASE}/api/reviews", token=cust_token, json={
        "order_id":      order_id,
        "restaurant_id": restaurant_id,
        "rating":        5,
        "comment":       "Test review - ngon tuyệt vời!"
    })
    check("POST /api/reviews", s == 201, str(b.get("detail","")))

    s, b = await req(client, "GET", f"{BASE}/api/reviews/restaurant/{restaurant_id}")
    check("GET reviews for restaurant", s == 200)
    check("Review appears in list", any(r.get("order_id") == order_id
          for r in (b.get("reviews") or b or [])))


async def test_analytics(client, admin_token):
    console.rule("[bold]8. Analytics")
    for path, name in [
        ("/api/analytics/summary",            "summary"),
        ("/api/analytics/revenue/daily",      "revenue daily"),
        ("/api/analytics/status/distribution","status distribution"),
        ("/api/analytics/restaurants/top",    "top restaurants"),
        ("/api/analytics/hourly/orders",      "hourly orders"),
    ]:
        s, b = await req(client, "GET", f"{BASE}{path}", token=admin_token)
        check(f"GET {path}", s == 200, str(b.get("detail","")))


async def test_rbac(client, cust_token, ship_token):
    console.rule("[bold]9. Role-Based Access Control")

    # Customer cannot access admin routes
    s, _ = await req(client, "GET", f"{BASE}/api/users", token=cust_token)
    check("Customer blocked from /api/users (admin only)", s == 403)

    # Shipper cannot access admin assign
    s, _ = await req(client, "POST", f"{BASE}/api/delivery/assign", token=ship_token,
                     json={"order_id": 999, "shipper_id": 1})
    check("Shipper blocked from /api/delivery/assign (admin only)", s == 403)

    # No token → 401
    s, _ = await req(client, "GET", f"{BASE}/api/orders")
    check("No token → 401", s == 401)


# ── Main ──────────────────────────────────────────────────────────────
async def main():
    console.print("\n[bold cyan]🛵 Food Delivery SOA — End-to-End Test Suite[/bold cyan]")
    console.print(f"[dim]Target: {BASE}[/dim]\n")

    start = time.time()

    async with httpx.AsyncClient() as client:
        # Check integration reachable
        try:
            await client.get(f"{BASE}/health", timeout=3)
        except Exception:
            console.print(f"[red]❌ Cannot reach {BASE} — is the system running? (make up)[/red]")
            sys.exit(1)

        await test_health(client)
        cust_tok, ship_tok, admin_tok, cust_user, ship_user, admin_user = await test_auth(client)
        rest_id, menu = await test_restaurants(client, admin_tok)
        order_id      = await test_orders(client, cust_tok, admin_tok, rest_id, menu)
        paid          = await test_payment_webhook(client, order_id)
        if paid:
            await test_delivery(client, admin_tok, ship_tok, ship_user, order_id)
        await test_review(client, cust_tok, order_id, rest_id)
        await test_analytics(client, admin_tok)
        await test_rbac(client, cust_tok, ship_tok)

    # ── Summary ───────────────────────────────────────────────────────
    elapsed = round(time.time() - start, 2)
    passed  = sum(1 for r in results if r["pass"])
    failed  = sum(1 for r in results if not r["pass"])
    total   = len(results)

    console.print()
    table = Table(title=f"Results — {elapsed}s", show_header=True)
    table.add_column("Status",    style="bold", width=10)
    table.add_column("Test",      width=50)
    table.add_column("Detail",    style="dim")
    for r in results:
        status = "[green]✅ PASS[/green]" if r["pass"] else "[red]❌ FAIL[/red]"
        table.add_row(status, r["name"], r["detail"] or "")
    console.print(table)

    color = "green" if failed == 0 else "red"
    console.print(f"\n[{color}]{'✅ ALL PASSED' if failed==0 else '❌ SOME FAILED'} — "
                  f"{passed}/{total} passed, {failed} failed[/{color}]\n")

    sys.exit(0 if failed == 0 else 1)


if __name__ == "__main__":
    asyncio.run(main())
