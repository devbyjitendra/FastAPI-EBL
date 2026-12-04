import logging

from fastapi import APIRouter, Depends, Header, Request

from app.config import Settings, get_settings
from app.db import Database, get_db
from app.errors import AppError, ValidationAppError
from app.services.checkout_service import finalize_checkout_order

router = APIRouter(tags=["Webhooks"])
logger = logging.getLogger("ebl.webhooks")


@router.post("/webhooks/stripe", summary="Stripe Checkout webhook handler")
async def stripe_webhook(
    request: Request,
    stripe_signature: str | None = Header(default=None, alias="Stripe-Signature"),
    db: Database = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, str]:
    if not settings.STRIPE_WEBHOOK_SECRET:
        raise AppError(
            code="STRIPE_WEBHOOK_NOT_CONFIGURED",
            message="STRIPE_WEBHOOK_SECRET is not configured.",
            status_code=500,
        )
    if not stripe_signature:
        raise ValidationAppError("Missing Stripe-Signature header.", status_code=400)

    import stripe

    payload = await request.body()
    try:
        event = stripe.Webhook.construct_event(
            payload=payload,
            sig_header=stripe_signature,
            secret=settings.STRIPE_WEBHOOK_SECRET,
        )
    except Exception as exc:
        raise ValidationAppError(f"Invalid Stripe webhook signature: {exc}", status_code=400)

    if event.get("type") == "checkout.session.completed":
        session_obj = event["data"]["object"]
        token = (session_obj.get("metadata") or {}).get("token")
        if token:
            order_id = await finalize_checkout_order(
                db,
                token=token,
                payment_method="stripe_test",
            )
            logger.info("Stripe checkout completed", extra={"order_id": order_id})

    return {"status": "received"}
