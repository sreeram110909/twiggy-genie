from uuid import uuid4

import pytest

pytestmark = pytest.mark.anyio


async def test_manual_and_agent_share_constraints(chat):
    first = await chat.send(basket_edit=dict(
        dish_id="D2114", expected_version=0, max_total=300, strict_total=True))
    assert first["preview"]["cart"]["total"] == "272.00"
    assert not chat.events[-1]["usage"]
    blocked = await chat.send(basket_edit=dict(
        dish_id="D2114", expected_version=1, operation="set", quantity=2))
    assert not blocked["preview"]
    assert any(e["type"] == "blocked" for e in chat.events)
    fresh = (await chat.http.get("/api/chat")).json()
    assert fresh["cart"]["total"] == "272.00"
    await chat.send(action="approve", decision_id=first["decision_id"])
    assert not chat.tools()
    assert (await chat.http.post("/api/chat", json=dict(
        event_id=str(uuid4()), expected_revision=chat.rev, message="yes",
        basket_edit=dict(dish_id="D2114", expected_version=1)
    ))).status_code == 422


async def test_web_limits_and_session(chat):
    session = (await chat.http.get("/api/auth/session")).json()
    assert session["account_kind"] == "registered"
    assert session["remaining_inference_turns"] == 4
    await chat.send("under 200")
    result = (await chat.http.post("/api/restaurants/search", json={"max_total": 800})).json()
    assert result["limits"]["max_total"] == "200.00"
    assert result["limits"]["strict_total"]
    menu = (await chat.http.get("/api/restaurants/R085/menu")).json()
    assert menu["limits"]["max_total"] == "200.00"


async def test_preview_replaced_from_another_client(chat):
    await chat.send("add D2114")
    assert (await chat.http.post("/api/orders/preview", json={})).json()["status"] == "previewed"
    snapshot = (await chat.http.get("/api/chat")).json()
    assert snapshot["receipt_status"] == "stale"
    assert snapshot["conversation"]["preview"] is None
