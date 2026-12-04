import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app.config import get_settings  # noqa: E402
from app.main import create_app  # noqa: E402


class FakeDatabase:
    """In-memory mock of app.db.Database for unit tests."""

    def __init__(self) -> None:
        self.products: list[dict[str, Any]] = [
            {
                "style_code": "EBL-LOAF-01",
                "product_name": "Desert Heritage Loafer",
                "category": "Loafers",
                "collection": "Heritage",
                "gender_age": "Men",
                "occasion_tags": "Eid;Formal;Office",
                "selling_points": "Full-grain camel leather",
                "price_from_aed": 550.0,
                "price_to_aed": 550.0,
                "product_url": "https://ebl.ae/p/ebl-loaf-01",
                "home_image": "https://cdn.example/loaf01.jpg",
                "colours": "Tan;Espresso",
                "sizes": "41;42",
                "gift_suitable": "Yes",
                "gift_wrap": "Yes",
                "return_eligible": "Yes",
                "return_window_days": 14,
                "exchange_eligible": "Yes",
                "warranty": "1 year",
                "alternative_products": "",
                "matching_style": "",
                "complete_the_look": "",
                "bot_ready": "Yes",
            }
        ]
        self.variants: list[dict[str, Any]] = [
            {
                "variation_id": 1001,
                "style_code": "EBL-LOAF-01",
                "variant_name": "Desert Heritage Loafer - Tan / 42",
                "colour": "Tan",
                "size": "42",
                "selling_price_aed": 550.0,
                "home_image": "https://cdn.example/loaf01-tan.jpg",
                "side_image": None,
                "top_image": None,
                "closeup_image": None,
                "back_image": None,
                "image_alt": "Tan Loafer",
                "product_url": "https://ebl.ae/p/ebl-loaf-01?v=1001",
                "package_l_cm": 32.0,
                "package_w_cm": 20.0,
                "package_h_cm": 12.0,
                "shipping_weight_kg": 0.9,
                "sellable": "Yes",
            },
            {
                "variation_id": 1002,
                "style_code": "EBL-LOAF-01",
                "variant_name": "Desert Heritage Loafer - Espresso / 41",
                "colour": "Espresso",
                "size": "41",
                "selling_price_aed": 550.0,
                "home_image": "https://cdn.example/loaf01-esp.jpg",
                "side_image": None,
                "top_image": None,
                "closeup_image": None,
                "back_image": None,
                "image_alt": "Espresso Loafer",
                "product_url": "https://ebl.ae/p/ebl-loaf-01?v=1002",
                "package_l_cm": 32.0,
                "package_w_cm": 20.0,
                "package_h_cm": 12.0,
                "shipping_weight_kg": 0.9,
                "sellable": "Yes",
            },
        ]
        self.categories: list[dict[str, Any]] = [
            {
                "category_id": "CAT_LOAF",
                "category": "Loafers",
                "collection": "Heritage",
                "gender_age": "Men",
                "display_order": 1,
                "journey_node": "N_2",
                "list_title": "Loafers",
                "list_description": "Camel leather loafers",
                "style_count": 1,
                "bot_ready_styles": 1,
                "price_from_aed": 550.0,
                "price_to_aed": 550.0,
                "product_group": "Footwear",
                "product_type": "Loafers",
            }
        ]
        self.stores: list[dict[str, Any]] = [
            {
                "store_id": "STR_DXB_MALL",
                "name": "EBL Dubai Mall",
                "type": "Flagship",
                "city": "Dubai",
                "location_notes": "Ground Floor",
                "hours": "10:00-22:00",
                "phone": "+97140000001",
                "email": "dxb@ebl.ae",
                "map_url": "https://maps.google.com/?q=25.1972,55.2796",
                "latitude": 25.1972,
                "longitude": 55.2796,
                "is_seasonal": "No",
            },
            {
                "store_id": "STR_AUH_GAL",
                "name": "EBL Abu Dhabi Galleria",
                "type": "Boutique",
                "city": "Abu Dhabi",
                "location_notes": "Level 1",
                "hours": "10:00-22:00",
                "phone": "+97120000002",
                "email": "auh@ebl.ae",
                "map_url": "https://maps.google.com/?q=24.5002,54.3896",
                "latitude": 24.5002,
                "longitude": 54.3896,
                "is_seasonal": "No",
            },
        ]
        self.events_calendar: list[dict[str, Any]] = []
        self.slot_synonyms: list[dict[str, Any]] = [
            {
                "synonym_id": "SYN_1",
                "slot": "who_for",
                "value": "Men",
                "maps_to_catalog": "Men",
                "synonyms_en": "men;mens;him;husband;brother",
                "synonyms_ar": "رجالي",
                "synonyms_arabizi": "rejali",
            },
            {
                "synonym_id": "SYN_2",
                "slot": "colour",
                "value": "Brown",
                "maps_to_catalog": "Tan;Espresso",
                "synonyms_en": "brown;tan;espresso;camel",
                "synonyms_ar": "بني",
                "synonyms_arabizi": "bonni",
            },
        ]
        self.faqs: list[dict[str, Any]] = [
            {
                "faq_id": "FAQ_SHIPPING",
                "intent": "shipping_info",
                "keywords": "shipping,delivery,deliver,courier",
                "answer_en": "We deliver across the UAE in 1-2 days.",
            }
        ]
        self.payloads: dict[str, dict[str, Any]] = {
            "P_WELCOME": {
                "payload_id": "P_WELCOME",
                "status": "Active",
                "json_template": '{"type":"text","body":"Hello {{name}}!","items":{{items}}}',
            },
            "P_INACTIVE": {
                "payload_id": "P_INACTIVE",
                "status": "Inactive",
                "json_template": '{"type":"text","body":"Hi"}',
            },
        }
        self.routes: list[dict[str, Any]] = [
            {
                "route_id": "go:N_2",
                "match_type": "exact",
                "payload_ids": "P_CAT_LIST",
                "save_to_session": "current_node=N_2",
                "data_source": "catalog.categories",
                "filters": "",
            },
            {
                "route_id": "add_*",
                "match_type": "prefix",
                "payload_ids": "P_ADDED",
                "save_to_session": "",
                "data_source": "commerce.basket",
                "filters": "",
            },
        ]
        self.settings: dict[str, str] = {
            "budget_bands": "0-250, 250-500, 500-1000, 1000-2000, 2000+",
            "lead_score_warm": "30",
            "lead_score_hot": "60",
            "cart_token_expiry": "24",
            "vat_rate": "5%",
            "otp_expiry": "10",
            "otp_max_attempts": "3",
            "low_stock_threshold": "2",
        }
        self.customers: dict[str, dict[str, Any]] = {}
        self.sessions: dict[str, dict[str, Any]] = {}
        self.events: list[dict[str, Any]] = []
        self.interests: list[dict[str, Any]] = []
        self.otp_codes: list[dict[str, Any]] = []
        self.carts: dict[str, dict[str, Any]] = {}
        self.cart_links: dict[str, dict[str, Any]] = {}
        self.orders: dict[str, dict[str, Any]] = {}
        self.order_items: list[dict[str, Any]] = []
        self.order_requests: list[dict[str, Any]] = []
        self.returns_requests: list[dict[str, Any]] = []
        self.short_links: dict[str, dict[str, Any]] = {}
        self.link_clicks: list[dict[str, Any]] = []

    async def ping(self) -> bool:
        return True

    async def fetch_all(self, query: str, *args: Any) -> list[dict[str, Any]]:
        q = " ".join(query.split()).lower()
        if "from catalog.products" in q and "any(" not in q:
            return [dict(p) for p in self.products]
        if "from catalog.products" in q and "any(" in q:
            codes = set(args[0])
            return [dict(p) for p in self.products if p["style_code"] in codes]
        if "from catalog.product_variants" in q:
            return [dict(v) for v in self.variants]
        if "from catalog.categories" in q:
            return [dict(c) for c in self.categories]
        if "from catalog.stores" in q:
            return [dict(s) for s in self.stores]
        if "from catalog.events_calendar" in q:
            return [dict(e) for e in self.events_calendar]
        if "from kb.slot_synonyms" in q:
            return [dict(s) for s in self.slot_synonyms]
        if "from kb.faqs" in q:
            return [dict(f) for f in self.faqs]
        if "from messaging.journey_routes" in q:
            return [dict(r) for r in self.routes]
        if "from commerce.orders o" in q:
            out = []
            for o in self.orders.values():
                cnt = sum(it["qty"] for it in self.order_items if it["order_id"] == o["order_id"])
                out.append({**o, "item_count": cnt})
            return out
        if "from commerce.order_items" in q:
            oid = args[0]
            return [dict(it) for it in self.order_items if it["order_id"] == oid]
        if "from commerce.returns_requests" in q:
            oid = args[0]
            return [dict(r) for r in self.returns_requests if r["order_id"] == oid]
        if "from config.settings" in q:
            return [{"setting_key": k, "value": v} for k, v in self.settings.items()]
        return []

    async def fetch_one(self, query: str, *args: Any) -> dict[str, Any] | None:
        q = " ".join(query.split()).lower()
        if "from config.settings" in q:
            k = args[0]
            return {"value": self.settings[k]} if k in self.settings else None
        if "from catalog.product_variants pv" in q:
            vid = int(args[0])
            for v in self.variants:
                if v["variation_id"] == vid:
                    p = next((pr for pr in self.products if pr["style_code"] == v["style_code"]), {})
                    return {
                        **v,
                        "var_image": v.get("home_image"),
                        "prod_image": p.get("home_image"),
                        "product_name": p.get("product_name"),
                        "bot_ready": p.get("bot_ready"),
                    }
            return None
        if "from catalog.product_variants" in q:
            vid = int(args[0])
            return next((dict(v) for v in self.variants if v["variation_id"] == vid), None)
        if "from messaging.payload_library" in q:
            pid = args[0]
            return dict(self.payloads[pid]) if pid in self.payloads else None
        if "from commerce.carts" in q:
            wa_id = args[0]
            for c in self.carts.values():
                if c["wa_id"] == wa_id and c["status"] == "open":
                    return dict(c)
            return None
        if "from commerce.cart_links" in q:
            tok = args[0]
            return dict(self.cart_links[tok]) if tok in self.cart_links else None
        if "from commerce.orders" in q:
            oid = args[0]
            return dict(self.orders[oid]) if oid in self.orders else None
        if "from crm.customers" in q:
            wa_id = args[0]
            return dict(self.customers[wa_id]) if wa_id in self.customers else None
        if "from crm.otp_codes" in q:
            wa_id = args[0]
            matches = [o for o in self.otp_codes if o["wa_id"] == wa_id]
            return dict(matches[-1]) if matches else None
        if "from commerce.short_links" in q:
            code = args[0]
            return dict(self.short_links[code]) if code in self.short_links else None
        return None

    async def fetch_val(self, query: str, *args: Any) -> Any:
        q = " ".join(query.split()).lower()
        if "count(*)" in q and "from crm.otp_codes" in q:
            wa_id, since = args[0], args[1]
            return sum(1 for o in self.otp_codes if o["wa_id"] == wa_id and o["created_at"] >= since)
        return None

    async def execute(self, query: str, *args: Any) -> str:
        q = " ".join(query.split()).lower()
        if "insert into commerce.carts" in q:
            cid, wa_id, now = args[0], args[1], args[2]
            self.carts[cid] = {
                "cart_id": cid,
                "wa_id": wa_id,
                "items_json": [],
                "subtotal_aed": 0.0,
                "shipping_aed": 0.0,
                "total_aed": 0.0,
                "status": "open",
                "created_at": now,
                "updated_at": now,
            }
        elif "update commerce.carts" in q and "status = 'converted'" in q:
            cid, oid, now = args[0], args[1], args[2]
            if cid in self.carts:
                self.carts[cid]["status"] = "converted"
                self.carts[cid]["converted_order_id"] = oid
                self.carts[cid]["updated_at"] = now
        elif "update commerce.carts" in q and "status = 'sent'" in q:
            cid, items_s, sub, ship, tot, now, exp = args
            if cid in self.carts:
                self.carts[cid].update(
                    {
                        "items_json": json.loads(items_s),
                        "subtotal_aed": sub,
                        "shipping_aed": ship,
                        "total_aed": tot,
                        "status": "sent",
                        "updated_at": now,
                        "expires_at": exp,
                    }
                )
        elif "update commerce.carts" in q:
            cid, items_s, sub, now = args[0], args[1], args[2], args[3]
            if cid in self.carts:
                self.carts[cid]["items_json"] = json.loads(items_s)
                self.carts[cid]["subtotal_aed"] = sub
                self.carts[cid]["total_aed"] = sub
                self.carts[cid]["updated_at"] = now
        elif "insert into commerce.cart_links" in q:
            link_id, cid, wa_id, tok, url, cust_s, quote_s, utm, ref, now, exp = args
            self.cart_links[tok] = {
                "link_id": link_id,
                "cart_id": cid,
                "wa_id": wa_id,
                "token": tok,
                "target_url": url,
                "customer_json": json.loads(cust_s),
                "quote_json": json.loads(quote_s),
                "utm_source": utm,
                "ref": ref,
                "sent_at": now,
                "expires_at": exp,
                "clicked_at": None,
                "used_at": None,
                "order_id": None,
            }
        elif "update commerce.cart_links" in q and "clicked_at" in q:
            tok, now, dos = args
            if tok in self.cart_links:
                self.cart_links[tok]["clicked_at"] = now
                self.cart_links[tok]["device_os"] = dos
        elif "update commerce.cart_links" in q and "used_at" in q:
            tok, now, oid = args
            if tok in self.cart_links:
                self.cart_links[tok]["used_at"] = now
                self.cart_links[tok]["order_id"] = oid
        elif "update commerce.cart_links" in q and "quote_json" in q:
            tok = args[0]
            if tok in self.cart_links:
                if len(args) == 3:
                    self.cart_links[tok]["customer_json"] = json.loads(args[1])
                    self.cart_links[tok]["quote_json"] = json.loads(args[2])
                else:
                    self.cart_links[tok]["quote_json"] = json.loads(args[1])
        elif "insert into commerce.orders" in q:
            oid, wa_id, phone, cname, email, cust_s, sub, vat, ship, tot, pm, tok, now = args
            self.orders[oid] = {
                "order_id": oid,
                "wa_id": wa_id,
                "phone": phone,
                "customer_name": cname,
                "email": email,
                "customer_json": json.loads(cust_s),
                "order_source": "demo_checkout",
                "channel": "whatsapp",
                "status": "confirmed",
                "payment_status": "paid",
                "subtotal_aed": sub,
                "vat_aed": vat,
                "shipping_aed": ship,
                "total_aed": tot,
                "payment_method": pm,
                "cart_token": tok,
                "created_at": now,
                "paid_at": now,
                "shipped_at": None,
                "delivered_at": None,
            }
        elif "update commerce.orders set status = 'cancelled'" in q:
            oid = args[0]
            if oid in self.orders:
                self.orders[oid]["status"] = "cancelled"
        elif "insert into commerce.order_items" in q:
            oid, vid, sc, name, sz, col, qty, up, lt = args
            self.order_items.append(
                {
                    "order_id": oid,
                    "variation_id": vid,
                    "style_code": sc,
                    "name": name,
                    "size": sz,
                    "colour": col,
                    "qty": qty,
                    "unit_price_aed": up,
                    "line_total_aed": lt,
                }
            )
        elif "insert into commerce.order_requests" in q:
            self.order_requests.append({"request_id": str(args[0]), "order_id": args[2], "request_type": "cancel" if "'cancel'" in q else "change"})
        elif "insert into commerce.returns_requests" in q:
            self.returns_requests.append({"return_id": args[0], "wa_id": args[1], "order_id": args[2], "reason": args[4], "status": "requested", "created_at": args[6]})
        elif "insert into crm.customers" in q:
            wa_id = args[0]
            if wa_id not in self.customers:
                self.customers[wa_id] = {"wa_id": wa_id, "lead_score": 0, "stage": "visitor", "orders_count": 0, "lifetime_value_aed": 0.0}
        elif "update crm.customers" in q and "lead_score" in q:
            wa_id, score, stage, now = args
            self.customers.setdefault(wa_id, {"wa_id": wa_id})
            self.customers[wa_id]["lead_score"] = score
            self.customers[wa_id]["stage"] = stage
            self.customers[wa_id]["last_seen"] = now
        elif "update crm.customers" in q and "orders_count" in q:
            wa_id, tot, now = args
            c = self.customers.setdefault(wa_id, {"wa_id": wa_id, "orders_count": 0, "lifetime_value_aed": 0.0})
            c["orders_count"] = c.get("orders_count", 0) + 1
            c["lifetime_value_aed"] = c.get("lifetime_value_aed", 0.0) + tot
            c["last_purchase_at"] = now
        elif "insert into crm.events" in q:
            self.events.append({"wa_id": args[0], "event_type": args[1]})
        elif "insert into crm.otp_codes" in q:
            wa_id, chash, exp, now = args
            self.otp_codes.append({"id": len(self.otp_codes) + 1, "wa_id": wa_id, "code_hash": chash, "expires_at": exp, "attempts": 0, "created_at": now})
        elif "update crm.otp_codes set attempts" in q:
            oid = args[0]
            for o in self.otp_codes:
                if o["id"] == oid:
                    o["attempts"] += 1
        elif "insert into commerce.short_links" in q:
            code, long_url, ref, camp, wa_id, now = args
            self.short_links[code] = {"code": code, "long_url": long_url, "ref": ref, "campaign": camp, "wa_id": wa_id, "created_at": now}
        elif "insert into commerce.link_clicks" in q:
            self.link_clicks.append({"code": args[0], "device_os": args[3], "device_type": args[4]})
        return "OK"


@pytest.fixture
def fake_db() -> FakeDatabase:
    return FakeDatabase()


@pytest.fixture
def fake_store(fake_db: FakeDatabase):
    from app.services.sheets_store import SheetsStore

    class FakeSheetsClient:
        def __init__(self) -> None:
            self.inventory = [
                {"variation_id": 1001, "store_id": "ONLINE", "qty_available": 5, "updated_at": "2026-12-01"},
                {"variation_id": 1002, "store_id": "ONLINE", "qty_available": 0, "updated_at": "2026-12-01"},
            ]
            self.shipping_rates = [
                {"destination_type": "uae", "city_or_country": "Dubai", "delivery_fee_aed": 20, "eta_min_days": 1, "eta_max_days": 2, "courier": "Quiqup"},
            ]
            self.promotions: list[dict[str, Any]] = []
            self.coupons: list[dict[str, Any]] = []
            self.orders: list[dict[str, Any]] = []
            self.order_items: list[dict[str, Any]] = []
            self.shipments: list[dict[str, Any]] = []
            self.returns: list[dict[str, Any]] = []
            self.refunds: list[dict[str, Any]] = []
            self.contact_channels = [{"key": "whatsapp", "value": "+971500000000"}]

        async def ping(self) -> bool:
            return True

        async def get_rows(self, logical_tab: str) -> list[dict[str, Any]]:
            return list(getattr(self, logical_tab, []))

    settings = get_settings()
    sheets = FakeSheetsClient()
    store = SheetsStore(db=fake_db, sheets=sheets, settings=settings)
    store._fake_sheets = sheets  # expose for test mutation
    return store


@pytest.fixture
async def client(fake_db: FakeDatabase, fake_store):
    app = create_app()
    app.state.db = fake_db
    app.state.store = fake_store
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


@pytest.fixture
def api_headers() -> dict[str, str]:
    return {"x-api-key": get_settings().API_KEY}
