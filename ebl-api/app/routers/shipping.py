from fastapi import APIRouter, Depends, Query

from app.schemas.pricing import (
    ShippingCountriesResponse,
    ShippingCountryOut,
    ShippingEstimateResponse,
)
from app.security import require_api_key
from app.services.store import StoreAdapter, get_store

router = APIRouter(
    prefix="/api/v1/shipping",
    tags=["Shipping"],
    dependencies=[Depends(require_api_key)],
)


@router.get("/estimate", response_model=ShippingEstimateResponse, summary="Estimate shipping fee and ETA")
async def estimate_shipping(
    city: str | None = None,
    country: str | None = None,
    variation_ids: str | None = Query(default=None, description="Comma-separated variation_ids"),
    qty: int = Query(default=1, ge=1),
    store: StoreAdapter = Depends(get_store),
) -> ShippingEstimateResponse:
    vids = (
        [int(v.strip()) for v in variation_ids.split(",") if v.strip()]
        if variation_ids
        else None
    )
    quote = await store.get_shipping_quote(
        city=city,
        country=country,
        variation_ids=vids,
        qty=qty,
    )
    return ShippingEstimateResponse(
        destination=quote["destination"],
        delivery_fee=quote["delivery_fee"],
        currency=quote["currency"],
        eta_min_days=quote["eta_min_days"],
        eta_max_days=quote["eta_max_days"],
        estimated_delivery_date=quote["estimated_delivery_date"],
        courier=quote["courier"],
    )


@router.get(
    "/countries",
    response_model=ShippingCountriesResponse,
    summary="List supported UAE & international shipping destinations",
)
async def list_shipping_countries(
    store: StoreAdapter = Depends(get_store),
) -> ShippingCountriesResponse:
    rows = await store.get_shipping_countries()
    return ShippingCountriesResponse(destinations=[ShippingCountryOut(**r) for r in rows])
