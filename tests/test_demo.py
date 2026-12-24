import json
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import text

from interfaces.chat import configure

pytestmark = pytest.mark.anyio
CONSENT = dict(eligible_adult_in_india=True, synthetic_only=True, accept_provider_processing=True)


SETUP = dict(city="Bengaluru", latitude=12.975, longitude=77.558, diet="nonveg", allergens=["peanut"], budget=629.01)


@pytest.fixture
async def demo(app, http, monkeypatch):
    monkeypatch.setenv("GENIE_ENABLED", "1")
    monkeypatch.setenv("GROQ_API_KEY", "offline-test")
    monkeypatch.setenv("GENIE_DEMOS_PER_MINUTE", "100")
    monkeypatch.setenv("GENIE_DEMOS_PER_DAY", "100000")
    app.state.limits.caps["demo"] = 100
    configure(app)
    http.headers.update({"Origin": app.state.origin, "X-Twiggy-CSRF": "1"})
    return http


async def send(client, message, revision=0, **kwargs):
    data = dict(event_id=str(uuid4()), expected_revision=revision, **kwargs)
    if message is not None:
        data["message"] = message
    response = await client.post("/api/chat", json=data)
    assert response.status_code == 200
    events = [json.loads(x[6:]) for x in response.text.splitlines() if x.startswith("data: ")]
    assert events[-1]["type"] == "turn_completed"
    return events[-1]


async def test_consent_and_expiry(demo, app, db, monkeypatch):
    url = "/api/auth/demo"
    assert (
        await demo.post(url, json=CONSENT, headers={"Origin": "https://bad.invalid"})
    ).status_code == 403
    for extra in (
        dict(synthetic_only=1),
        dict(setup=dict(SETUP, diet="anything")),
        dict(setup=dict(SETUP, budget=-1)),
        dict(setup=dict(SETUP, budget=100.001)),
        dict(setup=dict(SETUP, allergens=["unknown"])),
        dict(user_id=str(uuid4())),
        dict(accept_provider_processing="true"),
    ):
        assert (await demo.post(url, json={**CONSENT, **extra})).status_code == 422
    for key in CONSENT:
        assert (await demo.post(url, json={**CONSENT, key: False})).status_code == 403
    monkeypatch.setenv("GENIE_TRY_ENABLED", "0")
    assert (await demo.post(url, json=CONSENT)).status_code == 503
    monkeypatch.setenv("GENIE_TRY_ENABLED", "1")
    r = await demo.post(url, json=CONSENT)
    assert r.status_code == 204 and not r.content
    assert all(
        x in r.headers["set-cookie"]
        for x in ("Secure", "HttpOnly", "SameSite=strict", "Max-Age=1800")
    )
    assert (await demo.post(url, json=CONSENT)).status_code == 409
    assert (await demo.post("/api/auth/mcp-token")).status_code == 403
    who = await app.state.identity.resolve(demo.cookies[app.state.cookie], "web")
    assert who.demo and who.guest
    with db.begin() as c:
        c.execute(
            text("update auth_tokens set expires_at=now() where id=:id"), dict(id=who.token_id)
        )
    assert (await demo.get("/api/profile")).status_code == 401
    monkeypatch.setenv("GENIE_DEMOS_PER_DAY", "1")
    assert (await demo.post(url, json=CONSENT)).status_code == 429


@pytest.mark.parametrize("diet", ["veg", "nonveg", "eggetarian", "jain"])
async def test_demo_menu_and_shared_budget(demo, diet):
    form = dict(**CONSENT, setup=dict(SETUP, diet=diet))
    assert (await demo.post("/api/auth/demo", json=form)).status_code == 204
    profile = (await demo.get("/api/profile")).json()
    assert profile["diet"] == diet and profile["allergens"] == ["peanut"]
    assert str(profile["budget"]) == "629.01"
    first = await send(demo, "add D0002")  # Chettinad Chicken
    assert not first["usage"]
    if diet != "nonveg":
        assert not first["conversation"]["preview"]
        assert not (await demo.get("/api/chat")).json()["cart"]["items"]
        return
    assert first["conversation"]["preview"]
    second = await send(demo, "add D0001", 1)  # Mysore Masala Dosa, same restaurant
    assert not second["usage"]
    assert second["conversation"]["preview"]["cart"]["total"] == "629.00"
    await send(demo, "add D0002", 2)
    assert (await demo.get("/api/chat")).json()["cart"]["total"] == "629.00"


async def test_demo_zero_budget_is_binding(demo):
    form = dict(**CONSENT, setup=dict(SETUP, budget=0, allergens=[]))
    assert (await demo.post("/api/auth/demo", json=form)).status_code == 204
    assert (await demo.get("/api/profile")).json()["allergens"] == []
    assert not (await send(demo, "add D0002"))["conversation"]["preview"]
    assert not (await demo.get("/api/chat")).json()["cart"]["items"]


async def test_two_fresh_guests(demo, app):
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url=app.state.origin,
        headers={"Origin": app.state.origin, "X-Twiggy-CSRF": "1"},
    ) as other:
        for client in (demo, other):
            assert (await client.post("/api/auth/demo", json=CONSENT)).status_code == 204
        a = (await demo.get("/api/profile")).json()
        b = (await other.get("/api/profile")).json()
        assert a["addresses"][0]["id"] != b["addresses"][0]["id"]
        assert a["diet"] == "nonveg" and not a["allergens"] and a["budget"] == "500"
        assert (await demo.patch("/api/profile", json={"budget": 600})).status_code == 200
        assert (await other.get("/api/profile")).json() == b
        first = await send(demo, "add D2114")
        assert first["conversation"]["preview"]
        empty = (await other.get("/api/chat")).json()
        assert not empty["cart"]["items"] and not empty["conversation"]["decision_id"]
        assert not (await send(other, "yes"))["conversation"]["preview"]
        assert (await send(demo, "yes", 1))["conversation"]["state"] == "ORDER_PLACED"
        assert not (await other.get("/api/chat")).json()["order"]
        assert (await demo.post("/api/auth/logout")).status_code == 204
        assert (await demo.post("/api/auth/demo", json=CONSENT)).status_code == 204
        assert (await demo.get("/api/chat")).json() == empty


@pytest.fixture
async def guest(demo, app, monkeypatch):
    # Avoid interference from previous tests on a reused disposable database.
    for key in ("GROQ_RPD", "GROQ_RPM", "GROQ_TPM", "GROQ_TPD", "GEMINI_RPD", "GEMINI_RPM"):
        monkeypatch.setenv("GENIE_" + key, "999999")
    # All vendor I/O must be mocked even if the SDK changes HTTP implementation.
    import asyncio

    original = asyncio.BaseEventLoop.create_connection

    async def local_only(self, factory, host=None, port=None, **kwargs):
        if host not in ("localhost", "127.0.0.1", "::1"):
            pytest.fail("Unexpected network in offline test")
        return await original(self, factory, host, port, **kwargs)

    monkeypatch.setattr(asyncio.BaseEventLoop, "create_connection", local_only)
    monkeypatch.setenv("GOOGLE_GENAI_HTTP_CLIENT", "httpx")
    monkeypatch.setenv("GEMINI_API_KEY", "offline-test")
    assert (await demo.post("/api/auth/demo", json=CONSENT)).status_code == 204
    return await app.state.identity.resolve(demo.cookies[app.state.cookie], "web")


def rows(db, guest):
    with db.connect() as c:
        return c.execute(
            text(
                "select provider,outcome,event_id from inference_usage where user_id=:user order by started_at"
            ),
            dict(user=guest.user_id),
        ).all()


async def test_fallback_metering(app, demo, guest, monkeypatch, db):
    from intelligence.providers import Providers
    from intelligence.resolver import simple

    app.state.providers.order = ("gemini", "groq")
    calls = []

    async def transport(self, request):
        assert app.state.engine.pool.checkedout() == 0
        calls.append(request.url.host)
        if len(calls) == 1:
            return httpx.Response(
                503,
                json={
                    "error": {
                        "code": 503,
                        "message": "temporarily unavailable",
                        "status": "UNAVAILABLE",
                    }
                },
            )
        value = simple("add", preference="spicy").model_dump_json()
        return httpx.Response(
            200,
            json=dict(
                id="test",
                model="openai/gpt-oss-20b",
                choices=[
                    dict(
                        index=0, message=dict(content=value, role="assistant"), finish_reason="stop"
                    )
                ],
                usage=dict(prompt_tokens=510, completion_tokens=62, total_tokens=572),
            ),
        )

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", transport)
    result = await send(demo, "order something spicy that works for lunch under 300")
    records = rows(db, guest)
    assert [r[:2] for r in records] == [("gemini", "temporary"), ("groq", "ok")], (
        calls,
        result["usage"],
    )
    assert len(calls) == 2 and records[0].event_id == records[1].event_id
    assert result["conversation"]["preview"]
    monkeypatch.setenv("GENIE_GROQ_RPD", "1")
    monkeypatch.setenv("GENIE_GEMINI_RPD", "1")
    app.state.providers = Providers()
    stopped = await send(demo, "show me a spicy dosa", 1)
    assert not stopped["usage"] and len(calls) == 2 and rows(db, guest) == records
    await send(demo, "no", 2)
    assert len(calls) == 2


async def test_provider_outage_and_limit_leave_mcp_available(
    app, demo, guest, monkeypatch, db, mcp_client
):
    import asyncio

    started, release = asyncio.Event(), asyncio.Event()

    async def transport(self, request):
        started.set()
        await release.wait()
        raise httpx.ReadTimeout("offline")

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", transport)
    job = asyncio.create_task(send(demo, "show me spicy dosa under 200"))
    await asyncio.wait_for(started.wait(), 12)
    try:
        async with mcp_client() as (call, session, _):
            assert len((await session.list_tools()).tools) == 8
            assert not (await call("view_cart"))["cart"]["items"]
    finally:
        release.set()
    result = await job
    assert not result["conversation"]["preview"]
    assert [r[:2] for r in rows(db, guest)] == [("groq", "timeout")]
    monkeypatch.setenv("GENIE_GROQ_RPD", "1")
    monkeypatch.setenv("GENIE_GEMINI_RPD", "1")
    assert not (await send(demo, "find dosa", 1))["usage"]
    async with mcp_client() as (call, _, _):
        await call("add_to_cart", dish_id="D0001")
        await call("preview_order", expected="previewed")
    assert len(rows(db, guest)) == 1


async def test_atomic_reservations_and_replay(guest, db, app, monkeypatch):
    import asyncio

    from business_logic.inference import Budget

    # Leave exactly one shared slot even when other tests have used this database.
    with db.connect() as conn:
        used = conn.scalar(text(
            "SELECT count(*) FROM inference_usage WHERE provider='groq' "
            "AND started_at > now() - interval '1 day'"
        ))
    monkeypatch.setenv("GENIE_GROQ_RPD", str(used + 1))

    def new():
        return Budget(app.state.identity.sessions, guest.user_id, guest.token_id, uuid4())

    a, b = new(), new()
    result = await asyncio.gather(a.reserve("groq"), b.reserve("groq"))
    assert result.count(None) == result.count("provider_quota") == 1
    assert await (a, b)[result.index(None)].reserve("groq") == "duplicate"
    assert len(rows(db, guest)) == 1
    await app.state.identity.revoke(guest.user_id, guest.token_id, "web")
    assert await new().reserve("groq") == "session"


async def test_private_runner_reuses_workflow_and_never_grants_public_chat(demo, app, monkeypatch):
    from evaluation.genie import scenario
    from intelligence.resolver import simple
    from interfaces.chat_schemas import ChatEvent
    from persistence.conversations import Conflict

    profile = dict(city="Bengaluru", diet="veg", allergens=[], budget=500)
    token = (await demo.post("/api/eval/token", json=profile)).json()["token"]
    assert (
        await demo.get("/api/chat", headers={"Authorization": "Bearer " + token})
    ).status_code == 401
    assert (await demo.post("/api/eval/token", json={**profile, "live": True})).status_code == 422

    async def model(text, state, metrics):
        return simple("add", preference="spicy")

    monkeypatch.setattr(app.state.providers, "interpret", model)
    run = await scenario(app, profile, live=True)
    event = ChatEvent(
        event_id=uuid4(), expected_revision=0, message="order something spicy that works for lunch under 300"
    )
    events = await run(event)
    assert events[-1]["conversation"]["preview"]
    assert any(e.get("tool") == "preview_order" for e in events)
    with pytest.raises(Conflict):
        await run(event)
    decline = await run(ChatEvent(event_id=uuid4(), expected_revision=1, message="no"))
    assert any(e.get("status") == "confirmation_declined" for e in decline)
    fresh = await scenario(app, profile)
    assert not (await fresh(event))[-1]["conversation"]["preview"]


async def test_browser_allowance_counts_turns_and_never_manual_actions(demo, app, monkeypatch):
    from business_logic.inference import Budget

    assert (await demo.post("/api/auth/demo", json=CONSENT)).status_code == 204
    session = (await demo.get("/api/session")).json()
    assert session["remaining_inference_turns"] is None
    assert session["account_kind"] == "demo" and not session["can_manage_mcp_tokens"]
    who = await app.state.identity.resolve(demo.cookies[app.state.cookie], "web")
    for key in ("GROQ_RPD", "GROQ_RPM", "GROQ_TPM", "GROQ_TPD", "GEMINI_RPD", "GEMINI_RPM"):
        monkeypatch.setenv("GENIE_" + key, "999999")
    for index in range(5):
        budget = Budget(app.state.identity.sessions, who.user_id, who.token_id, uuid4())
        assert await budget.reserve("groq") is None
        if not index:
            assert await budget.reserve("gemini") is None
        current = (await demo.get("/api/session")).json()
        assert current["remaining_inference_turns"] is None
    assert current["inference_status"] == "available" and not current["next_eligible_at"]
    result = await send(demo, None, basket_edit=dict(dish_id="D2114", expected_version=0))
    assert result["conversation"]["preview"]["cart"]["total"] == "272.00"
    assert result["usage"] == []


async def test_order_events_and_history_belong_to_one_session(demo):
    assert (await demo.post("/api/auth/demo", json=CONSENT)).status_code == 204
    await send(demo, "add D2114")
    result = await send(demo, "yes", revision=1)
    key = result["conversation"]["order_id"]
    assert key
    await demo.post("/api/auth/logout")
    assert (await demo.post("/api/auth/demo", json=CONSENT)).status_code == 204
    assert not (await demo.get("/api/orders")).json()["orders"]
    assert (await demo.get(f"/api/orders/{key}/events")).status_code == 404


async def test_registered_reserve_does_not_block_demo(demo, app, monkeypatch):
    from business_logic.inference import Budget

    assert (await demo.post("/api/auth/demo", json=CONSENT)).status_code == 204
    who = await app.state.identity.resolve(demo.cookies[app.state.cookie], "web")
    monkeypatch.setenv("GENIE_GROQ_RPD", "999999")
    monkeypatch.setenv("GENIE_JUDGE_RESERVE", "999999")
    for key in ("RPM", "TPM", "TPD"):
        monkeypatch.setenv("GENIE_GROQ_" + key, "999999")
    args = app.state.identity.sessions, who.user_id, who.token_id, uuid4()
    assert await Budget(*args, registered=True).reserve("groq") == "provider_quota"
    assert await Budget(*args).reserve("groq") is None
    import httpx
    from intelligence.providers import Unavailable

    providers = app.state.providers
    await providers.groq_capacity(httpx.Response(200, headers={"x-ratelimit-remaining-requests": "22"}))
    bound = providers.for_event(Budget(*args, registered=True))
    with pytest.raises(Unavailable, match="provider_quota"):
        await bound.interpret("lunch", "IDLE", [])
