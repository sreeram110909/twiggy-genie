"""The eight public contracts. All tool arguments are flat, with no owner field."""

from mcp.types import Tool

from persistence.models import DIETS

from .commerce_schemas import (
    BasketResult,
    Discovery,
    Edit,
    MenuInput,
    OrderInput,
    OrderResult,
    Placement,
    Preview,
    Search,
)
from .schemas import Input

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
        Edit,
        BasketResult,
        "Add portions, set quantity, remove a line, replace a line or switch the whole basket. "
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
