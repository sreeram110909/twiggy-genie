"""Preferences come from this owner's deliveries and never authorize payment."""

from datetime import timedelta
from uuid import UUID

import pytest
from sqlalchemy import func, update

from persistence.models import Order

pytestmark = pytest.mark.anyio


def age(db, key):
    with db.begin() as conn:
        conn.execute(
            update(Order)
            .where(Order.id == UUID(key))
            .values(placed_at=func.clock_timestamp() - timedelta(minutes=5))
        )


async def place(chat, dish):
    assert (await chat.send("add " + dish))["preview"]
    return (await chat.send("yes"))["order_id"]


async def test_only_deliveries_are_remembered(chat, db):
    assert not (await chat.send("my usual"))["options"]
    key = await place(chat, "D2114")
    assert not (await chat.send("my usual"))["options"]
    await chat.send("cancel my order")
    age(db, key)
    assert not (await chat.send("my usual"))["options"]
    assert not chat.events[-1]["usage"]


async def test_repeat_suggestion_requires_current_eligibility_and_approval(chat, db):
    for _ in range(2):
        age(db, await place(chat, "D2114"))
    await chat.http.patch("/api/profile", json={"budget": 500})
    age(db, await place(chat, "D1511"))
    suggestion = await chat.send("mera usual")
    assert chat.tools() == ["view_cart", "search_restaurants"]
    assert [d["dish_id"] for d in suggestion["options"]] == ["D2114"]
    assert "2 delivered" in suggestion["messages"][-1]["text"]
    assert (await chat.send("pehla wala"))["preview"]
    assert "place_order" not in chat.tools()
    assert not (await chat.send("my usual"))["options"]
    assert (await chat.http.get("/api/chat")).json()["cart"]["total"] == "272.00"


async def test_budget_rechecked(chat, db):
    age(db, await place(chat, "D2114"))
    assert (await chat.send("my usual"))["options"][0]["dish_id"] == "D2114"
    assert (await chat.http.patch("/api/profile", json={"budget": 200})).status_code == 200
    result = await chat.send("order my usual")
    assert not result["options"] and not result["preview"]
    assert chat.tools() == ["view_cart", "search_restaurants"]


async def test_hinglish_edit_is_not_consent(chat):
    await chat.send("add D2114")
    changed = await chat.send("haan lekin do kar do")
    assert changed["preview"]["cart"]["total"] == "544.00"
    assert "place_order" not in chat.tools()
    choices = await chat.send("kuch sasta dikhao")
    assert choices["options"] and "place_order" not in chat.tools()
    await chat.send("nahi, order mat karo")
    assert not (await chat.send("haan"))["order_id"]
    assert "place_order" not in chat.tools()


async def test_other_owner_gets_no_history(chat, db, app):
    from evaluation.genie import scenario
    from interfaces.chat_schemas import ChatEvent
    from uuid import uuid4

    age(db, await place(chat, "D2114"))
    other = await scenario(app, dict(city="Bengaluru", diet="veg", budget=500, allergens=[]))
    frames = await other(ChatEvent(event_id=uuid4(), expected_revision=0, message="my usual"))
    assert frames[-1]["type"] == "turn_completed" and not frames[-1]["usage"]
    assert not frames[-1]["conversation"]["options"]
    assert "D2114" not in str(frames)
