"""Assert the published contracts, raw wire semantics and safe validation errors."""

from uuid import uuid4

import pytest
from jsonschema import Draft202012Validator

pytestmark = pytest.mark.anyio


async def test_flat_contracts(mcp_client):
    async with mcp_client() as (_, session, _):
        tools = (await session.list_tools()).tools
        required = {
            "get_menu": ["restaurant_id"],
            "add_to_cart": ["dish_id"],
            "place_order": ["confirmation_id"],
            "track_order": ["order_id"],
            "cancel_order": ["order_id"],
        }
        for tool in tools:
            for schema in (tool.inputSchema, tool.outputSchema):
                Draft202012Validator.check_schema(schema)
                assert schema["type"] == "object" and schema["additionalProperties"] is False
            props = tool.inputSchema["properties"]
            assert (
                not {"owner_id", "user_id", "request", "payload", "params", "address", "total"}
                & props.keys()
            )
            assert ("decline_confirmation_id" in props) == (tool.name == "preview_order")
            assert tool.inputSchema.get("required", []) == required.get(tool.name, [])
            assert all(field["type"] not in ("object", "null") for field in props.values())
            assert tool.description and "INR" in tool.description


async def test_bad_arguments_do_not_echo_or_mutate(mcp_client):
    async with mcp_client() as (call, session, _):
        private = "private-do-not-echo"
        for tool, bad in [
            ("view_cart", dict(user_id=private)),
            ("track_order", dict(order_id=private)),
            ("search_restaurants", dict(min_rating="2")),
            ("search_restaurants", dict(max_total="500")),
            ("search_restaurants", dict(query=None)),
            ("get_menu", dict(restaurant_id="R001", eligible_only="false")),
            ("place_order", dict(confirmation_id=str(uuid4()), high_value_approved="true")),
            ("preview_order", dict(decline_confirmation_id=str(uuid4()), revise_limits=False)),
            ("preview_order", dict(decline_confirmation_id=None)),
            ("add_to_cart", dict(dish_id="D0001", decline_confirmation_id=str(uuid4()))),
            ("add_to_cart", dict(dish_id="D0001", unit_price=1)),
            ("add_to_cart", dict(dish_id="D0001", max_total=1.001)),
            *(
                ("add_to_cart", dict(dish_id="D0001", quantity=x))
                for x in [0, -1, 100, 1.2, True, "2", None]
            ),
        ]:
            response = await session.call_tool(tool, bad)
            assert response.isError and response.structuredContent["status"] == "invalid_arguments"
            assert private not in response.model_dump_json()
        assert (await call("view_cart"))["cart"]["items"] == []


async def test_wire_decimal_and_duplicate_fields(http):
    profile = dict(city="Bengaluru", diet="veg", allergens=[], budget=500)
    bearer = (await http.post("/api/eval/token", json=profile)).json()["token"]
    headers = {
        "Authorization": "Bearer " + bearer,
        "Accept": "application/json, text/event-stream",
        "Content-Type": "application/json",
    }

    async def raw(fields):
        body = (
            '{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"add_to_cart","arguments":{"dish_id":"D0001",'
            + fields
            + "}}}"
        )
        response = await http.post("/mcp", content=body, headers=headers)
        if response.status_code == 400:
            return response.json()["error"]
        return response.json()["result"]["structuredContent"]

    assert (await raw('"quantity":1,"quantity":2'))["code"] == -32600
    for bad in [
        '"max_total":343.001',
        '"max_total":92233720368547758.08',
        '"max_total":NaN',
        '"max_total":true',
    ]:
        assert (await raw(bad))["status"] == "invalid_arguments"
    assert (await raw('"max_total":342.99'))["excess"] == "0.01"
    accepted = await raw(
        '"max_total":92233720368547758.07,"revise_limits":true,"expected_version":0'
    )
    assert accepted["cart"]["limits"]["max_total"] == "92233720368547758.07"
    assert accepted["cart"]["items"][0]["quantity"] == 1


async def test_safe_tool_failure_and_rollback(mcp_client, monkeypatch):
    from sqlalchemy.exc import SQLAlchemyError

    from business_logic import cart

    original = cart.edit

    async def fail(*args, **kwargs):
        await original(*args, **kwargs)
        raise SQLAlchemyError("sensitive fault")

    async with mcp_client() as (call, session, _):
        monkeypatch.setattr(cart, "edit", fail)
        response = await session.call_tool("add_to_cart", {"dish_id": "D0001"})
        assert response.isError and response.structuredContent["status"] == "service_unavailable"
        assert "sensitive fault" not in response.model_dump_json()
        assert (await call("view_cart"))["cart"]["items"] == []


@pytest.mark.parametrize("paise", [199999, 200000, 200001])
async def test_threshold_paise(db, mcp_client, paise):
    from sqlalchemy import select, update

    from persistence.models import Dish

    stmt = update(Dish).where(Dish.id == "D0001")
    with db.begin() as c:
        price = c.scalar(select(Dish.price_paise).where(Dish.id == "D0001"))
        c.execute(stmt.values(price_paise=paise))
    try:
        async with mcp_client() as (call, _, _):
            await call("add_to_cart", dish_id="D0001")
            p = await call("preview_order", "previewed")
            assert p["high_value"] == (paise > 200000)
            args = dict(confirmation_id=p["confirmation_id"])
            if paise > 200000:
                await call("place_order", "requires_high_value_approval", **args)
                args["high_value_approved"] = True
            assert (await call("place_order", "order_placed", **args))["total"] == p["cart"][
                "total"
            ]
    finally:
        with db.begin() as c:
            c.execute(stmt.values(price_paise=price))


@pytest.mark.parametrize(
    "paise,strict,status",
    [
        (29999, True, "ok"),
        (30000, True, "budget_exceeded"),
        (30000, False, "ok"),
        (30001, False, "budget_exceeded"),
    ],
)
async def test_budget_paise(db, mcp_client, paise, strict, status):
    from sqlalchemy import select, update

    from persistence.models import Dish

    stmt = update(Dish).where(Dish.id == "D0001")
    with db.begin() as c:
        price = c.scalar(select(Dish.price_paise).where(Dish.id == "D0001"))
        c.execute(stmt.values(price_paise=paise))
    try:
        async with mcp_client() as (call, _, _):
            await call("add_to_cart", status, dish_id="D0001", max_total=300, strict_total=strict)
    finally:
        with db.begin() as c:
            c.execute(stmt.values(price_paise=price))


@pytest.mark.parametrize(
    "limits,reason",
    [
        (dict(max_eta_minutes=0), "eta_exceeded"),
        (dict(diet="jain"), "diet_conflict"),
        (dict(exclude_allergens=["peanut"]), "allergen_conflict"),
    ],
)
async def test_failed_limits_survive_omission(mcp_client, limits, reason):
    async with mcp_client() as (call, _, _):
        dish = "D1502" if "exclude_allergens" in limits else "D0001"
        await call("add_to_cart", dish_id=dish)
        blocked = await call("preview_order", reason, **limits)
        again = await call("preview_order", reason)
        assert again == blocked and again["version"] == 2 and "confirmation_id" not in again


async def test_malformed_request_is_sanitized(http):
    issued = await http.post(
        "/api/eval/token", json=dict(city="Pune", diet="veg", budget=0, allergens=[])
    )
    headers = {
        "Authorization": "Bearer " + issued.json()["token"],
        "Accept": "application/json, text/event-stream",
    }
    for payload in [
        {"jsonrpc": "private-marker", "method": "tools/list", "id": 1},
        {
            "jsonrpc": "2.0",
            "method": "tools/call",
            "id": 1,
            "params": {"name": "place_order", "arguments": "private-marker"},
        },
    ]:
        response = await http.post("/mcp", headers=headers, json=payload)
        assert "private-marker" not in response.text
        assert "error" in response.json()


async def test_atomic_additions(mcp_client):
    import asyncio

    async with mcp_client(diet="nonveg", allergens=["peanut"]) as (call, _, _):
        batch = dict(dish_id="D0001", additional_dish_ids=["D0005"],
                     additional_quantities=[2], expected_version=0)
        before = await call("view_cart")
        for extra, status in [
            (dict(additional_quantities=[]), "invalid_arguments"),
            (dict(additional_quantities=[True]), "invalid_arguments"),
            (dict(additional_quantities=[1, 2]), "invalid_arguments"),
            (dict(additional_dish_ids=["D0001"]), "invalid_arguments"),
            (dict(operation="switch"), "invalid_arguments"),
            (dict(additional_dish_ids=["D0026"]), "restaurant_mismatch"),
            (dict(additional_dish_ids=["D0010"]), "allergen_conflict"),
            (dict(max_total=915, strict_total=True), "budget_exceeded"),
            (dict(max_eta_minutes=1), "eta_exceeded"),
        ]:
            await call("add_to_cart", status, **(batch | extra))
            assert await call("view_cart") == before
        results = await asyncio.gather(*(call("add_to_cart", None, **batch) for _ in range(2)))
        assert sorted(r["status"] for r in results) == ["ok", "stale_cart"]
        cart = (await call("view_cart"))["cart"]
        assert cart["version"] == 1 and cart["total"] == "915.00"
        assert [i["quantity"] for i in cart["items"]] == [1, 2]
        await call("add_to_cart", "invalid_quantity", **(batch | dict(
            expected_version=1, additional_quantities=[99])))
        assert (await call("view_cart"))["cart"] == cart
