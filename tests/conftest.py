"""Integration tests must be pointed explicitly at a disposable test database."""

import os
from pathlib import Path

import pytest
from sqlalchemy import make_url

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
