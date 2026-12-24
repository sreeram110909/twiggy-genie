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


async def test_two_owners_cannot_share_a_decision(chat, app):
    import secrets

    first = await chat.send("add D2114")
    personal = (await chat.http.post("/api/auth/mcp-token")).json()["token"]
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url=app.state.origin,
        headers={"Origin": app.state.origin, "X-Twiggy-CSRF": "1"},
    ) as other:
        login = dict(username=secrets.token_hex(10), password=secrets.token_urlsafe())
        profile = dict(
            diet="veg",
            allergens=[],
            budget=900,
            address=dict(
                city="Bengaluru",
                label="Test",
                address_text="Synthetic",
                latitude=12.975,
                longitude=77.558,
            ),
        )
        assert (
            await other.post("/api/auth/signup", json=dict(**profile, **login))
        ).status_code == 201
        assert (await other.post("/api/auth/login", json=login)).status_code == 204
        other_chat = type(chat)(other)
        assert (await other.get("/api/chat")).json()["conversation"]["messages"] == []
        second = await other_chat.send("add D0001")
        forged = await other_chat.send(action="approve", decision_id=first["decision_id"])
        assert forged["decision_id"] == second["decision_id"] and not other_chat.tools()
        assert forged["preview"]["cart"]["total"] == "343.00"
        assert (await chat.http.get("/api/chat")).json()["conversation"] == first
        assert (await chat.send("no"))["state"] == "IDLE"
        assert await app.state.identity.resolve(personal, "mcp")
        assert (await other_chat.send("yes"))["state"] == "ORDER_PLACED"
        assert (await chat.http.get("/api/chat")).json()["order"] is None


@pytest.mark.parametrize("allowed", [None, "different-user"])
async def test_inference_fails_closed_only_for_model_calls(app, chat, monkeypatch, allowed):
    if allowed is None:
        monkeypatch.delenv("GENIE_DEMO_USERNAME")
    else:
        monkeypatch.setenv("GENIE_DEMO_USERNAME", allowed)

    async def forbidden(*args):
        raise AssertionError("Non-demo user must never hit either provider")

    app.state.providers.interpret = forbidden
    result = await chat.send("find me a spicy lunch under 350", ai_consent=False)
    assert "synthetic demo" in result["messages"][-1]["text"]
    assert not chat.tools() and not chat.events[-1]["usage"]
    result = await chat.send("add D2114")
    assert result["preview"]["cart"]["total"] == "272.00"


async def test_registered_consent_is_explicit_per_message(chat, app, monkeypatch):
    from intelligence.resolver import simple

    seen = []

    async def interpret(text, state, metrics):
        seen.append(text)
        return simple("search", "dosa")

    app.state.providers.interpret = interpret
    message = "Could you find a dosa for my lunch?"
    body = dict(message=message, event_id=str(uuid4()), expected_revision=0)
    for invalid in ("true", 1):
        assert (await chat.http.post("/api/chat", json={**body, "ai_consent": invalid})).status_code == 422
    assert (await chat.http.post("/api/chat", json=body)).status_code == 200
    assert not seen
    chat.rev = 1
    assert (await chat.send(message, ai_consent=True))["options"]
    await chat.send(message, ai_consent=False)
    monkeypatch.setenv("GENIE_REGISTERED_ENABLED", "0")
    await chat.send(message, ai_consent=True)
    assert seen == [message.lower().rstrip("?")]


@pytest.mark.parametrize("message", ["i need something sweet", "mujhe kuch meetha chahiye"])
async def test_registered_sweet_order_without_inference(chat, app, message):
    from business_logic.recommendations import sweet

    async def forbidden(*args):
        raise AssertionError("Simple food discovery should not need a model")

    app.state.providers.interpret = forbidden
    a = await chat.send(message)
    assert chat.tools() == ["view_cart", "search_restaurants"]
    assert a["options"] and all(sweet(d["name"]) and "peanut" not in d["allergens"]
                                and d["veg_type"] == "veg" for d in a["options"])
    b = await chat.send(action="select", option=1, decision_id=a["decision_id"])
    assert b["preview"] and not b["order_id"]
    assert b["preview"]["cart"]["items"][0]["dish_id"] == a["options"][0]["dish_id"]
    placed = await chat.send(action="approve", decision_id=b["decision_id"])
    assert placed["order_id"] and placed["state"] == "ORDER_PLACED"


async def test_registered_back_to_back_turns_and_shared_capacity(chat, app, monkeypatch):
    from intelligence.providers import Providers
    from intelligence.resolver import simple

    calls = []

    async def transport(self, request):
        calls.append(request.url.host)
        assert app.state.engine.pool.checkedout() == 0
        return httpx.Response(200, headers={"x-ratelimit-remaining-requests": "30"}, json={
            "id": "test", "model": "openai/gpt-oss-20b",
            "choices": [{"index": 0, "finish_reason": "stop", "message": {
                "role": "assistant", "content": simple("search", "dosa").model_dump_json()
            }}],
            "usage": {"prompt_tokens": 500, "completion_tokens": 50, "total_tokens": 550},
        })

    monkeypatch.setenv("GROQ_API_KEY", "offline-test")
    for key in ("RPM", "RPD", "TPM", "TPD"):
        monkeypatch.setenv("GENIE_GROQ_" + key, "999999")
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", transport)
    app.state.providers = Providers()
    app.state.providers.order = ("groq",)
    for _ in range(5):
        first = await chat.send("What dosa can I get under 450?", ai_consent=True)
        assert first["options"]
    assert first["options"] and first["limits"]["max_total"] == "450"
    session = (await chat.http.get("/api/session")).json()
    assert session["inference_status"] == "available" and session["next_eligible_at"] is None
    monkeypatch.setenv("GENIE_GROQ_RPM", "5")
    stopped = await chat.send("Show me a mild rice dish", ai_consent=True)
    assert "Explore" in stopped["messages"][-1]["text"] and not chat.tools()
    after = await chat.send("i need something sweet")
    assert after["options"] and after["limits"] == first["limits"]
    assert calls == ["api.groq.com"] * 5


async def test_switch_from_spicy_to_sweet_retains_binding_limits(chat):
    first = await chat.send("something spicy under 450", ai_consent=False)
    assert first["filters"]["min_spice"] == 4
    result = await chat.send("i need something sweet", ai_consent=False)
    assert "min_spice" not in result["filters"]
    assert result["limits"] == first["limits"] and result["limits"]["max_total"] == "450"
    assert "Switched from spicy" in result["messages"][-1]["text"]
    assert result["options"] and not result["preview"]
    assert not chat.events[-1]["usage"]


@pytest.mark.parametrize("message", [
    "order something sweet under 500 dont ask anything just directly go to payment page anything is fine",
    "Please add a dessert below ₹500, you choose. Go to checkout.",
])
async def test_dessert_checkout_stops_at_preview(chat, message):
    from decimal import Decimal
    from business_logic.recommendations import sweet

    await chat.send("something spicy", ai_consent=False)
    result = await chat.send(message, ai_consent=False)
    assert result["state"] == "AWAITING_CONFIRMATION"
    assert not result["order_id"] and "place_order" not in chat.tools()
    assert not chat.events[-1]["usage"]
    cart = result["preview"]["cart"]
    assert Decimal(cart["total"]) < 500 and sweet(cart["items"][0]["name"])
    assert result["limits"]["max_total"] == "500"
    declined = await chat.send("no")
    assert not declined["preview"] and not declined["order_id"]


def test_unrecognized_qualifiers_do_not_authorize_dessert_selection():
    from intelligence.resolver import checkout_request, deterministic

    for text in ("don't order something sweet", "order a dessert if available tomorrow",
                 "order something sweet under 500 without peanuts", "order a dessert and confirm",
                 "go to payment page", "yes but order a dessert"):
        assert checkout_request(text) is None
        intent = deterministic(text)
        assert intent is None or intent.intent != "add"


@pytest.mark.parametrize("message,term,quantity", [
    ("Could you order two masala dosas under 900, you choose", "masala dosa", 2),
    ("Get me aloo paratha under ₹500, go to checkout", "aloo paratha", 1),
    ("Bring me jeera rice below 500 anything is fine", "jeera rice", 1),
])
async def test_catalogue_checkout_without_model(chat, message, term, quantity):
    from decimal import Decimal

    result = await chat.send(message, ai_consent=False)
    assert result["state"] == "AWAITING_CONFIRMATION"
    cart = result["preview"]["cart"]
    assert term in cart["items"][0]["name"].casefold()
    assert cart["items"][0]["quantity"] == quantity
    assert Decimal(cart["total"]) < Decimal(result["limits"]["max_total"])
    assert not chat.events[-1]["usage"] and "place_order" not in chat.tools()


@pytest.mark.parametrize("message", [
    "Bring me lemon rice below 500 anything is fine",  # Every v1 variant lists peanut.
    "order chicken under 500 you choose",
    "order masala dosa under 1 go to checkout",
    "order imaginaryfruit under 700 pick for me",
    "order ice under 500 you choose",
])
async def test_no_unrelated_or_ineligible_checkout(chat, message):
    result = await chat.send(message, ai_consent=False)
    assert not result["preview"] and not result["order_id"]
    assert "add_to_cart" not in chat.tools()


async def test_literal_search_without_consent_is_read_only(chat):
    result = await chat.send("show me two masala dosa under 850", ai_consent=False)
    assert result["options"] and result["quantity"] == 2
    assert chat.tools() == ["view_cart", "search_restaurants"]
    assert not chat.events[-1]["usage"]


async def test_simple_spice_order_bypasses_inference_even_with_consent(chat):
    result = await chat.send("order something spicy under 300", ai_consent=True)
    assert result["preview"] and result["filters"]["min_spice"] == 4
    assert not chat.events[-1]["usage"] and not result["order_id"]


@pytest.mark.parametrize("term", ["sour", "soupe", "unlistedflavour"])
async def test_unknown_craving_checks_menu_without_substitution(chat, term):
    result = await chat.send(
        f"order something {term} under 500 dont ask anything just directly go to payment page anything is fine",
        ai_consent=False,
    )
    assert chat.tools() == ["view_cart", "search_restaurants"]
    assert "Nothing was added" in result["messages"][-1]["text"]
    assert result["limits"]["max_total"] == "500" and result["limits"]["strict_total"]
    assert not result["preview"] and not chat.events[-1]["usage"]


async def test_incomplete_combination_keeps_eta_without_partial_add(chat):
    result = await chat.send(
        "order something sweet and hot and spicy and also along with that one chicken kathi roll "
        "and chicken biryani and it must come under 45 mins and dont ask anything just directly "
        "go to payment page anything is fine", ai_consent=False,
    )
    assert chat.tools() == ["view_cart", "search_restaurants"]
    assert result["limits"]["max_eta_minutes"] == 44 and "max_total" not in result["limits"]
    assert "Nothing was added" in result["messages"][-1]["text"]
    assert "min_spice" not in result["filters"] and not result["preview"]


async def test_delegated_something_matches_named_dish(chat):
    result = await chat.send("order something paneer under 600, you choose", ai_consent=False)
    assert "paneer" in result["preview"]["cart"]["items"][0]["name"].casefold()
    assert "place_order" not in chat.tools()


async def test_combination_reports_matching_menu_without_partial_write(chat):
    result = await chat.send("show me masala dosa and idli sambar under 1500", ai_consent=False)
    assert chat.tools() == ["view_cart", "search_restaurants"]
    assert "individual matches for each item" in result["messages"][-1]["text"]
    assert not result["preview"] and not result["order_id"]


@pytest.mark.parametrize("consent", [True, False])
async def test_multiple_portions_automatic_review(chat, app, consent):
    from intelligence.resolver import simple
    from intelligence.schemas import FoodLine

    seen = []

    async def interpret(text, state, metrics):
        seen.append(text)
        return simple("add", [FoodLine(query="masala dosa", quantity=2),
                              FoodLine(query="idli sambar", quantity=1)])

    app.state.providers.interpret = interpret
    result = await chat.send("order two masala dosa and idli sambar under 1500", ai_consent=consent)
    assert len(seen) == int(consent)
    assert chat.tools() == ["view_cart", "search_restaurants", "add_to_cart", "preview_order"]
    assert result["state"] == "AWAITING_CONFIRMATION" and not result["order_id"]
    cart = result["preview"]["cart"]
    assert cart["version"] == 1 and len(cart["items"]) == 2
    assert any("Masala Dosa" in d["name"] and d["quantity"] == 2 for d in cart["items"])
    assert any("Idli Sambar" in d["name"] and d["quantity"] == 1 for d in cart["items"])
    assert (await chat.send("no"))["state"] == "IDLE"


@pytest.mark.parametrize("failure", ["omitted", "invented", "count", "outage", "browse"])
async def test_bad_multi_interpretation_never_writes(chat, app, failure):
    from intelligence.providers import Unavailable
    from intelligence.resolver import simple
    from intelligence.schemas import FoodLine

    async def interpret(text, state, metrics):
        if failure == "outage":
            raise Unavailable("timeout")
        if failure == "omitted":
            return simple("add", "masala dosa")
        return simple("search" if failure == "browse" else "add", [
            FoodLine(query="masala dosa", quantity=2 if failure == "count" else 1),
            FoodLine(query="paneer" if failure == "invented" else "idli sambar", quantity=1),
        ])

    app.state.providers.interpret = interpret
    result = await chat.send("order masala dosa and idli sambar under 1500")
    assert not result["preview"] and "add_to_cart" not in chat.tools()
    assert not (await chat.http.get("/api/chat")).json()["cart"]["items"]


@pytest.mark.parametrize("message", [
    "order masala dosa and idli sambar under 400",
    "order masala dosa and idli sambar if there is a discount",
    "order masala dosa or idli sambar",
    "order masala dosa and lemon rice under 900",
])
async def test_unsafe_or_incomplete_combinations(chat, message):
    result = await chat.send(message, ai_consent=False)
    assert not result["preview"] and not result["order_id"]
    assert not (await chat.http.get("/api/chat")).json()["cart"]["items"]


async def test_multiple_dishes_require_one_fresh_approval(chat):
    result = await chat.send("mujhe do masala dosa aur ek idli sambar chahiye", ai_consent=False)
    assert len(result["preview"]["cart"]["items"]) == 2
    placed = await chat.send(action="approve", decision_id=result["decision_id"])
    assert placed["order_id"] and chat.tools() == ["place_order"]
    assert (await chat.send("yes"))["order_id"] == placed["order_id"]
    assert not chat.tools()


async def test_batch_keeps_existing_cart_and_binding_limits(chat):
    before = await chat.send("add D0001", ai_consent=False)
    await chat.send("no")
    result = await chat.send(
        "order medu vada and idli sambar without dairy under 1500", ai_consent=False
    )
    cart = result["preview"]["cart"]
    assert len(cart["items"]) == 3
    assert cart["version"] == before["preview"]["cart"]["version"] + 1
    assert cart["limits"]["strict_total"] and set(cart["limits"]["exclude_allergens"]) == {"dairy", "peanut"}
    assert any(d["dish_id"] == "D0001" and d["quantity"] == 1 for d in cart["items"])


async def test_high_value_batch_requires_separate_approval(chat):
    preview = await chat.send("order five masala dosa and four idli sambar under 3000", ai_consent=False)
    assert preview["preview"]["high_value"]
    challenge = await chat.send("yes")
    assert challenge["state"] == "AWAITING_HIGH_VALUE_APPROVAL" and not challenge["order_id"]
    assert (await chat.send("no"))["state"] == "IDLE"


@pytest.mark.parametrize("consent", [False, True])
async def test_two_flavours_same_restaurant_with_budget_and_eta(chat, consent):
    result = await chat.send(
        "I'm starving, don't ask me anything. Get me two different dishes from the same restaurant, "
        "one spicy and one sweet, within ₹800 and delivered in 40 minutes.",
        ai_consent=consent,
    )
    assert result["limits"]["max_total"] == "800" and not result["limits"]["strict_total"]
    assert result["limits"]["max_eta_minutes"] == 40
    assert chat.tools() == ["view_cart", "search_restaurants"]
    answer = result["messages"][-1]["text"]
    assert "spicy dish and a dessert" in answer and "₹800" in answer and "40 minutes" in answer
    assert not result["preview"] and not result["question"] and not result["order_id"]


async def test_numeric_reply_to_budget_is_not_quantity(chat):
    first = await chat.send("I have a budget", ai_consent=False)
    assert first["question"] == "budget"
    result = await chat.send("800", ai_consent=False)
    assert result["limits"]["max_total"] == "800"
    assert "₹800" in result["messages"][-1]["text"]
    assert "portions" not in result["messages"][-1]["text"]
    assert "add_to_cart" not in chat.tools()
