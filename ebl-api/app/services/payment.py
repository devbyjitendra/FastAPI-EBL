import asyncio
from typing import Any, Protocol

from app.config import Settings
from app.errors import AppError


class PaymentAdapter(Protocol):
    """Payment backend adapter protocol."""

    mode: str

    async def create_payment_intent(
        self,
        *,
        token: str,
        amount_aed: float,
        currency: str,
        items: list[dict[str, Any]],
        customer_email: str | None,
        success_url: str,
        cancel_url: str,
    ) -> dict[str, Any]: ...


class DemoPayment:
    """Immediate demo payment confirmation."""

    mode = "demo"

    async def create_payment_intent(
        self,
        *,
        token: str,
        amount_aed: float,
        currency: str,
        items: list[dict[str, Any]],
        customer_email: str | None,
        success_url: str,
        cancel_url: str,
    ) -> dict[str, Any]:
        return {
            "mode": "demo",
            "paid_immediately": True,
            "redirect_url": success_url,
            "payment_method": "demo_card",
        }


class StripeTestPayment:
    """Stripe Checkout Session in test mode."""

    mode = "stripe_test"

    def __init__(self, secret_key: str) -> None:
        self._secret_key = secret_key

    async def create_payment_intent(
        self,
        *,
        token: str,
        amount_aed: float,
        currency: str,
        items: list[dict[str, Any]],
        customer_email: str | None,
        success_url: str,
        cancel_url: str,
    ) -> dict[str, Any]:
        if not self._secret_key:
            raise AppError(
                code="STRIPE_NOT_CONFIGURED",
                message="STRIPE_SECRET_KEY is not configured.",
                status_code=500,
            )
        import stripe

        stripe.api_key = self._secret_key
        total_fils = max(1, int(round(amount_aed * 100)))
        line_items = [
            {
                "price_data": {
                    "currency": currency.lower(),
                    "product_data": {
                        "name": f"EBL Order ({len(items)} item{'s' if len(items) != 1 else ''})",
                    },
                    "unit_amount": total_fils,
                },
                "quantity": 1,
            }
        ]
        params: dict[str, Any] = {
            "mode": "payment",
            "line_items": line_items,
            "success_url": success_url,
            "cancel_url": cancel_url,
            "metadata": {"token": token},
        }
        if customer_email:
            params["customer_email"] = customer_email

        session = await asyncio.wait_for(
            asyncio.to_thread(stripe.checkout.Session.create, **params),
            timeout=5.0,
        )
        return {
            "mode": "stripe_test",
            "paid_immediately": False,
            "redirect_url": session.url,
            "stripe_session_id": session.id,
            "payment_method": "stripe_test",
        }


def get_payment_adapter(settings: Settings) -> PaymentAdapter:
    """Instantiate the configured payment adapter."""
    if settings.PAYMENT_MODE == "stripe_test":
        return StripeTestPayment(settings.STRIPE_SECRET_KEY)
    return DemoPayment()
