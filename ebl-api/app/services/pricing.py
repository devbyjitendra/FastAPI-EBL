from typing import Any

from app.db import Database
from app.errors import NotFoundError
from app.services.store import StoreAdapter


async def compute_quote(
    *,
    db: Database,
    store: StoreAdapter,
    items: list[dict[str, Any]],
    city: str | None = None,
    country: str | None = "AE",
    coupon_code: str | None = None,
) -> dict[str, Any]:
    """Re-validate stock and live prices for a list of {variation_id, qty} items."""
    stock_map = await store.get_stock_map("ONLINE")
    validated_items: list[dict[str, Any]] = []
    removed_items: list[dict[str, Any]] = []
    subtotal = 0.0

    for raw in items:
        vid = int(raw["variation_id"])
        req_qty = max(1, int(raw.get("qty", 1)))

        var = await db.fetch_one(
            """
            SELECT pv.variation_id, pv.style_code, pv.size, pv.colour,
                   pv.home_image AS var_image, pv.sellable,
                   p.product_name, p.home_image AS prod_image, p.bot_ready
            FROM catalog.product_variants pv
            JOIN catalog.products p ON p.style_code = pv.style_code
            WHERE pv.variation_id = $1
            """,
            vid,
        )
        if (
            not var
            or str(var.get("sellable") or "").strip().lower() not in {"yes", "true", "t", "1"}
            or str(var.get("bot_ready") or "").strip().lower() not in {"yes", "true", "t", "1"}
        ):
            removed_items.append(
                {
                    "variation_id": vid,
                    "name": (var or {}).get("product_name") or raw.get("name"),
                    "reason": "Product is no longer available",
                }
            )
            continue

        avail = stock_map.get(vid, 0)
        if avail <= 0:
            removed_items.append(
                {
                    "variation_id": vid,
                    "name": var.get("product_name") or raw.get("name"),
                    "reason": "Out of stock",
                }
            )
            continue

        final_qty = min(req_qty, avail)
        price_info = await store.get_price(vid)
        unit_price = float(price_info["price"]) if price_info else 0.0
        line_total = round(unit_price * final_qty, 2)
        subtotal = round(subtotal + line_total, 2)

        validated_items.append(
            {
                "variation_id": vid,
                "style_code": var["style_code"],
                "name": var.get("product_name") or "",
                "size": var.get("size"),
                "colour": var.get("colour"),
                "qty": final_qty,
                "unit_price": round(unit_price, 2),
                "line_total": line_total,
                "image": var.get("var_image") or var.get("prod_image"),
                "in_stock": True,
            }
        )

    # Coupon calculation
    discount = 0.0
    if coupon_code and validated_items:
        coupons = await store.get_coupons(code=coupon_code)
        if coupons:
            cpn = coupons[0]
            if subtotal >= float(cpn.get("min_spend_aed") or 0):
                eligible_codes = [c.upper() for c in cpn.get("eligible_style_codes") or []]
                eligible_sub = sum(
                    it["line_total"]
                    for it in validated_items
                    if not eligible_codes
                    or "ALL" in eligible_codes
                    or it["style_code"].upper() in eligible_codes
                )
                if eligible_sub > 0:
                    if cpn["discount_type"] == "percent":
                        discount = round(eligible_sub * float(cpn["discount_value"]) / 100.0, 2)
                    elif cpn["discount_type"] == "amount":
                        discount = round(min(eligible_sub, float(cpn["discount_value"])), 2)

    # Shipping calculation
    delivery_fee = 0.0
    eta_min = 1
    eta_max = 3
    if validated_items:
        try:
            ship = await store.get_shipping_quote(city=city, country=country or "AE")
            delivery_fee = float(ship["delivery_fee"])
            eta_min = int(ship["eta_min_days"])
            eta_max = int(ship["eta_max_days"])
        except NotFoundError:
            delivery_fee = 0.0

    total = round(max(0.0, subtotal - discount + delivery_fee), 2)
    vat_amount = round(total * 5.0 / 105.0, 2)

    return {
        "items": validated_items,
        "subtotal": round(subtotal, 2),
        "discount": round(discount, 2),
        "delivery_fee": round(delivery_fee, 2),
        "vat_amount": vat_amount,
        "total": total,
        "currency": "AED",
        "eta_min_days": eta_min,
        "eta_max_days": eta_max,
        "removed_items": removed_items,
    }
