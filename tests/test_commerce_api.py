"""REST regression with the real cookie, CSRF, database and cart service."""

import secrets
from uuid import uuid4

import httpx
import pytest

from interfaces.main import create_app

pytestmark = pytest.mark.anyio
EDIT = "/api/cart/items"
PREVIEW = "/api/orders/preview"
PLACE = "/api/orders/place"
SEARCH = "/api/restaurants/search"
MENU = "/api/restaurants/R001/menu"


async def register(client, budget=3000):
    client.headers.update({"Origin": str(client.base_url).rstrip("/"), "X-Twiggy-CSRF": "1"})
    creds = dict(username=secrets.token_hex(10), password=secrets.token_urlsafe(25))
    address = dict(
        label="Home",
        address_text="Private synthetic location",
        city="Bengaluru",
        latitude=12.975,
        longitude=77.558,
    )
    assert (
        await client.post(
            "/api/auth/signup",
            json=dict(**creds, address=address, diet="veg", allergens=[], budget=budget),
        )
    ).status_code == 201
    assert (await client.post("/api/auth/login", json=creds)).status_code == 204


async def test_guards_and_validation(http):
    assert (await http.get("/api/cart")).status_code == 401
    assert (await http.get(MENU)).status_code == 401
    assert (await http.post(EDIT, json={"dish_id": "D0001"})).status_code == 403
    await register(http)
    for data in [dict(quantity=q) for q in (0, -1, 1.5, True, 100, "2")] + [
        dict(operation="replace"),
        dict(operation="set"),
        dict(max_total=1.234),
        dict(max_total=None),
        dict(user_id=str(uuid4())),
        dict(exclude_allergens=["mystery"]),
        dict(unit_price=1),
    ]:
        assert (await http.post(EDIT, json=dict(dish_id="D0001", **data))).status_code == 422
    assert (await http.post(PREVIEW, json={})).json()["status"] == "empty_cart"
    for payload in [
        {},
        {"high_value_approved": True},
        {"confirmation_id": str(uuid4()), "total": 1},
        {"confirmation_id": str(uuid4()), "high_value_approved": "true"},
    ]:
        assert (await http.post(PLACE, json=payload)).status_code == 422
    assert (await http.post(PLACE, json={"confirmation_id": str(uuid4())})).json() == {
        "status": "confirmation_not_found"
    }


async def test_search_and_menu(http):
    await register(http)
    data = dict(
        query="D2114",
        diet="veg",
        exclude_allergens=["peanut"],
        max_total=300,
        strict_total=True,
        min_spice=4,
        max_eta_minutes=30,
        min_rating=1,
        min_dish_rating=1,
        max_price=280,
    )
    out = (await http.post(SEARCH, json=data)).json()
    assert out["restaurants"][0]["dishes"][0]["basket_eta_minutes"] == 19
    assert (await http.get(MENU + "?eligible_only=false")).json()["restaurants"][0][
        "restaurant_id"
    ] == "R001"
    assert (await http.get("/api/cart")).json()["cart"]["limits"]["max_total"] == "3000.00"
    assert (await http.post(SEARCH, json=dict(data, max_price=271.99))).json()[
        "status"
    ] == "no_match"


async def test_order_and_service_restart(http, app):
    await register(http)
    for key, qty in (("D0001", 5), ("D0005", 1)):
        assert (await http.post(EDIT, json=dict(dish_id=key, quantity=qty))).json()[
            "status"
        ] == "ok"
    receipt = await http.post(PREVIEW, json={})
    assert "Private synthetic" not in receipt.text
    assert receipt.json()["cart"]["total"] == "2001.00"
    payload = {"confirmation_id": receipt.json()["confirmation_id"]}
    assert (await http.post(PLACE, json=payload)).json()["status"] == "requires_high_value_approval"
    other = create_app()
    async with (
        other.router.lifespan_context(other),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=other), base_url=app.state.origin
        ) as client,
    ):
        await register(client)
        assert (await client.get("/api/cart")).json()["cart"]["items"] == []
        assert (await client.post(PLACE, json=payload)).json()["status"] == "confirmation_not_found"
        client.cookies = http.cookies
        placed = (await client.post(PLACE, json=dict(payload, high_value_approved=True))).json()
        assert placed["status"] == "order_placed"
    path = "/api/orders/" + placed["order_id"]
    assert (await http.get(path)).json()["order_status"] == "PLACED"
    assert (await http.post(path + "/cancel")).json()["order_status"] == "CANCELLED"
    assert (await http.post(PLACE, json=payload)).json() == placed


async def test_budget_revision(http):
    await register(http, budget=300)
    data = dict(dish_id="D0001")
    denied = (await http.post(EDIT, json=data)).json()
    assert denied["excess"] == "43.00"
    assert (await http.post(EDIT, json=dict(data, max_total=350))).json()[
        "status"
    ] == "budget_exceeded"
    ok = (
        await http.post(
            EDIT, json=dict(data, max_total=350, revise_limits=True, expected_version=0)
        )
    ).json()
    assert ok["cart"]["limits"]["max_total"] == "350.00"
    assert (await http.get("/api/profile")).json()["budget"] == "300"
    rejected = (await http.post(PREVIEW, json={"max_total": 343, "strict_total": True})).json()
    assert rejected["minimum_reduction"] == "0.01" and "confirmation_id" not in rejected
    for args in ({}, {"max_total": 343}, {"max_total": 343, "strict_total": False}):
        retry = (await http.post(PREVIEW, json=args)).json()
        assert retry["status"] == "budget_exceeded" and "confirmation_id" not in retry
        assert retry["cart"]["limits"]["strict_total"] and retry["version"] == 2
    revision = dict(max_total=343, strict_total=False, expected_version=2, revise_limits=True)
    assert (await http.post(PREVIEW, json=revision)).json()["status"] == "previewed"


async def test_decline_exclusive_to_preview(http):
    await register(http)
    line = {"dish_id": "D0001"}
    before = (await http.post(EDIT, json=line)).json()["cart"]
    confirmation = (await http.post(PREVIEW, json={})).json()["confirmation_id"]
    decline = {"decline_confirmation_id": confirmation}
    for path, extra in [
        (EDIT, line),
        (SEARCH, {}),
        (PLACE, {}),
        (PREVIEW, {"revise_limits": False}),
    ]:
        assert (await http.post(path, json=decline | extra)).status_code == 422
    for _ in range(2):
        assert (await http.post(PREVIEW, json=decline)).json()["status"] == "confirmation_declined"
    assert (await http.get("/api/cart")).json()["cart"] == before
    result = await http.post(PLACE, json={"confirmation_id": confirmation})
    assert result.json()["status"] == "stale_preview"
