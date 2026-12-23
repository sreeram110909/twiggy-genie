"""Simulated elapsed time survives restarts. Each order keeps its original schedule."""

from datetime import timedelta

from sqlalchemy import func, select

from persistence.database import setting
from persistence.models import Order, OrderItem

from .eligibility import rupees

STATES = ("PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED")


def schedule():
    times = [
        setting(f"{stage}_SECONDS", default)
        for stage, default in zip(STATES[1:], (15, 45, 90, 150))
    ]
    if times != sorted(set(times)):
        raise RuntimeError("Simulator thresholds must increase")
    return times


async def now(db):
    return await db.scalar(select(func.clock_timestamp()))


def stage_at(order, instant):
    if order.status == "CANCELLED":
        return "CANCELLED"
    elapsed = (instant - order.placed_at).total_seconds()
    position = sum(elapsed >= t for t in order.transition_seconds)
    return STATES[max(position, STATES.index(order.status))]


async def inspect_order(db, owner, *, order_id, cancel=False):
    stmt = select(Order).where(Order.user_id == owner, Order.id == order_id).with_for_update()
    order = await db.scalar(stmt)
    if not order:
        return dict(status="order_not_found")
    instant = await now(db)
    order.status = stage_at(order, instant)
    allowed = order.status in ("PLACED", "ACCEPTED")
    status = "ok"
    if cancel:
        if allowed:
            order.status = "CANCELLED"
            order.cancelled_at = instant
            allowed = False
        status = "cancelled" if order.status == "CANCELLED" else "cancellation_not_allowed"
    items = await db.scalars(
        select(OrderItem.item_snapshot)
        .where(OrderItem.order_id == order.id)
        .order_by(OrderItem.dish_id)
    )
    return dict(
        status=status,
        order_id=order.id,
        order_status=order.status,
        placed_at=order.placed_at,
        cancelled_at=order.cancelled_at,
        can_cancel=allowed,
        cancel_before=order.placed_at + timedelta(seconds=order.transition_seconds[1]),
        eta_minutes=order.eta_minutes,
        restaurant_id=order.restaurant_id,
        items=list(items),
        total=rupees(order.total_paise),
        currency="INR",
        message="Cancellation is allowed before preparation begins.",
    )


async def usual(sessions, owner):
    """Count a dish once per delivery. Ties keep the most recent, then dish ID."""
    from collections import Counter

    async with sessions() as db:
        instant = await now(db)
        recent = await db.scalars(
            select(Order)
            .where(Order.user_id == owner, Order.status != "CANCELLED")
            .order_by(Order.placed_at.desc(), Order.id.desc())
            .limit(20)
        )
        delivered = [o.id for o in recent if stage_at(o, instant) == "DELIVERED"]
        if not delivered:
            return None
        dishes = await db.scalars(
            select(OrderItem.dish_id)
            .join(Order, Order.id == OrderItem.order_id)
            .where(Order.user_id == owner, Order.id.in_(delivered))
            .order_by(Order.placed_at.desc(), Order.id.desc(), OrderItem.dish_id)
        )
        best = Counter(dishes).most_common(1)
        return best[0] if best else None


async def history(db, owner, offset, size):
    from persistence.models import Restaurant

    instant = await now(db)
    rows = (await db.execute(
        select(Order, Restaurant.name)
        .join(Restaurant, Restaurant.id == Order.restaurant_id)
        .where(Order.user_id == owner)
        .order_by(Order.placed_at.desc(), Order.id.desc())
        .offset(offset).limit(size + 1)
    )).all()
    items = {order.id: [] for order, _ in rows[:size]}
    if items:
        for key, item in await db.execute(
            select(OrderItem.order_id, OrderItem.item_snapshot)
            .where(OrderItem.order_id.in_(items)).order_by(OrderItem.dish_id)
        ):
            items[key].append(item)
    return dict(
        orders=[dict(order_id=o.id, restaurant=name, restaurant_id=o.restaurant_id,
                     placed_at=o.placed_at, order_status=stage_at(o, instant),
                     city=o.delivery_snapshot["city"], items=items[o.id],
                     total=rupees(o.total_paise)) for o, name in rows[:size]],
        more=len(rows) > size,
    )


async def progress(db, identity, who, key):
    # One short read rechecks both session and ownership. Never sleep with a connection.
    row = (await db.execute(
        select(Order, func.clock_timestamp()).where(
            Order.id == key, Order.user_id == who.user_id, identity.web_expiry(who).exists()
        )
    )).one_or_none()
    if row:
        return stage_at(*row)
