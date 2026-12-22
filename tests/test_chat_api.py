import asyncio
import json
from uuid import uuid4

import httpx
import pytest

pytestmark = pytest.mark.anyio


async def test_browser_auth_and_contract(chat, app):
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url=app.state.origin
    ) as stranger:
        assert (await stranger.get("/api/chat")).status_code == 401
    body = dict(event_id=str(uuid4()), expected_revision=0, message="yes")
    assert (
        await chat.http.post(
            "/api/chat", headers={"Origin": "https://untrusted.invalid"}, json=body
        )
    ).status_code == 403
    for extra in [
        dict(user_id=str(uuid4())),
        dict(confirmation_id=str(uuid4())),
        dict(high_value_approved=True),
        dict(message="a" * 1501),
        dict(action="approve"),
    ]:
        assert (await chat.http.post("/api/chat", json={**body, **extra})).status_code == 422
    stale = dict(body, expected_revision=4)
    assert (await chat.http.post("/api/chat", json=stale)).status_code == 409


async def test_stream_and_cookies(chat, app):
    await chat.send("add D0001")
    kinds = [e["type"] for e in chat.events]
    assert kinds[0] == "turn_started" and kinds[-1] == "turn_completed"
    assert kinds.count("tool_started") == kinds.count("tool_finished") == 4
    assert kinds.index("preview_ready") < kinds.index("approval_required")
    assert await app.state.identity.web_active(
        await app.state.identity.resolve(chat.http.cookies[app.state.cookie], "web")
    )
    assert (await chat.http.post("/api/auth/logout")).status_code == 204
    assert (await chat.http.get("/api/chat")).status_code == 401


async def test_stream_recovery_two_tabs(chat):
    await chat.send("add D2114")
    body = dict(expected_revision=1, message="yes")
    replies = await asyncio.gather(
        *(chat.http.post("/api/chat", json=dict(body, event_id=str(uuid4()))) for _ in range(2))
    )
    assert sorted(r.status_code for r in replies) == [200, 409]
    state = (await chat.http.get("/api/chat")).json()
    assert state["conversation"]["state"] == "ORDER_PLACED"
    assert state["order"]["total"] == "272.00" and not state["cart"]["items"]
    assert not state["conversation"]["decision_id"]


async def test_no_approval_from_options(chat):
    b = await chat.send("menu R007")
    assert b["state"] == "AWAITING_SELECTION"
    c = await chat.send("the second one")
    assert c["state"] == "AWAITING_CONFIRMATION"
    assert c["preview"]["cart"]["items"][0]["dish_id"] == b["options"][1]["dish_id"]
    assert "place_order" not in chat.tools()
    assert "description" not in json.dumps(chat.events)
