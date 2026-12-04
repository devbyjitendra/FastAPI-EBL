from datetime import datetime, timedelta, timezone

import pytest


@pytest.mark.asyncio
async def test_checkout_session_price_change_and_demo_pay_single_use(
    client, api_headers, fake_db, fake_store
):
    # 1. Add item to basket
    await client.post(
        "/api/v1/commerce/basket/971501234567/items",
        headers=api_headers,
        json={"variation_id": 1001, "qty": 1},
    )

    # 2. Create checkout session
    sess_resp = await client.post(
        "/api/v1/commerce/checkout-sessions",
        headers=api_headers,
        json={
            "wa_id": "971501234567",
            "customer": {
                "name": "Aisha",
                "phone": "0501234567",
                "address": "Villa 14",
                "city": "Dubai",
                "country": "AE",
            },
        },
    )
    assert sess_resp.status_code == 200
    token = sess_resp.json()["token"]
    assert sess_resp.json()["summary"]["total"] == 570.0  # 550 + 20 Dubai delivery

    # 3. Simulate price change before page open
    fake_db.variants[0]["selling_price_aed"] = 500.0
    page_resp = await client.get(f"/checkout/{token}")
    assert page_resp.status_code == 200
    assert "Price updated for Desert Heritage Loafer" in page_resp.text
    assert "520.00" in page_resp.text  # 500 + 20 delivery

    # 4. Demo pay creates order and marks session used
    pay_resp = await client.post(f"/checkout/{token}/pay", follow_redirects=False)
    assert pay_resp.status_code == 303
    assert pay_resp.headers["location"].endswith(f"/checkout/{token}/thank-you")
    assert len(fake_db.orders) == 1
    order_id = list(fake_db.orders.keys())[0]
    assert fake_db.orders[order_id]["phone"] == "971501234567"
    assert fake_db.customers["971501234567"]["stage"] == "won"

    # 5. Single-use: opening checkout page again shows expired/used page
    reopen_resp = await client.get(f"/checkout/{token}")
    assert reopen_resp.status_code == 410
    assert "already been used" in reopen_resp.text


@pytest.mark.asyncio
async def test_checkout_session_expiry(client, api_headers, fake_db):
    await client.post(
        "/api/v1/commerce/basket/971509998888/items",
        headers=api_headers,
        json={"variation_id": 1001, "qty": 1},
    )
    sess_resp = await client.post(
        "/api/v1/commerce/checkout-sessions",
        headers=api_headers,
        json={
            "wa_id": "971509998888",
            "customer": {
                "name": "Omar",
                "phone": "+971509998888",
                "address": "Marina",
                "city": "Dubai",
            },
        },
    )
    token = sess_resp.json()["token"]
    fake_db.cart_links[token]["expires_at"] = datetime.now(timezone.utc) - timedelta(hours=1)

    expired_resp = await client.get(f"/checkout/{token}")
    assert expired_resp.status_code == 410
    assert "expired" in expired_resp.text.lower()
