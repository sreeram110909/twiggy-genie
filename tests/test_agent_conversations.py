import json
from decimal import Decimal

import pytest

pytestmark = pytest.mark.anyio


async def test_refusal(chat):
    a = await chat.send("add D2114")
    assert a["state"] == "AWAITING_CONFIRMATION" and a["preview"]["cart"]["total"] == "272.00"
    assert "confirmation_id" not in json.dumps(chat.events)
    assert (await chat.send("no"))["state"] == "IDLE"
    await chat.send("yes")
    assert not chat.tools()
    assert (await chat.http.get("/api/chat")).json()["cart"]["total"] == "272.00"


async def test_two_approvals(chat):
    a = await chat.send("add 6 D0001")
    assert a["preview"]["high_value"]
    b = await chat.send("yes")
    assert b["state"] == "AWAITING_HIGH_VALUE_APPROVAL"
    c = await chat.send(action="approve", decision_id=a["decision_id"])
    assert c["state"] == b["state"] and not chat.tools()
    placed = await chat.send("yes")
    assert placed["state"] == "ORDER_PLACED"
    assert (await chat.send("yes"))["order_id"] == placed["order_id"] and not chat.tools()
    await chat.send("where is it?")
    assert chat.tools() == ["track_order"]
    await chat.send("cancel my order")
    assert chat.tools() == ["cancel_order"]


async def test_limit_and_explicit_switch(chat):
    await chat.send("order D2114 under 300 in 30 minutes, no peanuts, vegetarian and spicy")
    b = await chat.send("make it two")
    assert b["state"] == "AWAITING_SELECTION" and b["options"][0]["basket_total"] == "228.00"
    assert "place_order" not in chat.tools()
    assert (await chat.http.get("/api/chat")).json()["cart"]["total"] == "272.00"
    c = await chat.send("yes, switch")
    assert c["state"] == "AWAITING_CONFIRMATION" and c["preview"]["cart"]["total"] == "228.00"
    assert "place_order" not in chat.tools()
    assert (await chat.send("yes"))["state"] == "ORDER_PLACED"


async def test_approval_with_edit(chat):
    await chat.send("add D2114")
    b = await chat.send("yes, make it two")
    assert "place_order" not in chat.tools()
    assert b["preview"]["cart"]["items"][0]["quantity"] == 2
    assert "Private test address" not in json.dumps(chat.events)


async def test_hinglish(chat):
    a = await chat.send("₹300 ke andar kuch spicy veg chahiye, peanuts bilkul nahi, 30 minute mein")
    assert a["limits"] == dict(
        diet="veg",
        exclude_allergens=["peanut"],
        strict_total=True,
        max_total="300",
        max_eta_minutes=30,
    )
    b = await chat.send("do kar do")
    assert b["limits"] == a["limits"]
    await chat.send("nahi, order mat karo")
    assert "place_order" not in chat.tools()


async def test_outage_then_retry(chat):
    a = await chat.send("offline under 300 no peanuts")
    assert a["limits"]["strict_total"] and "peanut" in a["limits"]["exclude_allergens"]
    b = await chat.send("add D0001")
    assert not b["preview"]
    assert (await chat.http.get("/api/chat")).json()["cart"]["items"] == []


async def test_revision(chat):
    await chat.send("add D0001")
    blocked = await chat.send("under 343")
    assert blocked["preview"] is None
    await chat.send("preview")
    assert "budget_exceeded" in [e.get("status") for e in chat.events]
    proposal = await chat.send("change budget to 343")
    assert proposal["state"] == "AWAITING_SELECTION"
    b = await chat.send("yes")
    assert b["preview"]["cart"]["total"] == "343.00" and "place_order" not in chat.tools()


@pytest.mark.parametrize("text", ["make it two", "something nice", "I have a nut allergy"])
async def test_clarify(chat, text):
    b = await chat.send(text)
    assert b["state"] == "AWAITING_CLARIFICATION"
    assert b["messages"][-1]["text"].count("?") == 1 and "add_to_cart" not in chat.tools()


async def test_ambiguity_resolved(chat):
    await chat.send("add D0001")
    await chat.send("add D0005")
    b = await chat.send("make it two")
    assert b["state"] == "AWAITING_CLARIFICATION"
    c = await chat.send("D0005")
    assert [l["quantity"] for l in c["preview"]["cart"]["items"]] == [1, 2]


async def test_swap(chat, app):
    from sqlalchemy import update

    from persistence.models import Address

    user = await app.state.identity.resolve(chat.http.cookies.get(app.state.cookie), "web")
    async with app.state.identity.sessions.begin() as db:
        await db.execute(
            update(Address)
            .where(Address.user_id == user.user_id)
            .values(city="Hyderabad", latitude=17.33, longitude=78.45)
        )
    a = await chat.send("add D0079")
    assert a["preview"]["cart"]["items"][0]["spice_level"] == 4
    b = await chat.send("swap the paneer for something less spicy")
    assert b["state"] == "AWAITING_SELECTION" and b["options"][0]["spice_level"] < 4
    c = await chat.send("yes")
    assert c["preview"]["cart"]["items"][0]["spice_level"] < 4
    assert "place_order" not in chat.tools()


async def test_only_accept_named_proposal(chat):
    await chat.send("add D2114")
    a = await chat.send("change budget to 400")
    assert a["state"] == "AWAITING_SELECTION"
    b = await chat.send("yes, switch")
    assert b["state"] == "AWAITING_SELECTION"
    assert chat.tools() == ["view_cart"]
    c = await chat.send("yes, revise")
    assert c["limits"]["max_total"] == "400" and c["preview"]
    assert "place_order" not in chat.tools()


async def test_menu_cannot_discard_conversation_limits(chat):
    await chat.send("offline under 100, no eggs")
    b = await chat.send("menu R007")
    assert chat.tools() == ["view_cart", "search_restaurants"]
    assert b["limits"]["max_total"] == "100"
    assert all(
        "egg" not in d["allergens"] and Decimal(d["basket_total"]) < 100 for d in b["options"]
    )


async def test_money_and_eta_precision(chat):
    a = await chat.send("order D2114 under ₹272.01, under 20 minutes")
    assert a["limits"]["max_eta_minutes"] == 19 and a["preview"]
    b = await chat.send("under 272.00")
    assert b["state"] == "IDLE" and not b["preview"]
    c = await chat.send("change budget to 1,000.019")
    assert c["state"] == "AWAITING_CLARIFICATION"
    assert c["limits"] == b["limits"]


async def test_multiple_offer_quantity_requotes_before_add(chat):
    offered = await chat.send("menu R007")
    question = await chat.send("make it two")
    assert question["state"] == "AWAITING_SELECTION" and "add_to_cart" not in chat.tools()
    updated = await chat.send("first")
    assert "add_to_cart" not in chat.tools()
    assert updated["options"][0]["dish_id"] == offered["options"][0]["dish_id"]
    assert Decimal(updated["options"][0]["basket_total"]) == 2 * Decimal(
        offered["options"][0]["basket_total"]
    )
    result = await chat.send("yes")
    assert result["preview"]["cart"]["items"][0]["quantity"] == 2


@pytest.mark.parametrize("query", ["dosa", "spicy dosa", "a spicy dosa"])
async def test_spice_is_a_filter_not_part_of_the_name(chat, app, query):
    from intelligence.resolver import simple

    async def interpret(*args):
        return simple("search", query, preference="spicy")

    app.state.providers.interpret = interpret
    result = await chat.send("show me a spicy dosa")
    assert result["state"] == "AWAITING_SELECTION"
    assert result["options"] and all(
        "dosa" in d["name"].casefold() and d["spice_level"] >= 4 for d in result["options"]
    )
    assert chat.tools() == ["view_cart", "search_restaurants"]


@pytest.mark.parametrize("query", ["dosa", "spicy dosa"])
async def test_food_search_excludes_restaurant_name_only_matches(chat, app, query):
    from intelligence.resolver import simple

    async def interpret(*args):
        return simple("search", query, preference="spicy")

    app.state.providers.interpret = interpret
    result = await chat.send("find spicy dosa under 300")
    assert result["options"] and all(
        "dosa" in dish["name"].casefold()
        and dish["spice_level"] >= 4
        and Decimal(dish["basket_total"]) < 300
        for dish in result["options"]
    )
    assert chat.tools() == ["view_cart", "search_restaurants"]
