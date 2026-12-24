"""Unseen phrasing, deterministic boundaries and real MCP under a controlled outage."""
import pytest

from intelligence.providers import Unavailable
from intelligence.resolver import ALLERGY_QUESTION, constraints, recovery_search, target


@pytest.mark.parametrize("message", ["no more than 300", "₹300 se zyada nahi", "not more than three hundred"])
def test_price_negation(message):
    assert constraints(message) == ({"max_total": "300", "strict_total": False}, None)


@pytest.mark.parametrize("message,label", [
    ("do idli, bina moongfali", "peanut"),
    ("moongfali mat daalna", "peanut"),
    ("bina doodh ke kuch milega", "dairy"),
])
def test_ingredient(message, label):
    assert constraints(message) == ({"exclude_allergens": [label]}, None)


def test_partial_allergy_and_ordinal():
    delta, issue = constraints("without peanuts or sesame")
    assert delta["exclude_allergens"] == ["peanut"] and issue == ALLERGY_QUESTION
    items = [dict(dish_id=x, name="Dish") for x in ("D0042", "D0061")]
    assert target(items, "make the second one less spicy") == items[1]
    assert not target(items, "remove the third")


@pytest.mark.parametrize("text", ["change that", "remove dosa", "switch to dosa", "add two more",
                                  "no chicken", "show rice and curry", "cheaper dosa", "confirm it"])
def test_ambiguous_request_cannot_recover_as_search(text):
    assert recovery_search(text) is None


@pytest.mark.anyio
async def test_mixed_diet_retains_limits(chat):
    await chat.send("under 850")
    view = await chat.send("veg and non-veg for two")
    assert view["state"] == "AWAITING_CLARIFICATION"
    assert "diet" not in view["limits"] and view["limits"]["max_total"] == "850"
    assert "add_to_cart" not in chat.tools()


@pytest.mark.anyio
@pytest.mark.parametrize("failure", ["timeout", "rejected", "temporary", "rate_limit"])
async def test_search_only_after_failed_interpretation(chat, app, failure):
    async def fail(*args):
        raise Unavailable(failure)

    app.state.providers.interpret = fail
    view = await chat.send("add two masala dosa under 900")
    assert view["quantity"] == 2 and view["options"]
    assert view["limits"]["max_total"] == "900"
    assert chat.tools() == ["view_cart", "search_restaurants"]
    assert not (await chat.http.get("/api/chat")).json()["cart"]["items"]


@pytest.mark.anyio
async def test_browse_verb_cannot_auto_add(chat):
    result = await chat.send("find something spicy under 500")
    assert chat.tools() == ["view_cart", "search_restaurants"]
    assert result["options"] and not result["preview"]


@pytest.mark.anyio
async def test_legacy_taste_data_cannot_reorder_eligible_dishes(chat, app):
    from intelligence.resolver import simple
    async def search(text, state, metrics):
        return simple("search")
    app.state.providers.interpret = search
    before = await chat.send("show me lunch")
    taste = dict(likes="Chicken, Dosa", dislikes=before["options"][0]["name"], spice="2")
    response = await chat.http.patch("/api/profile", json={"taste": taste})
    assert response.status_code == 200
    result = await chat.send("show me lunch")
    assert result["options"] == before["options"]
    assert all(d["veg_type"] == "veg" and "peanut" not in d["allergens"] for d in result["options"])


def test_dish_before_allergy_is_not_an_unknown_ingredient():
    text = "south indian food, i am allergic to milk"
    assert constraints(text) == ({"exclude_allergens": ["dairy"]}, None)
    assert recovery_search(text).query == "south indian"
    assert recovery_search("show dosa without peanuts under 500").query == "dosa"


def test_restaurant_clause_is_not_an_item_list():
    from intelligence.resolver import combined_order

    assert not combined_order("order from the corner cafe, whichever dish is fastest")
    assert combined_order("order rice and salad from the corner cafe")[-1] == "salad from the corner cafe"
