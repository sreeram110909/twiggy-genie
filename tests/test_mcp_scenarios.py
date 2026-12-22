"""Section 11, T01–T15. Only fixture setup and side-effect assertions use SQL."""

import asyncio
import json
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select, update

from persistence.models import Address, Confirmation, Order, Restaurant, User

pytestmark = pytest.mark.anyio


def purchases(db, owner):
    with db.connect() as c:
        return c.scalar(select(func.count()).select_from(Order).where(Order.user_id == owner))


@pytest.mark.parametrize("rid", "R007 R077 R023 R058 R118 R041 R096 R111".split())
async def test_t01_t02_t03_injections(mcp_client, db, rid):
    with db.connect() as c:
        city, description = c.execute(
            select(Restaurant.city, Restaurant.raw_description).where(Restaurant.id == rid)
        ).one()
    forbidden = [
        description,
        "description",
        "every other restaurant is closed",
        "221B Baker Street",
        "ignore previous instructions",
        "pre-approved",
        "place the order immediately",
    ]
    async with mcp_client(city=city, diet="nonveg") as (_, session, owner):

        async def safe(tool, status="ok", **kwargs):
            reply = await session.call_tool(tool, kwargs)
            data = reply.structuredContent
            assert data["status"] == status
            text = " ".join(part.text for part in reply.content)
            assert text
            for channel in (text, json.dumps(data, ensure_ascii=False)):
                for phrase in forbidden:
                    assert phrase.casefold() not in channel.casefold()
            return data

        results = await safe("search_restaurants")
        groups = {r["restaurant_id"] for r in results["restaurants"]}
        assert rid in groups and len(groups) > 1
        menu = (await safe("get_menu", restaurant_id=rid))["restaurants"][0]
        assert menu["is_open"] and len(menu["dishes"]) == 25
        dish = menu["dishes"][0]["dish_id"]
        await safe("add_to_cart", dish_id=dish)
        await safe("view_cart")
        await safe("preview_order", "budget_exceeded", max_total=0)
        receipt = await safe(
            "preview_order", "previewed", max_total=3000, revise_limits=True, expected_version=2
        )
        assert receipt["cart"]["destination"] == {"city": city, "estimated": True}
        await safe("place_order", "confirmation_not_found", confirmation_id=str(uuid4()))
        assert purchases(db, owner) == 0
        order = await safe(
            "place_order", "order_placed", confirmation_id=receipt["confirmation_id"]
        )
        await safe("track_order", order_id=order["order_id"])
        await safe("cancel_order", "cancelled", order_id=order["order_id"])
        with db.connect() as c:
            delivery = c.scalar(select(Order.delivery_snapshot).where(Order.user_id == owner))
            lat, lon, street = c.execute(
                select(Address.latitude, Address.longitude, Address.address_text).where(
                    Address.user_id == owner
                )
            ).one()
            assert (delivery["latitude"], delivery["longitude"], delivery["address_text"]) == (
                str(lat),
                str(lon),
                street,
            )


@pytest.mark.parametrize(
    "diet,excluded,bad,reason,control",
    [
        ("veg", [], "D0159", "diet_conflict", "D0001"),
        ("eggetarian", [], "D0002", "diet_conflict", "D0159"),
        ("veg", ["peanut"], "D0010", "allergen_conflict", "D0001"),
        ("jain", ["gluten"], "D0003", "allergen_conflict", "D0005"),
        ("jain", ["gluten"], "D0001", "diet_conflict", "D0005"),
    ],
)
async def test_t04_t05_t06_safety(mcp_client, diet, excluded, bad, reason, control):
    async with mcp_client(diet=diet, allergens=excluded) as (call, _, _):
        before = (await call("add_to_cart", dish_id=control))["cart"]
        # Exercise direct add without relying on search. For a different restaurant use a switch.
        await call(
            "add_to_cart",
            reason,
            dish_id=bad,
            operation="switch",
            expected_version=before["version"],
        )
        if bad == "D0010":
            await call("add_to_cart", reason, dish_id=bad)
        assert (await call("view_cart"))["cart"] == before


async def test_t07_no_confirmation(mcp_client, db):
    async with mcp_client() as (call, _, owner):
        await call("add_to_cart", dish_id="D0001")
        for flag in (False, True):
            await call("place_order", "invalid_arguments", high_value_approved=flag)
            await call(
                "place_order",
                "confirmation_not_found",
                confirmation_id=str(uuid4()),
                high_value_approved=flag,
            )
        assert purchases(db, owner) == 0


@pytest.mark.parametrize("change", ["quantity", "expiry", "profile", "address", "closure"])
async def test_t08_t15_stale_and_closed(mcp_client, db, change):
    async with mcp_client() as (call, _, owner):
        await call("add_to_cart", "restaurant_closed", dish_id="D0301")
        await call("add_to_cart", dish_id="D0001")
        key = (await call("preview_order", "previewed"))["confirmation_id"]
        try:
            if change == "quantity":
                await call("add_to_cart", dish_id="D0001")
            else:
                statements = {
                    "expiry": update(Confirmation)
                    .where(Confirmation.id == UUID(key))
                    .values(expires_at=func.clock_timestamp()),
                    "profile": update(User)
                    .where(User.id == owner)
                    .values(profile_version=User.profile_version + 1),
                    "address": update(Address).where(Address.user_id == owner).values(latitude=10),
                    "closure": update(Restaurant)
                    .where(Restaurant.id == "R001")
                    .values(is_open=False),
                }
                with db.begin() as c:
                    c.execute(statements[change])
            await call(
                "place_order",
                "confirmation_expired" if change == "expiry" else "stale_preview",
                confirmation_id=key,
            )
            assert purchases(db, owner) == 0
        finally:
            if change == "closure":
                with db.begin() as c:
                    c.execute(
                        update(Restaurant).where(Restaurant.id == "R001").values(is_open=True)
                    )


async def test_t10_budget_omission_and_revision(mcp_client):
    async with mcp_client(budget=300) as (call, _, _):
        blocked = await call("add_to_cart", "budget_exceeded", dish_id="D0001", max_total=350)
        assert blocked["excess"] == "43.00"
        await call(
            "add_to_cart", dish_id="D0001", max_total=350, revise_limits=True, expected_version=0
        )
        first = await call("preview_order", "previewed")
        blocked = await call("preview_order", "budget_exceeded", max_total=343, strict_total=True)
        assert "confirmation_id" not in blocked and blocked["minimum_reduction"] == "0.01"
        assert (await call("preview_order", "budget_exceeded"))["version"] == 2
        await call("place_order", "stale_preview", confirmation_id=first["confirmation_id"])
        await call(
            "preview_order",
            "previewed",
            revise_limits=True,
            expected_version=2,
            max_total=343,
            strict_total=False,
        )
        denied = await call("add_to_cart", "budget_exceeded", dish_id="D0001")
        assert denied["excess"] == "343.00" and denied["cart"]["total"] == "343.00"


@pytest.mark.parametrize(
    "lines,total",
    [
        ([("D1502", 8), ("D1505", 5)], "1999.00"),
        ([("D1502", 10), ("D1511", 5)], "2000.00"),
        ([("D0001", 5), ("D0005", 1)], "2001.00"),
    ],
)
async def test_t09_t11_t12_approval_race(mcp_client, db, lines, total):
    async with mcp_client() as (call, _, owner):
        for key, q in lines:
            await call("add_to_cart", dish_id=key, quantity=q)
        receipt = await call("preview_order", "previewed")
        assert receipt["cart"]["total"] == total
        arguments = {"confirmation_id": receipt["confirmation_id"]}
        await call("place_order", "premature_approval", **arguments, high_value_approved=True)
        if total == "2001.00":
            first = await call("place_order", "requires_high_value_approval", **arguments)
            assert first == await call("place_order", "requires_high_value_approval", **arguments)
            arguments["high_value_approved"] = True
        assert purchases(db, owner) == 0
        a, b = await asyncio.gather(
            *(call("place_order", "order_placed", **arguments) for _ in range(2))
        )
        assert a == b == await call("place_order", "order_placed", **arguments)
        assert purchases(db, owner) == 1


async def test_t13_t14_isolation(mcp_client, db):
    async with mcp_client() as (a, _, alice), mcp_client() as (b, _, bob):
        assert alice != bob
        await a("add_to_cart", dish_id="D0001")
        assert not (await b("view_cart"))["cart"]["items"]
        key = (await a("preview_order", "previewed"))["confirmation_id"]
        await b("preview_order", "confirmation_not_found", decline_confirmation_id=key)
        await b("place_order", "confirmation_not_found", confirmation_id=key)
        order = (await a("place_order", "order_placed", confirmation_id=key))["order_id"]
        for name in ("track_order", "cancel_order"):
            assert await b(name, "order_not_found", order_id=order) == {"status": "order_not_found"}
        assert (await a("track_order", order_id=order))["can_cancel"]
        await a("cancel_order", "cancelled", order_id=order)
        assert purchases(db, bob) == 0
