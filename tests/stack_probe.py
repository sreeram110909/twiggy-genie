"""Run inside the limited application container with disposable PostgreSQL only."""

import asyncio
import os
import resource
from pathlib import Path
from time import perf_counter

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from pydantic import BaseModel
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


class Intent(BaseModel, extra="forbid"):
    query: str


async def main():
    assert make_url(os.environ["DATABASE_URL"]).database == "twiggy_test"
    app = create_app()
    async with app.router.lifespan_context(app):
        sample("Phase 4 app")
        from langchain.chat_models import init_chat_model
        from langgraph.graph import StateGraph, START, END

        graph = StateGraph(dict)
        graph.add_node("check", lambda state: state)
        graph.add_edge(START, "check")
        graph.add_edge("check", END)
        assert await graph.compile().ainvoke({"ok": True}) == {"ok": True}
        sample("Graph")
        clients = []
        for name in ("google_genai:gemini-3.8-flash", "groq:openai/gpt-oss-20b"):
            model = init_chat_model(name, api_key="offline-test", max_retries=0)
            opts = {"strict": True} if name.startswith("groq:") else {}
            clients.append(model.with_structured_output(Intent, method="json_schema", **opts))
            sample(name)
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
        await asyncio.to_thread(app.state.identity.passwords.hash, "synthetic")
        assert app.state.engine.pool.checkedout() == 0
        sample("Argon2")


if __name__ == "__main__":
    asyncio.run(main())
