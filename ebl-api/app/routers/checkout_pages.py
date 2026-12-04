import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from app.config import Settings, get_settings
from app.db import Database, get_db
from app.services.checkout_service import (
    finalize_checkout_order,
    record_lead_event,
    upsert_customer_non_null,
)
from app.services.payment import get_payment_adapter
from app.services.pricing import compute_quote
from app.services.store import StoreAdapter, get_store
from app.utils.phone import normalize_phone

router = APIRouter(tags=["Checkout Pages"])

_TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "templates"
templates = Jinja2Templates(directory=str(_TEMPLATES_DIR))


def _detect_device_os(user_agent: str | None) -> str:
    ua = (user_agent or "").lower()
    if "iphone" in ua or "ipad" in ua or "ios" in ua:
        return "iOS"
    if "android" in ua:
        return "Android"
    if "windows" in ua:
        return "Windows"
    if "mac" in ua:
        return "macOS"
    if "linux" in ua:
        return "Linux"
    return "Other"


def _parse_json_field(val: Any) -> dict[str, Any]:
    if isinstance(val, dict):
        return val
    if isinstance(val, str) and val.strip():
        return json.loads(val)
    return {}


async def _load_active_link(db: Database, token: str) -> tuple[dict[str, Any] | None, str | None]:
    link = await db.fetch_one(
        """
        SELECT link_id, cart_id, wa_id, token, customer_json, quote_json,
               expires_at, clicked_at, used_at, order_id
        FROM commerce.cart_links
        WHERE token = $1
        """,
        token,
    )
    if not link:
        return None, "This checkout link is invalid."
    if link.get("used_at") is not None:
        return None, "This checkout link has already been used."
    expires_at = link.get("expires_at")
    if expires_at is not None:
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        if datetime.now(timezone.utc) > expires_at:
            return None, "This checkout link has expired."
    return link, None


@router.get("/checkout/{token}", response_class=HTMLResponse, summary="Render pre-filled checkout page")
async def render_checkout_page(
    token: str,
    request: Request,
    db: Database = Depends(get_db),
    store: StoreAdapter = Depends(get_store),
    settings: Settings = Depends(get_settings),
) -> HTMLResponse:
    link, err_msg = await _load_active_link(db, token)
    if err_msg or link is None:
        return templates.TemplateResponse(
            request=request,
            name="checkout_expired.html",
            context={
                "title": "Checkout Link Unavailable",
                "message": err_msg,
                "wa_business_number": settings.WA_BUSINESS_NUMBER,
            },
            status_code=410,
        )

    now = datetime.now(timezone.utc)
    if link.get("clicked_at") is None:
        device_os = _detect_device_os(request.headers.get("user-agent"))
        await db.execute(
            "UPDATE commerce.cart_links SET clicked_at = $2, device_os = $3 WHERE token = $1",
            token,
            now,
            device_os,
        )
        await record_lead_event(
            db,
            wa_id=str(link["wa_id"]),
            event_type="link_clicked",
            points=3,
            detail=f"Checkout opened ({device_os})",
        )

    customer = _parse_json_field(link.get("customer_json"))
    old_quote = _parse_json_field(link.get("quote_json"))
    old_items = old_quote.get("items") or []

    # Re-validate stock and prices on page open
    new_quote = await compute_quote(
        db=db,
        store=store,
        items=[{"variation_id": it["variation_id"], "qty": it["qty"]} for it in old_items],
        city=customer.get("city"),
        country=customer.get("country") or "AE",
        coupon_code=old_quote.get("coupon_code"),
    )
    new_quote["coupon_code"] = old_quote.get("coupon_code")

    notices: list[str] = []
    old_by_vid = {int(it["variation_id"]): it for it in old_items}
    for rem in new_quote.get("removed_items") or []:
        name = rem.get("name") or f"Item #{rem['variation_id']}"
        notices.append(f"{name} was removed because it is out of stock.")

    for it in new_quote["items"]:
        vid = int(it["variation_id"])
        prev = old_by_vid.get(vid)
        if prev:
            if float(prev.get("unit_price", 0)) != float(it["unit_price"]):
                notices.append(
                    f"Price updated for {it['name']}: AED {float(prev['unit_price']):.2f} -> AED {float(it['unit_price']):.2f}."
                )
            if int(prev.get("qty", 1)) != int(it["qty"]):
                notices.append(
                    f"Quantity adjusted for {it['name']} to {it['qty']} based on available stock."
                )

    if notices or new_quote["total"] != old_quote.get("total"):
        await db.execute(
            "UPDATE commerce.cart_links SET quote_json = $2::jsonb WHERE token = $1",
            token,
            json.dumps(new_quote),
        )

    return templates.TemplateResponse(
        request=request,
        name="checkout.html",
        context={
            "token": token,
            "items": new_quote["items"],
            "quote": new_quote,
            "customer": customer,
            "notices": notices,
            "payment_mode": settings.PAYMENT_MODE,
            "wa_business_number": settings.WA_BUSINESS_NUMBER,
        },
    )


@router.post("/checkout/{token}/details", summary="Update delivery details on checkout page")
async def update_checkout_details(
    token: str,
    name: str = Form(...),
    phone: str = Form(...),
    email: str = Form(default=""),
    address: str = Form(...),
    area: str = Form(default=""),
    city: str = Form(...),
    country: str = Form(default="AE"),
    landmark: str = Form(default=""),
    db: Database = Depends(get_db),
    store: StoreAdapter = Depends(get_store),
) -> RedirectResponse:
    link, err_msg = await _load_active_link(db, token)
    if err_msg or link is None:
        return RedirectResponse(url=f"/checkout/{token}", status_code=303)

    customer = _parse_json_field(link.get("customer_json"))
    customer.update(
        {
            "name": name.strip(),
            "phone": normalize_phone(phone) or phone.strip(),
            "email": email.strip() or None,
            "address": address.strip(),
            "area": area.strip() or None,
            "city": city.strip(),
            "country": country.strip() or "AE",
            "landmark": landmark.strip() or None,
        }
    )

    old_quote = _parse_json_field(link.get("quote_json"))
    new_quote = await compute_quote(
        db=db,
        store=store,
        items=[
            {"variation_id": it["variation_id"], "qty": it["qty"]}
            for it in (old_quote.get("items") or [])
        ],
        city=customer["city"],
        country=customer["country"],
        coupon_code=old_quote.get("coupon_code"),
    )
    new_quote["coupon_code"] = old_quote.get("coupon_code")

    await db.execute(
        """
        UPDATE commerce.cart_links
        SET customer_json = $2::jsonb, quote_json = $3::jsonb
        WHERE token = $1
        """,
        token,
        json.dumps(customer),
        json.dumps(new_quote),
    )
    await upsert_customer_non_null(db, str(link["wa_id"]), customer)
    return RedirectResponse(url=f"/checkout/{token}", status_code=303)


@router.post("/checkout/{token}/pay", summary="Initiate payment (demo or Stripe Test)")
async def pay_checkout(
    token: str,
    db: Database = Depends(get_db),
    store: StoreAdapter = Depends(get_store),
    settings: Settings = Depends(get_settings),
) -> RedirectResponse:
    link, err_msg = await _load_active_link(db, token)
    if err_msg or link is None:
        return RedirectResponse(url=f"/checkout/{token}", status_code=303)

    customer = _parse_json_field(link.get("customer_json"))
    old_quote = _parse_json_field(link.get("quote_json"))
    new_quote = await compute_quote(
        db=db,
        store=store,
        items=[
            {"variation_id": it["variation_id"], "qty": it["qty"]}
            for it in (old_quote.get("items") or [])
        ],
        city=customer.get("city"),
        country=customer.get("country") or "AE",
        coupon_code=old_quote.get("coupon_code"),
    )
    new_quote["coupon_code"] = old_quote.get("coupon_code")

    if not new_quote["items"]:
        await db.execute(
            "UPDATE commerce.cart_links SET quote_json = $2::jsonb WHERE token = $1",
            token,
            json.dumps(new_quote),
        )
        return RedirectResponse(url=f"/checkout/{token}", status_code=303)

    await db.execute(
        "UPDATE commerce.cart_links SET quote_json = $2::jsonb WHERE token = $1",
        token,
        json.dumps(new_quote),
    )

    base = settings.PUBLIC_URL.rstrip("/")
    adapter = get_payment_adapter(settings)
    intent = await adapter.create_payment_intent(
        token=token,
        amount_aed=float(new_quote["total"]),
        currency="AED",
        items=new_quote["items"],
        customer_email=customer.get("email"),
        success_url=f"{base}/checkout/{token}/thank-you",
        cancel_url=f"{base}/checkout/{token}",
    )

    if intent.get("paid_immediately"):
        await finalize_checkout_order(
            db,
            token=token,
            payment_method=intent.get("payment_method", "demo_card"),
        )
        return RedirectResponse(url=f"/checkout/{token}/thank-you", status_code=303)

    return RedirectResponse(url=intent["redirect_url"], status_code=303)


@router.get("/checkout/{token}/thank-you", response_class=HTMLResponse, summary="Order confirmation page")
async def checkout_thank_you(
    token: str,
    request: Request,
    db: Database = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> HTMLResponse:
    link = await db.fetch_one(
        "SELECT order_id FROM commerce.cart_links WHERE token = $1",
        token,
    )
    if not link or not link.get("order_id"):
        return templates.TemplateResponse(
            request=request,
            name="checkout_expired.html",
            context={
                "title": "Order Pending",
                "message": "If you just completed payment, please check WhatsApp shortly for your confirmation.",
                "wa_business_number": settings.WA_BUSINESS_NUMBER,
            },
            status_code=200,
        )

    return templates.TemplateResponse(
        request=request,
        name="thank_you.html",
        context={
            "order_id": link["order_id"],
            "wa_business_number": settings.WA_BUSINESS_NUMBER,
        },
    )
