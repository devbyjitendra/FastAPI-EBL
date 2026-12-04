import json
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, Depends, Query

from app.db import Database, get_db
from app.errors import ConflictError, NotFoundError
from app.schemas.orders import (
    OrderCancelRequest,
    OrderChangeRequest,
    OrderRequestResponse,
    OrdersListResponse,
    OrderSummaryOut,
    ReturnCreateRequest,
    ReturnCreateResponse,
)
from app.security import require_api_key
from app.services.store import StoreAdapter, get_store
from app.utils.phone import normalize_phone

router = APIRouter(
    prefix="/api/v1",
    tags=["Orders & After-Sales"],
    dependencies=[Depends(require_api_key)],
)


def _parse_dt(val: Any) -> datetime | None:
    if isinstance(val, datetime):
        return val if val.tzinfo else val.replace(tzinfo=timezone.utc)
    s = str(val or "").strip()
    if not s:
        return None
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


@router.get("/orders", response_model=OrdersListResponse, summary="List customer orders")
async def list_orders(
    verified_phone: str = Query(...),
    limit: int = Query(default=10, ge=1, le=50),
    store: StoreAdapter = Depends(get_store),
) -> OrdersListResponse:
    rows = await store.list_orders(verified_phone=verified_phone, limit=limit)
    return OrdersListResponse(orders=[OrderSummaryOut(**r) for r in rows])


@router.get("/orders/{order_id}", summary="Get order details")
async def get_order_detail(
    order_id: str,
    verified_phone: str = Query(...),
    store: StoreAdapter = Depends(get_store),
) -> dict[str, Any]:
    order = await store.get_order(order_id=order_id, verified_phone=verified_phone)
    if not order:
        raise NotFoundError("Order not found.")
    return order


@router.get("/orders/{order_id}/tracking", summary="Get shipment tracking")
async def get_order_tracking(
    order_id: str,
    verified_phone: str = Query(...),
    store: StoreAdapter = Depends(get_store),
) -> dict[str, Any]:
    tracking = await store.get_tracking(order_id=order_id, verified_phone=verified_phone)
    if not tracking:
        raise NotFoundError("Order not found.")
    return tracking


@router.get("/orders/{order_id}/invoice", summary="Get order invoice URL / summary")
async def get_order_invoice(
    order_id: str,
    verified_phone: str = Query(...),
    store: StoreAdapter = Depends(get_store),
) -> dict[str, Any]:
    order = await store.get_order(order_id=order_id, verified_phone=verified_phone)
    if not order:
        raise NotFoundError("Order not found.")
    return {
        "order_id": order_id,
        "invoice_url": order.get("invoice_url"),
        "subtotal_aed": order.get("subtotal_aed"),
        "vat_aed": order.get("vat_aed"),
        "shipping_aed": order.get("shipping_aed"),
        "total_aed": order.get("total_aed"),
        "currency": "AED",
    }


@router.post(
    "/orders/{order_id}/cancel",
    response_model=OrderRequestResponse,
    summary="Request order cancellation (<24h and not shipped)",
)
async def cancel_order(
    order_id: str,
    body: OrderCancelRequest,
    db: Database = Depends(get_db),
    store: StoreAdapter = Depends(get_store),
) -> OrderRequestResponse:
    order = await store.get_order(order_id=order_id, verified_phone=body.verified_phone)
    if not order:
        raise NotFoundError("Order not found.")

    status_val = str(order.get("status") or "").lower()
    if order.get("shipped_at") or status_val in {"shipped", "delivered", "cancelled"}:
        raise ConflictError("Order can no longer be cancelled because it has been shipped or closed.")

    created_dt = _parse_dt(order.get("created_at"))
    if created_dt and (datetime.now(timezone.utc) - created_dt) > timedelta(hours=24):
        raise ConflictError("Cancellation window (24 hours) has expired.")

    req_id = uuid.uuid4()
    now = datetime.now(timezone.utc)
    norm_phone = normalize_phone(body.verified_phone)
    await db.execute(
        """
        INSERT INTO commerce.order_requests (
            request_id, wa_id, order_id, request_type, payload_json, status, created_at
        )
        VALUES ($1, $2, $3, 'cancel', $4::jsonb, 'approved', $5)
        """,
        req_id,
        order.get("wa_id") or norm_phone,
        order_id,
        json.dumps({"reason": body.reason}),
        now,
    )
    if order.get("order_source") == "demo_checkout":
        await db.execute(
            "UPDATE commerce.orders SET status = 'cancelled' WHERE order_id = $1",
            order_id,
        )

    return OrderRequestResponse(
        request_id=str(req_id),
        order_id=order_id,
        request_type="cancel",
        status="approved",
    )


@router.post(
    "/orders/{order_id}/change-requests",
    response_model=OrderRequestResponse,
    summary="Submit order change request (not shipped)",
)
async def create_order_change_request(
    order_id: str,
    body: OrderChangeRequest,
    db: Database = Depends(get_db),
    store: StoreAdapter = Depends(get_store),
) -> OrderRequestResponse:
    order = await store.get_order(order_id=order_id, verified_phone=body.verified_phone)
    if not order:
        raise NotFoundError("Order not found.")

    status_val = str(order.get("status") or "").lower()
    if order.get("shipped_at") or status_val in {"shipped", "delivered", "cancelled"}:
        raise ConflictError("Order cannot be modified after dispatch.")

    req_id = uuid.uuid4()
    now = datetime.now(timezone.utc)
    norm_phone = normalize_phone(body.verified_phone)
    await db.execute(
        """
        INSERT INTO commerce.order_requests (
            request_id, wa_id, order_id, request_type, payload_json, status, created_at
        )
        VALUES ($1, $2, $3, 'change', $4::jsonb, 'pending', $5)
        """,
        req_id,
        order.get("wa_id") or norm_phone,
        order_id,
        json.dumps({"change_type": body.change_type, "new_details": body.new_details}),
        now,
    )
    return OrderRequestResponse(
        request_id=str(req_id),
        order_id=order_id,
        request_type="change",
        status="pending",
    )


@router.post(
    "/returns",
    response_model=ReturnCreateResponse,
    summary="Submit a return request",
)
async def create_return(
    body: ReturnCreateRequest,
    db: Database = Depends(get_db),
    store: StoreAdapter = Depends(get_store),
) -> ReturnCreateResponse:
    order = await store.get_order(order_id=body.order_id, verified_phone=body.verified_phone)
    if not order:
        raise NotFoundError("Order not found.")

    delivered_dt = _parse_dt(order.get("delivered_at"))
    if not delivered_dt:
        raise ConflictError("Returns can only be requested after delivery.")

    # Check return_eligible and return_window_days for items in the order
    order_items = order.get("items") or []
    style_codes = {str(it.get("style_code") or "") for it in order_items if it.get("style_code")}
    window_days = 14
    if style_codes:
        prods = await db.fetch_all(
            """
            SELECT style_code, return_eligible, return_window_days
            FROM catalog.products
            WHERE style_code = ANY($1::text[])
            """,
            list(style_codes),
        )
        for p in prods:
            if str(p.get("return_eligible") or "").strip().lower() not in {"yes", "true", "t", "1"}:
                raise ConflictError(f"Product {p['style_code']} is not eligible for return.")
            if p.get("return_window_days") is not None:
                window_days = min(window_days, int(p["return_window_days"]))

    if (datetime.now(timezone.utc) - delivered_dt) > timedelta(days=window_days):
        raise ConflictError(f"Return window ({window_days} days from delivery) has expired.")

    return_id = uuid.uuid4()
    now = datetime.now(timezone.utc)
    norm_phone = normalize_phone(body.verified_phone)
    await db.execute(
        """
        INSERT INTO commerce.returns_requests (
            return_id, wa_id, order_id, items_json, reason, photos_json, status, created_at
        )
        VALUES ($1, $2, $3, $4::jsonb, $5, $6::jsonb, 'requested', $7)
        """,
        return_id,
        order.get("wa_id") or norm_phone,
        body.order_id,
        json.dumps(body.items),
        body.reason,
        json.dumps(body.photos or []),
        now,
    )
    return ReturnCreateResponse(
        return_id=str(return_id),
        order_id=body.order_id,
        status="requested",
    )


@router.get("/returns", summary="Get returns for an order")
async def get_returns(
    order_id: str = Query(...),
    verified_phone: str = Query(...),
    store: StoreAdapter = Depends(get_store),
) -> dict[str, Any]:
    rows = await store.get_returns(order_id=order_id, verified_phone=verified_phone)
    return {"order_id": order_id, "returns": rows}


@router.get("/refunds", summary="Get refunds for an order")
async def get_refunds(
    order_id: str = Query(...),
    verified_phone: str = Query(...),
    store: StoreAdapter = Depends(get_store),
) -> dict[str, Any]:
    rows = await store.get_refunds(order_id=order_id, verified_phone=verified_phone)
    return {"order_id": order_id, "refunds": rows}


@router.get("/payments", summary="Get payment summary for an order")
async def get_payments(
    order_id: str = Query(...),
    verified_phone: str = Query(...),
    store: StoreAdapter = Depends(get_store),
) -> dict[str, Any]:
    order = await store.get_order(order_id=order_id, verified_phone=verified_phone)
    if not order:
        raise NotFoundError("Order not found.")
    return {
        "order_id": order_id,
        "payment_status": order.get("payment_status"),
        "payment_method": order.get("payment_method"),
        "total_aed": order.get("total_aed"),
        "paid_at": order.get("paid_at"),
    }


@router.get("/store-credit", summary="Get customer store credit")
async def get_store_credit(
    verified_phone: str = Query(...),
) -> dict[str, Any]:
    raise NotImplementedError("Store credit is not available yet.")
