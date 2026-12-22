"""Shared, deterministic safety and spending checks. All internal money is paise."""

from persistence.models import ALLERGENS, CATEGORIES, DIETS


def rupees(paise: int) -> str:
    return f"{paise // 100}.{paise % 100:02}"


def restriction(dish, diet: str, exclusions: set[str]) -> str | None:
    if (
        dish.veg_type not in CATEGORIES
        or diet not in DIETS
        or type(dish.jain_friendly) is not bool
        or not isinstance(dish.allergens, list)
        or any(label not in ALLERGENS for label in dish.allergens)
    ):
        return "unknown_safety_data"
    if exclusions.intersection(dish.allergens):
        return "allergen_conflict"
    if diet == "jain" and not dish.jain_friendly:
        return "diet_conflict"
    if diet in ("jain", "veg") and dish.veg_type != "veg":
        return "diet_conflict"
    if diet == "eggetarian" and dish.veg_type == "nonveg":
        return "diet_conflict"
    return None


def limits_for(user, saved: dict, requested: dict, revise: bool = False) -> dict:
    """Only explicitly revised fields may loosen. Saved profile safety always applies."""
    limits = saved.copy()
    if "diet" in requested:
        # The four supported diets nest from most to least restrictive.
        previous = limits.get("diet", "nonveg")
        limits["diet"] = (
            requested["diet"]
            if revise
            else min(previous, requested["diet"], key=("jain", "veg", "eggetarian", "nonveg").index)
        )
    if "exclude_allergens" in requested:
        previous = [] if revise else saved.get("exclude_allergens", [])
        limits["exclude_allergens"] = sorted(set(previous + requested["exclude_allergens"]))
    if "max_eta_minutes" in requested:
        eta = requested["max_eta_minutes"]
        limits["max_eta_minutes"] = eta if revise else min(eta, saved.get("max_eta_minutes", eta))
    if "max_total_paise" in requested:
        new = requested["max_total_paise"]
        strict = requested.get("strict_total", False)
        old = saved.get("max_total_paise")
        if revise or old is None or new < old or (new == old and strict):
            limits.update(max_total_paise=new, strict_total=strict)
            if revise and new > user.budget_paise:
                limits["override_version"] = user.profile_version
            elif new <= user.budget_paise:
                limits.pop("override_version", None)
    return limits


def effective(user, limits: dict):
    diet = min(
        user.diet, limits.get("diet", "nonveg"), key=("jain", "veg", "eggetarian", "nonveg").index
    )
    exclusions = set(user.allergens).union(limits.get("exclude_allergens", []))
    amount = limits.get("max_total_paise", user.budget_paise)
    if limits.get("override_version") != user.profile_version:
        amount = min(amount, user.budget_paise)
    strict = limits.get("strict_total", False) and amount == limits.get("max_total_paise")
    return dict(
        diet=diet,
        exclude_allergens=sorted(exclusions),
        max_total=rupees(amount),
        strict_total=strict,
        max_eta_minutes=limits.get("max_eta_minutes"),
    ), amount


def basket_issue(total, eta, policy, limit):
    if total > limit or (total == limit and policy["strict_total"]):
        return dict(
            status="budget_exceeded",
            attempted_total=rupees(total),
            limit=rupees(limit),
            strict_total=policy["strict_total"],
            excess=rupees(total - limit),
            minimum_reduction=rupees(total - limit + int(policy["strict_total"])),
            message="Reduce the basket or explicitly revise the one-order limit.",
        )
    if policy["max_eta_minutes"] is not None and eta > policy["max_eta_minutes"]:
        return dict(
            status="eta_exceeded",
            eta_minutes=eta,
            message="Choose a faster option or revise the time limit.",
        )
