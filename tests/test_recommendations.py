"""End-to-end through the real MCP client with controlled intent variants."""

from decimal import Decimal

import pytest

from intelligence.resolver import simple

pytestmark = pytest.mark.anyio


async def test_portion_change_preserves_meal_type(chat):
    await chat.send("add D2114")
    await chat.send("under 300")
    result = await chat.send("make it two")
    choices = result["options"]
    assert choices and all(Decimal(d["basket_total"]) < 300 for d in choices)
    assert all("Rasmalai" not in d["name"] and "Custard" not in d["name"] for d in choices)
    assert "place_order" not in chat.tools()
    snapshot = (await chat.http.get("/api/chat")).json()
    assert snapshot["cart"]["total"] == "272.00"


@pytest.mark.parametrize(
    "query,request_text",
    [
        ("dinner", "please find a dairy free vegetarian dinner under 350"),
        ("food", "show me gluten free jain food"),
        ("dessert", "find a dessert below 150"),
        ("desserts", "show me desserts below 150"),
    ],
)
async def test_categories_and_meal_words(chat, app, query, request_text):
    async def understand(*args):
        return simple("search", query)

    app.state.providers.interpret = understand
    result = await chat.send(request_text)
    assert result["options"]
    for dish in result["options"]:
        if query.startswith("dessert"):
            assert any(
                s in dish["name"] for s in ("Custard", "Chikki", "Jamun", "Rasmalai", "Brownie")
            )
        if query == "food":
            assert dish["jain_friendly"] and "gluten" not in dish["allergens"]
        if query == "dinner":
            assert "dairy" not in dish["allergens"]
    assert "add_to_cart" not in chat.tools()


@pytest.mark.parametrize("query", [None, "light dinner"])
async def test_lighter_meal_after_masking(chat, app, query):
    async def interpret(*args):
        return simple("search", query)

    app.state.providers.interpret = interpret
    view = await chat.send("could you suggest a light dinner for me below 400")
    assert view["options"]
    assert all(
        any(
            word in dish["name"] for word in ("Salad", "Idli", "Upma", "Khichdi", "Sprouts", "Bhel")
        )
        for dish in view["options"]
    )


async def test_missing_specific_dish_does_not_add_unrelated_food(chat, app):
    async def interpret(*args):
        return simple("add")

    app.state.providers.interpret = interpret
    result = await chat.send("bring a masala dosa for lunch under 320")
    assert result["state"] == "AWAITING_CLARIFICATION"
    assert "add_to_cart" not in chat.tools()


async def test_variants_outrank_unrelated_high_rated_offers():
    from business_logic.recommendations import similar

    names = ["Fruit Custard", "Vada Pav", "Masala Dosa", "Mysore Masala Dosa (Large)"]
    choices = similar("Mysore Masala Dosa (Small)", [{"name": name} for name in names])
    assert [d["name"] for d in choices] == [names[3], names[2], names[1]]
    assert not similar("Gulab Jamun", [{"name": "Veg Thali"}])


async def test_basket_endpoint_also_checks_category(chat):
    await chat.send("add D2114")
    await chat.send("under 300")
    from business_logic.recommendations import sweet

    result = await chat.http.post(
        "/api/cart/items", json={"dish_id": "D2114", "operation": "set", "quantity": 2}
    )
    body = result.json()
    assert body["status"] == "budget_exceeded"
    assert not sweet(body["alternative"]["dishes"][0]["name"])
