import secrets
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse

from app.config import Settings, get_settings
from app.db import Database, get_db
from app.errors import NotFoundError
from app.schemas.support_links import ShortLinkCreateRequest, ShortLinkCreateResponse
from app.security import require_api_key
from app.services.checkout_service import record_lead_event
from app.utils.phone import normalize_phone

api_router = APIRouter(
    prefix="/api/v1/links",
    tags=["Short Links"],
    dependencies=[Depends(require_api_key)],
)

public_router = APIRouter(tags=["Short Links"])


def _parse_ua(ua_raw: str | None) -> tuple[str, str]:
    ua = (ua_raw or "").lower()
    if "iphone" in ua or "ipad" in ua or "ios" in ua:
        os_name = "iOS"
    elif "android" in ua:
        os_name = "Android"
    elif "windows" in ua:
        os_name = "Windows"
    elif "mac" in ua:
        os_name = "macOS"
    else:
        os_name = "Other"

    if "ipad" in ua or "tablet" in ua:
        dev_type = "tablet"
    elif "mobile" in ua or "iphone" in ua or "android" in ua:
        dev_type = "mobile"
    else:
        dev_type = "desktop"
    return os_name, dev_type


@api_router.post("", response_model=ShortLinkCreateResponse, summary="Create a tracked short link")
async def create_short_link(
    body: ShortLinkCreateRequest,
    db: Database = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ShortLinkCreateResponse:
    code = secrets.token_urlsafe(6).replace("-", "").replace("_", "")[:8]
    norm_wa = normalize_phone(body.wa_id) if body.wa_id else None
    now = datetime.now(timezone.utc)
    await db.execute(
        """
        INSERT INTO commerce.short_links (code, long_url, ref, campaign, wa_id, created_at)
        VALUES ($1, $2, $3, $4, $5, $6)
        """,
        code,
        body.long_url,
        body.ref,
        body.campaign,
        norm_wa,
        now,
    )
    short_url = f"{settings.PUBLIC_URL.rstrip('/')}/c/{code}"
    return ShortLinkCreateResponse(short_url=short_url, code=code)


@public_router.get("/c/{code}", summary="Redirect short link and log click")
async def redirect_short_link(
    code: str,
    request: Request,
    db: Database = Depends(get_db),
) -> RedirectResponse:
    row = await db.fetch_one(
        "SELECT code, long_url, wa_id FROM commerce.short_links WHERE code = $1",
        code,
    )
    if not row:
        raise NotFoundError("Short link not found.")

    ua = request.headers.get("user-agent") or ""
    device_os, device_type = _parse_ua(ua)
    now = datetime.now(timezone.utc)
    await db.execute(
        """
        INSERT INTO commerce.link_clicks (code, clicked_at, user_agent, device_os, device_type)
        VALUES ($1, $2, $3, $4, $5)
        """,
        code,
        now,
        ua[:500],
        device_os,
        device_type,
    )
    if row.get("wa_id"):
        await record_lead_event(
            db,
            wa_id=str(row["wa_id"]),
            event_type="link_clicked",
            points=3,
            detail=f"Short link /c/{code}",
        )

    return RedirectResponse(url=row["long_url"], status_code=302)
