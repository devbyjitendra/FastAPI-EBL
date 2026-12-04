from typing import Any, Protocol

from fastapi import Request


class StoreAdapter(Protocol):
    """Protocol defining all store backend operations (SheetsStore / WooStore)."""

    async def ping(self) -> bool: ...

    async def get_stock(
        self, variation_id: int, channel: str = "online"
    ) -> dict[str, Any]: ...

    async def get_stock_map(self, store_id: str = "ONLINE") -> dict[int, int]: ...

    async def get_store_inventory(
        self, variation_id: int | None = None, store_id: str | None = None
    ) -> list[dict[str, Any]]: ...

    async def get_restock(self, variation_id: int) -> dict[str, Any] | None: ...

    async def get_price(self, variation_id: int) -> dict[str, Any] | None: ...

    async def get_promotions(self, style_code: str | None = None) -> list[dict[str, Any]]: ...

    async def get_coupons(
        self, code: str | None = None, public_only: bool = False
    ) -> list[dict[str, Any]]: ...

    async def get_payment_methods(self, channel: str | None = None) -> list[dict[str, Any]]: ...

    async def get_shipping_quote(
        self,
        city: str | None = None,
        country: str | None = None,
        variation_ids: list[int] | None = None,
        qty: int = 1,
    ) -> dict[str, Any]: ...

    async def get_shipping_countries(self) -> list[dict[str, Any]]: ...

    async def create_checkout_session(
        self,
        wa_id: str,
        customer: dict[str, Any],
        coupon_code: str | None = None,
        gift_message: str | None = None,
        gift_wrap: bool = False,
        utm_source: str = "whatsapp",
        ref: str | None = None,
    ) -> dict[str, Any]: ...

    async def get_order(
        self, order_id: str, verified_phone: str
    ) -> dict[str, Any] | None: ...

    async def list_orders(
        self, verified_phone: str, limit: int = 10
    ) -> list[dict[str, Any]]: ...

    async def get_tracking(
        self, order_id: str, verified_phone: str
    ) -> dict[str, Any] | None: ...

    async def get_returns(
        self, order_id: str, verified_phone: str
    ) -> list[dict[str, Any]]: ...

    async def get_refunds(
        self, order_id: str, verified_phone: str
    ) -> list[dict[str, Any]]: ...

    async def get_store_hours(
        self, store_id: str, target_date: str | None = None
    ) -> list[dict[str, Any]]: ...

    async def get_appointment_slots(
        self, store_id: str, target_date: str | None = None
    ) -> list[dict[str, Any]]: ...

    async def get_contact_channels(self) -> dict[str, str]: ...


def get_store(request: Request) -> StoreAdapter:
    """FastAPI dependency returning the active StoreAdapter."""
    return request.app.state.store
