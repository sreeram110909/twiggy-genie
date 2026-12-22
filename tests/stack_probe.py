"""Run inside the limited application container with disposable PostgreSQL only."""

import asyncio
import json
import os
import resource
import secrets
from pathlib import Path
from time import perf_counter
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy import make_url

from interfaces.main import create_app


def sample(stage):
    root = Path("/sys/fs/cgroup")
    memory = {
        key: (root / ("memory." + key)).read_text().strip()
        for key in ("current", "peak", "max")
        if (root / ("memory." + key)).is_file()
    }
    print(stage, "maxrss", resource.getrusage(resource.RUSAGE_SELF).ru_maxrss, memory, flush=True)


async def main():
    assert make_url(os.environ["DATABASE_URL"]).database == "twiggy_test"
    app = create_app()
    async with app.router.lifespan_context(app):
        sample("Base")
        from interfaces.chat import configure

        os.environ.update(
            GENIE_ENABLED="1",
            GENIE_PRIMARY="gemini",
            GENIE_GEMINI_ENABLED="1",
            GEMINI_API_KEY="offline-test",
            GROQ_API_KEY="offline-test",
        )
        configure(app)
        sample("Graph")
        for provider in ("gemini", "groq"):
            app.state.providers.client(provider)
            sample(provider)
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url=app.state.origin
        ) as client:
            profile = dict(city="Bengaluru", budget=3000, diet="nonveg", allergens=[])
            token = (await client.post("/api/eval/token", json=profile)).json()["token"]
            client.headers["Authorization"] = "Bearer " + token
            async with streamable_http_client(
                app.state.origin + "/mcp", http_client=client
            ) as streams:
                async with ClientSession(*streams[:2]) as session:
                    await session.initialize()
                    assert len((await session.list_tools()).tools) == 8
                    for i in range(2):
                        start = perf_counter()
                        result = await session.call_tool("search_restaurants", {})
                        assert (
                            sum(len(r["dishes"]) for r in result.structuredContent["restaurants"])
                            == 450
                        )
                        print("450 dishes ms", round((perf_counter() - start) * 1000))
                        sample("MCP search")
                        del result
            del client.headers["Authorization"]
            profile.pop("city")
            client.headers.update({"Origin": app.state.origin, "X-Twiggy-CSRF": "1"})
            credentials = dict(username=secrets.token_hex(10), password=secrets.token_urlsafe())
            address = dict(
                city="Bengaluru",
                label="Home",
                address_text="Synthetic",
                latitude=12.975,
                longitude=77.558,
            )
            assert (
                await client.post(
                    "/api/auth/signup", json=dict(**profile, **credentials, address=address)
                )
            ).status_code == 201
            assert (await client.post("/api/auth/login", json=credentials)).status_code == 204
            os.environ["GENIE_DEMO_USERNAME"] = credentials["username"]
            # Patch only the external provider I/O. Real LangChain adapters and MCP.
            value = json.dumps(
                dict(
                    intent="add",
                    query=None,
                    quantity=None,
                    reference=None,
                    preference="spicy",
                    language="en",
                )
            )
            answer = dict(
                choices=[
                    dict(
                        index=0, message=dict(content=value, role="assistant"), finish_reason="stop"
                    )
                ],
                model="openai/gpt-oss-20b",
                id="test",
            )
            with (
                patch(
                    "google.genai.models.AsyncModels.generate_content",
                    new=AsyncMock(side_effect=TimeoutError),
                ),
                patch(
                    "groq.resources.chat.completions.AsyncCompletions.create",
                    new=AsyncMock(return_value=answer),
                ),
            ):
                for revision, message in enumerate(["order something spicy under 300", "no"]):
                    async with httpx.AsyncClient(
                        transport=httpx.ASGITransport(app=app),
                        base_url=app.state.origin,
                        headers={"Origin": app.state.origin, "X-Twiggy-CSRF": "1"},
                    ) as other:
                        start = perf_counter()
                        r, login = await asyncio.gather(
                            client.post(
                                "/api/chat",
                                json=dict(
                                    event_id=str(uuid4()),
                                    expected_revision=revision,
                                    message=message,
                                ),
                            ),
                            other.post("/api/auth/login", json=credentials),
                        )
                        assert login.status_code == 204
                        print("Concurrent login + chat ms", round((perf_counter() - start) * 1000))
                    events = [
                        json.loads(line[6:])
                        for line in r.text.splitlines()
                        if line.startswith("data: ")
                    ]
                    assert events[-1]["type"] == "turn_completed", [e["type"] for e in events]
                    if revision == 0:
                        assert events[-1]["conversation"]["state"] == "AWAITING_CONFIRMATION"
                        assert [m["result"] for m in events[-1]["usage"]] == ["timeout", "ok"]
                    else:
                        assert any(e.get("status") == "confirmation_declined" for e in events)
                    sample("Integrated chat")
        assert app.state.engine.pool.checkedout() == 0
        sample("Released")


if __name__ == "__main__":
    asyncio.run(main())
