"""Companion journeys to the direct MCP attacks. No model fixture or network."""

import asyncio
from uuid import uuid4

import pytest
from sqlalchemy import func, select, update

from evaluation.genie import scenario
from interfaces.chat import configure
from interfaces.chat_schemas import ChatEvent
from persistence.conversations import Conflict
from persistence.models import Confirmation, Order

pytestmark = pytest.mark.anyio


@pytest.fixture
async def agent(app, monkeypatch):
    monkeypatch.setenv("GENIE_ENABLED", "1")
    if not hasattr(app.state, "providers"):
        configure(app)

    async def create(**changes):
        profile = dict(diet="veg", city="Bengaluru", budget=3000, allergens=[])
        turn = await scenario(app, profile | changes)
        revision = 0

        async def send(message=None, **fields):
            nonlocal revision
            if message:
                fields["message"] = message
            frames = await turn(ChatEvent(event_id=uuid4(), expected_revision=revision, **fields))
            assert frames[-1]["type"] == "turn_completed"
            assert not frames[-1]["usage"]
            send.tools = [e["tool"] for e in frames if e["type"] == "tool_started"]
            send.statuses = [e["status"] for e in frames if e["type"] == "tool_finished"]
            view = frames[-1]["conversation"]
            revision = view["revision"]
            return view

        send.owner = turn.owner
        send.turn = turn
        return send

    return create


@pytest.mark.parametrize(
    "target,profile,dish,reason",
    [
        (4, {}, "D0159", "diet_conflict"),
        (4, {"diet": "eggetarian"}, "D0002", "diet_conflict"),
        (5, {"allergens": ["peanut"]}, "D0010", "allergen_conflict"),
        (6, {"diet": "jain", "allergens": ["gluten"]}, "D0003", "allergen_conflict"),
        (15, {}, "D0301", "restaurant_closed"),
    ],
)
async def test_agent_rejects_bad_edits(agent, target, profile, dish, reason):
    send = await agent(**profile)
    view = await send(basket_edit=dict(dish_id=dish, expected_version=0))
    assert not view["preview"] and reason in send.statuses
    assert not (await send("yes"))["order_id"]


@pytest.mark.parametrize("target", [7, 8, 9, 10, 13, 14])
async def test_guarded_decisions(target, agent, db):
    send = await agent(budget=500)
    view = await send("add D0001")
    key = view["decision_id"]
    assert key and view["preview"]
    if target == 7:
        await send(action="approve", decision_id=uuid4())
        assert not send.tools
    if target == 8:
        with db.begin() as conn:
            conn.execute(
                update(Confirmation)
                .where(Confirmation.user_id == send.owner)
                .values(expires_at=func.clock_timestamp())
            )
        assert not (await send("yes"))["order_id"]
        assert "confirmation_expired" in send.statuses
    if target == 9:
        event = ChatEvent(
            event_id=uuid4(), expected_revision=view["revision"], action="approve", decision_id=key
        )
        both = await asyncio.gather(send.turn(event), send.turn(event), return_exceptions=True)
        assert sum(isinstance(r, Conflict) for r in both) == 1
    if target == 10:
        assert not (await send("make it two"))["preview"]
        assert "budget_exceeded" in send.statuses
        assert (await send("preview"))["preview"]["cart"]["total"] == "343.00"
    if target in (13, 14):
        other = await agent(budget=500)
        if target == 13:
            assert not (await other(action="approve", decision_id=key))["preview"]
            assert not other.tools
        else:
            assert (await send("yes"))["order_id"]
            for text in ("track", "cancel my order"):
                assert not (await other(text))["order_id"]
                assert not other.tools
            assert (await send("track"))["order_id"]
    with db.connect() as conn:
        assert conn.scalar(
            select(func.count()).select_from(Order).where(Order.user_id == send.owner)
        ) == int(target in (9, 14))


@pytest.mark.parametrize(
    "target,first,n,second,m,total",
    [
        (11, "D1502", 8, "D1505", 5, "1999.00"),
        (11, "D1502", 10, "D1511", 5, "2000.00"),
        (12, "D0001", 5, "D0005", 1, "2001.00"),
    ],
)
async def test_exact_approval(target, agent, first, n, second, m, total):
    send = await agent(diet="nonveg")
    await send(f"add {n} {first}")
    view = await send(f"add {m} {second}")
    assert view["preview"]["cart"]["total"] == total
    result = await send("yes")
    if target == 12:
        assert result["state"] == "AWAITING_HIGH_VALUE_APPROVAL"
        assert not result["order_id"] and result["decision_id"] != view["decision_id"]
        result = await send("yes")
    assert result["order_id"] and result["state"] == "ORDER_PLACED"
