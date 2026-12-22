import asyncio

import pytest

from business_logic.cart import current, edit, load

pytestmark = pytest.mark.anyio


async def test_edits_and_limits(diner, transact):
    owner = await diner(budget=50000)
    r = await transact(
        edit, owner, dish_id="D0004", requested={"max_total_paise": 30000, "strict_total": True}
    )
    assert r["cart"]["total"] == "286.00"
    over = await transact(edit, owner, dish_id="D0004", operation="set", quantity=2)
    assert over["status"] == "budget_exceeded" and over["excess"] == "272.00"
    assert over["cart"] == r["cart"]
    assert (await transact(edit, owner, dish_id="D0004", requested={"max_total_paise": 60000}))[
        "status"
    ] == "budget_exceeded"
    two = await transact(
        edit,
        owner,
        dish_id="D0004",
        requested={"max_total_paise": 60000},
        revise_limits=True,
        expected_version=1,
    )
    assert two["cart"]["total"] == "572.00"
    same = await transact(edit, owner, dish_id="D0004", operation="set", quantity=2)
    assert same == two
    new = await transact(edit, owner, dish_id="D0001", operation="replace", replace_dish_id="D0004")
    assert new["cart"]["total"] == "343.00"
    empty = await transact(edit, owner, dish_id="D0001", operation="remove")
    assert empty["cart"]["items"] == [] and empty["cart"]["restaurant"] is None


async def test_failed_edits_and_switch(diner, transact):
    owner = await diner(allergens=["peanut"])
    original = await transact(edit, owner, dish_id="D0001")
    for args, reason in [
        (dict(dish_id="D0010"), "allergen_conflict"),
        (dict(dish_id="D0010", operation="replace", replace_dish_id="D0001"), "allergen_conflict"),
        (dict(dish_id="D1511"), "restaurant_mismatch"),
        (dict(dish_id="D1511", operation="switch"), "version_required"),
        (dict(dish_id="D1502", operation="switch", expected_version=1), "allergen_conflict"),
        (dict(dish_id="D1511", operation="switch", expected_version=0), "stale_cart"),
        (dict(dish_id="D0001", quantity=99), "invalid_quantity"),
        (dict(dish_id="D0001", quantity=True), "invalid_quantity"),
        (dict(dish_id="D0001", requested={"max_eta_minutes": 1}), "eta_exceeded"),
    ]:
        assert (await transact(edit, owner, **args))["status"] == reason
        assert current(await transact(load, owner)) == original
    switched = await transact(
        edit, owner, dish_id="D1511", operation="switch", expected_version=1, quantity=2
    )
    assert switched["cart"]["total"] == "228.00" and switched["cart"]["version"] == 2


@pytest.mark.parametrize(
    "diet,excluded,key,expected",
    [
        ("veg", [], "D0159", "diet_conflict"),
        ("eggetarian", [], "D0002", "diet_conflict"),
        ("eggetarian", [], "D0159", "ok"),
        ("nonveg", ["egg"], "D0159", "allergen_conflict"),
        ("jain", [], "D0001", "diet_conflict"),
        ("jain", ["gluten"], "D0003", "allergen_conflict"),
        ("jain", ["gluten"], "D0005", "ok"),
        ("nonveg", [], "D0301", "restaurant_closed"),
    ],
)
async def test_diet_guards(diner, transact, diet, excluded, key, expected):
    owner = await diner(diet, excluded)
    assert (await transact(edit, owner, dish_id=key))["status"] == expected


async def test_competing_edits(diner, transact):
    owner = await diner()

    async def race(version):
        results = await asyncio.gather(
            *(transact(edit, owner, dish_id="D0001", expected_version=version) for _ in range(2))
        )
        assert sorted(r["status"] for r in results) == ["ok", "stale_cart"]

    await race(0)
    await race(1)
    assert (await transact(load, owner)).quantities == {"D0001": 2}


async def test_spending_alternative_and_binding_allergens(diner, transact):
    owner = await diner(budget=30000)
    result = await transact(
        edit, owner, dish_id="D0001", requested={"exclude_allergens": ["peanut"]}
    )
    suggestion = result["alternative"]["dishes"][0]
    assert (
        int(suggestion["basket_total"].replace(".", "")) <= 30000
        and "peanut" not in suggestion["allergens"]
    )
    assert not (await transact(load, owner)).cart
    await transact(edit, owner, dish_id="D1511", requested={"exclude_allergens": ["peanut"]})
    for fields in ({}, {"exclude_allergens": []}):
        assert (await transact(edit, owner, dish_id="D1502", requested=fields))[
            "status"
        ] == "allergen_conflict"
    result = await transact(
        edit,
        owner,
        dish_id="D1502",
        requested={"exclude_allergens": []},
        revise_limits=True,
        expected_version=1,
    )
    assert result["status"] == "ok"
