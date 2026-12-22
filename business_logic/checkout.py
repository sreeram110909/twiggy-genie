"""One transaction per preview or placement. Never hold a lock across approvals."""

from datetime import timedelta

from sqlalchemy import select

from persistence.models import Confirmation, Order, OrderItem

from . import orders
from .cart import invalidate, load, persist, quote
from .catalogue import suggest
from .eligibility import limits_for, rupees

HIGH_VALUE_PAISE = 200000
PENDING = "PENDING_HIGH_VALUE_APPROVAL"


def snapshot(basket, receipt):
    # Keep the exact destination private. Only the receipt goes to the caller.
    a = basket.address
    return dict(
        receipt=receipt,
        request_limits=basket.saved,
        delivery=dict(
            city=a.city,
            latitude=str(a.latitude),
            longitude=str(a.longitude),
            source=a.coordinate_source,
            address_text=a.address_text,
        ),
    )


async def locked_confirmation(db, owner, key):
    return await db.scalar(
        select(Confirmation)
        .where(Confirmation.id == key, Confirmation.user_id == owner)
        .with_for_update()
    )


async def preview(
    db,
    owner,
    *,
    decline_confirmation_id=None,
    requested=None,
    revise_limits=False,
    expected_version=None,
    ttl=300,
    max_quantity=99,
):
    basket = await load(db, owner, write=True)
    if decline_confirmation_id is not None:
        # Same lock order as placement. A decline never mutates the basket or an order.
        if requested or revise_limits or expected_version is not None:
            return dict(status="invalid_arguments")
        confirmation = await locked_confirmation(db, owner, decline_confirmation_id)
        if not confirmation:
            return dict(status="confirmation_not_found")
        if confirmation.stage == "CONSUMED":
            return dict(status="already_placed", message="Track or cancel the existing order.")
        confirmation.stage = "INVALIDATED"
        return dict(
            status="confirmation_declined", message="Confirmation inactive. Cart unchanged."
        )
    if not basket.lines:
        return dict(status="empty_cart")
    if not basket.address:
        return dict(status="address_required")
    if expected_version is not None and expected_version != basket.version:
        return dict(status="stale_cart", version=basket.version)
    if revise_limits and expected_version is None:
        return dict(status="version_required")
    limits = limits_for(basket.user, basket.saved, requested or {}, revise_limits)
    receipt, total, limit = quote(basket, basket.quantities, limits)
    if receipt["issues"]:
        # A rejected revision can tighten the current basket but cannot grant a waiver.
        retained = limits_for(basket.user, basket.saved, requested or {})
        await persist(db, basket, basket.quantities, retained)
        receipt, _, _ = quote(basket, basket.quantities, retained)
        failure = dict(receipt["issues"][0], cart=receipt, version=basket.version)
        return await suggest(db, basket.address, receipt, failure, max_quantity)
    if limits != basket.saved:
        await persist(db, basket, basket.quantities, limits)
        receipt["version"] = basket.version
    else:
        await invalidate(db, basket.cart)
    instant = await orders.now(db)
    confirmation = Confirmation(
        user_id=owner,
        cart_id=basket.cart.id,
        cart_version=basket.version,
        profile_version=basket.user.profile_version,
        address_id=basket.address.id,
        preview_snapshot=snapshot(basket, receipt),
        total_paise=total,
        spending_limit_paise=limit,
        stage="PREVIEWED",
        expires_at=instant + timedelta(seconds=ttl),
    )
    db.add(confirmation)
    await db.flush()
    return dict(
        status="previewed",
        cart=receipt,
        confirmation_id=confirmation.id,
        expires_at=confirmation.expires_at,
        high_value=total > HIGH_VALUE_PAISE,
        estimated_arrival=instant + timedelta(minutes=receipt["eta_minutes"]),
        message="Show this receipt and obtain approval before placing.",
    )


def placed(order):
    return dict(
        status="order_placed",
        order_id=order.id,
        total=rupees(order.total_paise),
        currency="INR",
        placed_at=order.placed_at,
        eta_minutes=order.eta_minutes,
    )


async def place(db, owner, *, confirmation_id, high_value_approved=False, transitions=None):
    basket = await load(db, owner, write=True)
    confirmation = await locked_confirmation(db, owner, confirmation_id)
    if not confirmation:
        return dict(status="confirmation_not_found")
    if confirmation.stage == "CONSUMED":
        # A lost response can be replayed even after the customer starts another cart.
        order = await db.scalar(
            select(Order).where(Order.confirmation_id == confirmation.id, Order.user_id == owner)
        )
        return placed(order)
    if confirmation.stage == "INVALIDATED":
        return dict(status="stale_preview")
    instant = await orders.now(db)
    if instant >= confirmation.expires_at:
        return dict(status="confirmation_expired")
    if (
        not basket.lines
        or basket.cart.id != confirmation.cart_id
        or basket.version != confirmation.cart_version
        or not basket.address
        or basket.address.id != confirmation.address_id
        or basket.user.profile_version != confirmation.profile_version
    ):
        confirmation.stage = "INVALIDATED"
        return dict(status="stale_preview")
    receipt, total, limit = quote(basket, basket.quantities, basket.saved)
    if (
        receipt["issues"]
        or total != confirmation.total_paise
        or limit != confirmation.spending_limit_paise
        or snapshot(basket, receipt) != confirmation.preview_snapshot
        or basket.cart.restaurant_id != receipt["restaurant"]["restaurant_id"]
    ):
        confirmation.stage = "INVALIDATED"
        return dict(status="stale_preview", issues=receipt["issues"])
    if high_value_approved and confirmation.stage != PENDING:
        return dict(status="premature_approval")
    if total > HIGH_VALUE_PAISE and high_value_approved is not True:
        confirmation.stage = PENDING
        return dict(
            status="requires_high_value_approval",
            confirmation_id=confirmation.id,
            total=rupees(total),
            currency="INR",
            expires_at=confirmation.expires_at,
            message=f"Ask again for explicit approval of ₹{rupees(total)} before retrying with high_value_approved=true.",
        )
    order = Order(
        user_id=owner,
        restaurant_id=basket.cart.restaurant_id,
        confirmation_id=confirmation.id,
        cart_id=basket.cart.id,
        cart_version=basket.version,
        total_paise=total,
        delivery_snapshot=confirmation.preview_snapshot["delivery"],
        eta_minutes=receipt["eta_minutes"],
        transition_seconds=transitions or orders.schedule(),
        status="PLACED",
        placed_at=instant,
    )
    db.add(order)
    await db.flush()
    for item in receipt["items"]:
        key = item["dish_id"]
        db.add(
            OrderItem(
                order_id=order.id,
                dish_id=key,
                purchased_name=item["name"],
                quantity=item["quantity"],
                unit_price_paise=basket.dishes[key].price_paise,
                item_snapshot=item,
            )
        )
    confirmation.stage = "CONSUMED"
    confirmation.consumed_at = instant
    basket.cart.status = "CHECKED_OUT"
    await db.flush()
    return placed(order)


async def receipt_state(db, owner, key, high_stage):
    """Read-only recovery. Never infer a purchase from another recent order."""
    c = await db.scalar(select(Confirmation).where(
        Confirmation.user_id == owner, Confirmation.id == key
    ))
    if not c:
        return "stale", None
    if c.stage == "CONSUMED":
        matched = await db.scalar(select(Order.id).where(
            Order.user_id == owner, Order.confirmation_id == c.id
        ))
        return "placed", matched
    if await orders.now(db) >= c.expires_at:
        return "expired", None
    basket = await load(db, owner)
    if (c.stage != (PENDING if high_stage else "PREVIEWED")
            or c.profile_version != basket.user.profile_version
            or not basket.cart or basket.cart.id != c.cart_id
            or not basket.address or c.address_id != basket.address.id):
        return "stale", None
    receipt, _, _ = quote(basket, basket.quantities, basket.saved)
    if receipt["issues"] or c.preview_snapshot != snapshot(basket, receipt):
        return "stale", None
    return "current", None
