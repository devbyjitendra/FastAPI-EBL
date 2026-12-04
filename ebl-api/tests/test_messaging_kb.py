import pytest


@pytest.mark.asyncio
async def test_messaging_render_success_and_errors(client, api_headers):
    # Success with scalar escaping and raw JSON list
    resp = await client.post(
        "/api/v1/messaging/render",
        headers=api_headers,
        json={
            "payload_id": "P_WELCOME",
            "values": {"name": 'Aisha "VIP"', "items": [{"id": 1, "title": "Loafer"}]},
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["body"] == 'Hello Aisha "VIP"!'
    assert data["items"] == [{"id": 1, "title": "Loafer"}]

    # Unfilled placeholder -> 422
    resp_missing = await client.post(
        "/api/v1/messaging/render",
        headers=api_headers,
        json={"payload_id": "P_WELCOME", "values": {"name": "Aisha"}},
    )
    assert resp_missing.status_code == 422

    # Inactive payload -> 422
    resp_inactive = await client.post(
        "/api/v1/messaging/render",
        headers=api_headers,
        json={"payload_id": "P_INACTIVE", "values": {}},
    )
    assert resp_inactive.status_code == 422


@pytest.mark.asyncio
async def test_messaging_routes_resolve(client, api_headers):
    resp = await client.get(
        "/api/v1/messaging/routes/resolve?id=go:N_2|who_for=Men|occasion=Eid",
        headers=api_headers,
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["route_id"] == "go:N_2"
    assert data["payload_ids"] == ["P_CAT_LIST"]
    assert data["save_to_session"]["who_for"] == "Men"
    assert data["filters"]["occasion"] == "Eid"

    # Prefix match add_*
    resp_prefix = await client.get(
        "/api/v1/messaging/routes/resolve?id=add_1001",
        headers=api_headers,
    )
    assert resp_prefix.status_code == 200
    assert resp_prefix.json()["payload_ids"] == ["P_ADDED"]


@pytest.mark.asyncio
async def test_kb_match(client, api_headers):
    resp = await client.post(
        "/api/v1/kb/match",
        headers=api_headers,
        json={"text": "Looking for brown men loafers size 42 under 700 for a gift, how is delivery?"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["intent"] == "shipping_info"
    assert data["slots"]["who_for"] == "Men"
    assert data["slots"]["colour"] == "Brown"
    assert data["slots"]["size"] == "42"
    assert data["slots"]["budget_max"] == 700
    assert data["slots"]["is_gift"] is True
