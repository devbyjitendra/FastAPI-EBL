from fastapi import APIRouter, Depends, Query

from app.errors import NotFoundError
from app.schemas.pricing import (
    CouponOut,
    CouponsResponse,
    PaymentMethodOut,
    PaymentMethodsResponse,
    PromotionOut,
    PromotionsResponse,
)
from app.security import require_api_key
from app.services.store import StoreAdapter, get_store

router = APIRouter(
    prefix="/api/v1/pricing",
    tags=["Pricing"],
    dependencies=[Depends(require_api_key)],
)


@router.get("/promotions", response_model=PromotionsResponse, summary="List active promotions")
async def list_promotions(
    style_code: str | None = None,
    store: StoreAdapter = Depends(get_store),
) -> PromotionsResponse:
    promos = await store.get_promotions(style_code=style_code)
    return PromotionsResponse(promotions=[PromotionOut(**p) for p in promos])


@router.get("/coupons/{code}", response_model=CouponOut, summary="Validate coupon code")
async def validate_coupon(
    code: str,
    subtotal: float | None = Query(default=None, ge=0),
    store: StoreAdapter = Depends(get_store),
) -> CouponOut:
    coupons = await store.get_coupons(code=code)
    if not coupons:
        raise NotFoundError(f"Coupon '{code}' is invalid or expired.")
    c = coupons[0]
    eligible = True
    preview = None
    if subtotal is not None:
        eligible = subtotal >= float(c.get("min_spend_aed") or 0)
        if eligible:
            if c["discount_type"] == "percent":
                preview = round(subtotal * float(c["discount_value"]) / 100.0, 2)
            elif c["discount_type"] == "amount":
                preview = round(min(subtotal, float(c["discount_value"])), 2)
        else:
            preview = 0.0
    return CouponOut(**c, eligible=eligible, discount_preview_aed=preview)


@router.get("/coupons", response_model=CouponsResponse, summary="List public coupons")
async def list_coupons(
    public: bool = Query(default=True),
    store: StoreAdapter = Depends(get_store),
) -> CouponsResponse:
    coupons = await store.get_coupons(public_only=public)
    return CouponsResponse(coupons=[CouponOut(**c) for c in coupons])


@router.get(
    "/payment-methods",
    response_model=PaymentMethodsResponse,
    summary="List active payment methods",
)
async def list_payment_methods(
    channel: str | None = Query(default=None, pattern="^(online|store)$"),
    store: StoreAdapter = Depends(get_store),
) -> PaymentMethodsResponse:
    methods = await store.get_payment_methods(channel=channel)
    return PaymentMethodsResponse(methods=[PaymentMethodOut(**m) for m in methods])
