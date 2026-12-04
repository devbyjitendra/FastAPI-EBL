import pytest


@pytest.mark.asyncio
async def test_catalog_options_filters_in_stock(client, api_headers):
    resp = await client.get(
        "/api/v1/catalog/options?slot=colour&who_for=Men",
        headers=api_headers,
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["slot"] == "colour"
    assert data["matching_products"] == 1
    assert data["options"][0]["id"] == "Brown"
    assert data["skip"] is True


@pytest.mark.asyncio
async def test_nearest_store_haversine(client, api_headers):
    # Coordinates near Dubai Mall
    resp = await client.get(
        "/api/v1/catalog/stores/nearest?lat=25.20&lng=55.28&limit=2",
        headers=api_headers,
    )
    assert resp.status_code == 200
    stores = resp.json()["stores"]
    assert len(stores) == 2
    assert stores[0]["store_id"] == "STR_DXB_MALL"
    assert stores[0]["distance_km"] < stores[1]["distance_km"]


@pytest.mark.asyncio
async def test_basket_stock_checks(client, api_headers):
    # Out-of-stock variant 1002 -> 409
    resp_oos = await client.post(
        "/api/v1/commerce/basket/971501234567/items",
        headers=api_headers,
        json={"variation_id": 1002, "qty": 1},
    )
    assert resp_oos.status_code == 409

    # In-stock variant 1001 -> 200
    resp_ok = await client.post(
        "/api/v1/commerce/basket/971501234567/items",
        headers=api_headers,
        json={"variation_id": 1001, "qty": 2},
    )
    assert resp_ok.status_code == 200
    assert resp_ok.json()["cart_count"] == 2
    assert resp_ok.json()["subtotal"] == 1100.0

    # Exceeding available stock (5) -> 409
    resp_over = await client.post(
        "/api/v1/commerce/basket/971501234567/items",
        headers=api_headers,
        json={"variation_id": 1001, "qty": 4},
    )
    assert resp_over.status_code == 409
