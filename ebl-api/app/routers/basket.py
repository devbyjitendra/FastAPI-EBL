import json
import secrets
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends

from app.db import Database, get_db
from app.errors import ConflictError, NotFoundError, ValidationAppError
from app.schemas.commerce import (
    BasketItemAdd,
    BasketItemOut,
    BasketItemUpdate,
    BasketResponse,
    QuoteRequest,
    QuoteResponse,
)
from app.security import require_api_key
from app.services.pricing import compute_quote
from app.services.store import StoreAdapter, get_store
from app.utils.phone import normalize_phone

router = APIRouter(
    prefix="/api/v1/commerce",
    tags=["Basket & Quote"],
    dependencies=[Depends(require_api_key)],
)


async def _get_or_create_open_cart(db: Database, wa_id: str) -> dict[str, Any]:
    norm_wa = normalize_phone(wa_id) or wa_id
    cart = await db.fetch_one(
        """
        SELECT cart_id, wa_id, items_json, subtotal_aed, shipping_aed, total_aed, status
        FROM commerce.carts
        WHERE wa_id = $1 AND status = 'open'
        ORDER BY updated_at DESC NULLS LAST
        LIMIT 1
        """,
        norm_wa,
    )
    if cart:
        items = cart.get("items_json") or []
        if isinstance(items, str):
            items = json.loads(items)
        cart["items_json"] = items
        return cart

    cart_id = f"CRT_{secrets.token_hex(8).upper()}"
    now = datetime.now(timezone.utc)
    await db.execute(
        """
        INSERT INTO commerce.carts (cart_id, wa_id, items_json, subtotal_aed, shipping_aed, total_aed, status, created_at, updated_at)
        VALUES ($1, $2, '[]'::jsonb, 0, 0, 0, 'open', $3, $3)
        """,
        cart_id,
        norm_wa,
        now,
    )
    return {
        "cart_id": cart_id,
        "wa_id": norm_wa,
        "items_json": [],
        "subtotal_aed": 0.0,
        "shipping_aed": 0.0,
        "total_aed": 0.0,
        "status": "open",
    }


async def _hydrate_basket(
    db: Database, store: StoreAdapter, cart: dict[str, Any]
) -> BasketResponse:
    raw_items: list[dict[str, Any]] = cart.get("items_json") or []
    stock_map = await store.get_stock_map("ONLINE")
    hydrated: list[BasketItemOut] = []
    subtotal = 0.0
    cart_count = 0

    for it in raw_items:
        vid = int(it["variation_id"])
        qty = int(it.get("qty", 1))
        var = await db.fetch_one(
            """
            SELECT pv.variation_id, pv.style_code, pv.size, pv.colour,
                   pv.home_image AS var_image, p.product_name, p.home_image AS prod_image
            FROM catalog.product_variants pv
            JOIN catalog.products p ON p.style_code = pv.style_code
            WHERE pv.variation_id = $1
            """,
            vid,
        )
        price_info = await store.get_price(vid)
        unit_price = float(price_info["price"]) if price_info else float(it.get("unit_price", 0))
        line_total = round(unit_price * qty, 2)
        in_stock = stock_map.get(vid, 0) >= qty
        subtotal = round(subtotal + line_total, 2)
        cart_count += qty
        hydrated.append(
            BasketItemOut(
                variation_id=vid,
                style_code=(var or {}).get("style_code") or it.get("style_code", ""),
                name=(var or {}).get("product_name") or it.get("name", ""),
                size=(var or {}).get("size") or it.get("size"),
                colour=(var or {}).get("colour") or it.get("colour"),
                qty=qty,
                unit_price=round(unit_price, 2),
                line_total=line_total,
                image=(var or {}).get("var_image") or (var or {}).get("prod_image") or it.get("image"),
                in_stock=in_stock,
            )
        )

    return BasketResponse(
        cart_id=cart["cart_id"],
        items=hydrated,
        cart_count=cart_count,
        subtotal=round(subtotal, 2),
    )


async def _save_cart_items(
    db: Database, cart_id: str, items: list[dict[str, Any]], subtotal: float
) -> None:
    await db.execute(
        """
        UPDATE commerce.carts
        SET items_json = $2::jsonb, subtotal_aed = $3, total_aed = $3, updated_at = $4
        WHERE cart_id = $1
        """,
        cart_id,
        json.dumps(items),
        round(subtotal, 2),
        datetime.now(timezone.utc),
    )


@router.get("/basket/{wa_id}", response_model=BasketResponse, summary="Get open basket")
async def get_basket(
    wa_id: str,
    db: Database = Depends(get_db),
    store: StoreAdapter = Depends(get_store),
) -> BasketResponse:
    cart = await _get_or_create_open_cart(db, wa_id)
    return await _hydrate_basket(db, store, cart)


@router.post("/basket/{wa_id}/items", response_model=BasketResponse, summary="Add item to basket")
async def add_basket_item(
    wa_id: str,
    body: BasketItemAdd,
    db: Database = Depends(get_db),
    store: StoreAdapter = Depends(get_store),
) -> BasketResponse:
    var = await db.fetch_one(
        """
        SELECT pv.variation_id, pv.style_code, pv.size, pv.colour, pv.sellable,
               p.product_name, p.bot_ready
        FROM catalog.product_variants pv
        JOIN catalog.products p ON p.style_code = pv.style_code
        WHERE pv.variation_id = $1
        """,
        body.variation_id,
    )
    if (
        not var
        or str(var.get("sellable") or "").strip().lower() not in {"yes", "true", "t", "1"}
        or str(var.get("bot_ready") or "").strip().lower() not in {"yes", "true", "t", "1"}
    ):
        raise NotFoundError(f"Sellable variant {body.variation_id} not found.")

    cart = await _get_or_create_open_cart(db, wa_id)
    items: list[dict[str, Any]] = list(cart.get("items_json") or [])

    existing_idx = next(
        (i for i, it in enumerate(items) if int(it["variation_id"]) == body.variation_id),
        None,
    )
    if existing_idx is None and len(items) >= 10:
        raise ValidationAppError("Basket cannot exceed 10 distinct item lines.")

    desired_qty = body.qty + (int(items[existing_idx]["qty"]) if existing_idx is not None else 0)
    stock = await store.get_stock(body.variation_id, channel="online")
    avail = int(stock.get("qty_available", 0))
    if avail <= 0 or desired_qty > avail:
        raise ConflictError(
            f"Insufficient stock for variant {body.variation_id} (available: {avail}).",
            code="OUT_OF_STOCK",
        )

    if existing_idx is not None:
        items[existing_idx]["qty"] = desired_qty
    else:
        items.append({"variation_id": body.variation_id, "qty": desired_qty})

    cart["items_json"] = items
    hydrated = await _hydrate_basket(db, store, cart)
    await _save_cart_items(db, cart["cart_id"], items, hydrated.subtotal)
    return hydrated


@router.patch(
    "/basket/{wa_id}/items/{variation_id}",
    response_model=BasketResponse,
    summary="Update item quantity (0 removes)",
)
async def update_basket_item(
    wa_id: str,
    variation_id: int,
    body: BasketItemUpdate,
    db: Database = Depends(get_db),
    store: StoreAdapter = Depends(get_store),
) -> BasketResponse:
    cart = await _get_or_create_open_cart(db, wa_id)
    items: list[dict[str, Any]] = list(cart.get("items_json") or [])
    idx = next(
        (i for i, it in enumerate(items) if int(it["variation_id"]) == variation_id),
        None,
    )
    if idx is None:
        raise NotFoundError(f"Variant {variation_id} not in basket.")

    if body.qty == 0:
        items.pop(idx)
    else:
        stock = await store.get_stock(variation_id, channel="online")
        avail = int(stock.get("qty_available", 0))
        if avail <= 0 or body.qty > avail:
            raise ConflictError(
                f"Insufficient stock for variant {variation_id} (available: {avail}).",
                code="OUT_OF_STOCK",
            )
        items[idx]["qty"] = body.qty

    cart["items_json"] = items
    hydrated = await _hydrate_basket(db, store, cart)
    await _save_cart_items(db, cart["cart_id"], items, hydrated.subtotal)
    return hydrated


@router.delete(
    "/basket/{wa_id}/items/{variation_id}",
    response_model=BasketResponse,
    summary="Remove item from basket",
)
async def remove_basket_item(
    wa_id: str,
    variation_id: int,
    db: Database = Depends(get_db),
    store: StoreAdapter = Depends(get_store),
) -> BasketResponse:
    cart = await _get_or_create_open_cart(db, wa_id)
    items = [it for it in (cart.get("items_json") or []) if int(it["variation_id"]) != variation_id]
    cart["items_json"] = items
    hydrated = await _hydrate_basket(db, store, cart)
    await _save_cart_items(db, cart["cart_id"], items, hydrated.subtotal)
    return hydrated


@router.delete("/basket/{wa_id}", response_model=BasketResponse, summary="Clear basket")
async def clear_basket(
    wa_id: str,
    db: Database = Depends(get_db),
) -> BasketResponse:
    cart = await _get_or_create_open_cart(db, wa_id)
    await _save_cart_items(db, cart["cart_id"], [], 0.0)
    return BasketResponse(cart_id=cart["cart_id"], items=[], cart_count=0, subtotal=0.0)


@router.post("/quote", response_model=QuoteResponse, summary="Compute live order quote")
async def quote_basket(
    body: QuoteRequest,
    db: Database = Depends(get_db),
    store: StoreAdapter = Depends(get_store),
) -> QuoteResponse:
    items_input: list[dict[str, Any]] = []
    if body.items:
        items_input = [it.model_dump() for it in body.items]
    elif body.wa_id:
        cart = await _get_or_create_open_cart(db, body.wa_id)
        items_input = list(cart.get("items_json") or [])
    else:
        raise ValidationAppError("Provide either 'wa_id' or 'items'.")

    quote = await compute_quote(
        db=db,
        store=store,
        items=items_input,
        city=body.city,
        country=body.country or "AE",
        coupon_code=body.coupon_code,
    )
    return QuoteResponse(**quote)
