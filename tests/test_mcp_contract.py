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
        return (await http.post("/mcp", content=body, headers=headers)).json()["result"][
            "structuredContent"
        ]

    for bad in [
        '"quantity":1,"quantity":2',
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
