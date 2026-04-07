"""
Orders routes — hỗ trợ bank transfer + COD, phân quyền cập nhật trạng thái rõ ràng
"""
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel
from typing import List, Optional, Literal


from middleware.auth import verify_token, require_role
from middleware import service_client as svc
from third_party import goong, firebase
from routes.delivery import _pick_nearest_shipper, _post_assign_tasks

router = APIRouter()


class OrderItem(BaseModel):
    menu_item_id: int
    quantity: int


class CreateOrderRequest(BaseModel):
    restaurant_id: int
    items: List[OrderItem]
    delivery_address: str
    recipient_name: Optional[str] = ""
    recipient_phone: Optional[str] = ""
    delivery_lat: Optional[float] = None
    delivery_lng: Optional[float] = None
    note: Optional[str] = ""
    payment_method: Literal["bank_transfer", "cod"] = "bank_transfer"


async def _notify_admin_new_order(order: dict, payment_method: str):
    try:
        payment_text = "COD" if payment_method == "cod" else "đã thanh toán"
        await firebase.push_notification(
            0, "NEW_ORDER",
            f"Đơn mới #{order['id']}",
            f"{order.get('total_amount', 0):,.0f}đ · {payment_text}",
        )
    except Exception as e:
        print(f"[WARN] firebase admin notify: {e}")


async def _save_notification(user_id: int, notif_type: str, title: str, body: str):
    try:
        await svc.post("notification", "/notifications", {
            "user_id": user_id,
            "type": notif_type,
            "title": title,
            "body": body,
        })
    except Exception as e:
        print(f"[WARN] notification: {e}")


async def _auto_assign_nearest_shipper(order: dict, background_tasks: Optional[BackgroundTasks] = None):
    if not order or order.get("shipper_id") or order.get("status") in {"CANCELLED", "DELIVERED"}:
        return order

    auto_pick = await _pick_nearest_shipper(order)
    shipper_id = int(auto_pick["best"]["shipper"]["id"])

    await svc.post("delivery", "/deliveries/assign", {
        "order_id": int(order["id"]),
        "shipper_id": shipper_id,
    })

    order = await svc.put("order", f"/orders/{order['id']}/assign-shipper", {"shipper_id": shipper_id})
    if background_tasks is not None:
        background_tasks.add_task(_post_assign_tasks, order, shipper_id)
    else:
        await _post_assign_tasks(order, shipper_id)
    return order


async def _try_auto_assign_nearest_shipper(order: dict, background_tasks: Optional[BackgroundTasks] = None):
    if not order or order.get("shipper_id") or order.get("status") not in {"CONFIRMED", "PREPARING", "READY"}:
        return order
    try:
        return await _auto_assign_nearest_shipper(order, background_tasks)
    except Exception as e:
        print(f"[WARN] auto assign visible order #{order.get('id')}: {e}")
        return order


async def _ensure_visible_orders_assigned(orders: List[dict]):
    updated_orders = []
    for order in orders:
        updated_orders.append(await _try_auto_assign_nearest_shipper(order))
    return updated_orders


def _sort_key_latest(order: dict):
    return order.get("updated_at") or order.get("created_at") or ""


async def _attach_payment_details(order: dict):
    if not order:
        return order
    try:
        payment = await svc.get("payment", f"/payments/{order['id']}")
        order["payment_method"] = payment.get("method")
        order["payment_status"] = payment.get("status")
        order["payment"] = payment
    except Exception as e:
        print(f"[WARN] attach payment for order #{order.get('id')}: {e}")
        order.setdefault("payment_method", None)
        order.setdefault("payment_status", None)
    return order


async def _attach_payment_details_many(orders: List[dict]):
    enriched = []
    for order in orders:
        enriched.append(await _attach_payment_details(order))
    return enriched


async def _merge_shipper_assigned_orders(shipper_id: int):
    orders = await svc.get("order", "/orders", params={"shipper_id": shipper_id})
    by_id = {int(o["id"]): o for o in orders}

    try:
        deliveries = await svc.get("delivery", "/deliveries", params={"shipper_id": shipper_id})
    except Exception as e:
        print(f"[WARN] delivery assigned lookup: {e}")
        deliveries = []

    for delivery in deliveries:
        order_id = delivery.get("order_id")
        if not order_id:
            continue
        if int(order_id) not in by_id:
            try:
                by_id[int(order_id)] = await svc.get("order", f"/orders/{order_id}")
            except Exception as e:
                print(f"[WARN] load order #{order_id} from delivery assignment: {e}")
                continue
        by_id[int(order_id)]["delivery_status"] = delivery.get("status")
        by_id[int(order_id)]["assigned_at"] = delivery.get("assigned_at")

    merged = list(by_id.values())
    merged.sort(key=_sort_key_latest, reverse=True)
    return merged


@router.get("/address/autocomplete")
async def address_autocomplete(q: str, payload: dict = Depends(verify_token)):
    return await goong.place_autocomplete(q)


@router.get("/stats/summary")
async def order_stats(payload: dict = Depends(require_role("admin"))):
    return await svc.get("order", "/orders/stats/summary")


@router.post("/", status_code=201)
async def create_order(
    body: CreateOrderRequest,
    background_tasks: BackgroundTasks,
    payload: dict = Depends(verify_token),
):
    customer_id = int(payload["sub"])
    customer_email = payload.get("email", "")
    customer_name = payload.get("name", "Khách hàng")
    customer_phone = payload.get("phone", "")
    payment_method = (body.payment_method or "bank_transfer").lower()

    recipient_name = (body.recipient_name or customer_name or "Khách hàng").strip()
    recipient_phone = (body.recipient_phone or customer_phone or "").strip()
    if not recipient_name:
        raise HTTPException(400, "Thiếu tên người nhận")
    if not recipient_phone:
        raise HTTPException(400, "Thiếu số điện thoại người nhận")

    lat, lng = body.delivery_lat, body.delivery_lng
    if lat is None or lng is None:
        coords = await goong.geocode(body.delivery_address)
        if coords:
            lat, lng = coords["lat"], coords["lng"]

    restaurant = await svc.get("restaurant", f"/restaurants/{body.restaurant_id}")
    distance_info = None
    if lat is not None and lng is not None and restaurant.get("lat") and restaurant.get("lng"):
        distance_info = await goong.calculate_distance(restaurant["lat"], restaurant["lng"], lat, lng)

    menu_items = await svc.get("restaurant", f"/restaurants/{body.restaurant_id}/menu")
    menu_map = {item["id"]: item for item in menu_items}
    enriched = []
    for req_item in body.items:
        menu_item = menu_map.get(req_item.menu_item_id)
        if not menu_item:
            raise HTTPException(400, f"Món #{req_item.menu_item_id} không tồn tại trong menu")
        if not menu_item.get("is_available", 1):
            raise HTTPException(400, f"Món '{menu_item['name']}' hiện không phục vụ")
        enriched.append({
            "menu_item_id": req_item.menu_item_id,
            "quantity": req_item.quantity,
            "name": menu_item["name"],
            "price": menu_item["price"],
        })

    order = await svc.post("order", "/orders", {
        "customer_id": customer_id,
        "restaurant_id": body.restaurant_id,
        "items": enriched,
        "delivery_address": body.delivery_address,
        "recipient_name": recipient_name,
        "recipient_phone": recipient_phone,
        "delivery_lat": lat,
        "delivery_lng": lng,
        "note": body.note,
        "distance_km": distance_info["distance_km"] if distance_info else None,
        "duration_minutes": distance_info["duration_minutes"] if distance_info else None,
    })

    payment_status = "UNPAID" if payment_method == "cod" else "PENDING"
    payment = await svc.post("payment", "/payments", {
        "order_id": order["id"],
        "amount": order["total_amount"],
        "method": payment_method,
        "status": payment_status,
    })

    if payment_method == "cod":
        order = await svc.put("order", f"/orders/{order['id']}/status", {"status": "CONFIRMED"})
        if not order.get("shipper_id"):
            order = await _try_auto_assign_nearest_shipper(order, background_tasks)

    order["payment_method"] = payment.get("method")
    order["payment_status"] = payment.get("status")
    order["payment"] = payment

    background_tasks.add_task(_post_order_tasks, order, customer_email, customer_name, payment_method)

    return {
        "order": order,
        "payment": payment,
        "delivery_estimate": distance_info,
        "requires_payment": payment_method == "bank_transfer",
    }


async def _post_order_tasks(order: dict, customer_email: str, customer_name: str, payment_method: str):
    is_cod = payment_method == "cod"
    order_status = "CONFIRMED" if is_cod else "PENDING"

    try:
        await firebase.update_order_status(order["id"], order_status)
    except Exception as e:
        print(f"[WARN] firebase order status: {e}")

    if is_cod:
        await _notify_admin_new_order(order, payment_method)
        await _save_notification(
            0,
            "NEW_ORDER",
            f"Đơn mới #{order['id']}",
            "Khách chọn thanh toán khi nhận hàng. Admin có thể xử lý đơn.",
        )
        await _save_notification(
            order["customer_id"],
            "ORDER_CREATED_COD",
            f"Đơn #{order['id']} đã được tạo",
            "Bạn chọn thanh toán khi nhận hàng. Nhà hàng có thể bắt đầu xử lý đơn ngay.",
        )
        return




    await _save_notification(
        order["customer_id"],
        "ORDER_CREATED",
        f"Đơn #{order['id']} đã được tạo",
        "Vui lòng thanh toán để xác nhận đơn hàng.",
    )


@router.get("/")
async def list_orders(payload: dict = Depends(verify_token)):
    user_id = int(payload["sub"])
    role = payload.get("role")
    if role == "admin":
        orders = await svc.get("order", "/orders")
        # Admin chỉ nhận/nhìn thấy đơn khi đã sẵn sàng xử lý:
        # - COD: create_order đã chuyển sang CONFIRMED ngay
        # - Chuyển khoản: chỉ hiện sau khi webhook xác nhận và đổi sang CONFIRMED
        visible_orders = [o for o in orders if o.get("status") != "PENDING"]
        visible_orders = await _ensure_visible_orders_assigned(visible_orders)
        return await _attach_payment_details_many(visible_orders)
    if role == "shipper":
        orders = await _merge_shipper_assigned_orders(user_id)
        return await _attach_payment_details_many(orders)
    orders = await svc.get("order", "/orders", params={"customer_id": user_id})
    return await _attach_payment_details_many(orders)


@router.get("/my-assigned")
async def my_assigned_orders(payload: dict = Depends(require_role("shipper"))):
    orders = await _merge_shipper_assigned_orders(int(payload["sub"]))
    return await _attach_payment_details_many(orders)


@router.get("/{order_id}")
async def get_order(order_id: int, payload: dict = Depends(verify_token)):
    order = await svc.get("order", f"/orders/{order_id}")
    return await _attach_payment_details(order)


@router.put("/{order_id}/status")
async def update_order_status(
    order_id: int,
    body: dict,
    background_tasks: BackgroundTasks,
    payload: dict = Depends(verify_token),
):
    new_status = body.get("status", "").upper()
    role = payload.get("role")
    user_id = int(payload["sub"])
    order = await svc.get("order", f"/orders/{order_id}")

    if role == "admin":
        allowed = {"CONFIRMED", "PREPARING", "READY", "CANCELLED"}
        if new_status not in allowed:
            raise HTTPException(403, "Admin chỉ được cập nhật: CONFIRMED, PREPARING, READY, CANCELLED")
    elif role == "shipper":
        if order.get("shipper_id") != user_id:
            raise HTTPException(403, "Đơn này chưa được gán cho shipper hiện tại")
        allowed = {"DELIVERING", "DELIVERED"}
        if new_status not in allowed:
            raise HTTPException(403, "Shipper chỉ được cập nhật: DELIVERING, DELIVERED")
    else:
        raise HTTPException(403, "Bạn không có quyền cập nhật trạng thái đơn")

    result = await svc.put("order", f"/orders/{order_id}/status", {"status": new_status})

    if role == "admin" and new_status == "CONFIRMED" and not result.get("shipper_id"):
        result = await _try_auto_assign_nearest_shipper(result, background_tasks)

    shipper_id = user_id if role == "shipper" else result.get("shipper_id") or order.get("shipper_id")

    if shipper_id:
        try:
            delivery = await svc.get("delivery", f"/deliveries/{order_id}/track")
            current_delivery_status = delivery.get("status")
            if new_status == "DELIVERING":
                if current_delivery_status == "ASSIGNED":
                    await svc.put("delivery", f"/deliveries/{order_id}/status", {"status": "PICKING_UP"})
                    current_delivery_status = "PICKING_UP"
                if current_delivery_status == "PICKING_UP":
                    await svc.put("delivery", f"/deliveries/{order_id}/status", {"status": "DELIVERING"})
            elif new_status == "DELIVERED" and current_delivery_status != "DELIVERED":
                if current_delivery_status == "ASSIGNED":
                    await svc.put("delivery", f"/deliveries/{order_id}/status", {"status": "PICKING_UP"})
                    current_delivery_status = "PICKING_UP"
                if current_delivery_status == "PICKING_UP":
                    await svc.put("delivery", f"/deliveries/{order_id}/status", {"status": "DELIVERING"})
                    current_delivery_status = "DELIVERING"
                if current_delivery_status == "DELIVERING":
                    await svc.put("delivery", f"/deliveries/{order_id}/status", {"status": "DELIVERED"})
        except Exception as e:
            print(f"[WARN] sync delivery status for order #{order_id}: {e}")

    background_tasks.add_task(_post_status_tasks, order_id, new_status, shipper_id)
    return result


async def _post_status_tasks(order_id: int, new_status: str, shipper_id: Optional[int]):
    try:
        await firebase.update_order_status(order_id, new_status, shipper_id)
    except Exception as e:
        print(f"[WARN] firebase status update: {e}")

    if new_status == "DELIVERED":
        try:
            order = await svc.get("order", f"/orders/{order_id}")
            customer = await svc.get("user", f"/users/{order['customer_id']}")
            payment = await svc.get("payment", f"/payments/{order_id}")

            if payment.get("method") == "cod" and payment.get("status") != "PAID":
                await svc.put("payment", f"/payments/by-order/{order_id}", {
                    "status": "PAID",
                    "paid_amount": order.get("total_amount", 0),
                    "gateway": "COD",
                    "transaction_id": f"COD_{order_id}",
                })

            await firebase.push_notification(
                order["customer_id"], "ORDER_DELIVERED",
                f"Đơn #{order_id} đã giao thành công!",
                "Hãy để lại đánh giá nhé!",
            )
            await _save_notification(
                order["customer_id"],
                "ORDER_DELIVERED",
                f"Đơn #{order_id} đã giao thành công!",
                "Hãy để lại đánh giá nhé!",
            )


            if order.get("shipper_id"):
                await firebase.clear_shipper_location(order["shipper_id"])
        except Exception as e:
            print(f"[WARN] delivered tasks: {e}")
