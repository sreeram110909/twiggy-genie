"""Quote the complete proposed basket before writing any line."""

from dataclasses import dataclass

from sqlalchemy import select, update

from persistence.models import (
    Address,
    Cart,
    CartItem,
    Confirmation,
    Dish,
    Order,
    Restaurant,
    User,
)

from .catalogue import dish_fields, restaurant_fields, suggest
from .eligibility import basket_issue, effective, limits_for, restriction, rupees
from .eta import travel_minutes


@dataclass
class Basket:
    user: User
    address: Address
    cart: Cart | None
    lines: dict[str, CartItem]
    dishes: dict[str, Dish]
    restaurants: dict[str, Restaurant]

    @property
    def version(self):
        return self.cart.version if self.cart else 0

    @property
    def saved(self):
        return self.cart.request_limits if self.cart else {}

    @property
    def quantities(self):
        return {key: line.quantity for key, line in self.lines.items()}


async def load(db, owner, *, write=False, extra=None):
    # Profile writers take this same owner lock. It also serializes first-cart creation.
    user = await db.get(User, owner, with_for_update=True if write else {"read": True})
    address = await db.scalar(select(Address).where(Address.user_id == owner, Address.is_default))
    stmt = select(Cart).where(Cart.user_id == owner, Cart.status == "ACTIVE")
    cart = await db.scalar(stmt.with_for_update() if write else stmt)
    lines = {}
    if cart:
        lines = {
            line.dish_id: line
            for line in await db.scalars(select(CartItem).where(CartItem.cart_id == cart.id))
        }
    dishes, restaurants = {}, {}
    ids = set(lines)
    if extra:
        ids.update(extra)
    if ids:
        stmt = select(Dish, Restaurant).join(Restaurant).where(Dish.id.in_(ids)).order_by(Dish.id)
        for dish, r in await db.execute(stmt.with_for_update(read=True) if write else stmt):
            dishes[dish.id] = dish
            restaurants[r.id] = r
    return Basket(user, address, cart, lines, dishes, restaurants)


def quote(basket, quantities, limits):
    policy, limit = effective(basket.user, limits)
    items = []
    total = eta = 0
    restaurant = None
    issues = []
    for key, qty in sorted(quantities.items()):
        dish = basket.dishes[key]
        r = basket.restaurants[dish.restaurant_id]
        if restaurant and r.id != restaurant.id:
            issues.append(
                dict(status="restaurant_mismatch", message="Review a whole-cart switch first.")
            )
        restaurant = r
        if not r.is_open:
            issues.append(dict(status="restaurant_closed"))
        if r.city != basket.address.city:
            issues.append(dict(status="outside_delivery_city"))
        conflict = restriction(dish, policy["diet"], set(policy["exclude_allergens"]))
        if conflict:
            issues.append(dict(status=conflict, dish_id=key))
        item = dish_fields(dish, travel_minutes(r, basket.address))
        price = dish.price_paise * qty
        items.append(dict(**item, quantity=qty, line_total=rupees(price)))
        total += price
        eta = max(eta, item["eta_minutes"])
    if items and (issue := basket_issue(total, eta, policy, limit)):
        issues.append(issue)
    receipt = dict(
        version=basket.version,
        restaurant=restaurant_fields(restaurant) if restaurant else None,
        items=items,
        total=rupees(total),
        currency="INR",
        eta_minutes=eta,
        limits=policy,
        destination=dict(
            city=basket.address.city, estimated=basket.address.coordinate_source == "city_estimate"
        ),
        issues=issues,
    )
    return receipt, total, limit


def current(basket):
    receipt, _, _ = quote(basket, basket.quantities, basket.saved)
    return dict(status="ok", cart=receipt)


async def invalidate(db, cart):
    await db.execute(
        update(Confirmation)
        .where(
            Confirmation.user_id == cart.user_id,
            Confirmation.cart_id == cart.id,
            Confirmation.stage.in_(["PREVIEWED", "PENDING_HIGH_VALUE_APPROVAL"]),
        )
        .values(stage="INVALIDATED")
    )


async def persist(db, basket, quantities, limits):
    if basket.quantities == quantities and limits == basket.saved:
        return
    if not basket.cart:
        # A previous cart's version must never match an edit on a later basket.
        last = await db.scalar(
            select(Order.cart_version)
            .where(Order.user_id == basket.user.id)
            .order_by(Order.cart_version.desc())
            .limit(1)
        )
        basket.cart = Cart(user_id=basket.user.id, version=last or 0, request_limits={})
        db.add(basket.cart)
        await db.flush()
    cart = basket.cart
    await invalidate(db, cart)
    for key, line in basket.lines.items():
        if key not in quantities:
            await db.delete(line)
    for key, qty in quantities.items():
        if key in basket.lines:
            basket.lines[key].quantity = qty
        else:
            db.add(CartItem(cart_id=cart.id, dish_id=key, quantity=qty))
    cart.restaurant_id = basket.dishes[next(iter(quantities))].restaurant_id if quantities else None
    cart.version += 1
    cart.request_limits = limits
    await db.flush()


async def edit(
    db,
    owner,
    *,
    dish_id,
    additions=None,
    quantity=1,
    operation="add",
    replace_dish_id=None,
    expected_version=None,
    requested=None,
    revise_limits=False,
    max_quantity=99,
):
    additions = additions or {}
    if additions and (operation != "add" or revise_limits or dish_id in additions or expected_version is None):
        return dict(status="invalid_operation")
    basket = await load(db, owner, write=True, extra=[dish_id, *additions])
    if expected_version is not None and expected_version != basket.version:
        return dict(status="stale_cart", version=basket.version)
    if not basket.address:
        return dict(status="address_required")
    if dish_id not in basket.dishes or not additions.keys() <= basket.dishes.keys():
        return dict(status="dish_not_found")
    if (operation == "switch" or revise_limits) and expected_version is None:
        return dict(status="version_required")
    quantities = basket.quantities
    if operation in ("set", "remove") and dish_id not in quantities:
        return dict(status="line_not_found")
    if operation == "remove":
        del quantities[dish_id]
    else:
        if operation == "switch":
            quantities.clear()
        elif operation == "replace":
            if replace_dish_id not in quantities:
                return dict(status="line_not_found")
            if basket.dishes[replace_dish_id].restaurant_id != basket.dishes[dish_id].restaurant_id:
                return dict(
                    status="restaurant_mismatch", message="Review a whole-cart switch first."
                )
            del quantities[replace_dish_id]
        elif operation not in ("add", "set"):
            return dict(status="invalid_operation")
        if type(quantity) is not int or not 1 <= quantity <= max_quantity:
            return dict(status="invalid_quantity")
        new = quantity if operation == "set" else quantities.get(dish_id, 0) + quantity
        if new > max_quantity:
            return dict(status="invalid_quantity")
        quantities[dish_id] = new
        for key, count in additions.items():
            previous = quantities.get(key, 0)
            if type(count) is not int or not 1 <= count <= max_quantity - previous:
                return dict(status="invalid_quantity")
            quantities[key] = previous + count

    limits = limits_for(basket.user, basket.saved, requested or {}, revise_limits)
    receipt, _, _ = quote(basket, quantities, limits)
    # Removing even one unsafe line must be possible after a profile changes.
    if receipt["issues"] and operation != "remove":
        failure = {**receipt["issues"][0], "cart": current(basket)["cart"]}
        return await suggest(db, basket.address, receipt, failure, max_quantity)
    await persist(db, basket, quantities, limits)
    receipt["version"] = basket.version
    return dict(status="ok", cart=receipt)
