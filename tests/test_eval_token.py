"""Round 2 contract, real owner isolation and exact decimal conversion."""

import asyncio
import json
from decimal import Decimal

import pytest
from sqlalchemy import func, select

from business_logic.identity import digest
from evaluation.profiles import evaluation_profile
from persistence.models import DIETS, Address, AuthToken, Restaurant, User

pytestmark = pytest.mark.anyio
URL = "/api/eval/token"
PROFILE = dict(diet="veg", allergens=["peanut"], city="Pune", budget=500)


async def mint(http, profile=PROFILE):
    response = await http.post(URL, json=profile)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert list(response.json()) == ["token"]
    return response.json()["token"]


@pytest.mark.parametrize("diet", DIETS)
async def test_same_profile_fresh_users_and_mcp_principals(db, app, http, diet):
    profile = dict(PROFILE, diet=diet, city=" pune ", allergens=["Peanuts", "tree nuts", "peanut"])
    first, second = await asyncio.gather(mint(http, profile), mint(http, profile))
    assert first != second
    ids = set()
    with db.connect() as c:
        lat, lon = c.execute(
            select(
                func.round(func.avg(Restaurant.latitude), 7),
                func.round(func.avg(Restaurant.longitude), 7),
            ).where(Restaurant.city == "Pune")
        ).one()
        for raw in (first, second):
            user = await app.state.identity.resolve(raw, "mcp")
            assert user and await app.state.identity.resolve(raw, "web") is None
            ids.add(user.user_id)
            row = c.execute(
                select(
                    User.__table__,
                    Address.latitude,
                    Address.longitude,
                    Address.city,
                    Address.is_default,
                    Address.coordinate_source,
                    Address.address_text,
                    AuthToken.token_digest,
                )
                .join(Address)
                .join(AuthToken, AuthToken.user_id == User.id)
                .where(User.id == user.user_id)
            ).one()
            assert row.login_identifier is row.password_hash is row.address_text is None
            assert (row.account_type, row.diet, row.allergens, row.budget_paise) == (
                "evaluation",
                diet,
                ["peanut", "tree_nut"],
                50000,
            )
            assert (row.city, row.latitude, row.longitude) == ("Pune", lat, lon)
            assert row.coordinate_source == "city_estimate" and row.is_default
            assert row.token_digest == digest(raw) and row.token_digest != raw
    assert len(ids) == 2


async def test_all_official_profiles(http, dataset):
    intents = json.loads((dataset / "intents.json").read_text())
    tokens = {await mint(http, evaluation_profile(i)) for i in intents}
    assert len(tokens) == 40


@pytest.mark.parametrize(
    "rupees",
    [
        "0",
        "0.01",
        "399.99",
        "400",
        "400.01",
        "499.99",
        "500",
        "500.01",
        "1999",
        "1999.99",
        "2000",
        "2000.01",
        "2001",
        "92233720368547758.07",
    ],
)
async def test_paise(http, db, rupees):
    data = json.dumps(PROFILE).replace("500", rupees)
    result = await http.post(URL, content=data, headers={"Content-Type": "application/json"})
    assert result.status_code == 200
    with db.connect() as c:
        stored = c.scalar(
            select(User.budget_paise)
            .join(AuthToken)
            .where(AuthToken.token_digest == digest(result.json()["token"]))
        )
    assert stored == int(Decimal(rupees) * 100)


@pytest.mark.parametrize(
    "invalid",
    [
        "-1",
        "-0.01",
        "0.001",
        "10.111",
        "499.99999999999999",
        "92233720368547758.08",
        "1e100",
        "true",
        '"500"',
        "null",
        "NaN",
        "Infinity",
    ],
)
async def test_invalid_money(http, invalid):
    result = await http.post(
        URL,
        content=json.dumps(PROFILE).replace("500", invalid),
        headers={"Content-Type": "application/json"},
    )
    assert result.status_code == 422
    assert result.json()["fields"] == ["budget"]


async def test_bad_profile_no_private_echo(http, db):
    with db.connect() as c:
        before = c.scalar(select(func.count()).select_from(User))
        for field in PROFILE:
            incomplete = PROFILE.copy()
            incomplete.pop(field)
            assert (await http.post(URL, json=incomplete)).status_code == 422
        for change in [
            dict(diet="vegan"),
            dict(city="Unknown"),
            dict(allergens=["something"]),
            dict(user_id="private-data"),
            dict(allergens=None),
        ]:
            resp = await http.post(URL, json={**PROFILE, **change})
            assert resp.status_code == 422 and "private-data" not in resp.text
        assert c.scalar(select(func.count()).select_from(User)) == before
    for data in ['{"budget":1,"budget":2}', '{"diet":']:
        assert (
            await http.post(URL, content=data, headers={"Content-Type": "application/json"})
        ).status_code == 400
