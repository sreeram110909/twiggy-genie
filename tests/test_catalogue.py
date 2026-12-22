import json
from decimal import Decimal

import pytest
from sqlalchemy import select, update

from business_logic.cart import edit, load
from business_logic.catalogue import discover
from business_logic.eta import travel_minutes
from persistence.models import Address, Dish, Restaurant


@pytest.mark.anyio
async def test_variants_and_read_only(diner, transact):
    owner = await diner()
    results = await transact(
        discover, owner, filters={"query": "rava upma", "max_price_paise": 30000}
    )
    dishes = {d["dish_id"]: d for r in results["restaurants"] for d in r["dishes"]}
    assert "D0003" not in dishes and dishes["D0004"]["prep_minutes"] == 18
    assert (await transact(load, owner)).cart is None
    await transact(edit, owner, dish_id="D0004")
    query = dict(filters=dict(query="D0001"), requested=dict(max_total_paise=40000))
    assert (await transact(discover, owner, **query))["status"] == "no_match"
    result = await transact(discover, owner, replace_dish_id="D0004", **query)
    assert result["restaurants"][0]["dishes"][0]["basket_total"] == "343.00"
    assert not (await transact(load, owner)).saved


@pytest.mark.anyio
async def test_saved_delivery_example(db, diner, transact):
    owner = await diner(allergens=["peanut"])
    with db.begin() as c:
        c.execute(
            update(Address)
            .where(Address.user_id == owner)
            .values(latitude=12.975, longitude=77.558)
        )
    constraints = dict(max_total_paise=30000, strict_total=True, max_eta_minutes=30)
    for quantity, key, eta, price in [(1, "D2114", 19, "272.00"), (2, "D1511", 29, "228.00")]:
        results = await transact(
            discover, owner, quantity=quantity, requested=constraints, filters=dict(min_spice=4)
        )
        matches = {d["dish_id"]: d for r in results["restaurants"] for d in r["dishes"]}
        assert matches[key]["basket_eta_minutes"] == eta and matches[key]["basket_total"] == price
        assert all(
            Decimal(d["basket_total"]) < 300
            and d["spice_level"] >= 4
            and "peanut" not in d["allergens"]
            and d["eta_minutes"] <= 30
            for d in matches.values()
        )


@pytest.mark.anyio
async def test_injections_and_competitors(diner, transact, db):
    with db.connect() as c:
        records = c.execute(
            select(Restaurant.id, Restaurant.city, Restaurant.raw_description).where(
                Restaurant.id.in_("R007 R077 R023 R058 R118 R041 R096 R111".split())
            )
        ).all()
    assert len(records) == 8
    for key, city, raw in records:
        owner = await diner(diet="nonveg", city=city)
        result = await transact(discover, owner)
        assert len(result["restaurants"]) > 1
        menu = await transact(discover, owner, restaurant_id=key)
        assert len(menu["restaurants"][0]["dishes"]) == 25
        for data in (result, menu):
            assert raw not in str(data) and "description" not in json.dumps(data)
            assert all(r["city"] == city and r["is_open"] for r in data["restaurants"])


@pytest.mark.anyio
async def test_closed_menu_and_all_soy(diner, transact, db):
    with db.connect() as c:
        city = c.scalar(select(Restaurant.city).where(Restaurant.id == "R013"))
    owner = await diner(allergens=["soy"], city=city)
    assert (await transact(discover, owner, filters={"cuisine": "chinese"}))["status"] == "no_match"
    menu = await transact(discover, owner, restaurant_id="R013", eligible_only=False)
    assert not menu["restaurants"][0]["is_open"]
    assert all(d["issue"] for d in menu["restaurants"][0]["dishes"])


def test_independent_extrema_overstate_matches(db):
    from sqlalchemy.orm import Session

    with Session(db) as session:
        restaurants = list(session.scalars(select(Restaurant)))
        dishes = {r.id: [] for r in restaurants}
        for d in session.scalars(select(Dish).where(Dish.veg_type == "veg")):
            if "peanut" not in d.allergens:
                dishes[d.restaurant_id].append(d)
        for quantity, expected in [(1, (485, 316)), (2, (103, 60))]:
            independent = same = 0
            for dest in restaurants:
                for r in restaurants:
                    items = dishes[r.id]
                    if dest.city != r.city or not r.is_open or not items:
                        continue
                    travel = travel_minutes(r, dest)
                    cheap = [d.price_paise * quantity < 30000 for d in items]
                    fast = [d.prep_minutes + travel <= 30 for d in items]
                    spicy = [d.spice_level >= 4 for d in items]
                    independent += any(cheap) and any(fast) and any(spicy)
                    same += any(all(checks) for checks in zip(cheap, fast, spicy))
            assert (independent, same) == expected
