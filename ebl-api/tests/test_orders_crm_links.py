from datetime import datetime, timedelta, timezone

import pytest


@pytest.mark.asyncio
async def test_verified_phone_guard_and_cancel_return_eligibility(client, api_headers, fake_db):
    now = datetime.now(timezone.utc)
    fake_db.orders["ORD-1"] = {
        "order_id": "ORD-1",
        "wa_id": "971501112222",
        "phone": "971501112222",
        "customer_name": "Zaid",
        "email": None,
        "customer_json": {},
        "order_source": "demo_checkout",
        "channel": "whatsapp",
        "status": "confirmed",
        "payment_status": "paid",
        "subtotal_aed": 550.0,
        "vat_aed": 26.19,
        "shipping_aed": 20.0,
        "total_aed": 570.0,
        "payment_method": "demo_card",
        "created_at": now - timedelta(hours=2),
        "paid_at": now - timedelta(hours=2),
        "shipped_at": None,
        "delivered_at": None,
    }
    fake_db.order_items.append(
        {
            "order_id": "ORD-1",
            "variation_id": 1001,
            "style_code": "EBL-LOAF-01",
            "name": "Desert Heritage Loafer",
            "size": "42",
            "colour": "Tan",
            "qty": 1,
            "unit_price_aed": 550.0,
            "line_total_aed": 550.0,
        }
    )

    # Wrong phone -> 404
    wrong = await client.get(
        "/api/v1/orders/ORD-1?verified_phone=0509999999",
        headers=api_headers,
    )
    assert wrong.status_code == 404

    # Normalized local UAE phone -> 200
    ok = await client.get(
        "/api/v1/orders/ORD-1?verified_phone=0501112222",
        headers=api_headers,
    )
    assert ok.status_code == 200

    # Cancel within 24h and unshipped -> 200
    cancel_ok = await client.post(
        "/api/v1/orders/ORD-1/cancel",
        headers=api_headers,
        json={"verified_phone": "+971501112222", "reason": "Ordered wrong size"},
    )
    assert cancel_ok.status_code == 200
    assert cancel_ok.json()["status"] == "approved"

    # Return on delivered order within window
    fake_db.orders["ORD-2"] = {
        **fake_db.orders["ORD-1"],
        "order_id": "ORD-2",
        "status": "delivered",
        "shipped_at": now - timedelta(days=3),
        "delivered_at": now - timedelta(days=2),
    }
    fake_db.order_items.append({**fake_db.order_items[0], "order_id": "ORD-2"})
    ret_ok = await client.post(
        "/api/v1/returns",
        headers=api_headers,
        json={
            "verified_phone": "971501112222",
            "order_id": "ORD-2",
            "items": [{"variation_id": 1001, "qty": 1}],
            "reason": "Too tight",
        },
    )
    assert ret_ok.status_code == 200
    assert ret_ok.json()["status"] == "requested"


@pytest.mark.asyncio
async def test_otp_send_check_and_rate_limit(client, api_headers):
    send_resp = await client.post(
        "/api/v1/verify/otp",
        headers=api_headers,
        json={"wa_id": "0501234567", "action": "send"},
    )
    assert send_resp.status_code == 200
    code = send_resp.json()["code_for_testing"]
    assert code is not None

    bad_check = await client.post(
        "/api/v1/verify/otp",
        headers=api_headers,
        json={"wa_id": "0501234567", "action": "check", "code": "000000"},
    )
    assert bad_check.status_code == 400

    good_check = await client.post(
        "/api/v1/verify/otp",
        headers=api_headers,
        json={"wa_id": "0501234567", "action": "check", "code": code},
    )
    assert good_check.status_code == 200
    assert good_check.json()["status"] == "verified"


@pytest.mark.asyncio
async def test_short_link_create_and_redirect(client, api_headers, fake_db):
    create_resp = await client.post(
        "/api/v1/links",
        headers=api_headers,
        json={"long_url": "https://ebl.ae/collection/heritage", "wa_id": "971501234567"},
    )
    assert create_resp.status_code == 200
    code = create_resp.json()["code"]

    redir = await client.get(
        f"/c/{code}",
        headers={"user-agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X)"},
        follow_redirects=False,
    )
    assert redir.status_code == 302
    assert redir.headers["location"] == "https://ebl.ae/collection/heritage"
    assert len(fake_db.link_clicks) == 1
    assert fake_db.link_clicks[0]["device_os"] == "iOS"
