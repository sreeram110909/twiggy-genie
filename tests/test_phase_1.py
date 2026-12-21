"""Exercise the HTTP boundary, including a real MCP client session."""

import hashlib
import os
import secrets
import time

import httpx
import pytest
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from interfaces.main import create_app

ORIGIN = "http://127.0.0.1:8000"
LIST = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def credential(monkeypatch):
    token = secrets.token_urlsafe(32)
    monkeypatch.delenv("RENDER_EXTERNAL_URL", raising=False)
    monkeypatch.setenv("PUBLIC_ORIGIN", ORIGIN)
    monkeypatch.setenv("MCP_TOKEN_SHA256", hashlib.sha256(token.encode()).hexdigest())
    monkeypatch.setenv("MCP_TOKEN_EXPIRES_AT", str(int(time.time()) + 3600))
    return f"Bearer {token}"


@pytest.fixture
async def client(credential):
    app = create_app()
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url=ORIGIN
        ) as http:
            yield http


@pytest.mark.parametrize("name", ["PUBLIC_ORIGIN", "MCP_TOKEN_SHA256", "MCP_TOKEN_EXPIRES_AT"])
@pytest.mark.parametrize("value", [None, "", "invalid"])
def test_bad_settings_stop_startup(credential, monkeypatch, name, value):
    if value is None:
        monkeypatch.delenv(name)
    else:
        monkeypatch.setenv(name, value)
    with pytest.raises(RuntimeError, match=name):
        create_app()


@pytest.mark.parametrize("origin", ["http://example.org", "https://example.org/path"])
def test_reject_unsafe_origin(credential, monkeypatch, origin):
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
async def test_expires_on_next_request(client, credential, monkeypatch):
    headers = {"Authorization": credential, "Accept": "application/json, text/event-stream"}
    assert (await client.post("/mcp", json=LIST, headers=headers)).status_code == 200
    expiry = int(os.environ["MCP_TOKEN_EXPIRES_AT"])
    monkeypatch.setattr(time, "time", lambda: expiry)
    assert (await client.post("/mcp", json=LIST, headers=headers)).status_code == 401


@pytest.mark.anyio
async def test_render_host_and_origin(credential, monkeypatch):
    origin = "https://twiggy.example.org"
    monkeypatch.delenv("PUBLIC_ORIGIN")
    monkeypatch.setenv("RENDER_EXTERNAL_URL", origin)
    app = create_app()
    headers = {"Authorization": credential, "Accept": "application/json, text/event-stream"}
    async with app.router.lifespan_context(app), httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url=origin, headers=headers
    ) as http:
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
            assert [tool.name for tool in tools] == ["ping"]
            tool = tools[0]
            assert tool.inputSchema["type"] == "object"
            assert tool.inputSchema["properties"] == {}
            assert tool.outputSchema["type"] == "object"
            assert tool.outputSchema["required"] == ["message"]
            assert tool.outputSchema["properties"]["message"]["type"] == "string"
            result = await session.call_tool("ping", {})
            assert not result.isError
            assert result.structuredContent == {"message": "pong"}
