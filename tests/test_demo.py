import json
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import text

from interfaces.chat import configure

pytestmark = pytest.mark.anyio
CONSENT = dict(eligible_adult_in_india=True, synthetic_only=True, accept_provider_processing=True)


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
    data = dict(event_id=str(uuid4()), expected_revision=revision, message=message, **kwargs)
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
