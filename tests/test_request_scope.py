from decimal import Decimal

import pytest
pytestmark = pytest.mark.anyio

BUNDLE = ("I'm starving, don't ask me anything. Get me two different dishes from the same restaurant, "
          "one spicy and one sweet, within ₹5,000 and delivered in 40 minutes.")

async def test_fresh_bundle_replaces_explicit_browse_bounds_only(chat):
    await chat.send("something spicy within 800", ai_consent=False)
    await chat.send("show idli within 35 minutes without soy", ai_consent=False)
    await chat.http.patch("/api/profile", json=dict(budget=5000, diet="nonveg", allergens=[]))
    result = await chat.send(BUNDLE, ai_consent=False)
    snapshot = (await chat.http.get("/api/chat")).json()
    assert result["limits"]["max_total"] == "5000", result["limits"]
    assert snapshot["effective_limits"]["max_eta_minutes"] == 40
    assert "soy" in snapshot["effective_limits"]["exclude_allergens"]
    assert not result["filters"] and not snapshot["cart"]["items"]
    assert result["alternatives"] and "one restaurant" in result["offer_notice"]
    assert "₹5000" in result["offer_notice"] and "40 minutes" in result["offer_notice"]
    assert "add_to_cart" not in chat.tools()


async def test_changed_profile_retires_old_choices(chat):
    old = await chat.send("show masala dosa below 750", ai_consent=False)
    assert old["options"]
    await chat.http.patch("/api/profile", json={"budget": 1})
    snapshot = (await chat.http.get("/api/chat")).json()
    assert not snapshot["conversation"]["options"]
    assert snapshot["effective_limits"]["max_total"] == "1.00"
    stale = await chat.send(action="select", decision_id=old["decision_id"], option=1)
    assert not stale["preview"] and not chat.tools()


@pytest.mark.parametrize("message,category", [
    ("order something", "meal"),
    ("get me anything under ₹450 and delivered in 40 minutes", "meal"),
    ("bring me something light within 500", "light"),
    ("order a mild meal below 500", "mild"),
    ("order something spicy within 40 minutes", "spicy"),
    ("get me a dessert under ₹500, you choose", "dessert"),
])
async def test_order_without_dish_name_stops_at_review(chat, message, category):
    from business_logic.recommendations import sweet
    from intelligence.resolver import light
    await chat.send("something spicy under 800", ai_consent=False)
    result = await chat.send(message, ai_consent=False)
    assert result["preview"], result["messages"][-1]
    cart = result["preview"]["cart"]
    assert len(cart["items"]) == 1 and not result["order_id"]
    assert "place_order" not in chat.tools() and not chat.events[-1]["usage"]
    dish = cart["items"][0]
    assert "peanut" not in dish["allergens"] and dish["veg_type"] == "veg"
    assert sweet(dish["name"]) == (category == "dessert")
    if category == "light":
        assert light(dish["name"])
    if category == "spicy":
        assert dish["spice_level"] >= 4
    if category == "mild":
        assert dish["spice_level"] <= 2
    if "minutes" in message:
        assert cart["eta_minutes"] <= 40
    if "450" in message:
        assert Decimal(cart["total"]) < 450


async def test_basket_keeps_bound_limits_across_new_request(chat):
    await chat.send("under 400 within 35 minutes", ai_consent=False)
    old = await chat.send("add D2114", ai_consent=False)
    assert old["preview"]
    await chat.send("no")
    await chat.send(BUNDLE, ai_consent=False)
    view = (await chat.http.get("/api/chat")).json()
    assert view["cart"]["items"] == old["preview"]["cart"]["items"]
    assert Decimal(view["effective_limits"]["max_total"]) == 400
    assert view["effective_limits"]["strict_total"]
    assert view["effective_limits"]["max_eta_minutes"] == 35


async def test_named_bundle_after_mild_search_drops_only_search_filters(chat):
    await chat.send("show something mild under 450", ai_consent=False)
    result = await chat.send("order two masala dosas and one idli sambar within 1500", ai_consent=False)
    assert result["preview"] and not result["filters"]
    assert sorted(i["quantity"] for i in result["preview"]["cart"]["items"]) == [1, 2]
    assert chat.tools().count("add_to_cart") == 1 and not result["order_id"]


async def test_latest_budget_cannot_raise_saved_profile_cap(chat):
    await chat.http.patch("/api/profile", json={"budget": 200})
    await chat.send(BUNDLE, ai_consent=False)
    view = (await chat.http.get("/api/chat")).json()
    assert view["effective_limits"]["max_total"] == "200.00"
    assert not view["cart"]["items"]


@pytest.mark.parametrize("mood", ["light", "sweet", "spicy", "mild"])
async def test_mood_browsing_stays_read_only(chat, mood):
    result = await chat.send(f"I’m in the mood for something {mood} below 500", ai_consent=False)
    assert chat.tools() == ["view_cart", "search_restaurants"]
    assert result["options"] and not result["preview"]
    assert all(Decimal(item["basket_total"]) < 500 for item in result["options"])


async def test_model_cannot_drop_unverified_flavour_and_pick_random_meal(chat, app):
    from intelligence.resolver import simple

    async def interpret(*args):
        return simple("add")

    app.state.providers.interpret = interpret
    result = await chat.send("Please order something tangy within 550")
    assert not result["preview"] and not result["options"]
    assert "add_to_cart" not in chat.tools()


async def test_alternative_selection_must_be_explicit(chat):
    result = await chat.send(BUNDLE, ai_consent=False)
    assert result["alternatives"]
    answer = await chat.send("yes", ai_consent=False)
    assert not answer["preview"] and "add_to_cart" not in chat.tools()
    assert answer["offer_notice"] is None
    assert "specific alternative" in answer["messages"][-1]["text"]


async def test_fresh_request_without_dish_after_conversational_lead_in(chat):
    result = await chat.send("I’m hungry! Please order me something to eat within ₹600 and in 35 minutes.", ai_consent=False)
    assert result["preview"] and not result["order_id"]
    cart = result["preview"]["cart"]
    assert Decimal(cart["total"]) <= 600 and cart["eta_minutes"] <= 35


async def test_delivery_clause_not_counted_as_an_extra_dish(chat):
    result = await chat.send(
        "Order two idli sambar and two medu vadas below ₹1,500 and delivered within 60 min",
        ai_consent=False,
    )
    assert result["preview"], result["messages"][-1]
    cart = result["preview"]["cart"]
    assert len(cart["items"]) == 2 and all(i["quantity"] == 2 for i in cart["items"])
    assert cart["eta_minutes"] <= 60 and Decimal(cart["total"]) < 1500
    assert chat.tools().count("add_to_cart") == 1 and "place_order" not in chat.tools()


@pytest.mark.parametrize("consent", [False, True])
async def test_profile_change_then_ranked_courses(chat, consent):
    from business_logic.recommendations import sweet

    await chat.send("something spicy under 800", ai_consent=False)
    await chat.http.patch("/api/profile", json=dict(budget=5000, diet="nonveg", allergens=[]))
    view = (await chat.http.get("/api/chat")).json()
    assert Decimal(view["effective_limits"]["max_total"]) == 5000
    result = await chat.send(
        "Get me a main course and dessert from the highest-rated restaurant that can deliver within 35 minutes.",
        ai_consent=consent,
    )
    assert result["limits"] == {"max_eta_minutes": 35}
    assert not result["filters"] and result["alternatives"]
    assert "main course" in result["offer_notice"] and "dessert" in result["offer_notice"]
    assert "800" not in result["offer_notice"]
    assert chat.tools() == ["view_cart", "search_restaurants"]
    assert not result["preview"] and not result["order_id"]
    assert {sweet(o["name"]) for o in result["options"]} == {False, True}
    groups = (await chat.http.post("/api/restaurants/search", json={"max_eta_minutes": 35})).json()["restaurants"]
    ratings = {r["restaurant_id"]: Decimal(r["rating"]) for r in groups}
    for option in result["options"]:
        available = [r for r in groups if any(sweet(d["name"]) == sweet(option["name"]) for d in r["dishes"])]
        assert option["basket_eta_minutes"] <= 35
        assert ratings[option["restaurant_id"]] == max(Decimal(r["rating"]) for r in available)


async def test_independent_order_does_not_inherit_browsing_cap(chat):
    await chat.send("show me two idli sambar below 800", ai_consent=False)
    result = await chat.send("Bring me a meal and a dessert within 45 minutes", ai_consent=False)
    assert "max_total" not in result["limits"]
    assert result["alternatives"]


async def test_ranked_named_bundle_uses_best_eligible_restaurant(chat):
    result = await chat.send("Order idli sambar and medu vada from a top rated restaurant under 1400", ai_consent=False)
    assert result["preview"], result["messages"][-1]
    cart = result["preview"]["cart"]
    assert len(cart["items"]) == 2 and not result["order_id"]
    groups = (await chat.http.post("/api/restaurants/search", json={})).json()["restaurants"]
    possible = [r for r in groups if all(any(term in d["name"].lower() for d in r["dishes"])
                                         for term in ("idli sambar", "medu vada"))]
    assert Decimal(cart["restaurant"]["rating"]) == max(Decimal(r["rating"]) for r in possible)


async def test_budget_set_before_first_order_is_not_old_browsing(chat):
    await chat.send("under 1", ai_consent=False)
    result = await chat.send("order something light", ai_consent=False)
    assert result["limits"]["max_total"] == "1" and not result["preview"]


async def test_ranked_bundle_skips_over_budget_restaurant(chat):
    result = await chat.send("Get me idli sambar and medu vada from the best-rated place under 570", ai_consent=False)
    assert result["preview"] and not result["order_id"]
    assert Decimal(result["preview"]["cart"]["total"]) < 570
    assert chat.tools().count("add_to_cart") == 1
