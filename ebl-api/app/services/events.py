import logging

logger = logging.getLogger("ebl.events")


async def on_order_paid(order_id: str) -> None:
    """Integration hook called after an order is paid.

    TODO: Wire WhatsApp order-confirmation template dispatch (Meta Cloud API / n8n).
    Currently logs the event for downstream consumers.
    """
    logger.info("Integration hook on_order_paid triggered", extra={"order_id": order_id})
