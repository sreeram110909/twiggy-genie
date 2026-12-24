"""Real PostgreSQL and MCP. Provider interpretations are controlled unless stated."""
from decimal import Decimal

import pytest

from intelligence.resolver import simple

pytestmark = pytest.mark.anyio


async def test_other_choices_keep_quantity_and_do_not_send_private_state(chat, app):
    contexts = []

    async def interpret(text, state, metrics):
        contexts.append(state)
        if len(contexts) == 1:
            return simple("search", "paratha", 2)
        return simple("search", reference="alternatives")

    app.state.providers.interpret = interpret
    first = await chat.send("Could I see two paratha for Priya below 1200?")
    assert first["options"], first["messages"][-1]["text"]
    second = await chat.send("What else would work for us?")
    assert "paratha" in contexts[-1].lower() and "options" in contexts[-1]
    for forbidden in ("Priya", "peanut", "Private test address", "1200", first["decision_id"]):
        assert forbidden not in contexts[-1]
    assert second["quantity"] == 2 and second["options"]
    assert not {o["dish_id"] for o in first["options"]}.intersection(o["dish_id"] for o in second["options"])
    assert all("paratha" in d["name"].lower() and Decimal(d["basket_total"]) < 1200
               for d in second["options"])
    assert chat.tools() == ["view_cart", "search_restaurants"]


async def test_tighter_limit_refreshes_persisted_search_without_ai(chat):
    first = await chat.send("show two idli sambar below 1200", ai_consent=False)
    assert first["options"], first["messages"][-1]["text"]
    second = await chat.send("under 700", ai_consent=False)
    assert second["options"] and second["quantity"] == 2
    assert all("Idli Sambar" in d["name"] and Decimal(d["basket_total"]) < 700
               for d in second["options"])
    assert first["decision_id"] != second["decision_id"]
    assert chat.tools() == ["view_cart", "search_restaurants"]


async def test_related_food_needs_selection_and_retains_exclusions(chat):
    result = await chat.send("get me lemon rice below 490, you choose", ai_consent=False)
    assert result["options"] and not result["preview"]
    assert "Nothing was added" in result["messages"][-1]["text"]
    assert all("rice" in d["name"].lower() and "peanut" not in d["allergens"]
               and Decimal(d["basket_total"]) < 490 for d in result["options"])
    assert "add_to_cart" not in chat.tools()
    chosen = await chat.send(action="select", option=1, decision_id=result["decision_id"])
    assert chosen["preview"]["cart"]["items"][0]["dish_id"] == result["options"][0]["dish_id"]
    assert not chosen["order_id"]


async def test_missing_combo_offers_separate_dishes_not_a_partial_order(chat):
    result = await chat.send("order medu vada and chocolate brownie below 750", ai_consent=False)
    assert not result["preview"] and result["options"]
    assert "separate" in result["messages"][-1]["text"]
    assert "add_to_cart" not in chat.tools()
    assert all(Decimal(d["basket_total"]) < 750 and "peanut" not in d["allergens"]
               for d in result["options"])


async def test_misleading_reference_cannot_select_or_approve(chat, app):
    async def interpret(text, state, metrics):
        return simple("search", reference="third")

    app.state.providers.interpret = interpret
    result = await chat.send("What did we talk about earlier?")
    assert not result["preview"] and not result["order_id"] and not chat.tools()


@pytest.mark.parametrize("hint", ["rice", "rasmalai", "D0001", "https://invalid.example"])
async def test_ai_suggestion_is_only_a_read_only_search_term(chat, app, hint):
    async def interpret(text, state, metrics):
        return simple("add", "biryani", 2, reference="related:" + hint)

    app.state.providers.interpret = interpret
    result = await chat.send("Bring us two biryani with a budget of 970")
    assert not result["preview"] and "add_to_cart" not in chat.tools()
    if hint == "rice":
        assert result["options"] and result["quantity"] == 2, (result["messages"][-1],chat.tools())
        assert all("rice" in d["name"].lower() and "peanut" not in d["allergens"]
                   and Decimal(d["basket_total"]) <= 970 for d in result["options"])
    else:
        assert not result["options"]


async def test_over_budget_bundle_keeps_separate_choices_on_refinement(chat):
    first = await chat.send("order masala dosa and idli sambar under 450", ai_consent=False)
    assert first["options"] and not first["preview"]
    assert "individually" in first["messages"][-1]["text"]
    result = await chat.send("within 380", ai_consent=False)
    assert chat.tools() == ["view_cart", "search_restaurants"]
    assert result["limits"]["max_total"] == "380"
    assert not (await chat.http.get("/api/chat")).json()["cart"]["items"]


async def test_new_search_supersedes_alternatives_and_retains_limits(chat):
    first = await chat.send("order medu vada and chocolate brownie below 750", ai_consent=False)
    second = await chat.send("show two idli sambar", ai_consent=False)
    assert second["limits"] == first["limits"] and second["quantity"] == 2
    assert second["options"] and all("Idli Sambar" in d["name"] for d in second["options"])
    stale = await chat.send(action="select", option=1, decision_id=first["decision_id"])
    assert not chat.tools() and not stale["preview"]
