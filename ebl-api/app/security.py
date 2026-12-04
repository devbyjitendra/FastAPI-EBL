import secrets

from fastapi import Depends, Header, Query

from app.config import Settings, get_settings
from app.errors import UnauthorizedError


async def require_api_key(
    x_api_key: str | None = Header(default=None, alias="x-api-key"),
    settings: Settings = Depends(get_settings),
) -> str:
    """Validate x-api-key header against configured API_KEY."""
    if not x_api_key or not secrets.compare_digest(x_api_key, settings.API_KEY):
        raise UnauthorizedError("Invalid or missing API key.")
    return x_api_key


async def verify_feed_key(
    key: str | None = Query(default=None),
    x_api_key: str | None = Header(default=None, alias="x-api-key"),
    settings: Settings = Depends(get_settings),
) -> str:
    """Validate API key via ?key= query param or x-api-key header for catalog feed."""
    candidate = key or x_api_key
    if not candidate or not secrets.compare_digest(candidate, settings.API_KEY):
        raise UnauthorizedError("Invalid or missing feed key.")
    return candidate
