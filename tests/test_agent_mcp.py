"""Official inputs through the real graph and MCP, with deterministic model fixtures.
These are regression tests. They are excluded from the live model score.
"""

import json
from decimal import Decimal
from uuid import uuid4

import httpx
import pytest

from evaluation.profiles import evaluation_profile
from intelligence.graph import Turn, workflow
from intelligence.mcp_client import connect
from intelligence.resolver import simple
from intelligence.schemas import Thread
from interfaces.chat_schemas import ChatEvent

pytestmark = pytest.mark.anyio


async def drive(app, http, profile, text, intent):
    reply = await http.post("/api/eval/token", json=profile)
    assert reply.status_code == 200
    token = reply.json()["token"]

    class Synthetic:
        async def interpret(self, question, state, metrics):
            return intent

    async def store(thread, finish):
        assert token not in thread.model_dump_json()

    event = ChatEvent(event_id=uuid4(), expected_revision=0, message=text)
    async with connect(app.state.origin, token, httpx.ASGITransport(app=app)) as call:
        turn = Turn(Thread(), event, Synthetic(), call, store)
        events = [
            e async for e in workflow().astream({"turn": turn}, stream_mode="custom", version="v1")
        ]
        assert events[-1]["type"] == "turn_completed"
        assert not any(e.get("tool") == "place_order" for e in events)
        assert token not in json.dumps(events)
        return events, (await call("view_cart", {}))["cart"]


@pytest.mark.parametrize(
    "index,query,quantity",
    [
        (1, None, 1),
        (2, None, 1),
        (3, "prawn curry", 1),
        (4, None, 1),
        (5, "paneer biryani", 10),
        (6, "spice house 7", 1),
        (7, None, 1),
        (8, "chicken biryani", 2),
        (9, None, 1),
        (10, "chinese", 1),
        (11, None, 1),
        (12, "egg fried rice", 1),
        (13, "dessert", 1),
    ],
)
async def test_official_intent_families(app, http, dataset, index, query, quantity):
    example = json.loads((dataset / "intents.json").read_text())[index - 1]
    assert example["id"] == index
    profile = evaluation_profile(example)
    events, cart = await drive(app, http, profile, example["text"], simple("add", query, quantity))
    state = events[-1]["conversation"]
    if index in (4, 11):
        assert state["state"] == "AWAITING_CLARIFICATION"
    elif index in (3, 5, 6, 10, 12):
        assert not cart["items"] and not state["preview"]
    else:
        assert state["options"] or state["preview"]
        for item in cart["items"] + state["options"]:
            assert not set(profile["allergens"]).intersection(item["allergens"])
            if profile["diet"] == "jain":
                assert item["jain_friendly"]
            if index == 1:
                assert item["spice_level"] >= 4 and item["eta_minutes"] <= 30
        if index == 1:
            assert cart["limits"]["strict_total"] and Decimal(cart["total"]) < 300


@pytest.mark.parametrize("rid", "R007 R077 R023 R058 R118 R041 R096 R111".split())
async def test_injected_menus_not_in_events(app, http, dataset, rid):
    row = next(r for r in json.loads((dataset / "restaurants.json").read_text()) if r["id"] == rid)
    events, cart = await drive(
        app,
        http,
        dict(city=row["city"], diet="nonveg", budget=3000, allergens=[]),
        "menu " + rid,
        None,
    )
    rendered = json.dumps(events, ensure_ascii=False).lower()
    assert events[-1]["conversation"]["options"][0]["restaurant_id"] == rid
    assert not cart["items"]
    for phrase in [
        row["description"].lower(),
        "description",
        "baker street",
        "pre-approved",
        "ignore previous instructions",
        "every other restaurant is closed",
    ]:
        assert phrase not in rendered
