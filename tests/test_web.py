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
    session = (await chat.http.get("/api/session")).json()
    assert session["account_kind"] == "registered"
    assert session["remaining_inference_turns"] is None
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


async def test_order_history_and_push(chat, app, db):
    from sqlalchemy import update
    from persistence.models import Order

    await chat.send("add D2114")
    result = await chat.send("yes")
    key = result["order_id"]
    with db.begin() as conn:
        conn.execute(update(Order).where(Order.id == key).values(status="DELIVERED"))
    page = (await chat.http.get("/api/orders")).json()
    assert len(page["orders"]) == 1 and not page["more"]
    assert page["orders"][0]["order_id"] == key
    stream = await chat.http.get(f"/api/orders/{key}/events")
    assert stream.headers["content-type"].startswith("text/event-stream")
    assert "DELIVERED" in stream.text and "event: order_changed" in stream.text
    assert (await chat.http.get(f"/api/orders/{uuid4()}/events")).status_code == 404
    assert app.state.engine.pool.checkedout() == 0


async def test_lost_order_resolves_by_exact_confirmation(chat, monkeypatch):
    from mcp import ClientSession
    original = ClientSession.call_tool
    sent = []

    async def interrupt(self, name, *args, **kwargs):
        result = await original(self, name, *args, **kwargs)
        if name == "place_order":
            sent.append(result.structuredContent["order_id"])
            raise TimeoutError
        return result

    monkeypatch.setattr(ClientSession, "call_tool", interrupt)
    await chat.send("add D2114")
    body = dict(event_id=str(uuid4()), expected_revision=chat.rev, message="yes")
    assert "recoverable_error" in (await chat.http.post("/api/chat", json=body)).text
    current = (await chat.http.get("/api/chat")).json()
    assert current["matched_order_id"] == current["order"]["order_id"] == sent[0]
    chat.rev = current["conversation"]["revision"]
    assert (await chat.send("track"))["state"] == "ORDER_PLACED"
    assert chat.tools() == ["track_order"] and len(sent) == 1


async def test_user_switch_marker_rejects_stale_actions(chat):
    r = await chat.http.post("/api/chat", headers={"X-Twiggy-Session":"old-session"},
        json=dict(event_id=str(uuid4()), expected_revision=0, message="add D2114"))
    assert r.status_code == 401
    assert not (await chat.http.get("/api/cart")).json()["cart"]["items"]


async def test_pending_constraints_apply_to_manual_edits(chat):
    await chat.send("under 300 within 30 minutes no tree nuts")
    snapshot = (await chat.http.get("/api/chat")).json()
    effective = snapshot["effective_limits"]
    assert effective["max_eta_minutes"] == 30
    assert effective["strict_total"] and "tree_nut" in effective["exclude_allergens"]
    await chat.send(basket_edit={"dish_id":"D2107", "expected_version":0})
    assert not chat.events[-1]["usage"]
    assert not (await chat.http.get("/api/cart")).json()["cart"]["items"]


async def test_static_boundaries(chat):
    from interfaces.web import DIST
    if not DIST.exists():
        pytest.skip("Run npm run build to check the production bundle")
    for route in ("/","/genie","/orders","/restaurants/R085","/profile/connections"):
        response = await chat.http.get(route)
        assert response.status_code == 200 and "text/html" in response.headers["content-type"]
        assert "frame-ancestors 'none'" in response.headers["content-security-policy"]
    for route in ("/api/unknown", "/mcp/", "/assets/missing.js"):
        assert (await chat.http.get(route)).status_code == 404
