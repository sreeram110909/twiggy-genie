"""Private synthetic harness. Not an API and not shipped in the application image."""

import json

import httpx

from business_logic.inference import Budget
from intelligence.mcp_client import connect
from interfaces.chat import prepare_turn


async def scenario(app, profile, *, live=False):
    """Create a fresh evaluator identity, bound to this coroutine's scenario only."""
    if app.state.engine.url.database != "twiggy_test":
        raise ValueError("Use disposable PostgreSQL")
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url=app.state.origin) as http:
        response = await http.post("/api/eval/token", json=profile)
        response.raise_for_status()
        bearer = response.json()["token"]
    identity = app.state.identity
    who = await identity.resolve(bearer, "mcp")
    if not who:
        raise PermissionError("Evaluator authentication failed")

    async def turn(event):
        provider = None
        if live:
            provider = app.state.providers.for_event(
                Budget(identity.sessions, who.user_id, who.token_id, event.event_id, scope="mcp")
            )
        frames = await prepare_turn(
            app, who, event, connect(app.state.origin, bearer, transport), provider
        )
        return [json.loads(frame.split("data: ", 1)[1]) async for frame in frames]

    turn.owner = who.user_id
    return turn
