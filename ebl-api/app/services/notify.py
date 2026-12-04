import logging

from app.utils.phone import mask_phone

logger = logging.getLogger("ebl.notify")


async def send_otp(wa_id: str, code: str) -> None:
    """Integration hook for sending OTP via WhatsApp authentication template.

    TODO: Wire Meta WhatsApp Cloud API / n8n OTP delivery.
    Currently logs the masked recipient without exposing the code in production logs.
    """
    logger.info(
        "Integration hook send_otp triggered",
        extra={"wa_id_masked": mask_phone(wa_id)},
    )
