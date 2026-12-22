"""Drive a real cookie, the compiled graph and the authenticated MCP endpoint."""

import json
import secrets
from uuid import uuid4

import pytest

from intelligence.providers import Unavailable
from intelligence.resolver import simple

pytestmark = pytest.mark.anyio


class Chat:
    def __init__(self, http):
        self.http = http
        self.rev = 0
        self.events = []

    async def send(self, text=None, **fields):
        body = dict(event_id=str(uuid4()), expected_revision=self.rev, **fields)
        if text is not None:
            body["message"] = text
        r = await self.http.post("/api/chat", json=body)
        assert r.status_code == 200, r.status_code
        self.events = [
            json.loads(line[6:]) for line in r.text.splitlines() if line.startswith("data: ")
        ]
        assert self.events[-1]["type"] == "turn_completed", self.events
        self.rev = self.events[-1]["conversation"]["revision"]
        return self.events[-1]["conversation"]

    def tools(self):
        return [e["tool"] for e in self.events if e["type"] == "tool_started"]


@pytest.fixture
async def chat(http, app, monkeypatch):
    from interfaces.chat import configure

    monkeypatch.setenv("GENIE_ENABLED", "1")
    configure(app)

    async def interpret(text, state, metrics):
        if "offline" in text:
            raise Unavailable()
        if "prawn" in text:
            return simple("add", "prawn curry")
        return simple("add", preference="spicy")

    app.state.providers.interpret = interpret
    http.headers.update({"Origin": app.state.origin, "X-Twiggy-CSRF": "1"})
    login = dict(username=secrets.token_hex(10), password=secrets.token_urlsafe())
    signup = dict(
        **login,
        diet="veg",
        budget=3000,
        allergens=["peanut"],
        address=dict(
            label="Test",
            address_text="Private test address",
            city="Bengaluru",
            latitude=12.975,
            longitude=77.558,
        ),
    )
    assert (await http.post("/api/auth/signup", json=signup)).status_code == 201
    assert (await http.post("/api/auth/login", json=login)).status_code == 204
    return Chat(http)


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
