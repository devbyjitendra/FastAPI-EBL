import asyncio
import logging
import secrets
from datetime import date, datetime, timedelta, timezone
from typing import Any

import gspread
from google.oauth2.service_account import Credentials

from app.cache import TTLCache
from app.config import Settings
from app.db import Database
from app.errors import AppError, NotFoundError
from app.services.sheets_map import SHEETS_MAP, SheetTabSpec
from app.utils.phone import normalize_phone

logger = logging.getLogger("ebl.sheets")

READONLY_SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets.readonly",
    "https://www.googleapis.com/auth/drive.readonly",
]


def _to_int(val: Any, default: int = 0) -> int:
    try:
        if val is None or str(val).strip() == "":
            return default
        return int(float(str(val).strip()))
    except (ValueError, TypeError):
        return default


def _to_float(val: Any, default: float = 0.0) -> float:
    try:
        if val is None or str(val).strip() == "":
            return default
        return float(str(val).strip())
    except (ValueError, TypeError):
        return default


def _to_bool(val: Any) -> bool:
    if isinstance(val, bool):
        return val
    return str(val or "").strip().lower() in {"true", "1", "yes", "y"}


def _parse_date(val: Any) -> date | None:
    s = str(val or "").strip()
    if not s:
        return None
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(s[:10], fmt).date()
        except ValueError:
            continue
    return None


class SheetsClient:
    """Async-safe, read-only Google Sheets client with in-memory TTL cache."""

    def __init__(
        self,
        spreadsheet_id: str,
        service_account_json: str,
        cache_ttl: int = 60,
    ) -> None:
        self._spreadsheet_id = spreadsheet_id
        self._service_account_json = service_account_json
        self._cache = TTLCache(ttl_seconds=cache_ttl)
        self._gc: gspread.Client | None = None
        self._spreadsheet: gspread.Spreadsheet | None = None

    def _ensure_spreadsheet(self) -> gspread.Spreadsheet:
        if self._spreadsheet is not None:
            return self._spreadsheet
        if not self._spreadsheet_id or not self._service_account_json:
            raise AppError(
                code="SHEETS_NOT_CONFIGURED",
                message="Google Sheets ID or service account JSON is not configured.",
                status_code=503,
            )
        creds = Credentials.from_service_account_file(
            self._service_account_json,
            scopes=READONLY_SCOPES,
        )
        self._gc = gspread.authorize(creds)
        self._spreadsheet = self._gc.open_by_key(self._spreadsheet_id)
        return self._spreadsheet

    def _read_tab_sync(self, spec: SheetTabSpec) -> list[dict[str, Any]]:
        ss = self._ensure_spreadsheet()
        try:
            ws = ss.worksheet(spec.tab_name)
        except gspread.WorksheetNotFound:
            target = spec.tab_name.strip().lower()
            ws = next(
                (w for w in ss.worksheets() if w.title.strip().lower() == target),
                None,
            )
            if ws is None:
                logger.warning("Worksheet not found in Google Sheet", extra={"tab": spec.tab_name})
                return []
        raw_rows = ws.get_all_records(default_blank="")
        reverse_map = {sheet_col: canon for canon, sheet_col in spec.columns.items()}
        mapped: list[dict[str, Any]] = []
        for row in raw_rows:
            item: dict[str, Any] = {}
            for k, v in row.items():
                canon = reverse_map.get(str(k).strip(), str(k).strip())
                item[canon] = v
            mapped.append(item)
        return mapped

    async def get_rows(self, logical_tab: str) -> list[dict[str, Any]]:
        spec = SHEETS_MAP[logical_tab]

        async def _load() -> list[dict[str, Any]]:
            return await asyncio.wait_for(
                asyncio.to_thread(self._read_tab_sync, spec),
                timeout=5.0,
            )

        return await self._cache.get_or_set(f"tab:{logical_tab}", _load)

    async def ping(self) -> bool:
        if not self._spreadsheet_id or not self._service_account_json:
            return False
        try:
            await self.get_rows("contact_channels")
            return True
        except Exception:
            return False

    async def invalidate_cache(self, logical_tab: str | None = None) -> None:
        key = f"tab:{logical_tab}" if logical_tab else None
        await self._cache.invalidate(key)


class SheetsStore:
    """StoreAdapter backed by Supabase (catalog/orders/CRM) + Google Sheets mock."""

    def __init__(self, db: Database, sheets: SheetsClient, settings: Settings) -> None:
        self._db = db
        self._sheets = sheets
        self._settings = settings

    async def ping(self) -> bool:
        return await self._sheets.ping()

    async def _get_setting_int(self, key: str, default: int) -> int:
        row = await self._db.fetch_one(
            "SELECT value FROM config.settings WHERE setting_key = $1",
            key,
        )
        if not row or row.get("value") is None:
            return default
        return _to_int(row["value"], default)

    async def _get_setting_float(self, key: str, default: float) -> float:
        row = await self._db.fetch_one(
            "SELECT value FROM config.settings WHERE setting_key = $1",
            key,
        )
        if not row or row.get("value") is None:
            return default
        raw = str(row["value"]).replace("%", "").strip()
        return _to_float(raw, default)

    def _classify_stock(self, qty: int, threshold: int) -> str:
        if qty <= 0:
            return "out_of_stock"
        if qty <= threshold:
            return "low_stock"
        return "in_stock"

    async def get_stock_map(self, store_id: str = "ONLINE") -> dict[int, int]:
        rows = await self._sheets.get_rows("inventory")
        result: dict[int, int] = {}
        target = store_id.strip().upper()
        for r in rows:
            if str(r.get("store_id", "")).strip().upper() == target:
                vid = _to_int(r.get("variation_id"), 0)
                if vid > 0:
                    result[vid] = _to_int(r.get("qty_available"), 0)
        return result

    async def get_stock(self, variation_id: int, channel: str = "online") -> dict[str, Any]:
        rows = await self._sheets.get_rows("inventory")
        threshold = await self._get_setting_int("low_stock_threshold", 2)
        online_qty = 0
        by_store: dict[str, int] = {}
        for r in rows:
            if _to_int(r.get("variation_id"), 0) != variation_id:
                continue
            sid = str(r.get("store_id", "")).strip()
            qty = _to_int(r.get("qty_available"), 0)
            by_store[sid] = qty
            if sid.upper() == "ONLINE":
                online_qty = qty

        resp: dict[str, Any] = {
            "variation_id": variation_id,
            "qty_available": online_qty,
            "stock_status": self._classify_stock(online_qty, threshold),
        }
        if channel.lower() == "all":
            resp["by_store"] = by_store
        return resp

    async def get_store_inventory(
        self, variation_id: int | None = None, store_id: str | None = None
    ) -> list[dict[str, Any]]:
        rows = await self._sheets.get_rows("inventory")
        threshold = await self._get_setting_int("low_stock_threshold", 2)
        results: list[dict[str, Any]] = []
        for r in rows:
            vid = _to_int(r.get("variation_id"), 0)
            sid = str(r.get("store_id", "")).strip()
            if variation_id is not None and vid != variation_id:
                continue
            if store_id is not None and sid.upper() != store_id.strip().upper():
                continue
            qty = _to_int(r.get("qty_available"), 0)
            results.append(
                {
                    "variation_id": vid,
                    "store_id": sid,
                    "qty_available": qty,
                    "stock_status": self._classify_stock(qty, threshold),
                    "updated_at": str(r.get("updated_at", "")),
                }
            )
        return results

    async def get_restock(self, variation_id: int) -> dict[str, Any] | None:
        rows = await self._sheets.get_rows("restock")
        for r in rows:
            if _to_int(r.get("variation_id"), 0) == variation_id:
                return {
                    "variation_id": variation_id,
                    "expected_restock_date": str(r.get("expected_restock_date", "")) or None,
                    "confidence": str(r.get("confidence", "")) or None,
                }
        return None

    async def get_promotions(self, style_code: str | None = None) -> list[dict[str, Any]]:
        rows = await self._sheets.get_rows("promotions")
        today = date.today()
        active: list[dict[str, Any]] = []
        for r in rows:
            status = str(r.get("status", "")).strip().lower()
            if status not in {"active", "live", "yes", "1", ""}:
                continue
            start_d = _parse_date(r.get("start_date"))
            end_d = _parse_date(r.get("end_date"))
            if start_d and today < start_d:
                continue
            if end_d and today > end_d:
                continue
            eligible_raw = str(r.get("eligible_style_codes", "")).strip()
            eligible = [
                s.strip()
                for s in eligible_raw.replace(";", ",").split(",")
                if s.strip()
            ]
            if style_code and eligible and "ALL" not in [e.upper() for e in eligible]:
                if style_code not in eligible:
                    continue
            active.append(
                {
                    "promo_id": str(r.get("promo_id", "")),
                    "title": str(r.get("title", "")),
                    "description": str(r.get("description", "")),
                    "discount_type": str(r.get("discount_type", "")).lower(),
                    "discount_value": _to_float(r.get("discount_value"), 0.0),
                    "start_date": str(r.get("start_date", "")),
                    "end_date": str(r.get("end_date", "")),
                    "eligible_style_codes": eligible,
                    "url": str(r.get("url", "")),
                    "status": str(r.get("status", "")),
                }
            )
        return active

    async def get_price(self, variation_id: int) -> dict[str, Any] | None:
        row = await self._db.fetch_one(
            """
            SELECT variation_id, style_code, selling_price_aed
            FROM catalog.product_variants
            WHERE variation_id = $1
            """,
            variation_id,
        )
        if not row:
            return None
        regular_price = float(row["selling_price_aed"] or 0.0)
        style_code = str(row["style_code"] or "")
        promos = await self.get_promotions(style_code=style_code)

        best_price = regular_price
        best_promo_id: str | None = None
        for promo in promos:
            dtype = promo["discount_type"]
            dval = promo["discount_value"]
            if dtype == "percent":
                candidate = round(regular_price * (1.0 - dval / 100.0), 2)
            elif dtype == "amount":
                candidate = round(max(0.0, regular_price - dval), 2)
            else:
                continue
            if candidate < best_price:
                best_price = candidate
                best_promo_id = promo["promo_id"]

        sale_price = best_price if best_promo_id else None
        return {
            "variation_id": variation_id,
            "regular_price": round(regular_price, 2),
            "sale_price": round(sale_price, 2) if sale_price is not None else None,
            "price": round(best_price, 2),
            "currency": "AED",
            "vat_included": True,
            "promo_id": best_promo_id,
        }

    async def get_coupons(
        self, code: str | None = None, public_only: bool = False
    ) -> list[dict[str, Any]]:
        rows = await self._sheets.get_rows("coupons")
        today = date.today()
        results: list[dict[str, Any]] = []
        for r in rows:
            ccode = str(r.get("coupon_code", "")).strip()
            if not ccode:
                continue
            if code and ccode.upper() != code.strip().upper():
                continue
            is_public = _to_bool(r.get("is_public"))
            if public_only and not is_public:
                continue
            limit_reached = _to_bool(r.get("usage_limit_reached"))
            exp = _parse_date(r.get("expiry_date"))
            if exp and today > exp:
                continue
            if limit_reached:
                continue
            eligible_raw = str(r.get("eligible_style_codes", "")).strip()
            eligible = [
                s.strip()
                for s in eligible_raw.replace(";", ",").split(",")
                if s.strip()
            ]
            results.append(
                {
                    "coupon_code": ccode,
                    "description": str(r.get("description", "")),
                    "discount_type": str(r.get("discount_type", "")).lower(),
                    "discount_value": _to_float(r.get("discount_value"), 0.0),
                    "min_spend_aed": _to_float(r.get("min_spend_aed"), 0.0),
                    "expiry_date": str(r.get("expiry_date", "")),
                    "eligible_style_codes": eligible,
                    "usage_limit_reached": limit_reached,
                    "is_public": is_public,
                }
            )
        return results

    async def get_payment_methods(self, channel: str | None = None) -> list[dict[str, Any]]:
        rows = await self._sheets.get_rows("payment_methods")
        results: list[dict[str, Any]] = []
        for r in rows:
            if not _to_bool(r.get("active")):
                continue
            ch = str(r.get("channel", "")).strip().lower()
            if channel and ch != channel.strip().lower():
                continue
            results.append(
                {
                    "channel": ch,
                    "method": str(r.get("method", "")).strip(),
                    "active": True,
                }
            )
        return results

    async def get_shipping_quote(
        self,
        city: str | None = None,
        country: str | None = None,
        variation_ids: list[int] | None = None,
        qty: int = 1,
    ) -> dict[str, Any]:
        rows = await self._sheets.get_rows("shipping_rates")
        dest_city = (city or "").strip()
        dest_country = (country or "AE").strip()

        matched: dict[str, Any] | None = None
        if dest_city:
            for r in rows:
                if (
                    str(r.get("destination_type", "")).strip().lower() == "uae"
                    and str(r.get("city_or_country", "")).strip().lower() == dest_city.lower()
                ):
                    matched = r
                    break
        if matched is None and dest_country:
            for r in rows:
                if (
                    str(r.get("destination_type", "")).strip().lower() == "international"
                    and str(r.get("city_or_country", "")).strip().lower()
                    == dest_country.lower()
                ):
                    matched = r
                    break
        if matched is None and rows:
            # Fallback to first UAE rate if country is AE/UAE
            if dest_country.upper() in {"AE", "UAE", "UNITED ARAB EMIRATES"}:
                for r in rows:
                    if str(r.get("destination_type", "")).strip().lower() == "uae":
                        matched = r
                        break

        if matched is None:
            raise NotFoundError(
                f"No shipping rate found for destination '{dest_city or dest_country}'."
            )

        eta_min = _to_int(matched.get("eta_min_days"), 2)
        eta_max = _to_int(matched.get("eta_max_days"), 4)
        est_date = (date.today() + timedelta(days=eta_max)).isoformat()
        return {
            "destination": dest_city or dest_country,
            "destination_type": str(matched.get("destination_type", "")),
            "delivery_fee": round(_to_float(matched.get("delivery_fee_aed"), 0.0), 2),
            "currency": "AED",
            "eta_min_days": eta_min,
            "eta_max_days": eta_max,
            "estimated_delivery_date": est_date,
            "courier": str(matched.get("courier", "")),
        }

    async def get_shipping_countries(self) -> list[dict[str, Any]]:
        rows = await self._sheets.get_rows("shipping_rates")
        return [
            {
                "destination_type": str(r.get("destination_type", "")),
                "city_or_country": str(r.get("city_or_country", "")),
                "delivery_fee_aed": round(_to_float(r.get("delivery_fee_aed"), 0.0), 2),
                "eta_min_days": _to_int(r.get("eta_min_days"), 2),
                "eta_max_days": _to_int(r.get("eta_max_days"), 5),
                "courier": str(r.get("courier", "")),
            }
            for r in rows
        ]

    async def get_store_hours(
        self, store_id: str, target_date: str | None = None
    ) -> list[dict[str, Any]]:
        rows = await self._sheets.get_rows("store_hours")
        results: list[dict[str, Any]] = []
        for r in rows:
            if str(r.get("store_id", "")).strip() != store_id:
                continue
            if target_date and str(r.get("date", "")).strip() != target_date:
                continue
            results.append(
                {
                    "store_id": store_id,
                    "date": str(r.get("date", "")),
                    "open_time": str(r.get("open_time", "")),
                    "close_time": str(r.get("close_time", "")),
                    "is_open": _to_bool(r.get("is_open")),
                    "special_note": str(r.get("special_note", "")) or None,
                }
            )
        return results

    async def get_appointment_slots(
        self, store_id: str, target_date: str | None = None
    ) -> list[dict[str, Any]]:
        rows = await self._sheets.get_rows("appointment_slots")
        results: list[dict[str, Any]] = []
        for r in rows:
            if str(r.get("store_id", "")).strip() != store_id:
                continue
            if target_date and str(r.get("date", "")).strip() != target_date:
                continue
            if not _to_bool(r.get("available")):
                continue
            results.append(
                {
                    "store_id": store_id,
                    "date": str(r.get("date", "")),
                    "slot_start": str(r.get("slot_start", "")),
                    "slot_end": str(r.get("slot_end", "")),
                    "available": True,
                }
            )
        return results

    async def get_contact_channels(self) -> dict[str, str]:
        rows = await self._sheets.get_rows("contact_channels")
        return {
            str(r.get("key", "")).strip(): str(r.get("value", "")).strip()
            for r in rows
            if str(r.get("key", "")).strip()
        }

    async def create_checkout_session(
        self,
        wa_id: str,
        customer: dict[str, Any],
        coupon_code: str | None = None,
        gift_message: str | None = None,
        gift_wrap: bool = False,
        utm_source: str = "whatsapp",
        ref: str | None = None,
    ) -> dict[str, Any]:
        # Implemented in detail for Phase 2 checkout_api, provided here so StoreAdapter is complete.
        from app.services.pricing import compute_quote

        cart = await self._db.fetch_one(
            """
            SELECT cart_id, items_json
            FROM commerce.carts
            WHERE wa_id = $1 AND status = 'open'
            ORDER BY updated_at DESC NULLS LAST
            LIMIT 1
            """,
            wa_id,
        )
        if not cart or not cart.get("items_json"):
            raise NotFoundError("No open basket found for this customer.")

        import json

        raw_items = cart["items_json"]
        if isinstance(raw_items, str):
            raw_items = json.loads(raw_items)
        if not raw_items:
            raise AppError("EMPTY_BASKET", "Basket is empty.", status_code=400)

        quote = await compute_quote(
            db=self._db,
            store=self,
            items=raw_items,
            city=customer.get("city"),
            country=customer.get("country") or "AE",
            coupon_code=coupon_code,
        )
        if not quote["items"]:
            raise AppError(
                "OUT_OF_STOCK",
                "All items in your basket are currently out of stock.",
                status_code=409,
            )

        expiry_hours = await self._get_setting_int("cart_token_expiry", 24)
        now = datetime.now(timezone.utc)
        expires_at = now + timedelta(hours=expiry_hours)
        token = secrets.token_urlsafe(24)
        link_id = f"LNK_{secrets.token_hex(8).upper()}"
        checkout_url = f"{self._settings.PUBLIC_URL.rstrip('/')}/checkout/{token}"

        customer_payload = {
            **customer,
            "phone": normalize_phone(customer.get("phone")),
            "gift_message": gift_message,
            "gift_wrap": gift_wrap,
        }
        quote_payload = {**quote, "coupon_code": coupon_code}

        await self._db.execute(
            """
            UPDATE commerce.carts
            SET items_json = $2::jsonb,
                subtotal_aed = $3,
                shipping_aed = $4,
                total_aed = $5,
                status = 'sent',
                updated_at = $6,
                expires_at = $7
            WHERE cart_id = $1
            """,
            cart["cart_id"],
            json.dumps(quote["items"]),
            quote["subtotal"],
            quote["delivery_fee"],
            quote["total"],
            now,
            expires_at,
        )

        await self._db.execute(
            """
            INSERT INTO commerce.cart_links (
                link_id, cart_id, wa_id, token, target_url,
                customer_json, quote_json, utm_source, ref, sent_at, expires_at
            )
            VALUES ($1, $2, $3, $4, $5, $6::jsonb, $7::jsonb, $8, $9, $10, $11)
            """,
            link_id,
            cart["cart_id"],
            wa_id,
            token,
            checkout_url,
            json.dumps(customer_payload),
            json.dumps(quote_payload),
            utm_source,
            ref,
            now,
            expires_at,
        )

        return {
            "checkout_url": checkout_url,
            "token": token,
            "expires_at": expires_at.isoformat(),
            "summary": {
                "item_lines": len(quote["items"]),
                "cart_count": sum(int(i["qty"]) for i in quote["items"]),
                "subtotal": quote["subtotal"],
                "delivery_fee": quote["delivery_fee"],
                "total": quote["total"],
                "currency": "AED",
            },
        }

    async def _sheet_orders_for_phone(self, norm_phone: str) -> list[dict[str, Any]]:
        orders = await self._sheets.get_rows("orders")
        items = await self._sheets.get_rows("order_items")
        items_by_order: dict[str, list[dict[str, Any]]] = {}
        for it in items:
            oid = str(it.get("order_id", "")).strip()
            items_by_order.setdefault(oid, []).append(
                {
                    "variation_id": _to_int(it.get("variation_id"), 0),
                    "style_code": str(it.get("style_code", "")),
                    "name": str(it.get("name", "")),
                    "size": str(it.get("size", "")),
                    "colour": str(it.get("colour", "")),
                    "qty": _to_int(it.get("qty"), 1),
                    "unit_price_aed": _to_float(it.get("unit_price_aed"), 0.0),
                    "line_total_aed": _to_float(it.get("line_total_aed"), 0.0),
                }
            )
        matched: list[dict[str, Any]] = []
        for o in orders:
            if normalize_phone(str(o.get("phone", ""))) != norm_phone:
                continue
            oid = str(o.get("order_id", "")).strip()
            o_items = items_by_order.get(oid, [])
            matched.append(
                {
                    "order_id": oid,
                    "phone": normalize_phone(str(o.get("phone", ""))),
                    "email": str(o.get("email", "")) or None,
                    "customer_name": str(o.get("customer_name", "")),
                    "order_source": "sheet_mock",
                    "status": str(o.get("status", "")),
                    "payment_status": str(o.get("payment_status", "")),
                    "payment_method": str(o.get("payment_method", "")),
                    "subtotal_aed": _to_float(o.get("subtotal_aed"), 0.0),
                    "vat_aed": _to_float(o.get("vat_aed"), 0.0),
                    "shipping_aed": _to_float(o.get("shipping_aed"), 0.0),
                    "total_aed": _to_float(o.get("total_aed"), 0.0),
                    "address": str(o.get("address", "")),
                    "area": str(o.get("area", "")),
                    "city": str(o.get("city", "")),
                    "country": str(o.get("country", "")),
                    "created_at": str(o.get("created_at", "")),
                    "paid_at": str(o.get("paid_at", "")) or None,
                    "shipped_at": str(o.get("shipped_at", "")) or None,
                    "delivered_at": str(o.get("delivered_at", "")) or None,
                    "invoice_url": str(o.get("invoice_url", "")) or None,
                    "items": o_items,
                    "item_count": sum(i["qty"] for i in o_items),
                }
            )
        return matched

    async def get_order(
        self, order_id: str, verified_phone: str
    ) -> dict[str, Any] | None:
        norm_phone = normalize_phone(verified_phone)
        if not norm_phone:
            return None

        # 1. Supabase commerce.orders first (demo_checkout)
        row = await self._db.fetch_one(
            """
            SELECT order_id, woo_order_id, wa_id, phone, customer_name, email,
                   customer_json, order_source, channel, status, payment_status,
                   subtotal_aed, vat_aed, shipping_aed, total_aed, payment_method,
                   cart_token, invoice_url, created_at, paid_at, shipped_at, delivered_at
            FROM commerce.orders
            WHERE order_id = $1
            """,
            order_id,
        )
        if row:
            if normalize_phone(row.get("phone")) != norm_phone:
                return None
            items = await self._db.fetch_all(
                """
                SELECT variation_id, erp_code, style_code, name, size, colour,
                       qty, unit_price_aed, line_total_aed
                FROM commerce.order_items
                WHERE order_id = $1
                """,
                order_id,
            )
            return {
                **row,
                "subtotal_aed": float(row["subtotal_aed"] or 0),
                "vat_aed": float(row["vat_aed"] or 0),
                "shipping_aed": float(row["shipping_aed"] or 0),
                "total_aed": float(row["total_aed"] or 0),
                "items": [
                    {
                        **it,
                        "unit_price_aed": float(it["unit_price_aed"] or 0),
                        "line_total_aed": float(it["line_total_aed"] or 0),
                    }
                    for it in items
                ],
                "item_count": sum(int(it["qty"] or 0) for it in items),
            }

        # 2. Google Sheets fallback (sheet_mock)
        for o in await self._sheet_orders_for_phone(norm_phone):
            if o["order_id"] == order_id:
                return o
        return None

    async def list_orders(
        self, verified_phone: str, limit: int = 10
    ) -> list[dict[str, Any]]:
        norm_phone = normalize_phone(verified_phone)
        if not norm_phone:
            return []

        db_orders = await self._db.fetch_all(
            """
            SELECT o.order_id, o.created_at, o.status, o.total_aed, o.phone,
                   COALESCE(SUM(oi.qty), 0)::int AS item_count
            FROM commerce.orders o
            LEFT JOIN commerce.order_items oi ON oi.order_id = o.order_id
            GROUP BY o.order_id
            ORDER BY o.created_at DESC
            """
        )
        results: list[dict[str, Any]] = []
        seen_ids: set[str] = set()
        for r in db_orders:
            if normalize_phone(r.get("phone")) != norm_phone:
                continue
            seen_ids.add(r["order_id"])
            results.append(
                {
                    "order_id": r["order_id"],
                    "created_at": r["created_at"].isoformat() if r["created_at"] else "",
                    "status": r["status"] or "",
                    "total_aed": float(r["total_aed"] or 0),
                    "item_count": int(r["item_count"] or 0),
                }
            )

        for so in await self._sheet_orders_for_phone(norm_phone):
            if so["order_id"] in seen_ids:
                continue
            results.append(
                {
                    "order_id": so["order_id"],
                    "created_at": so["created_at"],
                    "status": so["status"],
                    "total_aed": so["total_aed"],
                    "item_count": so["item_count"],
                }
            )

        return results[:limit]

    async def get_tracking(
        self, order_id: str, verified_phone: str
    ) -> dict[str, Any] | None:
        order = await self.get_order(order_id, verified_phone)
        if not order:
            return None
        rows = await self._sheets.get_rows("shipments")
        for r in rows:
            if str(r.get("order_id", "")).strip() == order_id:
                return {
                    "order_id": order_id,
                    "courier": str(r.get("courier", "")),
                    "awb_number": str(r.get("awb_number", "")),
                    "tracking_url": str(r.get("tracking_url", "")),
                    "last_event": str(r.get("last_event", "")),
                    "last_event_at": str(r.get("last_event_at", "")),
                    "eta": str(r.get("eta", "")),
                }
        return {
            "order_id": order_id,
            "courier": "Pending Dispatch",
            "awb_number": "",
            "tracking_url": "",
            "last_event": order.get("status", "confirmed"),
            "last_event_at": str(order.get("created_at", "")),
            "eta": "",
        }

    async def get_returns(
        self, order_id: str, verified_phone: str
    ) -> list[dict[str, Any]]:
        order = await self.get_order(order_id, verified_phone)
        if not order:
            raise NotFoundError("Order not found.")
        results: list[dict[str, Any]] = []
        db_rows = await self._db.fetch_all(
            """
            SELECT return_id::text, order_id, reason, status, created_at
            FROM commerce.returns_requests
            WHERE order_id = $1
            ORDER BY created_at DESC
            """,
            order_id,
        )
        for r in db_rows:
            results.append(
                {
                    "return_id": r["return_id"],
                    "order_id": r["order_id"],
                    "status": r["status"],
                    "reason": r["reason"],
                    "received_at": r["created_at"].isoformat() if r["created_at"] else None,
                    "inspection_result": None,
                }
            )
        sheet_rows = await self._sheets.get_rows("returns")
        for r in sheet_rows:
            if str(r.get("order_id", "")).strip() == order_id:
                results.append(
                    {
                        "return_id": str(r.get("return_id", "")),
                        "order_id": order_id,
                        "status": str(r.get("status", "")),
                        "reason": str(r.get("reason", "")),
                        "received_at": str(r.get("received_at", "")) or None,
                        "inspection_result": str(r.get("inspection_result", "")) or None,
                    }
                )
        return results

    async def get_refunds(
        self, order_id: str, verified_phone: str
    ) -> list[dict[str, Any]]:
        order = await self.get_order(order_id, verified_phone)
        if not order:
            raise NotFoundError("Order not found.")
        rows = await self._sheets.get_rows("refunds")
        return [
            {
                "refund_id": str(r.get("refund_id", "")),
                "order_id": order_id,
                "amount_aed": _to_float(r.get("amount_aed"), 0.0),
                "status": str(r.get("status", "")),
                "processed_at": str(r.get("processed_at", "")) or None,
                "reference": str(r.get("reference", "")) or None,
            }
            for r in rows
            if str(r.get("order_id", "")).strip() == order_id
        ]
