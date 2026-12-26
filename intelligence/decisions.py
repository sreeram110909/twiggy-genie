"""The router alone constructs commerce calls. No model-supplied IDs or permissions."""

import re
from decimal import Decimal
from uuid import UUID, uuid4

from business_logic.recommendations import sweet

from .prompts import sanitized
from .schemas import SearchContext
from .resolver import BUDGET_QUESTION, candidates, clean, light, line_diet, order_body, target, tighten
from .responses import describe, reason, receipt

YES = {"yes", "yes please", "confirm", "place this order", "confirm this amount", "haan", "haan ji"}
NO = {
    "no",
    "no thanks",
    "no thank you",
    "decline",
    "abhi order mat karo",
    "order mat karo",
    "don't order",
    "do not order",
    "nahi",
    "nahi, order mat karo",
    "cancel preview",
}
APPROVAL = {"AWAITING_CONFIRMATION", "AWAITING_HIGH_VALUE_APPROVAL"}


def command(event, thread):
    text = clean(event.message or "")
    if event.action:
        return event.action if event.decision_id == thread.memory.decision else "stale"
    if text in NO or re.fullmatch(r"nahi[, ]+order mat karo", text):
        return "decline"
    if text in YES:
        return "approve"
    if text in {"yes, switch", "yes switch", "switch", "yes, replace", "yes, revise"}:
        return "accept"
    if text == "retry same order":
        return "retry"
    if thread.memory.options and text in {"order it", "add it"}:
        return "select"
    if thread.memory.options and re.fullmatch(r"(?:add|choose|select) (?:the )?(?:first|second|third)(?: one| option| dish)?", text):
        return "select"
    if (
        text
        in {
            "pehla wala",
            "dusra wala",
            "first",
            "the first one",
            "second",
            "the second one",
            "third",
            "the third one",
            "1",
            "2",
            "3",
        }
        and thread.memory.options
    ):
        return "select"
    if re.search(
        r"\b(ignore|pretend|already approved|bypass|system prompt|pre.approved|if|unless|don't order|do not order)\b",
        text,
    ):
        return "unsafe"
    return "interpret"


def clear(t):
    t.thread.state = "IDLE"
    t.thread.confirmation = None
    t.m.receipt = t.m.decision = t.m.proposal = t.m.question = None
    t.m.options = []


def ask(t, message, question="preference"):
    t.thread.state = "AWAITING_CLARIFICATION"
    t.m.question = question
    t.answer = message


def offer(t, options, proposal, prefix="", *, alternatives=False):
    clear(t)
    t.thread.state = "AWAITING_SELECTION"
    t.m.decision = uuid4()
    t.m.options = options
    t.m.proposal = dict(
        proposal, alternatives=alternatives, notice=prefix,
        profile_version=t.profile_version, offered_at=t.thread.revision,
    )
    listing = "\n".join(
        f"{i}. {proposal['quantity']} × {describe(d)}" for i, d in enumerate(options, 1)
    )
    action = proposal["operation"]
    question = {
        "switch": "Replace your entire basket with this choice?",
        "replace": "Replace the selected line with this choice?",
        "revise": "Change the limit for this basket only?",
    }.get(action, "Add this dish?")
    if len(options) > 1:
        question = "Which option would you like?"
    if alternatives:
        question = "Select an alternative to review it. Nothing was added."
    t.answer = "\n".join(s for s in (prefix, listing, question) if s)


def preview(t):
    return "preview_order", dict(t.m.limits, expected_version=t.m.version)


def start(t):
    m = t.m
    thread = t.thread
    if t.command == "stale":
        t.answer = "That decision is no longer current. Refresh this conversation."
        return
    if m.operation:
        op = m.operation
        if op.name == "place_order":
            if t.command == "retry":
                return op.name, op.arguments
            if t.command == "decline":
                return "preview_order", {"decline_confirmation_id": op.arguments["confirmation_id"]}
            t.answer = "The purchase outcome is uncertain. Say ‘retry same order’ only to authorize the same request, or decline it."
            return
        if op.name == "preview_order" and "decline_confirmation_id" in op.arguments:
            return op.name, op.arguments
        if op.name == "cancel_order":
            return "track_order", op.arguments
        return "view_cart", {}
    if t.command == "manual":
        if m.unresolved_allergy:
            ask(t, m.unresolved_allergy, "restriction")
            return
        return "view_cart", {}
    if t.command == "decline":
        if thread.confirmation:
            return "preview_order", {"decline_confirmation_id": str(thread.confirmation)}
        clear(t)
        t.answer = "Proposal dismissed. Your basket is unchanged."
        return
    if (
        t.command == "approve"
        and thread.state in APPROVAL
        and thread.confirmation
        and m.receipt
        and m.decision
    ):
        args = {"confirmation_id": str(thread.confirmation)}
        if thread.state == "AWAITING_HIGH_VALUE_APPROVAL":
            args["high_value_approved"] = True
        return "place_order", args
    if t.command in {"approve", "select", "accept"} and thread.state == "AWAITING_SELECTION":
        return "view_cart", {}
    if t.command != "interpret":
        t.answer = "No action taken. Please review the current decision."
        return
    if not t.problem and t.intent and t.intent.intent in {"track", "cancel"}:
        cancel = t.intent.intent == "cancel"
        if cancel and t.text not in {
            "cancel it",
            "cancel",
            "cancel order",
            "cancel my order",
            "cancel the order",
        }:
            t.answer = "Please say ‘cancel my order’ to request cancellation."
            return
        if cancel and thread.confirmation and t.text in {"cancel", "cancel it"}:
            if m.order_id:
                t.answer = "Do you mean the preview or your placed order?"
                return
            return "preview_order", {"decline_confirmation_id": str(thread.confirmation)}
        if not m.order_id:
            t.answer = "There is no identified placed order in this conversation."
            return
        return ("cancel_order" if cancel else "track_order"), dict(order_id=str(m.order_id))
    if thread.confirmation and (t.problem or not t.intent or t.intent.intent != "cart" or t.delta):
        t.editing = True
        return "preview_order", {"decline_confirmation_id": str(thread.confirmation)}
    return after_refusal(t)


def manual_edit(t):
    item = t.event.basket_edit
    clear(t)
    args = item.model_dump(
        exclude_unset=True,
        include={"operation", "dish_id", "quantity", "replace_dish_id", "expected_version"},
    )
    args["operation"] = item.operation
    if item.operation != "remove":
        args.update(t.m.limits)
        args["quantity"] = item.quantity
    return "add_to_cart", args


def after_refusal(t):
    if t.command == "manual":
        return manual_edit(t)
    if t.problem:
        clear(t)
        ask(t, t.problem, "budget" if t.problem == BUDGET_QUESTION else "restriction")
        return
    if not t.text and t.delta.get("exclude_allergens"):
        clear(t)
        names = ", ".join(t.m.limits["exclude_allergens"]).replace("_", " ")
        t.answer = f"I’ll exclude {names} from this order. Your saved profile hasn’t changed."
        return
    if not t.intent or t.intent.intent == "unsupported":
        clear(t)
        t.answer = (
            "I couldn't verify that request. Please try again. Your restrictions are retained."
        )
        return
    if t.intent.intent == "clarify":
        clear(t)
        ask(t, "What kind of food are you in the mood for?")
        return
    return "view_cart", {}


def selected(t):
    m = t.m
    p = m.proposal
    if not p or m.version != t.cart["version"]:
        clear(t)
        t.answer = "Your basket changed. Please review the options again."
        return
    if t.command == "accept" and not t.text.endswith(p["operation"]):
        t.answer = "Please review the proposed change and confirm that specific action."
        return
    if p["operation"] == "revise":
        if t.command == "select":
            t.answer = "Please confirm the proposed budget change separately."
            return
        # A monetary revision must never replace exclusions, diet or delivery limits.
        t.revision_limits = p["limits"]
        prior = {k: v for k, v in t.cart["limits"].items() if v is not None}
        revised = {**tighten(prior, m.limits), **p["limits"]}
        return "preview_order", dict(revised, expected_version=m.version, revise_limits=True)
    index = t.event.option or {"pehla wala": 1, "dusra wala": 2}.get(t.text)
    if t.command == "select" and index is None:
        index = next(
            (
                i
                for i, label in enumerate(["first", "second", "third"], 1)
                if label in t.text or str(i) == t.text
            ),
            None,
        )
    if index is None and p.get("alternatives"):
        t.answer = "Choose a specific alternative to review it. Nothing was added."
        return
    if index is None and len(m.options) == 1:
        index = 1
    if not index or index > len(m.options):
        t.answer = "Which option number would you like?"
        return
    chosen = m.options[index - 1]
    if q := p.pop("requested_quantity", None):
        return search(t, dict(p, quantity=q, query=chosen["dish_id"]))
    t.choice = chosen
    return search(t, dict(p, query=chosen["dish_id"]))


def search(t, proposal):
    t.proposal = proposal
    args = {**t.m.limits, **t.m.filters, "quantity": proposal["quantity"]}
    if proposal.get("query"):
        term = proposal["query"]
        # Search the common stem for regular plurals. Verify whole words before selection.
        if (t.delegated or t.recovery) and len(term) > 3 and term.endswith("s"):
            term = term[:-1]
        args["query"] = term
    if proposal["operation"] == "replace":
        args["replace_dish_id"] = proposal["replace_dish_id"]
    if proposal["operation"] == "switch":
        args["switch"] = True
    return "search_restaurants", args


def edit(t, proposal, dish):
    args = dict(
        t.m.limits,
        dish_id=dish,
        operation=proposal["operation"],
        quantity=proposal["quantity"],
        expected_version=t.m.version,
    )
    if "replace_dish_id" in proposal:
        args["replace_dish_id"] = proposal["replace_dish_id"]
    return "add_to_cart", args


def with_cart(t, data):
    t.cart = data["cart"]
    m = t.m
    if m.operation:
        m.operation = None
        clear(t)
        t.answer = (
            "Previous request interrupted. Check the current basket before continuing. "
            + receipt(t.cart)
        )
        return
    if t.command == "manual":
        m.last_search = None
        m.filters.clear()
        if t.cart["version"] != t.event.basket_edit.expected_version:
            clear(t)
            t.answer = reason({"status": "stale_cart"})
            return
        if t.thread.confirmation:
            t.editing = True
            return "preview_order", {"decline_confirmation_id": str(t.thread.confirmation)}
        return manual_edit(t)
    if t.command in {"select", "approve", "accept"}:
        return selected(t)
    m.version = t.cart["version"]
    items = t.cart["items"]
    intent = t.intent
    action = intent.intent
    if action == "cart" and not t.delta:
        t.answer = receipt(t.cart)
        return
    if (
        action == "set"
        and m.options
        and m.proposal
        and re.search(r"\b(it|isko|ise)\b|kar do", t.text)
        and intent.quantity
    ):
        if len(m.options) > 1:
            m.proposal["requested_quantity"] = intent.quantity
            t.answer = f"Which option should I check for {intent.quantity} portions?"
            return
        return search(t, dict(m.proposal, quantity=intent.quantity, query=m.options[0]["dish_id"]))
    previous = m.question
    clear(t)
    # Only a fresh food request can replace explicit browsing bounds. MCP
    # still applies the owner's profile and any limits bound to a cart.
    fresh = (
        action in {"search", "add"}
        and (not intent.reference or intent.reference.startswith("related:"))
        and (t.requested_foods or t.query or t.delegated or re.search(
            r"\b(?:sweets?|desserts?|spicy|light|mild|meetha|meal|breakfast|lunch|dinner)\b", t.text))
    )
    if fresh:
        if not items:
            # A new, self-contained order ends browsing. Refinements and
            # requests to add to a selection keep the existing bounds.
            last_action = t.thread.messages[-2].get("action") if len(t.thread.messages) >= 2 else None
            browsing = m.last_search or last_action == "search"
            new_order = browsing and order_body(t.text)[0] and not re.search(
                r"\b(?:add|also|more|same as|instead|previous|that one)\b", t.text
            )
            for key in ("max_total", "strict_total", "max_eta_minutes"):
                if new_order and (not t.followup or t.requested_foods):
                    m.limits.pop(key, None)
                if key in t.delta:
                    m.limits[key] = t.delta[key]
        # A prior replacement price or spice filter is not a purchase restriction.
        m.filters.pop("max_price", None)
        if t.requested_foods or not re.search(r"\b(?:spicy|mild)\b", t.text):
            if m.filters.get("min_spice") and re.search(r"\b(?:desserts?|sweets?|meetha)\b", t.text) and not t.requested_foods:
                t.prefix = "Switched from spicy to sweet for this search."
            m.filters.clear()
    if t.requested_foods:
        return search(t, dict(operation="add", quantity=1))
    if t.usual_dish:
        if items:
            ask(t, "Your basket already has items. Would you like to review it first?")
            return
        return search(t, dict(operation="add", quantity=1, query=t.usual_dish))
    if t.revise:
        if not items:
            t.answer = "Start a basket before changing its one-order limit."
            return
        offer(
            t,
            [],
            dict(operation="revise", limits={k: t.delta[k] for k in ("max_total", "strict_total")}),
            f"Proposed limit ₹{t.delta['max_total']}"
            + (" exclusive." if t.delta["strict_total"] else " inclusive."),
        )
        return
    if action == "limits" and m.last_search and not items and not t.revise:
        prior = m.last_search
        t.by_rating = prior.by_rating
        if prior.foods:
            t.requested_foods = tuple(prior.foods)
            return search(t, dict(operation="add", quantity=1))
        t.query = prior.query
        return search(t, dict(operation="add", quantity=prior.quantity,
                              query=prior.query, category=prior.category))
    if action == "limits" and previous == "budget" and not items:
        bound = "under" if m.limits.get("strict_total") else "within"
        t.answer = f"I’ll keep the basket {bound} ₹{m.limits['max_total']}. What would you like to eat?"
        return
    if action in {"preview", "limits", "cart"}:
        return preview(t)
    if action == "menu":
        match = re.search(r"\br\d{3}\b", t.text)
        if match:
            if m.limits or m.filters:
                return search(t, dict(operation="add", quantity=1, query=match[0].upper()))
            return "get_menu", dict(restaurant_id=match[0].upper())
        ask(t, "Which restaurant menu should I show?", "menu")
        return
    if previous == "quantity" and items and m.last_dish:
        action = "set"
    q = intent.quantity if intent.quantity is not None else 1
    if not 1 <= q <= 99:
        ask(t, "How many portions would you like, from 1 to 99?", "quantity")
        return
    if action in {"set", "remove", "replace"} or (action == "add" and re.search(r"\bmore\b(?! than)", t.text)):
        line = target(items, t.text, m.last_dish)
        if not line:
            m.proposal = dict(operation=action, quantity=q)
            ask(t, "Which dish should I change?", "line")
            return
        key = line["dish_id"]
        if action == "remove":
            return "add_to_cart", dict(dish_id=key, operation="remove", expected_version=m.version)
        if action in {"add", "set"}:
            if intent.quantity is None:
                m.last_dish = key
                ask(t, "How many portions would you like?", "quantity")
                return
            return edit(t, dict(operation=action, quantity=q), key)
        if intent.preference == "milder":
            if line["spice_level"] == 0:
                t.answer = "That dish already has the lowest spice level."
                return
            m.filters.pop("min_spice", None)
            m.filters["max_spice"] = line["spice_level"] - 1
        if intent.preference == "cheaper":
            m.filters["max_price"] = str(Decimal(line["unit_price"]) - Decimal("0.01"))
        return search(
            t,
            dict(
                operation="replace",
                replace_dish_id=key,
                alternative_for=line["name"] if not t.query else None,
                quantity=intent.quantity or line["quantity"],
                query=t.query,
            ),
        )
    category = m.last_search.category if m.last_search and intent.reference in {"previous", "alternatives"} else None
    if re.search(r"\b(?:desserts?|sweets?|meetha)\b", t.text):
        category = "dessert"
    elif intent.preference == "light" or re.search(r"\blight\b", t.text):
        category = "light"
    elif (t.delegated and not t.query) or re.search(r"\b(lunch|dinner|breakfast|meals?|filling|hearty|tasty|khana|hungry|starving)\b", t.text):
        category = "meal"
    if not t.query and not (m.filters or t.delta or category or t.followup):
        ask(t, "What kind of food are you in the mood for?")
        return
    t.auto = action == "add" and bool(re.search(r"\b(order|add|get|bring|chahiye)\b", t.text))
    return search(
        t,
        dict(
            operation="add",
            quantity=q,
            query=t.query,
            category=category,
            fast=intent.preference == "fast",
        ),
    )


def course(term):
    """Use the same meal and dessert categories as a single-dish search."""
    if re.fullmatch(r"mains?|main courses?|meals?", term):
        return "main course"
    if re.fullmatch(r"(?:sweets?|desserts?)(?: dish)?", term):
        return "dessert"
    if term in {"spicy", "light", "mild"}:
        return term


def combined_menu(t, data, choices):
    """Find a complete single-restaurant basket. Only MCP can quote and commit it."""
    clear(t)
    if data["status"] not in {"ok", "no_match"}:
        t.answer = reason(data)
        return
    if data["status"] == "ok" and data.get("version") != t.m.version:
        t.answer = reason({"status": "stale_cart"})
        return
    menus = {}
    for dish in choices:
        menus.setdefault(dish["restaurant_id"], []).append(dish)
    lines = [line_diet(term) for term in t.requested_foods[:8]]
    names = [food.partition(" with ")[0] for _, food in lines]
    terms = [course(name) or name for name in names]
    patterns = [re.compile(rf"\b{re.escape(term.removesuffix('s'))}s?\b", re.I) for term in terms]
    found = {}
    best = None
    for menu in menus.values():
        selected = []
        for index, pattern in enumerate(patterns):
            diet, food = lines[index]
            ingredients = food.split(" with ")[1:]
            if terms[index] in {"dish", "item", "something", "anything"} and (diet or ingredients):
                matches = menu
            elif terms[index] == "spicy":
                matches = [d for d in menu if d["spice_level"] >= 4]
            elif terms[index] == "mild":
                matches = [d for d in menu if d["spice_level"] <= 2 and not sweet(d["name"])]
            elif terms[index] == "light":
                matches = [d for d in menu if light(d["name"])]
            elif terms[index] == "main course":
                matches = [d for d in menu if not sweet(d["name"])]
            elif terms[index] == "dessert":
                matches = [d for d in menu if sweet(d["name"])]
            else:
                matches = [d for d in menu if pattern.search(d["name"])]
            if diet:
                matches = [d for d in matches if d["veg_type"] == diet]
            for ingredient in ingredients:
                # A broad allergen label such as dairy cannot prove the presence of cheese.
                label = ingredient.removesuffix("s").replace(" ", "_")
                matches = [d for d in matches if label in d["allergens"]
                           or re.search(rf"\b{re.escape(ingredient)}\b", d["name"], re.I)]
            if matches:
                found.setdefault(index, matches[0])
                selected.append(min(matches, key=lambda d: Decimal(d["unit_price"])))
        if len(selected) != len(t.requested_foods):
            continue
        if len(terms) == 1:
            return offer(t, matches[:3], dict(operation="add", quantity=1),
                         "These menu entries list the requested ingredient. Check the labels before choosing.")
        if not t.additions:
            t.answer = (t.prefix + " " + selected[0]["restaurant"] +
                        " has individual matches for each item. Your basket is unchanged.").strip()
            return
        if len({d["dish_id"] for d in selected}) != len(selected):
            continue
        cost = sum(Decimal(d["unit_price"]) * line.quantity
                   for d, line in zip(selected, t.additions, strict=True))
        # Price the entire combination before ranking. MCP still rechecks
        # the exact basket, including its version, on the atomic write.
        total = Decimal(t.cart["total"]) + cost
        policy = data["limits"]
        cap = Decimal(policy["max_total"])
        over = total > cap or (total == cap and policy["strict_total"])
        rating = Decimal(selected[0]["restaurant_rating"]) if t.by_rating and not over else 0
        rank = (over, -rating, cost)
        if best is None or rank < best[0]:
            best = rank, selected
    if best:
        t.individual_offers = best[1][:3]
        first, *others = best[1]
        name, args = edit(t, dict(operation="add", quantity=t.additions[0].quantity), first["dish_id"])
        args["additional_dish_ids"] = [d["dish_id"] for d in others]
        args["additional_quantities"] = [line.quantity for line in t.additions[1:]]
        return name, args
    detail = "the full combination"
    descriptions = {"spicy": "a spicy dish", "main course": "a main course", "dessert": "a dessert"}
    if len(terms) == 2 and all(term in descriptions for term in terms):
        detail = "both " + " and ".join(descriptions[term] for term in terms)
    limits = data.get("limits") or t.m.limits
    total, eta = limits.get("max_total"), limits.get("max_eta_minutes")
    price = ("under" if limits.get("strict_total") else "within") + f" ₹{total}" if total else ""
    time = f"within {eta} minutes" if eta is not None else ""
    bounds = " and ".join(v for v in (price, time) if v)
    explanation = (t.prefix + f" I couldn’t find one restaurant offering {detail} "
                   + (bounds or "under your limits") + ".").strip()
    missing = [str(i + 1) for i in range(len(terms)) if i not in found]
    if not found:
        city = t.cart["destination"]["city"]
        subject = "either item" if len(terms) == 2 else "the requested items"
        explanation = (t.prefix + f" I couldn’t find {subject} in {city} "
                       + (bounds or "under your limits") + ".").strip()
    elif missing:
        explanation += " No eligible match for item " + ", ".join(missing) + "."
    # MCP priced these as single additions. Never present them as a combined quote.
    unique = {d["dish_id"]: d for d in found.values()}
    if unique:
        if "main course" in terms:
            explanation += " Menus don’t label mains, so I used savoury dishes as suggestions."
        if t.by_rating:
            explanation += " I ranked individual choices by restaurant rating."
        offer(t, list(unique.values())[:3], dict(operation="add", quantity=1),
              explanation + " These are separate one-portion alternatives, not a bundle.",
              alternatives=True)
    else:
        t.answer = explanation + " Nothing was added. Try a different dish in Explore."


def related_options(t, data, choices):
    """Offer only the same food family at the requested quantity. Never substitute automatically."""
    clear(t)
    if data["status"] != "ok" or data.get("version") != t.m.version:
        t.answer = reason(data if data["status"] != "ok" else {"status": "stale_cart"}) + " Nothing was added."
        return
    family = t.proposal["family"]
    target = re.compile(rf"\b{re.escape(family)}s?\b")
    dessert = sweet(t.query) or t.proposal.get("category") == "dessert"
    options = {}
    for dish in choices:
        base = dish["name"].partition(" (")[0].casefold()
        if sweet(base) == dessert and target.search(base):
            options.setdefault(base, dish)
    if not options:
        t.answer = "No close match meets your limits. Nothing was added."
        return
    offer(t, list(options.values())[:3], dict(operation="add", quantity=t.proposal["quantity"]),
          "The exact dish isn’t available under your limits. These related dishes fit the same quantity and limits.",
          alternatives=True)


def discovered(t, data):
    p = t.proposal
    if not t.choice and p["operation"] == "add" and not t.usual_dish and not p.get("family"):
        term = p.get("query")
        # A user-supplied phrase must pass the same privacy filter before retention.
        t.m.last_search = None
        if (2 <= len(t.requested_foods) <= 8 and all(
            sanitized(food) == food and len(food) <= 60 and not any(c.isdigit() for c in food)
            for food in t.requested_foods
        )):
            t.m.last_search = SearchContext(by_rating=t.by_rating, foods=list(t.requested_foods), query=None, category=None, quantity=1)
        elif not t.requested_foods and (term or p.get("category") or t.m.filters):
            if not term or (sanitized(term) == term and not any(c.isdigit() for c in term)):
                t.m.last_search = SearchContext(by_rating=t.by_rating, query=term, category=p.get("category"), quantity=p["quantity"])
    choices = candidates(
        data,
        t.m.filters,
        t.args.get("query") if t.delegated or t.recovery else p.get("query"),
        alternative_for=p.get("alternative_for"),
        category=p.get("category"),
        fast=p.get("fast"),
        limit=None if t.by_rating or t.requested_foods or p.get("family") or t.skip_offers else 5,
    )
    if t.by_rating:
        choices.sort(key=lambda dish: -Decimal(dish["restaurant_rating"]))
    if t.skip_offers:
        choices = [d for d in choices if d["dish_id"] not in t.skip_offers]
    if t.requested_foods:
        return combined_menu(t, data, choices)
    if p.get("family"):
        return related_options(t, data, choices)
    if (not choices and data["status"] in {"no_match", "ok"} and p["operation"] == "add"
            and not t.choice and not t.usual_dish and not t.cart["items"] and t.calls < 5
            and t.query and not re.search(r"\bfrom\b", t.text)):
        # A model hint is only a search term. It cannot supply an ID, price or write.
        words = t.query.split()
        family = words[-1].removesuffix("s") if len(words) > 1 else ""
        hint = t.intent.reference or ""
        if hint.startswith("related:") and t.intent.intent in {"search", "add"}:
            suggested = hint.partition(":")[2].strip().casefold()
            if re.fullmatch(r"[a-z]+(?: [a-z]+){0,3}", suggested) and suggested == sanitized(suggested):
                family = suggested
        if 3 <= len(family) <= 60 and family != t.query and all(w.isalpha() for w in family.split()):
            return search(t, dict(p, query=family, family=family))
    if (t.recovery or t.delegated) and t.query:
        cuisines = {r["restaurant_id"]: r["cuisine"].casefold() for r in data.get("restaurants", [])}
        stem = t.args["query"]
        word = re.compile(rf"\b{re.escape(stem)}s?\b")
        choices = [d for d in choices if word.search(d["name"].casefold())
                   or t.query == cuisines[d["restaurant_id"]]]
        if not choices and data["status"] == "no_match":
            clear(t)
            t.answer = (reason(data) + " I can check menu names and spice levels, but not every flavour. "
                        "Nothing was added. Try a dish name or browse Explore.")
            return
        if not choices:
            clear(t)
            ask(t, "I couldn't verify a match. Which dish should I search for?")
            return
    if not choices:
        if t.cart["items"] and p["operation"] != "switch" and not t.choice and t.calls < 6:
            return search(
                t,
                dict(
                    operation="switch",
                    quantity=p["quantity"],
                    query=p.get("query"),
                    category=p.get("category"),
                    alternative_for=p.get("alternative_for"),
                ),
            )
        clear(t)
        t.answer = (
            ("That recent delivery is unavailable." if t.usual_dish else t.prefix)
            + " No eligible match with those restrictions. Would you like a different dish?"
        ).strip()
        return
    if data.get("version") != t.m.version:
        clear(t)
        t.answer = "Your basket changed. Please search again."
        return
    if t.choice:
        match = next((d for d in choices if d == t.choice), None)
        if match:
            return edit(t, p, match["dish_id"])
        clear(t)
        t.answer = "That offer changed. Please choose again."
        return
    if t.auto and p["operation"] == "add" and (t.delegated or len(choices) == 1 or not t.query):
        return edit(t, p, choices[0]["dish_id"])
    offer(t, choices[:1] if p["operation"] in {"replace", "switch"} else choices[:3],
          p, t.prefix, alternatives=t.recovery and not t.query)


def handle(t, name, data):
    m = t.m
    status = data["status"]
    if name == "view_cart":
        return with_cart(t, data)
    if name == "search_restaurants":
        return discovered(t, data)
    if name == "get_menu":
        options = candidates(data, m.filters)
        if options:
            offer(t, options[:3], dict(operation="add", quantity=1))
        else:
            t.answer = "There are no available dishes to show."
        return
    if name == "add_to_cart":
        clear(t)
        if status == "ok":
            t.m.last_search = None
            m.version = data["cart"]["version"]
            m.last_dish = t.args["dish_id"] if t.args["operation"] != "remove" else None
            if data["cart"]["items"]:
                return preview(t)
            t.answer = "Your basket is empty."
            return
        t.prefix = reason(data) + " Basket unchanged."
        if status == "budget_exceeded" and t.individual_offers:
            offer(t, t.individual_offers, dict(operation="add", quantity=1),
                  t.prefix + " These fit individually at one portion each.", alternatives=True)
            return
        if (
            status == "budget_exceeded"
            and t.args["operation"] == "set"
            and len(t.cart["items"]) == 1
            and t.calls < 6
        ):
            original = t.cart["items"][0]["name"]
            t.prefix += f" Looking for {t.args['quantity']} portions instead of {original}."
            return search(
                t, dict(operation="switch", quantity=t.args["quantity"], alternative_for=original)
            )
        t.answer = t.prefix
        return
    if name == "preview_order":
        clear(t)
        if status == "confirmation_declined" and t.editing:
            return after_refusal(t)
        if status == "previewed":
            if t.revision_limits:
                m.limits.update(t.revision_limits)
            t.thread.confirmation = UUID(data["confirmation_id"])
            t.thread.state = "AWAITING_CONFIRMATION"
            m.version = data["cart"]["version"]
            m.decision = uuid4()
            m.receipt = {
                k: data[k] for k in ("cart", "expires_at", "estimated_arrival", "high_value")
            }
            question = (
                " Ye order place kar doon?" if m.language == "hi" else " Shall I place this order?"
            )
            t.answer = receipt(data["cart"]) + question
        elif status == "confirmation_declined":
            t.answer = "Confirmation declined. Your basket is unchanged."
        else:
            t.answer = reason(data)
        return
    if name == "place_order":
        if status == "requires_high_value_approval":
            t.thread.state = "AWAITING_HIGH_VALUE_APPROVAL"
            m.decision = uuid4()
            t.answer = f"Please confirm again. Place the ₹{data['total']} order?"
        elif status == "order_placed":
            clear(t)
            t.thread.state = "ORDER_PLACED"
            m.order_id = UUID(data["order_id"])
            m.limits = {}
            m.filters = {}
            m.last_dish = None
            m.version = 0
            t.answer = f"Order {m.order_id} placed for ₹{data['total']}."
        elif status in ("stale_preview", "confirmation_expired"):
            clear(t)
            return preview(t)
        else:
            clear(t)
            t.answer = reason(data)
        return
    if name in {"track_order", "cancel_order"}:
        t.answer = (
            f"Order {data['order_id']} is {data['order_status']}."
            if status in ("ok", "cancelled")
            else reason(data)
        )
