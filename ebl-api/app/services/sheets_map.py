"""Configurable Google Sheets tab names and column mappings."""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class SheetTabSpec:
    tab_name: str
    columns: dict[str, str] = field(default_factory=dict)

    def col(self, canonical: str) -> str:
        return self.columns.get(canonical, canonical)

    @property
    def headers(self) -> list[str]:
        return list(self.columns.values())


SHEETS_MAP: dict[str, SheetTabSpec] = {
    "inventory": SheetTabSpec(
        tab_name="inventory",
        columns={
            "variation_id": "variation_id",
            "store_id": "store_id",
            "qty_available": "qty_available",
            "updated_at": "updated_at",
        },
    ),
    "orders": SheetTabSpec(
        tab_name="orders",
        columns={
            "order_id": "order_id",
            "phone": "phone",
            "email": "email",
            "customer_name": "customer_name",
            "status": "status",
            "payment_status": "payment_status",
            "payment_method": "payment_method",
            "subtotal_aed": "subtotal_aed",
            "vat_aed": "vat_aed",
            "shipping_aed": "shipping_aed",
            "total_aed": "total_aed",
            "address": "address",
            "area": "area",
            "city": "city",
            "country": "country",
            "created_at": "created_at",
            "paid_at": "paid_at",
            "shipped_at": "shipped_at",
            "delivered_at": "delivered_at",
            "invoice_url": "invoice_url",
        },
    ),
    "order_items": SheetTabSpec(
        tab_name="order_items",
        columns={
            "order_id": "order_id",
            "variation_id": "variation_id",
            "style_code": "style_code",
            "name": "name",
            "size": "size",
            "colour": "colour",
            "qty": "qty",
            "unit_price_aed": "unit_price_aed",
            "line_total_aed": "line_total_aed",
        },
    ),
    "shipments": SheetTabSpec(
        tab_name="shipments",
        columns={
            "order_id": "order_id",
            "courier": "courier",
            "awb_number": "awb_number",
            "tracking_url": "tracking_url",
            "last_event": "last_event",
            "last_event_at": "last_event_at",
            "eta": "eta",
        },
    ),
    "returns": SheetTabSpec(
        tab_name="returns",
        columns={
            "return_id": "return_id",
            "order_id": "order_id",
            "status": "status",
            "reason": "reason",
            "received_at": "received_at",
            "inspection_result": "inspection_result",
        },
    ),
    "refunds": SheetTabSpec(
        tab_name="refunds",
        columns={
            "refund_id": "refund_id",
            "order_id": "order_id",
            "amount_aed": "amount_aed",
            "status": "status",
            "processed_at": "processed_at",
            "reference": "reference",
        },
    ),
    "shipping_rates": SheetTabSpec(
        tab_name="shipping_rates",
        columns={
            "destination_type": "destination_type",
            "city_or_country": "city_or_country",
            "delivery_fee_aed": "delivery_fee_aed",
            "eta_min_days": "eta_min_days",
            "eta_max_days": "eta_max_days",
            "courier": "courier",
        },
    ),
    "promotions": SheetTabSpec(
        tab_name="promotions",
        columns={
            "promo_id": "promo_id",
            "title": "title",
            "description": "description",
            "discount_type": "discount_type",
            "discount_value": "discount_value",
            "start_date": "start_date",
            "end_date": "end_date",
            "eligible_style_codes": "eligible_style_codes",
            "url": "url",
            "status": "status",
        },
    ),
    "coupons": SheetTabSpec(
        tab_name="coupons",
        columns={
            "coupon_code": "coupon_code",
            "description": "description",
            "discount_type": "discount_type",
            "discount_value": "discount_value",
            "min_spend_aed": "min_spend_aed",
            "expiry_date": "expiry_date",
            "eligible_style_codes": "eligible_style_codes",
            "usage_limit_reached": "usage_limit_reached",
            "is_public": "is_public",
        },
    ),
    "restock": SheetTabSpec(
        tab_name="restock",
        columns={
            "variation_id": "variation_id",
            "expected_restock_date": "expected_restock_date",
            "confidence": "confidence",
        },
    ),
    "store_hours": SheetTabSpec(
        tab_name="store_hours",
        columns={
            "store_id": "store_id",
            "date": "date",
            "open_time": "open_time",
            "close_time": "close_time",
            "is_open": "is_open",
            "special_note": "special_note",
        },
    ),
    "appointment_slots": SheetTabSpec(
        tab_name="appointment_slots",
        columns={
            "store_id": "store_id",
            "date": "date",
            "slot_start": "slot_start",
            "slot_end": "slot_end",
            "available": "available",
        },
    ),
    "contact_channels": SheetTabSpec(
        tab_name="contact_channels",
        columns={
            "key": "key",
            "value": "value",
        },
    ),
    "payment_methods": SheetTabSpec(
        tab_name="payment_methods",
        columns={
            "channel": "channel",
            "method": "method",
            "active": "active",
        },
    ),
}
