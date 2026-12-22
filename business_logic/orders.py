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
