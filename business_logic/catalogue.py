"""Read-only discovery. Each offer has one source dish and one resulting basket."""

from sqlalchemy import func, select
from sqlalchemy.orm import defer

from persistence.models import Dish, Restaurant

from .eligibility import basket_issue, limits_for, restriction, rupees
from .eta import travel_minutes
from .recommendations import similar


def restaurant_fields(r):
    return dict(
        restaurant_id=r.id,
        name=r.name,
        city=r.city,
        cuisine=r.cuisine,
        rating=str(r.rating),
        is_open=r.is_open,
        open_hours=r.open_hours,
        price_band=r.price_band,
    )


def dish_fields(d, travel):
    return dict(
        dish_id=d.id,
        name=d.name,
        veg_type=d.veg_type,
        jain_friendly=d.jain_friendly,
        allergens=d.allergens,
        spice_level=d.spice_level,
        rating=str(d.rating),
        unit_price=rupees(d.price_paise),
        prep_minutes=d.prep_minutes,
        eta_minutes=d.prep_minutes + travel,
    )


def matches(r, d, filters):
    query = filters.get("query", "").strip().casefold()
    return (
        (
            not query
            or any(query in value.casefold() for value in (d.name, r.name, r.cuisine, d.id, r.id))
        )
        and d.price_paise <= filters.get("max_price_paise", 2**63 - 1)
        and filters.get("min_spice", 0) <= d.spice_level <= filters.get("max_spice", 5)
        and d.rating >= filters.get("min_dish_rating", 0)
    )


async def discover(
    db,
    owner,
    *,
    restaurant_id=None,
    requested=None,
    filters=None,
    quantity=1,
    replace_dish_id=None,
    switch=False,
    eligible_only=True,
    max_quantity=99,
):
    from .cart import load, quote

    basket = await load(db, owner)
    if not basket.address:
        return dict(status="address_required")
    filters = filters or {}
    limits = limits_for(basket.user, basket.saved, requested or {})
    quantities = {} if switch else basket.quantities
    if replace_dish_id is not None and quantities.pop(replace_dish_id, None) is None:
        return dict(status="line_not_found")
    base, subtotal, _ = quote(basket, quantities, limits)
    existing = basket.cart.restaurant_id if basket.cart and not switch else None
    return await offers(
        db,
        basket.address,
        base,
        subtotal,
        quantity,
        max_quantity,
        existing=existing,
        restaurant_id=restaurant_id,
        filters=filters,
        eligible_only=eligible_only,
    )


async def suggest(db, address, receipt, failure, max_quantity):
    # Offer a separate whole-basket alternative for the same number of portions.
    quantity = sum(item["quantity"] for item in receipt["items"])
    if failure["status"] != "budget_exceeded" or quantity > max_quantity or len(receipt["items"]) != 1:
        return failure
    empty = dict(receipt, issues=[], eta_minutes=0, items=[])
    matches = await offers(db, address, empty, 0, quantity, max_quantity, filters={})
    groups = matches["restaurants"]
    choices = similar(receipt["items"][0]["name"], (d for r in groups for d in r["dishes"]))
    if choices:
        first = next(r for r in groups if choices[0] in r["dishes"])
        failure["alternative"] = {**first, "dishes": choices[:1]}
        failure["message"] += (
            f" Review this whole-cart alternative for {quantity} portion(s) before switching."
        )
    return failure


async def offers(
    db,
    address,
    base,
    subtotal,
    quantity,
    max_quantity,
    *,
    filters,
    existing=None,
    restaurant_id=None,
    eligible_only=True,
):
    policy = base["limits"]
    limit = int(policy["max_total"].replace(".", ""))
    quantities = {line["dish_id"]: line["quantity"] for line in base["items"]}
    stmt = (
        select(Restaurant, Dish)
        .options(defer(Restaurant.raw_description, raiseload=True))
        .join(Dish)
        .where(Restaurant.city == address.city)
    )
    if restaurant_id:
        stmt = stmt.where(Restaurant.id == restaurant_id)
    else:
        stmt = stmt.where(Restaurant.is_open)
        if existing:
            stmt = stmt.where(Restaurant.id == existing)
        if filters.get("cuisine"):
            stmt = stmt.where(func.lower(Restaurant.cuisine) == filters["cuisine"].strip().lower())
        if "min_rating" in filters:
            stmt = stmt.where(Restaurant.rating >= filters["min_rating"])

    groups = {}
    excluded = set(policy["exclude_allergens"])
    for r, d in await db.execute(stmt.order_by(Restaurant.id, Dish.id)):
        if restaurant_id or matches(r, d, filters):
            if r.id not in groups:
                groups[r.id] = (
                    dict(**restaurant_fields(r), dishes=[]),
                    travel_minutes(r, address),
                )
        else:
            continue
        group, travel = groups[r.id]
        if restaurant_id and not matches(r, d, filters):
            continue
        issue = restriction(d, policy["diet"], excluded)
        if existing and existing != r.id:
            issue = issue or "restaurant_mismatch"
        if quantities.get(d.id, 0) + quantity > max_quantity:
            issue = issue or "invalid_quantity"
        if base["issues"]:
            issue = issue or base["issues"][0]["status"]
        total = subtotal + quantity * d.price_paise
        eta = max(base["eta_minutes"], d.prep_minutes + travel)
        excess = basket_issue(total, eta, policy, limit)
        if excess:
            issue = issue or excess["status"]
        if issue and eligible_only:
            continue
        if not r.is_open:
            issue = issue or "restaurant_closed"
        group["dishes"].append(
            dict(
                **dish_fields(d, travel),
                basket_total=rupees(total),
                basket_eta_minutes=eta,
                issue=issue,
            )
        )

    def rank(item):
        return (
            -float(item["rating"]),
            item["basket_eta_minutes"],
            int(item["basket_total"].replace(".", "")),
            item["dish_id"],
        )

    results = []
    for group, _ in groups.values():
        if group["dishes"] or restaurant_id:
            group["dishes"].sort(key=rank)
            results.append(group)
    if not results:
        if restaurant_id:
            return dict(status="restaurant_not_found")
        return dict(
            status="no_match",
            limits=policy,
            restaurants=[],
            message="No eligible match. Try another dish or review the active limits.",
        )
    if not restaurant_id:
        results.sort(key=lambda g: (-float(g["rating"]), rank(g["dishes"][0]), g["restaurant_id"]))
    return dict(status="ok", restaurants=results, limits=policy, version=base["version"])
