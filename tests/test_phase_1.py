"""Exercise the HTTP boundary, including a real MCP client session."""

import secrets

import httpx
import pytest
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy import func, update

from business_logic.identity import Identity, digest
from interfaces.main import create_app
from persistence.database import runtime_pool
from persistence.models import AuthToken

ORIGIN = "http://127.0.0.1:8000"
LIST = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
async def credential(db, monkeypatch):
    monkeypatch.delenv("RENDER_EXTERNAL_URL", raising=False)
    monkeypatch.setenv("PUBLIC_ORIGIN", ORIGIN)
    engine, sessions = runtime_pool()
    try:
        token = await Identity(sessions).provision(
            "Pune", dict(diet="veg", allergens=[], budget_paise=50000)
        )
        return f"Bearer {token}"
    finally:
        await engine.dispose()


@pytest.fixture
async def client(credential):
    app = create_app()
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url=ORIGIN
        ) as http:
            yield http


@pytest.mark.parametrize("name", ["PUBLIC_ORIGIN", "DATABASE_URL"])
@pytest.mark.parametrize("value", [None, "", "invalid"])
def test_bad_settings_stop_startup(db, monkeypatch, name, value):
    monkeypatch.setenv("PUBLIC_ORIGIN", ORIGIN)
    monkeypatch.delenv("RENDER_EXTERNAL_URL", raising=False)
    if value is None:
        monkeypatch.delenv(name, raising=False)
    else:
        monkeypatch.setenv(name, value)
    with pytest.raises(RuntimeError, match=name):
        create_app()


@pytest.mark.parametrize("origin", ["http://example.org", "https://example.org/path"])
def test_reject_unsafe_origin(db, monkeypatch, origin):
    monkeypatch.setenv("PUBLIC_ORIGIN", origin)
    with pytest.raises(RuntimeError, match="PUBLIC_ORIGIN"):
        create_app()


@pytest.mark.anyio
async def test_routes(client):
    health = await client.get("/health")
    assert health.status_code == 200
    assert health.json() == {"status": "ok"}
    for path in ["/mcp/", "/mcp/mcp"]:
        assert (await client.post(path, json=LIST)).status_code == 404
    for method in ["GET", "POST", "DELETE"]:
        result = await client.request(method, "/mcp")
        assert result.status_code == 401
        assert result.headers["www-authenticate"] == "Bearer"


@pytest.mark.anyio
async def test_bad_credentials(client, credential):
    for values in [
        ["Basic " + secrets.token_urlsafe(32)],
        ["Bearer "],
        ["Bearer " + secrets.token_urlsafe(32)],
        [credential, credential],
    ]:
        headers = [("Authorization", v) for v in values]
        result = await client.post("/mcp", json=LIST, headers=headers)
        assert result.status_code == 401
        assert result.json() == {"detail": "Unauthorized"}


@pytest.mark.anyio
async def test_expires_on_next_request(client, credential, db):
    headers = {"Authorization": credential, "Accept": "application/json, text/event-stream"}
    assert (await client.post("/mcp", json=LIST, headers=headers)).status_code == 200
    with db.begin() as c:
        c.execute(
            update(AuthToken)
            .where(AuthToken.token_digest == digest(credential.split()[1]))
            .values(expires_at=func.now())
        )
    assert (await client.post("/mcp", json=LIST, headers=headers)).status_code == 401


@pytest.mark.anyio
async def test_render_host_and_origin(credential, monkeypatch):
    origin = "https://twiggy.example.org"
    monkeypatch.delenv("PUBLIC_ORIGIN")
    monkeypatch.setenv("RENDER_EXTERNAL_URL", origin)
    app = create_app()
    headers = {"Authorization": credential, "Accept": "application/json, text/event-stream"}
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url=origin, headers=headers
        ) as http,
    ):
        for extra, status in [
            ({}, 200),
            ({"Origin": origin}, 200),
            ({"Origin": "https://other.example.org"}, 403),
            ({"Origin": ""}, 403),
            ([("Origin", origin), ("Origin", "https://other.example.org")], 403),
            ({"Host": "other.example.org"}, 421),
        ]:
            result = await http.post("/mcp", json=LIST, headers=extra)
            assert result.status_code == status


@pytest.mark.anyio
async def test_mcp_contract(client, credential):
    client.headers["Authorization"] = credential
    async with streamable_http_client(ORIGIN + "/mcp", http_client=client) as (read, write, _):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = (await session.list_tools()).tools
            assert len(tools) == 8
            assert {t.name for t in tools} == {
                "search_restaurants",
                "get_menu",
                "add_to_cart",
                "view_cart",
                "preview_order",
                "place_order",
                "track_order",
                "cancel_order",
            }
            for tool in tools:
                assert tool.inputSchema["type"] == tool.outputSchema["type"] == "object"
                assert tool.inputSchema["additionalProperties"] is False
                assert tool.outputSchema["additionalProperties"] is False
                assert tool.outputSchema["required"] == ["status"]
                assert tool.outputSchema["properties"]["status"]["type"] == "string"
            assert next(t for t in tools if t.name == "view_cart").inputSchema["properties"] == {}
            result = await session.call_tool("view_cart", {})
            assert not result.isError
            assert result.structuredContent["cart"]["items"] == []
            assert (await session.call_tool("ping", {})).isError
