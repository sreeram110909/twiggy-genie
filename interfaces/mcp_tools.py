"""The eight public contracts. All tool arguments are flat, with no owner field."""

import json
from decimal import Decimal

from pydantic import Field, model_validator
from mcp.types import CallToolResult, TextContent, Tool

from business_logic import cart, catalogue, checkout, orders
from persistence.models import DIETS

from .commerce_schemas import (
    BasketResult,
    Discovery,
    DishId,
    Quantity,
    Edit,
    MenuInput,
    OrderInput,
    OrderResult,
    Placement,
    Preview,
    Search,
)
from .schemas import Input


class CartAddition(Edit):
    """Only MCP supports a versioned, all-or-nothing set of extra additions."""
    additional_dish_ids: list[DishId] | None = Field(None, min_length=1, max_length=7)
    additional_quantities: list[Quantity] | None = Field(None, min_length=1, max_length=7)

    @model_validator(mode="after")
    def validate_batch(self):
        ids, quantities = self.additional_dish_ids, self.additional_quantities
        if ids is None and quantities is None:
            return self
        if (not ids or not quantities or len(ids) != len(quantities)
                or len(set([self.dish_id, *ids])) != len(ids) + 1
                or self.operation != "add" or self.expected_version is None or self.revise_limits):
            raise ValueError("Supply distinct paired additions and the current cart version")
        return self


TOOLS = {
    "search_restaurants": (
        Search,
        Discovery,
        "Find matching dish variants for your destination. Read only. Forward binding diet, "
        "exclude_allergens, max_total, strict_total and max_eta_minutes to add_to_cart. "
        "Use switch to compare a different restaurant or replace_dish_id to subtract a line.",
    ),
    "get_menu": (
        MenuInput,
        Discovery,
        "Read a restaurant menu. Set eligible_only=false to inspect blocked dishes and issues. "
        "A closed restaurant cannot take orders.",
    ),
    "add_to_cart": (
        CartAddition,
        BasketResult,
        "Add portions, set quantity, remove a line, replace a line or switch the whole basket. "
        "For one atomic add, pair additional_dish_ids with additional_quantities in order. "
        "Use distinct dishes, expected_version and no limit revisions. "
        "Forward purchase constraints even if already used in search. Omitted limits persist. "
        "Use expected_version. Switching or revising limits requires consent and the version.",
    ),
    "view_cart": (
        Input,
        BasketResult,
        "View your current cart, limits, totals, ETA, issues and version. Empty is valid.",
    ),
    "preview_order": (
        Preview,
        BasketResult,
        "Review the full receipt before purchase. Show it and ask for approval. Tighter limits "
        "persist even on a blocked preview. To decline, send ONLY decline_confirmation_id "
        "with the preview ID, including when a second approval is pending.",
    ),
    "place_order": (
        Placement,
        OrderResult,
        "Only after receipt approval send confirmation_id alone. If requires_high_value_approval "
        "is returned, show the amount and ask again. Only after a separate yes resend the same "
        "ID with high_value_approved=true. On refusal decline through preview_order.",
    ),
    "track_order": (
        OrderInput,
        OrderResult,
        "Track your order, purchased items, estimated minutes and cancellation cutoff.",
    ),
    "cancel_order": (
        OrderInput,
        OrderResult,
        "Cancel your placed or accepted order before preparation starts. To decline a preview "
        "use preview_order instead.",
    ),
}


def definitions(maximum):
    tools = []
    for name, (form, result, description) in TOOLS.items():
        schema = form.model_json_schema()
        fields = schema["properties"]
        for key, field in fields.items():
            # Optional means omit. Null and numeric strings are not tool arguments.
            if "anyOf" in field:
                field.update(field.pop("anyOf")[0])
                field.pop("default", None)
            if key in ("max_total", "max_price"):
                unit = "complete basket" if key == "max_total" else "portion"
                field.update(
                    type="number",
                    minimum=0,
                    description=f"INR per {unit}, at most two decimal places",
                )
            if key == "diet":
                field["enum"] = list(DIETS)
            if key == "quantity":
                field["maximum"] = maximum
            if key == "additional_quantities":
                field["items"]["maximum"] = maximum
            if key == "strict_total":
                field.pop("default", None)
                field["description"] = (
                    "With max_total, true means strictly under. Omission preserves prior strictness."
                )
            if key == "revise_limits":
                field["description"] = (
                    "Only after explicit consent. Send expected_version and the revised fields."
                )
        tools.append(
            Tool(
                name=name,
                description=description + " Money is INR. ETA is in minutes.",
                inputSchema=schema,
                outputSchema=result.model_json_schema(mode="serialization"),
            )
        )
    return tools


def arguments(name, values, maximum):
    if not isinstance(values, dict) or any(value is None for value in values.values()):
        raise ValueError("Omit unused fields")
    for key in ("min_rating", "min_dish_rating"):
        if key in values and type(values[key]) not in (int, Decimal):
            raise ValueError("Expected numeric rating")
    form = TOOLS[name][0].model_validate(values)
    if getattr(form, "quantity", 1) > maximum:
        raise ValueError("Quantity exceeds limit")
    if isinstance(form, CartAddition) and any(q > maximum for q in form.additional_quantities or []):
        raise ValueError("Quantity exceeds limit")
    return form


async def execute(db, owner, state, name, form):
    """One caller-owned transaction. The authenticated principal supplies the owner."""
    maximum = state.max_quantity
    if name == "search_restaurants":
        return await catalogue.discover(
            db,
            owner,
            requested=form.requested(),
            filters=form.filters(),
            quantity=form.quantity,
            replace_dish_id=form.replace_dish_id,
            switch=form.switch,
            max_quantity=maximum,
        )
    if name == "get_menu":
        return await catalogue.discover(
            db,
            owner,
            restaurant_id=form.restaurant_id,
            filters={"query": form.query or ""},
            quantity=form.quantity,
            switch=form.switch,
            eligible_only=form.eligible_only,
            max_quantity=maximum,
        )
    if name == "view_cart":
        return cart.current(await cart.load(db, owner))
    if name == "add_to_cart":
        return await cart.edit(
            db,
            owner,
            dish_id=form.dish_id,
            additions=dict(zip(form.additional_dish_ids or [], form.additional_quantities or [], strict=True)),
            quantity=form.quantity,
            operation=form.operation,
            replace_dish_id=form.replace_dish_id,
            expected_version=form.expected_version,
            revise_limits=form.revise_limits,
            requested=form.requested(),
            max_quantity=maximum,
        )
    if name == "preview_order":
        return await checkout.preview(
            db,
            owner,
            requested=form.requested(),
            decline_confirmation_id=form.decline_confirmation_id,
            revise_limits=form.revise_limits,
            expected_version=form.expected_version,
            ttl=state.preview_ttl,
            max_quantity=maximum,
        )
    if name == "place_order":
        return await checkout.place(db, owner, **form.model_dump(), transitions=state.transitions)
    if name in ("track_order", "cancel_order"):
        return await orders.inspect_order(
            db, owner, order_id=form.order_id, cancel=name == "cancel_order"
        )
    raise ValueError("Unknown tool")


NORMAL = {
    "ok",
    "no_match",
    "previewed",
    "confirmation_declined",
    "order_placed",
    "requires_high_value_approval",
    "cancelled",
}


def text_for(data):
    """Summarize wide results without copying hundreds of dish objects into text."""
    status = data["status"]
    heading = data.get("message") or status.replace("_", " ").capitalize()
    if data.get("restaurants"):
        groups = data["restaurants"]
        lines = [f"{len(groups)} restaurant(s). Full results in structuredContent. Prices in INR."]
        for r in groups:
            lines.append(
                f"{r['restaurant_id']} {r['name']} ({r['cuisine']}) "
                + ("open" if r["is_open"] else "closed")
            )
            dishes = r["dishes"] if len(groups) == 1 else r["dishes"][:1]
            for d in dishes:
                lines.append(
                    f"{d['dish_id']} {d['name']} ₹{d['unit_price']}, "
                    f"basket ₹{d['basket_total']}, {d['basket_eta_minutes']} min"
                    + (f" ({d['issue']})" if d["issue"] else "")
                )
        return "\n".join(lines)
    if status == "budget_exceeded":
        heading = f"Basket ₹{data['attempted_total']}, limit ₹{data['limit']}. Reduce by ₹{data['minimum_reduction']} or explicitly revise the limit."
    elif status == "previewed":
        heading = f"Preview ₹{data['cart']['total']}. {heading}"
    return heading + "\n" + json.dumps(data, ensure_ascii=False, separators=(",", ":"))


def result(name, payload):
    # Validate before committing a write. Both output channels use only this projection.
    model = TOOLS[name][1]
    data = model.model_validate(payload).model_dump(mode="json", exclude_unset=True)
    return CallToolResult(
        isError=data["status"] not in NORMAL,
        structuredContent=data,
        content=[TextContent(type="text", text=text_for(data))],
    )
