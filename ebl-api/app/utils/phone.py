import re

_NON_DIGITS_RE = re.compile(r"\D+")


def normalize_phone(phone: str | None) -> str:
    """Normalize phone numbers to digits with country code.

    Rules:
    - Strip all non-digit characters (handling +971, spaces, hyphens, parentheses).
    - Leading '00971...' -> '971...'
    - Leading '00...' -> strip '00'
    - Leading '05...' (UAE local mobile) -> '9715...'
    - 9-digit UAE mobile starting with '5' -> '9715...'
    """
    if not phone:
        return ""
    digits = _NON_DIGITS_RE.sub("", phone.strip())
    if not digits:
        return ""
    if digits.startswith("00971"):
        return digits[2:]
    if digits.startswith("00"):
        digits = digits[2:]
    if digits.startswith("05") and len(digits) == 10:
        return "971" + digits[1:]
    if digits.startswith("5") and len(digits) == 9:
        return "971" + digits
    return digits


def mask_phone(phone: str | None) -> str:
    """Mask phone number in logs, keeping only the last 4 digits."""
    if not phone:
        return ""
    digits = _NON_DIGITS_RE.sub("", phone)
    if len(digits) <= 4:
        return "*" * len(digits)
    return f"{'*' * (len(digits) - 4)}{digits[-4:]}"
