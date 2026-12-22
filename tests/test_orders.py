import asyncio
from datetime import timedelta

import pytest

from business_logic import orders
from business_logic.cart import edit
from business_logic.checkout import place, preview
from persistence.database import runtime_pool

pytestmark = pytest.mark.anyio


async def buy(diner, transact):
    owner = await diner()
    await transact(edit, owner, dish_id="D0001")
    receipt = await transact(preview, owner)
    return owner, await transact(place, owner, confirmation_id=receipt["confirmation_id"])


async def test_timeline_and_new_pool(diner, transact, monkeypatch):
    owner, purchase = await buy(diner, transact)

    async def clock(db):
        return purchase["placed_at"] + timedelta(seconds=elapsed)

    monkeypatch.setattr(orders, "now", clock)
    for elapsed, stage in [
        (0, "PLACED"),
        (14.999, "PLACED"),
        (15, "ACCEPTED"),
        (45, "PREPARING"),
        (90, "OUT_FOR_DELIVERY"),
        (150, "DELIVERED"),
    ]:
        engine, sessions = runtime_pool()
        try:
            async with sessions.begin() as db:
                response = await orders.inspect_order(db, owner, order_id=purchase["order_id"])
                assert response["order_status"] == stage and response["can_cancel"] == (
                    elapsed < 45
                )
                assert response["items"][0]["unit_price"] == "343.00"
        finally:
            await engine.dispose()
    assert (
        await transact(orders.inspect_order, owner, order_id=purchase["order_id"], cancel=True)
    )["status"] == "cancellation_not_allowed"


@pytest.mark.parametrize("seconds", [0, 15, 44.999, 45, 90, 150])
async def test_owner_and_cancel_cutoff(diner, transact, monkeypatch, seconds):
    owner, purchase = await buy(diner, transact)
    other = await diner()

    async def clock(db):
        return purchase["placed_at"] + timedelta(seconds=seconds)

    monkeypatch.setattr(orders, "now", clock)

    async def request(who, cancel):
        return await transact(
            orders.inspect_order, who, order_id=purchase["order_id"], cancel=cancel
        )

    for cancel in [True, False]:
        assert await request(other, cancel) == {"status": "order_not_found"}
    first, second = await asyncio.gather(request(owner, True), request(owner, True))
    assert first == second and first["status"] == (
        "cancelled" if seconds < 45 else "cancellation_not_allowed"
    )
    cancelled = seconds < 45
    seconds = 999
    assert (await request(owner, False))["order_status"] == (
        "CANCELLED" if cancelled else "DELIVERED"
    )


async def test_clock_checked_after_waiting_for_order_lock(app, diner, transact, monkeypatch):
    from persistence.models import Order

    owner, purchase = await buy(diner, transact)
    seconds = 44

    async def clock(db):
        return purchase["placed_at"] + timedelta(seconds=seconds)

    monkeypatch.setattr(orders, "now", clock)
    async with app.state.identity.sessions.begin() as db:
        await db.get(Order, purchase["order_id"], with_for_update=True)
        request = asyncio.create_task(
            transact(orders.inspect_order, owner, order_id=purchase["order_id"], cancel=True)
        )
        await asyncio.sleep(0)
        seconds = 45
    assert (await request)["status"] == "cancellation_not_allowed"
