import json
from typing import Any

from fastapi import APIRouter, Depends

from app.config import Settings, get_settings
from app.db import Database, get_db
from app.errors import NotFoundError
from app.schemas.commerce import (
    CheckoutSessionCreateRequest,
    CheckoutSessionCreateResponse,
    CheckoutSessionDetailResponse,
    CheckoutSummary,
)
from app.security import require_api_key
from app.services.checkout_service import upsert_customer_non_null
from app.services.store import StoreAdapter, get_store
from app.utils.phone import normalize_phone

router = APIRouter(
    prefix="/api/v1/commerce",
    tags=["Checkout Sessions"],
    dependencies=[Depends(require_api_key)],
)


@router.post(
    "/checkout-sessions",
    response_model=CheckoutSessionCreateResponse,
    summary="Create single-use checkout session link",
)
async def create_checkout_session(
    body: CheckoutSessionCreateRequest,
    db: Database = Depends(get_db),
    store: StoreAdapter = Depends(get_store),
    settings: Settings = Depends(get_settings),
) -> CheckoutSessionCreateResponse:
    norm_wa = normalize_phone(body.wa_id) or body.wa_id
    customer_dict = body.customer.model_dump()
    await upsert_customer_non_null(db, norm_wa, customer_dict)

    if settings.STORE_MODE == "woocommerce":
        # Future WordPress snippet integration: still persist session or delegate to WooStore
        result = await store.create_checkout_session(
            wa_id=norm_wa,
            customer=customer_dict,
            coupon_code=body.coupon_code,
            gift_message=body.gift_message,
            gift_wrap=body.gift_wrap,
            utm_source=body.utm_source,
            ref=body.ref,
        )
        result["checkout_url"] = f"https://ebl.ae/?ebl_cart={result['token']}"
    else:
        result = await store.create_checkout_session(
            wa_id=norm_wa,
            customer=customer_dict,
            coupon_code=body.coupon_code,
            gift_message=body.gift_message,
            gift_wrap=body.gift_wrap,
            utm_source=body.utm_source,
            ref=body.ref,
        )

    return CheckoutSessionCreateResponse(
        checkout_url=result["checkout_url"],
        token=result["token"],
        expires_at=result["expires_at"],
        summary=CheckoutSummary(**result["summary"]),
    )


@router.get(
    "/checkout-sessions/{token}",
    response_model=CheckoutSessionDetailResponse,
    summary="Read checkout session payload (for WordPress / internal use)",
)
async def get_checkout_session(
    token: str,
    db: Database = Depends(get_db),
) -> CheckoutSessionDetailResponse:
    row = await db.fetch_one(
        """
        SELECT token, wa_id, customer_json, quote_json, expires_at, used_at
        FROM commerce.cart_links
        WHERE token = $1
        """,
        token,
    )
    if not row:
        raise NotFoundError("Checkout session not found.")

    customer: dict[str, Any] = row.get("customer_json") or {}
    if isinstance(customer, str):
        customer = json.loads(customer)
    quote: dict[str, Any] = row.get("quote_json") or {}
    if isinstance(quote, str):
        quote = json.loads(quote)

    return CheckoutSessionDetailResponse(
        token=row["token"],
        wa_id=row["wa_id"],
        expires_at=row["expires_at"].isoformat() if row.get("expires_at") else "",
        used_at=row["used_at"].isoformat() if row.get("used_at") else None,
        items=quote.get("items") or [],
        customer=customer,
        quote=quote,
    )
