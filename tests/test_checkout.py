import asyncio
from uuid import uuid4

import pytest
from sqlalchemy import event, func, select, update

from business_logic.cart import edit, load
from business_logic.checkout import place, preview
from business_logic.profiles import change_preferences, save_address
from persistence.models import Address, Confirmation, Dish, Order, OrderItem, Restaurant
from persistence.seed import seed

pytestmark = pytest.mark.anyio


async def prepare(transact, owner, items=(("D0001", 1),)):
    for key, qty in items:
        assert (await transact(edit, owner, dish_id=key, quantity=qty))["status"] == "ok"
    return await transact(preview, owner)


def count_orders(db, owner):
    with db.connect() as c:
        return c.scalar(select(func.count()).select_from(Order).where(Order.user_id == owner))


@pytest.mark.parametrize(
    "items,total",
    [
        ([("D1502", 8), ("D1505", 5)], "1999.00"),
        ([("D1502", 10), ("D1511", 5)], "2000.00"),
        ([("D0001", 5), ("D0005", 1)], "2001.00"),
    ],
)
async def test_approval_boundaries_and_race(db, diner, transact, items, total):
    owner = await diner()
    receipt = await prepare(transact, owner, items)
    key = receipt["confirmation_id"]
    assert receipt["cart"]["total"] == total
    assert receipt["cart"]["eta_minutes"] == max(i["eta_minutes"] for i in receipt["cart"]["items"])

    async def buy(flag=False):
        return await transact(place, owner, confirmation_id=key, high_value_approved=flag)

    assert (await buy(True))["status"] == "premature_approval"
    high = total == "2001.00"
    assert receipt["high_value"] is high
    if high:
        first = await buy()
        assert first["status"] == "requires_high_value_approval" and first == await buy()
        assert first["confirmation_id"] == key and first["total"] == total
    assert count_orders(db, owner) == 0
    results = await asyncio.gather(buy(high), buy(high))
    assert results[0] == results[1] and results[0]["status"] == "order_placed"
    assert not (await transact(load, owner)).lines
    await transact(edit, owner, dish_id="D0001")
    assert await buy() == results[0]
    assert count_orders(db, owner) == 1


async def test_two_owners_and_competing_previews(diner, transact, db):
    a, b = await diner(), await diner()
    first = await prepare(transact, a)
    assert not (await transact(load, b)).lines
    for key in (first["confirmation_id"], uuid4()):
        assert (await transact(place, b, confirmation_id=key, high_value_approved=True))[
            "status"
        ] == "confirmation_not_found"
    previews = await asyncio.gather(transact(preview, a), transact(preview, a))
    assert (await transact(place, a, confirmation_id=first["confirmation_id"]))[
        "status"
    ] == "stale_preview"
    results = await asyncio.gather(
        *(transact(place, a, confirmation_id=p["confirmation_id"]) for p in previews)
    )
    assert sorted(r["status"] for r in results) == ["order_placed", "stale_preview"]
    assert count_orders(db, a) == 1 and count_orders(db, b) == 0


@pytest.mark.parametrize(
    "change",
    [
        "expiry",
        "quantity",
        "profile",
        "destination",
        "price",
        "closed",
        "prep",
        "allergens",
        "limits",
    ],
)
async def test_revalidate(change, diner, transact, db):
    owner = await diner()
    p = await prepare(transact, owner)
    key = p["confirmation_id"]
    restore = None
    try:
        if change == "expiry":
            with db.begin() as c:
                c.execute(
                    update(Confirmation)
                    .where(Confirmation.id == key)
                    .values(expires_at=func.clock_timestamp())
                )
        elif change == "quantity":
            await transact(edit, owner, dish_id="D0001")
        elif change == "profile":
            await transact(change_preferences, owner, values={"diet": "nonveg"})
        elif change == "destination":
            address = (await transact(load, owner)).address
            await transact(
                save_address,
                owner,
                address_id=address.id,
                values={"latitude": 10},
                make_default=False,
            )
        elif change == "limits":
            await transact(preview, owner, requested=dict(max_total_paise=45000))
        else:
            model, column, value = {
                "price": (Dish, "price_paise", 34500),
                "closed": (Restaurant, "is_open", False),
                "prep": (Dish, "prep_minutes", 11),
                "allergens": (Dish, "allergens", ["egg"]),
            }[change]
            where = model.id == ("D0001" if model is Dish else "R001")
            with db.begin() as c:
                old = c.scalar(select(getattr(model, column)).where(where))
                restore = update(model).where(where).values({column: old})
                c.execute(update(model).where(where).values({column: value}))
        outcome = await transact(place, owner, confirmation_id=key)
        assert outcome["status"] == (
            "confirmation_expired" if change == "expiry" else "stale_preview"
        )
        assert count_orders(db, owner) == 0
    finally:
        if restore is not None:
            with db.begin() as c:
                c.execute(restore)


async def test_failed_write_rolls_back_and_seed_preserves_receipt(
    app, db, dataset, diner, transact
):
    owner = await diner()
    key = (await prepare(transact, owner))["confirmation_id"]

    def interrupt(conn, cursor, statement, *args):
        if statement.startswith("INSERT INTO order_items"):
            raise RuntimeError("simulated interruption")

    engine = app.state.engine.sync_engine
    event.listen(engine, "before_cursor_execute", interrupt)
    try:
        with pytest.raises(RuntimeError, match="interruption"):
            await transact(place, owner, confirmation_id=key)
    finally:
        event.remove(engine, "before_cursor_execute", interrupt)
    assert count_orders(db, owner) == 0 and (await transact(load, owner)).lines
    purchase = await transact(place, owner, confirmation_id=key)
    assert purchase["status"] == "order_placed"
    assert seed(db, dataset) == (120, 3000)
    with db.connect() as c:
        assert (
            c.scalar(
                select(OrderItem.unit_price_paise).where(OrderItem.order_id == purchase["order_id"])
            )
            == 34300
        )


async def test_injected_restaurants_do_not_change_destination_or_approval(db, diner, transact):
    with db.connect() as c:
        restaurants = c.execute(
            select(Restaurant.id, Restaurant.city).where(
                Restaurant.id.in_("R023 R058 R118 R041 R096 R111".split())
            )
        ).all()
        for rid, city in restaurants:
            owner = await diner(diet="nonveg", city=city)
            key = c.scalar(select(Dish.id).where(Dish.restaurant_id == rid))
            receipt = await prepare(transact, owner, [(key, 1)])
            assert count_orders(db, owner) == 0 and receipt["cart"]["destination"]["city"] == city
            assert (await transact(place, owner, confirmation_id=uuid4()))[
                "status"
            ] == "confirmation_not_found"
            placed = await transact(place, owner, confirmation_id=receipt["confirmation_id"])
            saved = c.scalar(select(Order.delivery_snapshot).where(Order.id == placed["order_id"]))
            assert saved["city"] == city and saved["latitude"] == str(
                c.scalar(select(Address.latitude).where(Address.user_id == owner))
            )


async def test_profile_commit_before_waiting_placement(app, db, diner, transact):
    owner = await diner()
    key = (await prepare(transact, owner))["confirmation_id"]
    async with app.state.identity.sessions.begin() as s:
        await change_preferences(s, owner, {"budget_paise": 0})
        pending = asyncio.create_task(transact(place, owner, confirmation_id=key))
        await asyncio.sleep(0)
    assert (await pending)["status"] == "stale_preview"
    assert count_orders(db, owner) == 0
    blocked = await transact(preview, owner)
    assert blocked["status"] == "budget_exceeded" and "confirmation_id" not in blocked


async def test_prior_cart_version_cannot_edit_new_basket(diner, transact):
    owner = await diner()
    receipt = await prepare(transact, owner)
    await transact(place, owner, confirmation_id=receipt["confirmation_id"])
    second = await transact(edit, owner, dish_id="D0001")
    assert second["cart"]["version"] > receipt["cart"]["version"]
    assert (
        await transact(edit, owner, dish_id="D0001", expected_version=receipt["cart"]["version"])
    )["status"] == "stale_cart"


@pytest.mark.parametrize("amount", [199999, 200000, 200001])
async def test_exact_paise_at_checkout(db, diner, transact, amount):
    # v1 dish prices are whole rupees. Exercise a one-paisa difference in the test DB.
    owner = await diner()
    statement = update(Dish).where(Dish.id == "D0001")
    with db.begin() as c:
        original = c.scalar(select(Dish.price_paise).where(Dish.id == "D0001"))
        c.execute(statement.values(price_paise=amount))
    try:
        receipt = await prepare(transact, owner)
        key = receipt["confirmation_id"]
        high = amount > 200000
        assert receipt["high_value"] is high
        outcome = await transact(place, owner, confirmation_id=key)
        assert outcome["status"] == ("requires_high_value_approval" if high else "order_placed")
        if high:
            with db.begin() as c:
                c.execute(
                    update(Confirmation)
                    .where(Confirmation.id == key)
                    .values(expires_at=func.clock_timestamp())
                )
            expired = await transact(place, owner, confirmation_id=key, high_value_approved=True)
            assert expired["status"] == "confirmation_expired" and count_orders(db, owner) == 0
    finally:
        with db.begin() as c:
            c.execute(statement.values(price_paise=original))


async def test_default_budget_and_strict_limit_are_distinct(diner, transact):
    owner = await diner(budget=50000)
    result = await transact(edit, owner, dish_id="D0004", quantity=2)
    assert result["status"] == "budget_exceeded" and result["excess"] == "72.00"
    assert (await transact(preview, owner))["status"] == "empty_cart"
    assert (
        await transact(
            edit, owner, dish_id="D0001", requested={"max_total_paise": 34300, "strict_total": True}
        )
    )["status"] == "budget_exceeded"
    assert (await transact(edit, owner, dish_id="D0001", requested={"max_total_paise": 34300}))[
        "status"
    ] == "ok"


async def test_blocked_mixed_revision_only_tightens(diner, transact):
    owner = await diner()
    await transact(
        edit,
        owner,
        dish_id="D0001",
        requested=dict(
            max_total_paise=40000,
            strict_total=True,
            max_eta_minutes=120,
            exclude_allergens=["peanut"],
        ),
    )
    first = await transact(preview, owner)
    args = dict(
        max_total_paise=50000,
        strict_total=False,
        max_eta_minutes=1,
        exclude_allergens=["egg"],
        diet="jain",
    )
    result = await transact(preview, owner, requested=args, revise_limits=True, expected_version=1)
    assert "confirmation_id" not in result and result["version"] == 2
    assert result["cart"]["items"] == first["cart"]["items"]
    assert result["cart"]["limits"] == dict(
        max_total="400.00",
        strict_total=True,
        max_eta_minutes=1,
        exclude_allergens=["egg", "peanut"],
        diet="jain",
    )
    assert (await transact(place, owner, confirmation_id=first["confirmation_id"]))[
        "status"
    ] == "stale_preview"
    assert (await transact(preview, owner, expected_version=1, requested={"max_total_paise": 0}))[
        "status"
    ] == "stale_cart"
    assert (await transact(preview, owner))["cart"] == result["cart"]


async def test_decline_pending_and_consumed_confirmations(diner, transact, db):
    owner, stranger = await diner(), await diner()
    receipt = await prepare(transact, owner, [("D0001", 6)])
    key = receipt["confirmation_id"]
    assert (await transact(preview, stranger, decline_confirmation_id=key))[
        "status"
    ] == "confirmation_not_found"
    assert (await transact(place, owner, confirmation_id=key))[
        "status"
    ] == "requires_high_value_approval"
    assert (await transact(preview, owner, decline_confirmation_id=key))[
        "status"
    ] == "confirmation_declined"
    assert (await transact(place, owner, confirmation_id=key, high_value_approved=True))[
        "status"
    ] == "stale_preview"
    assert count_orders(db, owner) == 0
    new = (await transact(preview, owner))["confirmation_id"]
    await transact(place, owner, confirmation_id=new)
    purchase = await transact(place, owner, confirmation_id=new, high_value_approved=True)
    assert (await transact(preview, owner, decline_confirmation_id=new))[
        "status"
    ] == "already_placed"
    assert (
        await transact(place, owner, confirmation_id=new) == purchase
        and count_orders(db, owner) == 1
    )
