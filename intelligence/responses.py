"""Only verified commerce fields and application text reach the chat stream."""

LABELS = {
    "search_restaurants": "Finding suitable dishes",
    "get_menu": "Checking the menu",
    "add_to_cart": "Updating the basket",
    "view_cart": "Checking the basket",
    "preview_order": "Checking the receipt",
    "place_order": "Submitting your decision",
    "track_order": "Checking your order",
    "cancel_order": "Requesting cancellation",
}


def describe(option):
    allergens = ", ".join(option["allergens"]) or "none listed"
    return (
        f"{option['name']} ({option['dish_id']}) from {option['restaurant']}, "
        f"basket ₹{option['basket_total']}, {option['basket_eta_minutes']} min, "
        f"spice {option['spice_level']}/5, allergens {allergens}"
    )


def receipt(cart):
    lines = ", ".join(f"{i['quantity']} × {i['name']} at ₹{i['unit_price']}" for i in cart["items"])
    if not lines:
        return "Your basket is empty."
    return f"{lines} from {cart['restaurant']['name']}. Total ₹{cart['total']}, {cart['eta_minutes']} min to {cart['destination']['city']}."


def reason(data):
    if data["status"] == "budget_exceeded":
        return (
            f"₹{data['attempted_total']} exceeds your {'strict ' if data.get('strict_total') else ''}"
            f"₹{data['limit']} limit. Reduce by at least ₹{data['minimum_reduction']}."
        )
    return {
        "stale_cart": "Your basket changed. Review it again.",
        "stale_preview": "This receipt changed. Please review a new preview.",
        "confirmation_expired": "The receipt expired. Please review a new preview.",
        "allergen_conflict": "This conflicts with an excluded allergen.",
        "diet_conflict": "This conflicts with your diet.",
        "restaurant_closed": "That restaurant is closed.",
        "eta_exceeded": "Delivery exceeds your time limit.",
        "restaurant_mismatch": "This would replace the entire basket. Review a switch first.",
        "empty_cart": "Your basket is empty.",
        "cancellation_not_allowed": "Preparation has begun. Cancellation is unavailable.",
        "already_placed": "That purchase already went through. Check its order status.",
        "no_match": "No eligible match under your current restrictions.",
    }.get(data["status"], "The request was blocked. Please check the current basket.")


def public(thread):
    m = thread.memory
    proposal = m.proposal or {}
    return dict(
        decision_kind=proposal.get("operation") if m.decision and not m.receipt else None,
        quantity=proposal.get("requested_quantity", proposal.get("quantity")),
        replace_dish_id=proposal.get("replace_dish_id"),
        proposed_limits=proposal.get("limits") if proposal.get("operation") == "revise" else None,
        alternatives=bool(proposal.get("alternatives")),
        offer_notice=proposal.get("notice", "") if proposal.get("offered_at") == thread.revision else None,
        filters=m.filters,
        recovery_kind=m.operation.name if m.operation else None,
        revision=thread.revision,
        state=thread.state,
        decision_id=str(m.decision) if m.decision else None,
        messages=thread.messages,
        options=m.options,
        question=m.question,
        preview=m.receipt,
        order_id=str(m.order_id) if m.order_id else None,
        limits=m.limits,
        recovery_required=m.operation is not None,
        processing=bool(m.active),
    )
