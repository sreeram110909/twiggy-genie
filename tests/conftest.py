"""Integration tests must be pointed explicitly at a disposable test database."""

import json
import os
import secrets
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import make_url

from intelligence.providers import Unavailable
from intelligence.resolver import simple
from persistence.database import maintenance_engine
from persistence.seed import download, seed


@pytest.fixture(scope="session")
def dataset(tmp_path_factory):
    if directory := os.getenv("TWIGGY_DATASET"):
        return Path(directory)
    return download(tmp_path_factory.mktemp("official"))


@pytest.fixture(scope="session")
def db(dataset):
    url = os.environ["TEST_DATABASE_URL"]
    if make_url(url).database != "twiggy_test":
        raise RuntimeError("Use a disposable twiggy_test database")
    previous = os.environ.get("DATABASE_URL")
    os.environ["DATABASE_URL"] = url
    try:
        with maintenance_engine() as engine:
            seed(engine, dataset)
            yield engine
    finally:
        if previous is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = previous


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
async def app(db, monkeypatch):
    from interfaces.main import create_app

    monkeypatch.setenv("PUBLIC_ORIGIN", "https://twiggy.example.org")
    app = create_app()
    async with app.router.lifespan_context(app):
        yield app


@pytest.fixture
async def http(app):
    import httpx

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url=app.state.origin
    ) as client:
        yield client


@pytest.fixture
async def diner(app):
    async def create(diet="veg", allergens=(), budget=300000, city="Bengaluru"):
        identity = app.state.identity
        token = await identity.provision(
            city, dict(diet=diet, allergens=list(allergens), budget_paise=budget)
        )
        return (await identity.resolve(token, "mcp")).user_id

    return create


@pytest.fixture
async def transact(app):
    async def execute(action, owner, **kwargs):
        async with app.state.identity.sessions.begin() as session:
            return await action(session, owner, **kwargs)

    return execute


@pytest.fixture
def mcp_client(app, http):
    """Acquire a fresh evaluator identity and drive the actual Streamable HTTP endpoint."""
    from contextlib import asynccontextmanager

    import httpx
    from jsonschema import Draft202012Validator
    from mcp import ClientSession
    from mcp.client.streamable_http import streamable_http_client

    @asynccontextmanager
    async def connect(*, city="Bengaluru", diet="veg", allergens=(), budget=3000, token=None):
        if token is None:
            profile = dict(city=city, diet=diet, allergens=list(allergens), budget=budget)
            issued = await http.post("/api/eval/token", json=profile)
            assert issued.status_code == 200
            token = issued.json()["token"]
        owner = (await app.state.identity.resolve(token, "mcp")).user_id
        async with (
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app),
                base_url=app.state.origin,
                headers={"Authorization": "Bearer " + token},
            ) as client,
            streamable_http_client(app.state.origin + "/mcp", http_client=client) as (
                read,
                write,
                _,
            ),
            ClientSession(read, write) as session,
        ):
            await session.initialize()
            schemas = {
                t.name: Draft202012Validator(t.outputSchema)
                for t in (await session.list_tools()).tools
            }

            async def call(name, expected="ok", **fields):
                response = await session.call_tool(name, fields)
                data = response.structuredContent
                schemas[name].validate(data)
                if expected:
                    assert data["status"] == expected, (name, data["status"], expected)
                assert response.isError == (
                    data["status"]
                    not in {
                        "ok",
                        "no_match",
                        "order_placed",
                        "confirmation_declined",
                        "previewed",
                        "cancelled",
                        "requires_high_value_approval",
                    }
                )
                assert response.content and all(
                    c.type == "text" and c.text for c in response.content
                )
                return data

            yield call, session, owner

    return connect


# Chat tests deliberately replace language interpretation only.


class Chat:
    def __init__(self, http):
        self.http = http
        self.rev = 0
        self.events = []

    async def send(self, text=None, **fields):
        body = dict(event_id=str(uuid4()), expected_revision=self.rev, **fields)
        if text is not None:
            body["message"] = text
            body.setdefault("ai_consent", True)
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
    monkeypatch.setenv("GENIE_DEMO_USERNAME", login["username"])
    return Chat(http)
