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


@pytest.mark.parametrize("verb", ["order", "get me"])
async def test_with_after_unrelated_search_offers_only_available_food(chat, verb):
    await chat.http.patch("/api/profile", json=dict(budget=5000, diet="nonveg", allergens=[]))
    await chat.send("Get me a main course and dessert within 35 minutes", ai_consent=False)
    result = await chat.send(f"{verb} chicken biryani with icecream", ai_consent=False)
    assert chat.tools() == ["view_cart", "search_restaurants"], result["messages"][-1]
    assert "max_eta_minutes" not in result["limits"]
    assert not result["options"] and not result["preview"]
    assert "either item in Bengaluru" in result["messages"][-1]["text"]
    assert not (await chat.http.get("/api/chat")).json()["cart"]["items"]


async def test_with_only_one_match_requires_selection(chat):
    await chat.http.patch("/api/profile", json=dict(diet="nonveg", allergens=[]))
    address = dict(label="Sample", address_text="Sample home", city="Mumbai",
                   latitude=19.076, longitude=72.878, is_default=True)
    assert (await chat.http.post("/api/addresses", json=address)).status_code == 201
    result = await chat.send("Order chicken biryani with ice cream", ai_consent=False)
    assert result["alternatives"] and not result["preview"] and result["options"]
    assert all("chicken biryani" in d["name"].lower() for d in result["options"])
    assert "item 2" in result["offer_notice"]  # No unverified free text in persistent receipts.
    assert not (await chat.http.get("/api/cart")).json()["cart"]["items"]


async def test_with_two_dishes_is_atomic_and_read_only_for_browsing(chat):
    view = await chat.send("show me idli sambar with medu vada", ai_consent=False)
    assert not view["preview"] and "add_to_cart" not in chat.tools()
    result = await chat.send("Order two idli sambar with one medu vada under 1500", ai_consent=False)
    assert sorted(d["quantity"] for d in result["preview"]["cart"]["items"]) == [1, 2]
    assert chat.tools().count("add_to_cart") == 1 and not result["order_id"]


@pytest.mark.parametrize("text", ["order dosa with a budget of 900", "order rice with no soy",
                                  "get me salad with extra dressing", "order rice with delivery in 35 minutes"])
async def test_with_modifiers_are_not_extra_dishes(text):
    from intelligence.resolver import combined_order
    assert not combined_order(text)


@pytest.mark.parametrize("text", ["I am allergic to dairy", "I have a milk allergy", "I'm allergic with milk", "I am allarrytic with dairy"])
async def test_declared_allergy_blocks_later_offers_and_explore(chat, text):
    result = await chat.send(text, ai_consent=False)
    assert result["limits"]["exclude_allergens"] == ["dairy"]
    assert "dairy" in result["messages"][-1]["text"].lower()
    assert not result["options"] and not result["preview"]
    result = await chat.send("show something sweet", ai_consent=False)
    assert all("dairy" not in o["allergens"] for o in result["options"])
    groups = (await chat.http.post("/api/restaurants/search", json={})).json()["restaurants"]
    assert groups and all("dairy" not in d["allergens"] for r in groups for d in r["dishes"])


async def test_unknown_allergy_blocks_suggestions(chat):
    await chat.send("I'm allergic with milk and sesame", ai_consent=False)
    result = await chat.send("Order something light", ai_consent=False)
    assert not result["preview"] and not result["options"] and not chat.tools()
    assert (await chat.http.post("/api/restaurants/search", json={})).status_code == 409


@pytest.mark.parametrize("message", [
    "Order one vegetarian dish with one non-vegetarian dish under 1500",
    "Get me one veg with one nonveg",
    "Get me a veg masala dosa with Chettinad chicken without milk and soy",
    "I'm allergic to soy, get me a vegetarian dosa with Chettinad chicken",
])
async def test_mixed_dishes_require_eligible_lines_and_no_profile_changes(chat, message):
    await chat.http.patch("/api/profile", json={"diet": "nonveg"})
    profile = (await chat.http.get("/api/profile")).json()
    result = await chat.send(message, ai_consent=False)
    assert result["preview"], result["messages"][-1]
    items = result["preview"]["cart"]["items"]
    assert sorted(d["veg_type"] for d in items) == ["nonveg", "veg"]
    assert all(not set(d["allergens"]).intersection({"soy", "dairy", "peanut"}) for d in items)
    assert chat.tools().count("add_to_cart") == 1 and not result["order_id"]
    assert (await chat.http.get("/api/profile")).json() == profile


async def test_mixed_dish_cannot_override_saved_or_stated_vegetarian(chat):
    message = "Order a veg masala dosa with Chettinad chicken"
    for diet in ["veg", "nonveg"]:
        await chat.http.patch("/api/profile", json={"diet": diet})
        if diet == "nonveg":
            await chat.send("show vegetarian dishes", ai_consent=False)
        result = await chat.send(message, ai_consent=False)
        assert not result["preview"] and "add_to_cart" not in chat.tools()
        assert all(d["veg_type"] == "veg" for d in result["options"])


async def test_positive_ingredient_requires_evidence_and_cannot_override_allergy(chat):
    await chat.http.patch("/api/profile", json={"allergens": []})
    result = await chat.send("Show rice with peanuts", ai_consent=False)
    assert result["options"] and all("peanut" in d["allergens"] for d in result["options"])
    await chat.send("I am allergic to peanuts", ai_consent=False)
    result = await chat.send("Order rice with peanuts", ai_consent=False)
    assert not result["options"] and not result["preview"] and "add_to_cart" not in chat.tools()
    assert (await chat.http.get("/api/profile")).json()["allergens"] == []


async def test_unlisted_ingredient_cannot_be_assumed_safe(chat):
    result = await chat.send("Get me a dosa with idli sambar without onions", ai_consent=False)
    assert result["state"] == "AWAITING_CLARIFICATION" and not chat.tools()


async def test_prefix_and_suffix_restrictions_are_both_applied(chat):
    result = await chat.send("I am allergic to soy, order idli sambar with medu vada without milk", ai_consent=False)
    assert result["limits"]["exclude_allergens"] == ["dairy", "soy"]
    assert set(result["preview"]["cart"]["limits"]["exclude_allergens"]) == {"soy", "dairy", "peanut"}


async def test_allergy_after_offer_invalidates_choice_and_stale_checkout(chat):
    await chat.http.patch("/api/profile", json={"allergens": []})
    first = await chat.send("add D0010", ai_consent=False)
    assert first["preview"]
    result = await chat.send("I’m allergic to peanuts", ai_consent=False)
    assert not result["preview"] and chat.tools() == ["preview_order"]
    assert not (await chat.send(action="approve", decision_id=first["decision_id"]))["order_id"]
    assert "place_order" not in chat.tools()
    assert not (await chat.send("checkout", ai_consent=False))["preview"]
    assert (await chat.http.get("/api/profile")).json()["allergens"] == []


async def test_combined_ingredient_evidence_requires_every_label(chat):
    result = await chat.send("Show me something with gluten and tree nuts", ai_consent=False)
    assert result["options"] and not result["preview"]
    assert all({"tree_nut", "gluten"} <= set(item["allergens"]) for item in result["options"])


async def test_explicit_new_dishes_after_an_unanswered_question(chat):
    await chat.send("show something spicy within 25 minutes", ai_consent=False)
    await chat.send("could you find a different surprise tomorrow instead?", ai_consent=False)
    result = await chat.send("Order idli sambar with medu vada", ai_consent=False)
    assert result["preview"] and "max_eta_minutes" not in result["limits"]
    assert len(result["preview"]["cart"]["items"]) == 2


@pytest.mark.parametrize("message,terms,counts", [
    ("Please order me a medu vada", ["medu vada"], [1]),
    ("Order two idli sambar, one masala dosa and three medu vada. Keep it below 2400",
     ["idli sambar", "masala dosa", "medu vada"], [2, 1, 3]),
    ("Mere liye ek idli sambar aur do medu vada order kar do", ["idli sambar", "medu vada"], [1, 2]),
])
async def test_literal_order_scope(chat, message, terms, counts):
    result = await chat.send(message, ai_consent=False)
    cart = result["preview"]["cart"]
    assert not result["order_id"] and chat.tools().count("add_to_cart") == 1
    assert len(cart["items"]) == len(terms)
    for term, count in zip(terms, counts, strict=True):
        assert any(term in d["name"].lower() and d["quantity"] == count for d in cart["items"])


async def test_separate_allergy_sentence_is_never_a_dish(chat):
    result = await chat.send("Order medu vada with idli sambar without soy. I'm also allergic to dairy.", ai_consent=False)
    cart = result["preview"]["cart"]
    assert len(cart["items"]) == 2
    assert set(cart["limits"]["exclude_allergens"]) == {"peanut", "dairy", "soy"}


async def test_ordinal_selection_requotes_the_chosen_dish(chat):
    options = await chat.send("Show me three vegetarian options under 700", ai_consent=False)
    assert len(options["options"]) == 3 and options["quantity"] == 1
    chosen = await chat.send("Choose the second option", ai_consent=False)
    assert chosen["preview"]["cart"]["items"][0]["dish_id"] == options["options"][1]["dish_id"]


async def test_refinement_keeps_safety_and_does_not_guess_which_offer(chat):
    await chat.send("I'm allergic to soy. Find me a meal", ai_consent=False)
    view = await chat.send("Make it spicy", ai_consent=False)
    assert len(view["options"]) > 1
    assert all(d["spice_level"] >= 4 and "soy" not in d["allergens"] for d in view["options"])
    reply = await chat.send("order it", ai_consent=False)
    assert not reply["preview"] and "add_to_cart" not in chat.tools()


async def test_model_cannot_resolve_safety_or_flavour_conflicts_by_guessing(chat):
    for message in ("I'm allergic to dairy. Get me dessert with milk", "I want spicy but non-spicy food"):
        result = await chat.send(message)
        assert result["state"] == "AWAITING_CLARIFICATION" and not chat.tools()


async def test_consented_unseen_order_uses_interpreter_and_mcp(chat, app):
    from intelligence.resolver import simple
    seen = []

    async def interpret(text, state, metrics):
        seen.append(text)
        return simple("add", preference="light")

    app.state.providers.interpret = interpret
    result = await chat.send("After a heavy breakfast, please bring something light within 600", ai_consent=True)
    assert len(seen) == 1 and result["preview"] and not result["order_id"]
    assert chat.tools() == ["view_cart", "search_restaurants", "add_to_cart", "preview_order"]


@pytest.mark.parametrize("text,query,count", [
    ("Can I see a pair of masala dosas within 950?", "masala dosa", 2),
    ("teen plate idli sambar dikhao", "idli sambar", 3),
])
async def test_model_cannot_replace_an_explicit_serving_count(chat, app, text, query, count):
    from intelligence.resolver import simple

    async def interpret(*args):
        return simple("search", query, quantity=1)

    app.state.providers.interpret = interpret
    result = await chat.send(text)
    assert result["quantity"] == count and result["options"]
    assert all(Decimal(d["basket_total"]) == count * Decimal(d["unit_price"]) for d in result["options"])


@pytest.mark.parametrize("text,query,dessert", [
    ("I'd love a hearty meal within 650", "hearty", False),
    ("Can you recommend something sweet for less than 350?", "sweet", True),
])
async def test_model_descriptors_are_not_catalogue_names(chat, app, text, query, dessert):
    from intelligence.resolver import simple
    from business_logic.recommendations import sweet

    async def interpret(*args):
        return simple("search", query)

    app.state.providers.interpret = interpret
    result = await chat.send(text)
    assert result["options"] and all(sweet(d["name"]) == dessert for d in result["options"])
    assert "add_to_cart" not in chat.tools()


async def test_postfix_allergen_is_not_a_second_dish_when_offline(chat):
    result = await chat.send("mujhe dosa dikhao, doodh mat daalna", ai_consent=False)
    assert result["limits"]["exclude_allergens"] == ["dairy"]
    assert result["options"] and all("dairy" not in d["allergens"] for d in result["options"])


async def test_negative_spice_never_becomes_a_minimum(chat, app):
    from intelligence.resolver import simple

    async def interpret(*args):
        return simple("search", preference="light")

    app.state.providers.interpret = interpret
    result = await chat.send("Mujhe halka khana chahiye, spicy mat dena")
    assert result["options"] and all(d["spice_level"] <= 2 for d in result["options"])


@pytest.mark.parametrize("intent,query", [("clarify", None), ("add", "invented snack")])
async def test_unverified_category_only_offers_read_only_alternatives(chat, app, intent, query):
    from intelligence.resolver import simple

    async def interpret(*args):
        return simple(intent, query)

    app.state.providers.interpret = interpret
    view = await chat.send("Can you bring something spicy to eat within 650?")
    assert view["alternatives"] and view["options"]
    assert all(d["spice_level"] >= 4 and Decimal(d["basket_total"]) <= 650 for d in view["options"])
    assert chat.tools() == ["view_cart", "search_restaurants"]
    assert not (await chat.send("yes"))["preview"]
    assert "add_to_cart" not in chat.tools()


async def test_trailing_hinglish_limit_is_not_a_second_dish(chat, app):
    from intelligence.resolver import simple

    async def interpret(*args):
        return simple("search", preference="spicy")

    app.state.providers.interpret = interpret
    result = await chat.send("Mujhe kuch spicy khana chahiye, 450 ke andar dikhao")
    assert result["options"] and not result["preview"]
    assert all(d["spice_level"] >= 4 and Decimal(d["basket_total"]) < 450 for d in result["options"])


async def test_unverified_dietary_category_browses_only_safe_options(chat, app):
    from intelligence.resolver import simple

    async def interpret(*args):
        return simple("add", "invented menu")

    app.state.providers.interpret = interpret
    view = await chat.send("Find vegetarian food, soy free")
    assert view["alternatives"] and view["options"]
    assert all(d["veg_type"] == "veg" and not {"peanut", "soy"}.intersection(d["allergens"])
               for d in view["options"])
    assert chat.tools() == ["view_cart", "search_restaurants"]
    assert not view["preview"]


@pytest.mark.parametrize("consent", [False, True])
async def test_flexible_second_course_stays_in_bundle(chat, consent):
    from business_logic.recommendations import sweet

    await chat.http.patch("/api/profile", json=dict(budget=5000, diet="nonveg", allergens=[]))
    view = await chat.send(
        "Order chicken kathi roll with any sweet dish that you have, don't ask me, directly go to the payment page",
        ai_consent=consent,
    )
    assert view["alternatives"] and not view["preview"] and not view["order_id"]
    assert any(sweet(o["name"]) for o in view["options"])
    assert any("chicken kathi roll" in o["name"].lower() for o in view["options"])
    assert chat.tools() == ["view_cart", "search_restaurants"]


async def test_available_pair_with_checkout_suffix_stops_at_review(chat):
    view = await chat.send(
        "Get me idli sambar with any medu vada available, don't ask me, go to checkout",
        ai_consent=False,
    )
    assert len(view["preview"]["cart"]["items"]) == 2
    assert not view["order_id"] and chat.tools().count("add_to_cart") == 1


async def test_unavailable_named_main_never_becomes_a_dessert_order(chat):
    await chat.http.patch("/api/profile", json=dict(diet="nonveg", allergens=[]))
    view = await chat.send("Order chicken biryani with a gulab jamun", ai_consent=False)
    assert view["alternatives"] and not view["preview"]
    assert view["options"] and all("gulab jamun" in o["name"].lower() for o in view["options"])
    assert "item 1" in view["offer_notice"] and chat.tools() == ["view_cart", "search_restaurants"]


@pytest.mark.parametrize("message,amount,strict,consent", [
    ("Show me dishes under ₹300", "300", True, True),
    ("Find vegetarian dishes below ₹275.50", "275.50", True, False),
    ("List meals within ₹350", "350", False, True),
])
async def test_budget_browse_without_provider(chat, app, message, amount, strict, consent):
    async def forbidden(*args, **kwargs):
        pytest.fail("Budget browsing should not require model inference")

    app.state.providers.interpret = forbidden
    view = await chat.send(message, ai_consent=consent)
    assert view["limits"]["max_total"] == amount
    assert view["limits"]["strict_total"] is strict
    assert view["options"] and not view["preview"]
    for dish in view["options"]:
        total = Decimal(dish["basket_total"])
        assert total < Decimal(amount) if strict else total <= Decimal(amount)
    assert chat.tools() == ["view_cart", "search_restaurants"]


@pytest.mark.parametrize("text,eta", [
    ("show me someting under 45 mins delivery and someting sweet", 44),
    ("Find me something within 39 minutes and something sweet", 39),
])
async def test_timed_craving_after_budget(chat, text, eta):
    from business_logic.recommendations import sweet

    await chat.send("Show me dishes under ₹300", ai_consent=False)
    view = await chat.send(text, ai_consent=False)
    assert view["limits"]["max_eta_minutes"] == eta
    assert view["options"] and not view["alternatives"] and not view["preview"]
    assert all(sweet(d["name"]) and d["basket_eta_minutes"] <= eta
               and Decimal(d["basket_total"]) < 300 for d in view["options"])
    assert chat.tools() == ["view_cart", "search_restaurants"]
