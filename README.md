# EBL WhatsApp Sales Chatbot API

Production FastAPI backend powering the **EBL** (UAE camel-leather retail brand) WhatsApp sales chatbot.

## Architecture Overview

- **No in-chat checkout or payment**: The chatbot builds a basket in chat, collects delivery details, and calls `POST /api/v1/commerce/checkout-sessions` to generate a single-use, time-limited checkout URL (`/checkout/{token}`).
- **Store Adapter (`STORE_MODE`)**:
  - `sheets` (active): Catalog, KB, CRM, carts, and checkout orders in **Supabase Postgres** (`asyncpg` with `statement_cache_size=0`), plus inventory, mock orders, shipments, returns, refunds, shipping rates, promotions, coupons, store hours, and appointment slots in **Google Sheets** (read-only service-account scope with in-memory TTL cache).
  - `woocommerce` (stub): `WooStore` raises `NotImplementedError("WooCommerce not connected yet")`; checkout URLs switch to `https://ebl.ae/?ebl_cart={token}` so WordPress can call `GET /api/v1/commerce/checkout-sessions/{token}`.
- **Payment Adapter (`PAYMENT_MODE`)**:
  - `demo`: "Pay now (demo)" button creates the order immediately (`order_source='demo_checkout'`), marks the session used and cart converted, logs a `purchase` CRM event (+10 points, stage `won`), and triggers `services/events.on_order_paid(order_id)`.
  - `stripe_test`: Redirects to Stripe Checkout (test mode) and confirms payment via `POST /webhooks/stripe`.
- **Schema Integrity**: All tables and columns in `sql/schema.sql` match the provided Supabase specification exactly (no invented columns; no `ALTER TABLE` needed).

---

## 1. Local Setup

```bash
cd ebl-api
python3.12 -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env
```

Edit `.env`:
- `DATABASE_URL`: Supabase Postgres connection string (use **Transaction pooler** port `6543` for PgBouncer).
- `API_KEY`: Shared secret required in `x-api-key` for `/api/v1/*` routes.
- `GSHEET_ID`: Google Spreadsheet ID from `https://docs.google.com/spreadsheets/d/<GSHEET_ID>/edit`.
- `GOOGLE_SERVICE_ACCOUNT_JSON`: Relative or absolute path to your service-account JSON (e.g. `./credentials.json`).

---

## 2. Supabase Database Setup & CSV Import Order

1. Open Supabase **SQL Editor** and run [`ebl-api/sql/schema.sql`](ebl-api/sql/schema.sql).
2. Import your CSVs in **parent → child** order so foreign keys succeed:
   1. `config.settings`, `config.lead_signals`, `config.chatwoot_queues`
   2. `kb.intents` → `kb.faqs` → `kb.training_utterances`
   3. `kb.policies`, `kb.escalation_rules`, `kb.complaint_categories`, `kb.guardrails`, `kb.journey_slots`, `kb.slot_synonyms`, `kb.journey_replies`
   4. `messaging.payload_library`, `messaging.wa_templates`, `messaging.flows`, `messaging.journey_routes`
   5. `catalog.products` → `catalog.product_variants`
   6. `catalog.categories`, `catalog.stores`, `catalog.events_calendar`

---

## 3. Google Sheets Mock Setup

1. Open your Google Sheet and click **Share**.
2. Add the `client_email` from your `credentials.json` as **Editor** (needed for `seed_demo.py`; the API itself uses read-only scope).
3. Run the seed script from `ebl-api/`:
   ```bash
   python scripts/seed_demo.py
   ```
   *(Set `SEED_OVERWRITE=true` to overwrite existing tabs.)*

---

## 4. Run Locally & Tests

```bash
uvicorn app.main:app --reload --port 8000
# OpenAPI Docs: http://localhost:8000/docs
```

Run the test suite (uses mocked DB & Sheets, no internet calls):
```bash
pytest -v
```

---

## 5. End-to-End Flow: Chat → Basket → Checkout Session → Pay

1. **Discover options & search**: `GET /api/v1/catalog/options?slot=who_for` → `GET /api/v1/catalog/products/search?who_for=Men&size=42`
2. **Add to basket**: `POST /api/v1/commerce/basket/971501234567/items` with `{"variation_id": 1001, "qty": 1}`
3. **Create checkout session**: `POST /api/v1/commerce/checkout-sessions` with customer delivery details → returns `{checkout_url, token, expires_at, summary}`
4. **Customer opens link**: `GET /checkout/{token}` (re-validates live stock & prices, logs `link_clicked` +3 pts, shows pre-filled details + "Edit details" toggle)
5. **Customer pays**: `POST /checkout/{token}/pay` → creates `commerce.orders` + `commerce.order_items`, marks session used & cart `converted`, records `purchase` (+10 pts, stage `won`), triggers `on_order_paid(order_id)`, and redirects to `/checkout/{token}/thank-you`.

---

## 6. Example `curl` Commands

Set variables:
```bash
BASE=http://localhost:8000
KEY=change-me-in-production
```

### Health
```bash
curl -s "$BASE/health"
```

### Catalog & Journey
```bash
curl -s -H "x-api-key: $KEY" "$BASE/api/v1/catalog/options?slot=colour&who_for=Men"
curl -s -H "x-api-key: $KEY" "$BASE/api/v1/catalog/products/search?who_for=Men&limit=5"
curl -s -H "x-api-key: $KEY" "$BASE/api/v1/catalog/products/EBL-LOAF-01"
curl -s -H "x-api-key: $KEY" "$BASE/api/v1/catalog/products/EBL-LOAF-01/variants?size=42"
curl -s -H "x-api-key: $KEY" "$BASE/api/v1/catalog/products/EBL-LOAF-01/media"
curl -s -H "x-api-key: $KEY" "$BASE/api/v1/catalog/products/EBL-LOAF-01/size-guide?usual_size=42"
curl -s -H "x-api-key: $KEY" "$BASE/api/v1/catalog/variants/1001/price"
curl -s -H "x-api-key: $KEY" "$BASE/api/v1/catalog/products/EBL-LOAF-01/related?limit=3"
curl -s -H "x-api-key: $KEY" "$BASE/api/v1/catalog/products/EBL-LOAF-01/alternatives?size=42"
curl -s -H "x-api-key: $KEY" "$BASE/api/v1/catalog/products/compare?codes=EBL-LOAF-01,EBL-LOAF-02"
curl -s -H "x-api-key: $KEY" "$BASE/api/v1/catalog/categories?who_for=Men"
curl -s -H "x-api-key: $KEY" "$BASE/api/v1/catalog/stores?city=Dubai"
curl -s -H "x-api-key: $KEY" "$BASE/api/v1/catalog/stores/nearest?lat=25.1972&lng=55.2796&limit=3"
curl -s -H "x-api-key: $KEY" "$BASE/api/v1/catalog/stores/STR_DXB_MALL"
curl -s -H "x-api-key: $KEY" "$BASE/api/v1/catalog/stores/STR_DXB_MALL/hours"
curl -s -H "x-api-key: $KEY" "$BASE/api/v1/catalog/stores/STR_DXB_MALL/slots"
curl -s -H "x-api-key: $KEY" "$BASE/api/v1/catalog/events?city=Dubai"
curl -s -H "x-api-key: $KEY" "$BASE/api/v1/catalog/events/EVT_01"
curl -s -H "x-api-key: $KEY" "$BASE/api/v1/contact-channels"
curl -s "$BASE/api/v1/catalog/feed.csv?key=$KEY"
```

### Inventory
```bash
curl -s -H "x-api-key: $KEY" "$BASE/api/v1/inventory/stock?variation_id=1001&channel=all"
curl -s -H "x-api-key: $KEY" "$BASE/api/v1/inventory/stores?variation_id=1001"
curl -s -H "x-api-key: $KEY" "$BASE/api/v1/inventory/restock?variation_id=1002"
curl -s -X POST -H "x-api-key: $KEY" -H "Content-Type: application/json" \
  -d '{"wa_id":"971501234567","variation_id":1002,"consent":true}' \
  "$BASE/api/v1/inventory/notify"
```

### Basket, Quote & Checkout
```bash
curl -s -H "x-api-key: $KEY" "$BASE/api/v1/commerce/basket/971501234567"
curl -s -X POST -H "x-api-key: $KEY" -H "Content-Type: application/json" \
  -d '{"variation_id":1001,"qty":1}' \
  "$BASE/api/v1/commerce/basket/971501234567/items"
curl -s -X PATCH -H "x-api-key: $KEY" -H "Content-Type: application/json" \
  -d '{"qty":2}' \
  "$BASE/api/v1/commerce/basket/971501234567/items/1001"
curl -s -X DELETE -H "x-api-key: $KEY" "$BASE/api/v1/commerce/basket/971501234567/items/1001"
curl -s -X DELETE -H "x-api-key: $KEY" "$BASE/api/v1/commerce/basket/971501234567"
curl -s -X POST -H "x-api-key: $KEY" -H "Content-Type: application/json" \
  -d '{"wa_id":"971501234567","city":"Dubai","coupon_code":"EBL10"}' \
  "$BASE/api/v1/commerce/quote"
curl -s -X POST -H "x-api-key: $KEY" -H "Content-Type: application/json" \
  -d '{"wa_id":"971501234567","customer":{"name":"Aisha","phone":"0501234567","address":"Villa 14","city":"Dubai","country":"AE"}}' \
  "$BASE/api/v1/commerce/checkout-sessions"
curl -s -H "x-api-key: $KEY" "$BASE/api/v1/commerce/checkout-sessions/<TOKEN>"
```

### Pricing & Shipping
```bash
curl -s -H "x-api-key: $KEY" "$BASE/api/v1/pricing/promotions"
curl -s -H "x-api-key: $KEY" "$BASE/api/v1/pricing/coupons/EBL10?subtotal=550"
curl -s -H "x-api-key: $KEY" "$BASE/api/v1/pricing/coupons?public=true"
curl -s -H "x-api-key: $KEY" "$BASE/api/v1/pricing/payment-methods?channel=online"
curl -s -H "x-api-key: $KEY" "$BASE/api/v1/shipping/estimate?city=Dubai"
curl -s -H "x-api-key: $KEY" "$BASE/api/v1/shipping/countries"
```

### Orders & After-Sales
```bash
curl -s -H "x-api-key: $KEY" "$BASE/api/v1/orders?verified_phone=0500001001"
curl -s -H "x-api-key: $KEY" "$BASE/api/v1/orders/EBL-MOCK-1001?verified_phone=0500001001"
curl -s -H "x-api-key: $KEY" "$BASE/api/v1/orders/EBL-MOCK-1001/tracking?verified_phone=0500001001"
curl -s -H "x-api-key: $KEY" "$BASE/api/v1/orders/EBL-MOCK-1001/invoice?verified_phone=0500001001"
curl -s -X POST -H "x-api-key: $KEY" -H "Content-Type: application/json" \
  -d '{"verified_phone":"0500001001","reason":"Ordered wrong size"}' \
  "$BASE/api/v1/orders/EBL-MOCK-1001/cancel"
curl -s -X POST -H "x-api-key: $KEY" -H "Content-Type: application/json" \
  -d '{"verified_phone":"0500001001","change_type":"address","new_details":{"city":"Abu Dhabi"}}' \
  "$BASE/api/v1/orders/EBL-MOCK-1001/change-requests"
curl -s -X POST -H "x-api-key: $KEY" -H "Content-Type: application/json" \
  -d '{"verified_phone":"0500001001","order_id":"EBL-MOCK-1001","items":[{"variation_id":1001,"qty":1}],"reason":"Too tight"}' \
  "$BASE/api/v1/returns"
curl -s -H "x-api-key: $KEY" "$BASE/api/v1/returns?order_id=EBL-MOCK-1001&verified_phone=0500001001"
curl -s -H "x-api-key: $KEY" "$BASE/api/v1/refunds?order_id=EBL-MOCK-1001&verified_phone=0500001001"
curl -s -H "x-api-key: $KEY" "$BASE/api/v1/payments?order_id=EBL-MOCK-1001&verified_phone=0500001001"
curl -s -H "x-api-key: $KEY" "$BASE/api/v1/store-credit?verified_phone=0500001001"
```

### CRM, OTP, KB, Messaging, Config, Support & Links
```bash
curl -s -H "x-api-key: $KEY" "$BASE/api/v1/crm/customers/971501234567"
curl -s -X PUT -H "x-api-key: $KEY" -H "Content-Type: application/json" -d '{"city":"Dubai"}' "$BASE/api/v1/crm/customers/971501234567"
curl -s -H "x-api-key: $KEY" "$BASE/api/v1/crm/sessions/971501234567"
curl -s -X PUT -H "x-api-key: $KEY" -H "Content-Type: application/json" -d '{"slots":{"who_for":"Men"}}' "$BASE/api/v1/crm/sessions/971501234567"
curl -s -X DELETE -H "x-api-key: $KEY" "$BASE/api/v1/crm/sessions/971501234567/slots"
curl -s -X POST -H "x-api-key: $KEY" -H "Content-Type: application/json" -d '{"wa_id":"971501234567","event_type":"product_viewed","style_code":"EBL-LOAF-01"}' "$BASE/api/v1/crm/events"
curl -s -X POST -H "x-api-key: $KEY" -H "Content-Type: application/json" -d '{"wa_id":"971501234567","lead_type":"purchase_intent"}' "$BASE/api/v1/crm/leads"
curl -s -X PATCH -H "x-api-key: $KEY" -H "Content-Type: application/json" -d '{"stage":"hot"}' "$BASE/api/v1/crm/leads/LEAD_123"
curl -s -X POST -H "x-api-key: $KEY" -H "Content-Type: application/json" -d '{"wa_id":"971501234567","purpose":"marketing","status":"granted"}' "$BASE/api/v1/crm/consent"
curl -s -X POST -H "x-api-key: $KEY" -H "Content-Type: application/json" -d '{"wa_id":"971501234567","action":"send"}' "$BASE/api/v1/verify/otp"

curl -s -H "x-api-key: $KEY" "$BASE/api/v1/kb/faqs/FAQ_01"
curl -s -H "x-api-key: $KEY" "$BASE/api/v1/kb/faqs?intent=shipping_info"
curl -s -H "x-api-key: $KEY" "$BASE/api/v1/kb/policies/POL_RETURN"
curl -s -H "x-api-key: $KEY" "$BASE/api/v1/kb/journey/product_discovery"
curl -s -H "x-api-key: $KEY" "$BASE/api/v1/kb/synonyms?slot=colour"
curl -s -H "x-api-key: $KEY" "$BASE/api/v1/kb/replies/REP_01"
curl -s -X POST -H "x-api-key: $KEY" -H "Content-Type: application/json" -d '{"text":"brown men loafers size 42"}' "$BASE/api/v1/kb/match"

curl -s -X POST -H "x-api-key: $KEY" -H "Content-Type: application/json" -d '{"payload_id":"P_WELCOME","values":{"name":"Aisha"}}' "$BASE/api/v1/messaging/render"
curl -s -H "x-api-key: $KEY" "$BASE/api/v1/messaging/routes/resolve?id=go:N_2|who_for=Men"
curl -s -H "x-api-key: $KEY" "$BASE/api/v1/config/settings"

curl -s -X POST -H "x-api-key: $KEY" -H "Content-Type: application/json" -d '{"wa_id":"971501234567","issue_type":"damaged_item","description":"Scuff on heel"}' "$BASE/api/v1/support/tickets"
curl -s -H "x-api-key: $KEY" "$BASE/api/v1/support/tickets/TKT-1234?verified_phone=0501234567"
curl -s -X POST -H "x-api-key: $KEY" -H "Content-Type: application/json" -d '{"long_url":"https://ebl.ae/collection/heritage","wa_id":"971501234567"}' "$BASE/api/v1/links"
```

---

## 7. AWS EC2 Deployment (Gunicorn + systemd + Nginx + Certbot)

1. Provision an Ubuntu 24.04 EC2 instance, install Python 3.12, Nginx, and Certbot:
   ```bash
   sudo apt update && sudo apt install -y python3.12 python3.12-venv nginx certbot python3-certbot-nginx
   ```
2. Clone/copy `ebl-api/` to `/opt/ebl-api`, create `.venv`, install `requirements.txt`, and configure `.env` + `credentials.json`.
3. Install the systemd unit:
   ```bash
   sudo cp deploy/ebl-api.service /etc/systemd/system/ebl-api.service
   sudo systemctl daemon-reload
   sudo systemctl enable --now ebl-api
   ```
4. Configure Nginx and HTTPS with Certbot:
   ```bash
   sudo cp deploy/nginx.conf /etc/nginx/sites-available/ebl-api
   sudo sed -i 's/api.yourdomain.ae/api.ebl.ae/g' /etc/nginx/sites-available/ebl-api
   sudo ln -s /etc/nginx/sites-available/ebl-api /etc/nginx/sites-enabled/
   sudo nginx -t && sudo systemctl reload nginx
   sudo certbot --nginx -d api.ebl.ae
   ```
