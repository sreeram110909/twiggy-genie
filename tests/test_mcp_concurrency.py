"""Competing actions run through the SDK on the same or separate bearer sessions."""

import asyncio
from uuid import UUID

import pytest
from sqlalchemy import func, select, update

from business_logic import orders
from persistence.models import Confirmation, Order, User

pytestmark = pytest.mark.anyio


async def test_eight_independent_sessions(mcp_client):
    async def run(qty):
        async with mcp_client(budget=4000) as (call, _, owner):
            await call("add_to_cart", dish_id="D0001", quantity=qty)
            cart = (await call("view_cart"))["cart"]
            assert cart["items"][0]["quantity"] == qty
            return owner

    assert len(set(await asyncio.gather(*(run(i) for i in range(1, 9))))) == 8


async def test_competing_edits_and_previews(mcp_client):
    async with mcp_client() as (call, _, _):
        for version in (0, 1):
            pair = await asyncio.gather(
                *(
                    call("add_to_cart", None, dish_id="D0001", expected_version=version)
                    for _ in range(2)
                )
            )
            assert sorted(r["status"] for r in pair) == ["ok", "stale_cart"]
        receipts = await asyncio.gather(*(call("preview_order", "previewed") for _ in range(2)))
        pair = await asyncio.gather(
            *(call("place_order", None, confirmation_id=r["confirmation_id"]) for r in receipts)
        )
        assert sorted(r["status"] for r in pair) == ["order_placed", "stale_preview"]


@pytest.mark.parametrize("high", [False, True])
async def test_decline_racing_purchase(mcp_client, db, high):
    async with mcp_client() as (call, _, owner):
        await call("add_to_cart", dish_id="D0001", quantity=6 if high else 1)
        key = (await call("preview_order", "previewed"))["confirmation_id"]
        if high:
            await call("place_order", "requires_high_value_approval", confirmation_id=key)
        decline, buy = await asyncio.gather(
            call("preview_order", None, decline_confirmation_id=key),
            call("place_order", None, confirmation_id=key, high_value_approved=high),
        )
        with db.connect() as c:
            count = c.scalar(select(func.count()).select_from(Order).where(Order.user_id == owner))
        assert (decline["status"], buy["status"], count) in {
            ("confirmation_declined", "stale_preview", 0),
            ("already_placed", "order_placed", 1),
        }
        assert await call("place_order", buy["status"], confirmation_id=key) == buy


async def test_decline_and_pending_expiry(mcp_client, db):
    async with mcp_client() as (call, _, _):
        for qty in (1, 6):
            await call(
                "add_to_cart",
                dish_id="D0001",
                quantity=qty,
                operation="switch",
                expected_version=(await call("view_cart"))["cart"]["version"],
            )
            receipt = await call("preview_order", "previewed")
            key = receipt["confirmation_id"]
            if qty == 6:
                await call("place_order", "requires_high_value_approval", confirmation_id=key)
            for _ in range(2):
                await call("preview_order", "confirmation_declined", decline_confirmation_id=key)
            await call(
                "place_order", "stale_preview", confirmation_id=key, high_value_approved=qty == 6
            )
            assert (await call("view_cart"))["cart"] == receipt["cart"]
        key = (await call("preview_order", "previewed"))["confirmation_id"]
        await call("place_order", "requires_high_value_approval", confirmation_id=key)
        with db.begin() as c:
            c.execute(
                update(Confirmation)
                .where(Confirmation.id == UUID(key))
                .values(expires_at=func.clock_timestamp())
            )
        await call(
            "place_order", "confirmation_expired", confirmation_id=key, high_value_approved=True
        )


async def test_placement_waits_for_profile(mcp_client, app):
    async with mcp_client() as (call, _, owner):
        await call("add_to_cart", dish_id="D0001")
        key = (await call("preview_order", "previewed"))["confirmation_id"]
        async with app.state.identity.sessions.begin() as db:
            await db.execute(
                update(User)
                .where(User.id == owner)
                .values(budget_paise=0, profile_version=User.profile_version + 1)
            )
            task = asyncio.create_task(call("place_order", "stale_preview", confirmation_id=key))
            await asyncio.sleep(0)
        await task
        await call("preview_order", "budget_exceeded")


async def test_cancel_waits_for_locked_order(mcp_client, app, monkeypatch):
    from datetime import timedelta

    async with mcp_client() as (call, _, _):
        await call("add_to_cart", dish_id="D0001")
        key = (await call("preview_order", "previewed"))["confirmation_id"]
        order = (await call("place_order", "order_placed", confirmation_id=key))["order_id"]
        async with app.state.identity.sessions.begin() as db:
            row = await db.get(Order, UUID(order), with_for_update=True)
            elapsed = 44

            async def clock(_):
                return row.placed_at + timedelta(seconds=elapsed)

            monkeypatch.setattr(orders, "now", clock)
            task = asyncio.create_task(
                call("cancel_order", "cancellation_not_allowed", order_id=order)
            )
            await asyncio.sleep(0)
            elapsed = 45
        assert (await task)["order_status"] == "PREPARING"
