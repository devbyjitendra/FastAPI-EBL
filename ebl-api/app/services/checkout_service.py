import json
import secrets
from datetime import datetime, timezone
from typing import Any

from app.db import Database
from app.errors import AppError, NotFoundError
from app.services.events import on_order_paid
from app.utils.phone import normalize_phone


async def upsert_customer_non_null(
    db: Database,
    wa_id: str,
    fields: dict[str, Any],
) -> None:
    """Insert or update crm.customers without ever overwriting existing fields with NULL."""
    norm_wa = normalize_phone(wa_id) or wa_id
    now = datetime.now(timezone.utc)
    await db.execute(
        """
        INSERT INTO crm.customers (
            wa_id, name, email, city, emirate, address, area, country,
            device_os, source, first_seen, last_seen
        )
        VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $11)
        ON CONFLICT (wa_id) DO UPDATE SET
            name = COALESCE(NULLIF(EXCLUDED.name, ''), crm.customers.name),
            email = COALESCE(NULLIF(EXCLUDED.email, ''), crm.customers.email),
            city = COALESCE(NULLIF(EXCLUDED.city, ''), crm.customers.city),
            emirate = COALESCE(NULLIF(EXCLUDED.emirate, ''), crm.customers.emirate),
            address = COALESCE(NULLIF(EXCLUDED.address, ''), crm.customers.address),
            area = COALESCE(NULLIF(EXCLUDED.area, ''), crm.customers.area),
            country = COALESCE(NULLIF(EXCLUDED.country, ''), crm.customers.country),
            device_os = COALESCE(NULLIF(EXCLUDED.device_os, ''), crm.customers.device_os),
            source = COALESCE(NULLIF(EXCLUDED.source, ''), crm.customers.source),
            last_seen = EXCLUDED.last_seen
        """,
        norm_wa,
        fields.get("name"),
        fields.get("email"),
        fields.get("city"),
        fields.get("emirate") or fields.get("city"),
        fields.get("address"),
        fields.get("area"),
        fields.get("country"),
        fields.get("device_os"),
        fields.get("source"),
        now,
    )


async def record_lead_event(
    db: Database,
    wa_id: str,
    event_type: str,
    points: int,
    *,
    value_aed: float | None = None,
    detail: str | None = None,
    force_stage: str | None = None,
) -> tuple[int, str]:
    """Ensure customer exists, insert crm.events row, and update lead_score/stage."""
    norm_wa = normalize_phone(wa_id) or wa_id
    now = datetime.now(timezone.utc)
    await db.execute(
        """
        INSERT INTO crm.customers (wa_id, first_seen, last_seen)
        VALUES ($1, $2, $2)
        ON CONFLICT (wa_id) DO UPDATE SET last_seen = $2
        """,
        norm_wa,
        now,
    )
    await db.execute(
        """
        INSERT INTO crm.events (wa_id, event_type, value_aed, detail, channel, created_at)
        VALUES ($1, $2, $3, $4, 'whatsapp', $5)
        """,
        norm_wa,
        event_type,
        value_aed,
        detail,
        now,
    )

    warm_row = await db.fetch_one(
        "SELECT value FROM config.settings WHERE setting_key = 'lead_score_warm'"
    )
    hot_row = await db.fetch_one(
        "SELECT value FROM config.settings WHERE setting_key = 'lead_score_hot'"
    )
    warm_th = int(float(warm_row["value"])) if warm_row and warm_row.get("value") else 30
    hot_th = int(float(hot_row["value"])) if hot_row and hot_row.get("value") else 60

    cust = await db.fetch_one(
        "SELECT lead_score, stage FROM crm.customers WHERE wa_id = $1",
        norm_wa,
    )
    new_score = int((cust or {}).get("lead_score") or 0) + points
    current_stage = (cust or {}).get("stage") or "visitor"

    if force_stage:
        new_stage = force_stage
    elif current_stage == "won":
        new_stage = "won"
    elif new_score >= hot_th:
        new_stage = "hot"
    elif new_score >= warm_th:
        new_stage = "warm"
    else:
        new_stage = current_stage or "visitor"

    await db.execute(
        "UPDATE crm.customers SET lead_score = $2, stage = $3, last_seen = $4 WHERE wa_id = $1",
        norm_wa,
        new_score,
        new_stage,
        now,
    )
    return new_score, new_stage


async def finalize_checkout_order(
    db: Database,
    *,
    token: str,
    payment_method: str,
) -> str:
    """Create commerce.orders + order_items, mark session used & cart converted, fire CRM + hook."""
    link = await db.fetch_one(
        """
        SELECT link_id, cart_id, wa_id, token, customer_json, quote_json,
               expires_at, used_at, order_id
        FROM commerce.cart_links
        WHERE token = $1
        """,
        token,
    )
    if not link:
        raise NotFoundError("Checkout session not found.")

    # Idempotent return if already finalized
    if link.get("used_at") is not None and link.get("order_id"):
        return str(link["order_id"])

    now = datetime.now(timezone.utc)
    expires_at = link.get("expires_at")
    if expires_at is not None:
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        if now > expires_at:
            raise AppError("SESSION_EXPIRED", "Checkout link has expired.", status_code=410)

    customer = link.get("customer_json") or {}
    if isinstance(customer, str):
        customer = json.loads(customer)
    quote = link.get("quote_json") or {}
    if isinstance(quote, str):
        quote = json.loads(quote)

    items = quote.get("items") or []
    if not items:
        raise AppError("EMPTY_ORDER", "No purchasable items in checkout session.", status_code=400)

    order_id = f"EBL-{now.strftime('%Y%m%d')}-{secrets.token_hex(3).upper()}"
    wa_id = str(link["wa_id"])
    phone = normalize_phone(customer.get("phone")) or normalize_phone(wa_id)
    subtotal = float(quote.get("subtotal") or 0.0)
    vat_aed = float(quote.get("vat_amount") or 0.0)
    shipping_aed = float(quote.get("delivery_fee") or 0.0)
    total_aed = float(quote.get("total") or 0.0)

    await db.execute(
        """
        INSERT INTO commerce.orders (
            order_id, wa_id, phone, customer_name, email, customer_json,
            order_source, channel, status, payment_status,
            subtotal_aed, vat_aed, shipping_aed, total_aed,
            payment_method, cart_token, created_at, paid_at
        )
        VALUES (
            $1, $2, $3, $4, $5, $6::jsonb,
            'demo_checkout', 'whatsapp', 'confirmed', 'paid',
            $7, $8, $9, $10,
            $11, $12, $13, $13
        )
        """,
        order_id,
        wa_id,
        phone,
        customer.get("name"),
        customer.get("email"),
        json.dumps(customer),
        subtotal,
        vat_aed,
        shipping_aed,
        total_aed,
        payment_method,
        token,
        now,
    )

    for it in items:
        await db.execute(
            """
            INSERT INTO commerce.order_items (
                order_id, variation_id, style_code, name, size, colour,
                qty, unit_price_aed, line_total_aed
            )
            VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9)
            """,
            order_id,
            int(it["variation_id"]),
            it.get("style_code"),
            it.get("name"),
            it.get("size"),
            it.get("colour"),
            int(it["qty"]),
            float(it["unit_price"]),
            float(it["line_total"]),
        )

    await db.execute(
        """
        UPDATE commerce.cart_links
        SET used_at = $2, order_id = $3
        WHERE token = $1
        """,
        token,
        now,
        order_id,
    )

    if link.get("cart_id"):
        await db.execute(
            """
            UPDATE commerce.carts
            SET status = 'converted', converted_order_id = $2, updated_at = $3
            WHERE cart_id = $1
            """,
            link["cart_id"],
            order_id,
            now,
        )

    await record_lead_event(
        db,
        wa_id=wa_id,
        event_type="purchase",
        points=10,
        value_aed=total_aed,
        detail=f"Order {order_id}",
        force_stage="won",
    )
    await db.execute(
        """
        UPDATE crm.customers
        SET orders_count = COALESCE(orders_count, 0) + 1,
            lifetime_value_aed = COALESCE(lifetime_value_aed, 0) + $2,
            last_purchase_at = $3
        WHERE wa_id = $1
        """,
        normalize_phone(wa_id) or wa_id,
        total_aed,
        now,
    )

    await on_order_paid(order_id)
    return order_id
