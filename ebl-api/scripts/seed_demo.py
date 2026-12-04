"""Seed demo data into the Google Sheet mock (read/write scope).

Creates any missing tabs defined in app.services.sheets_map.SHEETS_MAP with their
header rows and populates realistic demo rows:
- qty for the first 40 sellable variation_ids from Supabase (mix of in stock / low / out)
- 10 fake orders with fake UAE phone numbers (+97150000xxxx) + order_items
- shipments for those orders
- 2 returns, 2 refunds
- UAE emirate shipping rates + 5 international countries
- 2 promotions, 2 coupons
- store hours and appointment slots for the next 7 days
- restock ETAs, contact_channels, payment_methods
"""

import asyncio
import os
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import asyncpg
import gspread
from google.oauth2.service_account import Credentials

# Allow running directly as `python scripts/seed_demo.py` from ebl-api/
ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app.config import get_settings  # noqa: E402
from app.services.sheets_map import SHEETS_MAP  # noqa: E402

RW_SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive",
]


def _find_worksheet_ci(ss: gspread.Spreadsheet, tab_name: str) -> gspread.Worksheet | None:
    target = tab_name.strip().lower()
    for ws in ss.worksheets():
        if ws.title.strip().lower() == target:
            return ws
    return None


def _ensure_tab(
    gc: gspread.Client,
    spreadsheet_id: str,
    ss: gspread.Spreadsheet,
    tab_name: str,
    headers: list[str],
    rows: list[list[object]],
    overwrite: bool = False,
) -> gspread.Spreadsheet:
    ws = _find_worksheet_ci(ss, tab_name)
    if ws is None:
        try:
            ws = ss.add_worksheet(
                title=tab_name,
                rows=max(100, len(rows) + 10),
                cols=max(10, len(headers)),
            )
        except gspread.exceptions.APIError as exc:
            if "already exists" in str(exc):
                ss = gc.open_by_key(spreadsheet_id)
                ws = _find_worksheet_ci(ss, tab_name)
            if ws is None:
                raise

    existing = ws.get_all_values()
    if len(existing) <= 1 or overwrite:
        ws.clear()
        ws.append_row(headers, value_input_option="USER_ENTERED")
        if rows:
            ws.append_rows(rows, value_input_option="USER_ENTERED")
        print(f"[seed] Wrote {len(rows)} rows to '{tab_name}'")
    else:
        print(f"[seed] Tab '{tab_name}' already has {len(existing) - 1} data rows; skipping")
    return ss


async def _fetch_supabase_seed_inputs(dsn: str) -> tuple[list[dict], list[str]]:
    conn = await asyncpg.connect(dsn, statement_cache_size=0, timeout=10.0)
    try:
        variants = await conn.fetch(
            """
            SELECT pv.variation_id, pv.style_code, COALESCE(p.product_name, pv.variant_name) AS name,
                   pv.size, pv.colour, COALESCE(pv.selling_price_aed, 450) AS price
            FROM catalog.product_variants pv
            LEFT JOIN catalog.products p ON p.style_code = pv.style_code
            WHERE LOWER(COALESCE(pv.sellable::text, '')) IN ('yes', 'true', 't', '1')
            ORDER BY pv.variation_id
            LIMIT 40
            """
        )
        stores = await conn.fetch("SELECT store_id FROM catalog.stores ORDER BY store_id")
        return [dict(v) for v in variants], [s["store_id"] for s in stores]
    finally:
        await conn.close()


async def main() -> None:
    settings = get_settings()
    if not settings.GSHEET_ID or not settings.GOOGLE_SERVICE_ACCOUNT_JSON:
        raise SystemExit("GSHEET_ID and GOOGLE_SERVICE_ACCOUNT_JSON must be set in environment/.env")

    creds = Credentials.from_service_account_file(settings.GOOGLE_SERVICE_ACCOUNT_JSON, scopes=RW_SCOPES)
    gc = gspread.authorize(creds)
    ss = gc.open_by_key(settings.GSHEET_ID)

    variants, store_ids = await _fetch_supabase_seed_inputs(settings.DATABASE_URL)
    if not variants:
        variants = [
            {
                "variation_id": 1000 + i,
                "style_code": f"EBL-ST-{100 + (i // 4)}",
                "name": f"EBL Heritage Camel Loafer {i // 4}",
                "size": str(39 + (i % 6)),
                "colour": ["Tan", "Espresso", "Sand", "Burgundy"][i % 4],
                "price": 490 + (i % 5) * 50,
            }
            for i in range(40)
        ]
    if not store_ids:
        store_ids = ["STR_DXB_MALL", "STR_AUH_GALLERIA"]

    now_iso = datetime.now(timezone.utc).isoformat()
    today = date.today()
    overwrite = os.getenv("SEED_OVERWRITE", "").lower() in {"1", "true", "yes"}

    # 1. inventory: mix of in stock (6..15), low stock (1..2), out of stock (0)
    inv_rows: list[list[object]] = []
    for idx, v in enumerate(variants):
        vid = v["variation_id"]
        if idx % 7 == 0:
            online_qty = 0
        elif idx % 5 == 0:
            online_qty = 1 + (idx % 2)
        else:
            online_qty = 5 + (idx % 10)
        inv_rows.append([vid, "ONLINE", online_qty, now_iso])
        inv_rows.append([vid, store_ids[idx % len(store_ids)], 2 + (idx % 4), now_iso])
    ss = _ensure_tab(gc, settings.GSHEET_ID, ss, SHEETS_MAP["inventory"].tab_name, SHEETS_MAP["inventory"].headers, inv_rows, overwrite)

    # 2. orders + order_items + shipments (10 fake orders with +97150000xxxx)
    order_rows: list[list[object]] = []
    order_item_rows: list[list[object]] = []
    shipment_rows: list[list[object]] = []
    cities = ["Dubai", "Abu Dhabi", "Sharjah", "Ajman", "Ras Al Khaimah"]
    statuses = ["delivered", "shipped", "processing", "delivered", "delivered"]
    for i in range(1, 11):
        oid = f"EBL-MOCK-{1000 + i}"
        phone = f"+97150000{1000 + i:04d}"
        v = variants[(i - 1) % len(variants)]
        qty = 1 if i % 3 else 2
        unit_p = float(v["price"])
        subtotal = round(unit_p * qty, 2)
        shipping = 0.0 if subtotal >= 500 else 25.0
        total = round(subtotal + shipping, 2)
        vat = round(total * 5.0 / 105.0, 2)
        status = statuses[i % len(statuses)]
        created_dt = datetime.now(timezone.utc) - timedelta(days=i * 2)
        paid_dt = created_dt + timedelta(minutes=5)
        shipped_dt = created_dt + timedelta(days=1) if status in {"shipped", "delivered"} else None
        delivered_dt = created_dt + timedelta(days=2) if status == "delivered" else None
        city = cities[i % len(cities)]

        order_rows.append([
            oid, phone, f"guest{i}@example.ae", f"Demo Customer {i}",
            status, "paid", "card", subtotal, vat, shipping, total,
            f"Villa {10 + i}, Al Wasl", "Jumeirah", city, "AE",
            created_dt.isoformat(), paid_dt.isoformat(),
            shipped_dt.isoformat() if shipped_dt else "",
            delivered_dt.isoformat() if delivered_dt else "",
            f"https://example.ae/invoices/{oid}.pdf",
        ])
        order_item_rows.append([
            oid, v["variation_id"], v["style_code"], v["name"],
            v["size"], v["colour"], qty, unit_p, subtotal,
        ])
        shipment_rows.append([
            oid, "Aramex", f"AWB{900000 + i}",
            f"https://www.aramex.com/track/results?ShipmentNumber=AWB{900000 + i}",
            "Delivered to recipient" if status == "delivered" else "In transit",
            (delivered_dt or shipped_dt or created_dt).isoformat(),
            (today + timedelta(days=1)).isoformat(),
        ])

    ss = _ensure_tab(gc, settings.GSHEET_ID, ss, SHEETS_MAP["orders"].tab_name, SHEETS_MAP["orders"].headers, order_rows, overwrite)
    ss = _ensure_tab(gc, settings.GSHEET_ID, ss, SHEETS_MAP["order_items"].tab_name, SHEETS_MAP["order_items"].headers, order_item_rows, overwrite)
    ss = _ensure_tab(gc, settings.GSHEET_ID, ss, SHEETS_MAP["shipments"].tab_name, SHEETS_MAP["shipments"].headers, shipment_rows, overwrite)

    # 3. 2 returns, 2 refunds
    return_rows = [
        ["RET-1001", "EBL-MOCK-1001", "approved", "Size too small", (today - timedelta(days=3)).isoformat(), "Passed - unworn"],
        ["RET-1002", "EBL-MOCK-1004", "pending_inspection", "Changed mind", (today - timedelta(days=1)).isoformat(), "Pending"],
    ]
    refund_rows = [
        ["REF-1001", "EBL-MOCK-1001", 490.0, "processed", (today - timedelta(days=2)).isoformat(), "TXN-MOCK-9901"],
        ["REF-1002", "EBL-MOCK-1004", 540.0, "pending", "", "TXN-MOCK-9902"],
    ]
    ss = _ensure_tab(gc, settings.GSHEET_ID, ss, SHEETS_MAP["returns"].tab_name, SHEETS_MAP["returns"].headers, return_rows, overwrite)
    ss = _ensure_tab(gc, settings.GSHEET_ID, ss, SHEETS_MAP["refunds"].tab_name, SHEETS_MAP["refunds"].headers, refund_rows, overwrite)

    # 4. UAE emirate shipping rates + 5 international countries
    shipping_rows = [
        ["uae", "Dubai", 20, 1, 2, "Quiqup"],
        ["uae", "Abu Dhabi", 25, 1, 2, "Aramex"],
        ["uae", "Sharjah", 20, 1, 2, "Quiqup"],
        ["uae", "Ajman", 25, 1, 3, "Aramex"],
        ["uae", "Umm Al Quwain", 30, 2, 3, "Aramex"],
        ["uae", "Ras Al Khaimah", 30, 2, 3, "Aramex"],
        ["uae", "Fujairah", 30, 2, 3, "Aramex"],
        ["international", "SA", 65, 3, 5, "DHL Express"],
        ["international", "KW", 65, 3, 5, "DHL Express"],
        ["international", "QA", 65, 3, 5, "DHL Express"],
        ["international", "GB", 95, 4, 7, "DHL Express"],
        ["international", "US", 110, 5, 8, "DHL Express"],
    ]
    ss = _ensure_tab(gc, settings.GSHEET_ID, ss, SHEETS_MAP["shipping_rates"].tab_name, SHEETS_MAP["shipping_rates"].headers, shipping_rows, overwrite)

    # 5. 2 promotions, 2 coupons
    promo_rows = [
        [
            "PROMO_EID_10", "Heritage Season 10% Off", "10% off selected styles",
            "percent", 10, (today - timedelta(days=5)).isoformat(), (today + timedelta(days=30)).isoformat(),
            "ALL", "https://ebl.ae/promotions", "active",
        ],
        [
            "PROMO_SANDAL_50", "AED 50 Off Sandals", "Flat AED 50 off select styles",
            "amount", 50, (today - timedelta(days=2)).isoformat(), (today + timedelta(days=20)).isoformat(),
            variants[0]["style_code"], "https://ebl.ae/promotions", "active",
        ],
    ]
    coupon_rows = [
        ["EBL10", "10% off your order", "percent", 10, 300, (today + timedelta(days=60)).isoformat(), "ALL", "FALSE", "TRUE"],
        ["VIP100", "AED 100 off orders above AED 900", "amount", 100, 900, (today + timedelta(days=60)).isoformat(), "ALL", "FALSE", "FALSE"],
    ]
    ss = _ensure_tab(gc, settings.GSHEET_ID, ss, SHEETS_MAP["promotions"].tab_name, SHEETS_MAP["promotions"].headers, promo_rows, overwrite)
    ss = _ensure_tab(gc, settings.GSHEET_ID, ss, SHEETS_MAP["coupons"].tab_name, SHEETS_MAP["coupons"].headers, coupon_rows, overwrite)

    # 6. store hours & appointment slots for next 7 days
    hour_rows: list[list[object]] = []
    slot_rows: list[list[object]] = []
    for d_off in range(7):
        d_str = (today + timedelta(days=d_off)).isoformat()
        for sid in store_ids:
            hour_rows.append([sid, d_str, "10:00", "22:00", "TRUE", ""])
            slot_rows.append([sid, d_str, "11:00", "12:00", "TRUE"])
            slot_rows.append([sid, d_str, "15:00", "16:00", "TRUE"])
            slot_rows.append([sid, d_str, "18:00", "19:00", "TRUE"])
    ss = _ensure_tab(gc, settings.GSHEET_ID, ss, SHEETS_MAP["store_hours"].tab_name, SHEETS_MAP["store_hours"].headers, hour_rows, overwrite)
    ss = _ensure_tab(gc, settings.GSHEET_ID, ss, SHEETS_MAP["appointment_slots"].tab_name, SHEETS_MAP["appointment_slots"].headers, slot_rows, overwrite)

    # 7. restock, contact_channels, payment_methods
    restock_rows = [
        [v["variation_id"], (today + timedelta(days=10)).isoformat(), "high"]
        for idx, v in enumerate(variants)
        if idx % 7 == 0
    ]
    contact_rows = [
        ["whatsapp", f"+{settings.WA_BUSINESS_NUMBER}"],
        ["email", "concierge@ebl.ae"],
        ["phone", "+97140000000"],
        ["instagram", "@ebl.uae"],
    ]
    payment_rows = [
        ["online", "Card (Visa / Mastercard)", "TRUE"],
        ["online", "Apple Pay", "TRUE"],
        ["online", "Tabby / Tamara", "TRUE"],
        ["store", "Card", "TRUE"],
        ["store", "Cash", "TRUE"],
    ]
    ss = _ensure_tab(gc, settings.GSHEET_ID, ss, SHEETS_MAP["restock"].tab_name, SHEETS_MAP["restock"].headers, restock_rows, overwrite)
    ss = _ensure_tab(gc, settings.GSHEET_ID, ss, SHEETS_MAP["contact_channels"].tab_name, SHEETS_MAP["contact_channels"].headers, contact_rows, overwrite)
    ss = _ensure_tab(gc, settings.GSHEET_ID, ss, SHEETS_MAP["payment_methods"].tab_name, SHEETS_MAP["payment_methods"].headers, payment_rows, overwrite)

    print("[seed] Demo Google Sheet seeding complete.")


if __name__ == "__main__":
    asyncio.run(main())
