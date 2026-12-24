"""One bounded LangGraph invocation per event. No suspended purchase execution."""

import asyncio
import re
from dataclasses import dataclass, field
from time import monotonic
from typing import Callable, TypedDict

from langgraph.config import get_stream_writer
from langgraph.graph import END, START, StateGraph

from . import decisions as router
from .mcp_client import WRITES
from .prompts import context
from .providers import Unavailable
from .resolver import (
    ALLERGY_QUESTION,
    ALLERGIES,
    AMOUNT,
    BUDGET_QUESTION,
    DISH,
    NUT_QUESTION,
    RATED_RESTAURANT,
    checkout_request,
    clean,
    combined_order,
    constraints,
    deterministic,
    food_lines,
    food_query,
    mixed_lines,
    portions,
    recovery_search,
    simple,
    strip_bound_exclusion,
    tighten,
    verified_foods,
)
from .responses import LABELS, public
from .schemas import FoodLine, Intent, Operation, Thread


@dataclass
class Turn:
    thread: Thread
    event: object
    provider: object
    call: Callable
    persist: Callable
    read_usual: Callable | None = None
    read_profile_version: Callable | None = None
    profile_version: int | None = None
    usual_dish: str | None = None
    metrics: list = field(default_factory=list)
    calls: int = 0
    command: str = ""
    text: str = ""
    delta: dict = field(default_factory=dict)
    problem: str | None = None
    intent: Intent | None = None
    query: str | None = None
    editing: bool = False
    followup: bool = False
    revise: bool = False
    revision_limits: dict | None = None
    cart: dict = field(default_factory=dict)
    proposal: dict = field(default_factory=dict)
    choice: dict | None = None
    recovery: bool = False
    auto: bool = False
    skip_offers: set[str] = field(default_factory=set)
    individual_offers: list[dict] = field(default_factory=list)
    delegated: bool = False
    by_rating: bool = False
    requested_foods: tuple[str, ...] = ()
    additions: tuple[FoodLine, ...] = ()
    prefix: str = ""
    answer: str = ""
    next_call: tuple | None = None
    args: dict = field(default_factory=dict)
    previous: tuple | None = None

    @property
    def m(self):
        return self.thread.memory


class Flow(TypedDict):
    turn: Turn


async def understand(state: Flow):
    t = state["turn"]
    if manual := getattr(t.event, "basket_edit", None):
        t.command = "manual"
        if not t.m.operation and not t.m.unresolved_allergy:
            limits = manual.model_dump(
                mode="json",
                exclude_unset=True,
                include={
                    "max_total",
                    "strict_total",
                    "diet",
                    "max_eta_minutes",
                    "exclude_allergens",
                },
            )
            if "max_total" in limits:
                limits.setdefault("strict_total", False)
            t.m.limits = tighten(t.m.limits, limits)
        return state
    t.text = clean(t.event.message or "")
    t.command = router.command(t.event, t.thread)
    if t.command == "unsafe" and not t.m.operation:
        # Conditional approvals cannot purchase, even when a limit is recognizable.
        t.command = "interpret"
        t.delta, _ = constraints(t.text)
        t.problem = "No approval accepted. What should I change before showing a new receipt?"
        t.intent = simple("clarify")
    if t.command != "interpret" or t.m.operation:
        return state
    if not t.problem:
        # A numeric answer belongs to the preceding question, not a cart edit.
        last = t.thread.messages[-1].get("text") if t.thread.messages else None
        budget_reply = t.m.question == "budget" or (
            t.m.question == "restriction" and last == BUDGET_QUESTION
        )
        if budget_reply and re.fullmatch(AMOUNT, t.text):
            t.m.question = "budget"
            t.text = "at most " + t.text
        t.text, ranking = RATED_RESTAURANT.subn("", t.text)
        t.by_rating = bool(ranking)
        food = strip_bound_exclusion(t.text)
        t.requested_foods = combined_order(food)
        t.delta, t.problem = constraints(t.text, item_diets=mixed_lines(t.requested_foods))
        if t.delta.get("exclude_allergens") and not t.problem:
            t.text = food
        if not t.problem and re.search(r"\b(?:order|add|get|bring)\b", t.text) and re.search(
            r"\b(?:if|unless|either|or)\b", t.text
        ):
            t.problem = "Please choose the dishes and limits before I change your basket."
        excluded = set(t.m.limits.get("exclude_allergens", [])) | set(t.delta.get("exclude_allergens", []))
        if not t.problem and any(
            label in excluded and re.search(rf"\bwith (?:{pattern})\b", food)
            for label, pattern in ALLERGIES.items()
        ):
            t.problem = "That ingredient conflicts with an exclusion. Which alternative would you like?"
        if not t.problem and not t.requested_foods:
            mild = re.search(r"\b(?:non[ -]?spicy|not spicy|mild)\b", t.text)
            if mild and re.search(r"\bspicy\b", t.text[:mild.start()] + t.text[mild.end():]):
                t.problem = "Would you like mild or spicy food?"
        t.intent = checkout_request(t.text, local=t.provider is None)
        t.delegated = t.intent is not None
        if t.requested_foods:
            # Without consent, preserve local availability checks. A provider may
            # interpret the whole request once but cannot authorize checkout.
            t.intent = None
            if t.provider is None or " with " in t.text or all(router.course(term) for term in t.requested_foods):
                t.intent = simple("search")
                t.additions = food_lines(t.requested_foods)
        elif not t.text and t.delta.get("exclude_allergens"):
            t.intent = simple("limits")
        elif t.m.last_search and re.fullmatch(r"make (?:that|it) (?:spicy|mild)", t.text):
            t.intent = simple("search", reference="previous")
        elif not t.intent:
            t.intent = deterministic(t.text)
    prior_allergy = t.m.unresolved_allergy
    if t.problem in (ALLERGY_QUESTION, NUT_QUESTION):
        t.m.unresolved_allergy = t.problem
    elif prior_allergy == NUT_QUESTION and t.text in {"both", "peanuts", "tree nuts"}:
        labels = {"both": ["peanut", "tree_nut"], "peanuts": ["peanut"], "tree nuts": ["tree_nut"]}
        t.delta["exclude_allergens"] = labels[t.text]
        t.problem = None
        t.intent = simple("search")
        t.m.unresolved_allergy = None
    elif prior_allergy:
        if t.delta.get("exclude_allergens") and not t.problem:
            t.m.unresolved_allergy = None
        else:
            t.problem = prior_allergy
    if (
        t.text in {"my usual", "order my usual", "show my usual", "mera usual", "mera usual dikhao"}
        and not t.problem
    ):
        candidate = await t.read_usual() if t.read_usual else None
        t.intent = simple("search")
        if candidate:
            t.usual_dish, count = candidate
            t.prefix = (
                f"You chose this dish in {count} delivered orders. Review one serving at today's price."
                if count > 1
                else "From your last delivery. Review one serving at today's price."
            )
        else:
            t.problem = "No recent delivered dishes found. What would you like to try?"
    elif t.m.question == "line" and t.m.proposal:
        p = t.m.proposal
        t.intent = simple(p["operation"], quantity=p["quantity"])
    if t.m.question == "quantity" and re.fullmatch(r"\d+", t.text):
        t.intent = simple("set", quantity=int(t.text))
    if (
        re.search(r"\b(?:change|increase|raise|revise|set) (?:my |the )?(?:budget|limit)\b", t.text)
        and "max_total" in t.delta
    ):
        t.intent = simple("limits")
        t.revise = True
    # A crash during interpretation must not leave the previous receipt actionable
    # at a looser limit. Keep its private reference so we can still decline it.
    updated = tighten(t.m.limits, t.delta)
    if (
        updated != t.m.limits
        or prior_allergy != t.m.unresolved_allergy
        or (t.problem and t.thread.confirmation)
    ):
        t.m.limits = updated
        t.m.receipt = t.m.decision = None
        await t.persist(t.thread, False)
    if not t.intent and not t.problem:
        if t.provider is None:
            # Without consent, a literal food request can still return read-only choices.
            # A new browse can supersede old recommendations, never a pending mutation.
            browsing = t.m.options and (t.m.proposal or {}).get("operation") == "add"
            if not (t.thread.confirmation or t.m.question or t.m.unresolved_allergy
                    or (t.m.proposal and not browsing)):
                t.intent = recovery_search(t.text)
                if t.intent:
                    t.recovery = True
                    return state
            if re.search(r"\b(?:with|without)\b", t.text):
                t.problem = "I can check listed dishes and allergens, but can’t verify custom ingredients. Which dish should I check?"
                return state
            t.problem = "Enable AI chat for complex requests using synthetic demo details only. You can also name a dish, type ‘cart’ or browse Explore."
            return state
        get_stream_writer()({"type": "progress", "message": "Understanding your food request"})
        try:
            t.intent = await t.provider.interpret(t.text, context(t.thread), t.metrics)
            if isinstance(t.intent.query, list):
                foods = verified_foods(t.text, t.intent.query)
                if not foods or t.intent.intent not in {"search", "add"} or t.intent.quantity is not None:
                    t.problem = "I couldn't verify each dish and quantity. Please list them separately."
                elif not t.requested_foods:
                    # Natural paraphrase without an independently recognizable order:
                    # show menu evidence only, never grant write access from AI alone.
                    t.requested_foods = foods
                elif t.intent.intent == "add" and tuple(t.intent.query) == food_lines(t.requested_foods):
                    t.additions = tuple(t.intent.query)
                elif t.intent.intent == "add":
                    t.problem = "I couldn’t verify every item and quantity. Your basket is unchanged."
            elif t.requested_foods:
                # A single model suggestion must never replace a multi-item request.
                t.intent = simple("search")
        except Unavailable as exc:
            if t.requested_foods:
                t.intent = simple("search")
                t.prefix = "AI unavailable. I checked the menu only."
                return state
            # Recover only by browsing. Never reinterpret a pending edit as a fresh order.
            if str(exc) in ("rejected", "timeout", "temporary", "rate_limit") and not (
                t.thread.confirmation or t.m.question or t.m.proposal or t.m.unresolved_allergy
            ):
                t.intent = recovery_search(t.text)
                if t.intent:
                    t.recovery = True
                    t.prefix = "Language service unavailable. Please check these matches before selecting."
                    return state
            if str(exc) in ("user_quota", "provider_quota", "rate_limit"):
                t.problem = "Live language limit reached. Try a dish name, type “cart” or order in Explore without credits."
            else:
                t.problem = "I couldn’t process that message. Your limits still apply. Try again later or choose dishes in Explore."
    return state


def resolve(state: Flow):
    t = state["turn"]
    if t.command != "interpret" or t.m.operation:
        return state
    m = t.m
    t.followup = m.question is not None
    i = t.intent
    if t.requested_foods:
        if t.text.startswith(("show ", "find ")):
            t.additions = ()
        if t.additions:
            t.requested_foods = tuple(line.query for line in t.additions)
        # A modifier for one dish must not silently filter every other item.
        return state
    if t.problem or not i:
        return state
    # An ungrounded model query never authorizes an edit. When a customer
    # explicitly asks for a category, we can still show labelled options.
    ungrounded = isinstance(i.query, str) and (
        not i.query.strip() or i.query.strip().casefold() not in t.text or "_" in i.query
    )
    if (
        (i.intent == "clarify" or (ungrounded and i.intent in {"search", "add"}))
        and not (t.thread.confirmation or m.proposal or i.reference or t.followup)
        and re.search(r"\b(?:something|anything|meal|khana|kuch|food)\b", t.text)
        and (
            t.delta.get("diet") or t.delta.get("exclude_allergens")
            or re.search(r"\b(?:light|mild|spicy|sweet|meetha|dessert|meal|khana|hearty|filling)\b", t.text)
        )
        and not re.search(r"\b(?:with|or|instead|except|swap|replace|remove|confirm|cancel)\b", t.text)
    ):
        t.intent = i = simple("search")
        t.prefix = "I could only verify the general request. Choose a dish to review it."
        t.recovery = True
    m.language = i.language
    if re.search(r"\b(?:ke andar|chahiye|kar do|nahi|kam spicy)\b", t.text):
        m.language = "hi"
    # Context can only initiate fresh reads. A selection still needs a user event.
    if i.intent == "search" and not i.query and i.reference:
        if i.reference in {"previous", "alternatives"}:
            if not m.last_search:
                t.problem = "Which dish or cuisine should I look for?"
                return state
            if i.reference == "alternatives":
                t.skip_offers = {d["dish_id"] for d in m.options}
            t.by_rating = m.last_search.by_rating
            if m.last_search.foods:
                t.requested_foods = tuple(m.last_search.foods)
                return state
            t.query = m.last_search.query
            t.intent = i = i.model_copy(update={"quantity": i.quantity if i.quantity is not None else m.last_search.quantity})
            t.followup = True
        elif i.reference in {"first", "second", "third"}:
            index = ("first", "second", "third").index(i.reference)
            if index >= len(m.options):
                t.problem = "Those options are no longer available. Which dish would you like?"
                return state
            t.query = m.options[index]["dish_id"]
            t.intent = i = i.model_copy(update={"quantity": i.quantity if i.quantity is not None else (m.proposal or {}).get("quantity", 1)})
    if i.intent in {"search", "add"} and (i.reference in (None, "previous") or i.reference.startswith("related:")):
        if re.search(r"\b(?:mild|not spicy|non[ -]?spicy)\b", t.text):
            m.filters.pop("min_spice", None)
            m.filters["max_spice"] = 2
        elif re.search(r"\bspicy\b", t.text) and not re.search(r"\b(?:less|kam|not) spicy", t.text):
            m.filters.pop("max_spice", None)
            m.filters["min_spice"] = 4
    if match := re.search(DISH, t.text):
        t.query = match[0].upper()
    elif i.query:
        query = i.query.strip().lower()
        if not query or len(query) > 100 or query not in t.text or "_" in query:
            t.problem = "Which dish or cuisine should I look for?"
        else:
            t.query = food_query(query)
    if i.intent in {"search", "add"} and t.query and not i.reference:
        count = portions(t.text, t.query)
        if count is not None:
            t.intent = i = i.model_copy(update={"quantity": count})
    if i.intent in {"search", "add"} and not t.query:
        # Never treat a named restaurant as an unconstrained meal request.
        if re.search(r"\bfrom +[a-z]", t.text):
            t.problem = "Which listed restaurant should I look for?"
        elif re.search(r"\b(?:sour|tangy|salty|bitter|crispy|crunchy|hot|cold)\b", t.text):
            t.problem = "I can’t verify that description from the menu. Which dish should I look for?"
        elif re.search(
            r"\b(?:biryanis?|dosas?|rice|curry|rolls?|salad|noodles|pizza|burger|thali|soup|paratha)\b",
            t.text,
        ):
            # A missing query must not silently broaden a concrete request.
            t.problem = "Which dish name should I search for?"
    if i.intent == "add" and re.match(r"^(?:please )?(?:show|find|list|browse|recommend)\b", t.text):
        t.intent = i = i.model_copy(update={"intent": "search"})
    if i.intent == "replace" and i.preference in ("milder", "cheaper"):
        t.query = None
    if (
        i.intent == "set"
        and not t.followup
        and not re.search(r"\b(make|set|change|kar|two|do|quantity)\b|\d", t.text)
    ):
        t.problem = "How many portions should I use?"
    if i.intent == "remove" and not re.match(r"(remove|delete) ", t.text):
        t.problem = "Which dish do you want to remove?"
    if i.intent == "replace" and not re.search(
        r"\b(replace|swap|milder|cheaper|less spicy|kam spicy|sasta)\b", t.text
    ):
        t.problem = "Which dish would you like to change?"
    if i.intent in {"add", "set", "replace"} and re.search(
        r"(?:^|\s)-\d|\b\d+\.\d+ (?:portions?|items?)", t.text
    ):
        t.problem = "How many whole portions would you like?"
    if i.quantity is not None and not 1 <= i.quantity <= 99:
        t.problem = "How many portions should I use, from 1 to 99?"
    return state


def decide(state: Flow):
    t = state["turn"]
    if t.previous:
        name, data = t.previous
        t.next_call = router.handle(t, name, data)
    else:
        t.next_call = router.start(t)
    if t.calls >= 6 and t.next_call:
        t.next_call = None
        t.answer = "Please review your current basket before continuing."
    return state


async def execute(state: Flow):
    t = state["turn"]
    name, t.args = t.next_call
    if t.recovery and name not in {"view_cart", "search_restaurants"}:
        raise RuntimeError("Search recovery is read-only")
    if name in WRITES:
        t.m.operation = Operation(name=name, arguments=t.args)
        await t.persist(t.thread, False)
    t.calls += 1
    emit = get_stream_writer()
    label = "Withdrawing the confirmation" if "decline_confirmation_id" in t.args else LABELS[name]
    emit(dict(type="tool_started", tool=name, message=label))
    start = monotonic()
    if name in {"search_restaurants", "get_menu"} and t.read_profile_version and t.profile_version is None and not t.choice:
        t.profile_version = await t.read_profile_version()
    data = await t.call(name, t.args)
    elapsed = round((monotonic() - start) * 1000)
    emit(dict(type="tool_finished", tool=name, status=data["status"], ms=elapsed))
    if data["status"] in {
        "budget_exceeded",
        "allergen_conflict",
        "diet_conflict",
        "eta_exceeded",
        "restaurant_mismatch",
        "restaurant_closed",
        "stale_cart",
        "invalid_quantity",
    }:
        emit(
            dict(
                type="blocked",
                issue={
                    k: data[k]
                    for k in (
                        "status",
                        "attempted_total",
                        "limit",
                        "minimum_reduction",
                        "strict_total",
                    )
                    if k in data
                },
            )
        )
    if name in WRITES or (t.m.operation and name == "track_order"):
        t.m.operation = None
    if data.get("cart"):
        emit(dict(type="cart_updated", cart=data["cart"]))
    if data.get("order_id"):
        emit(dict(type="order_changed", order=data))
    t.previous = (name, data)
    return state


async def respond(state: Flow):
    t = state["turn"]
    emit = get_stream_writer()
    if not t.answer:
        raise RuntimeError("No verified outcome")
    # Store a bounded action summary instead of retaining private customer messages.
    summary = t.intent.intent if t.intent else t.command
    if t.usual_dish:
        summary = "my usual"
    t.thread.messages = (
        t.thread.messages
        + [
            {"role": "user", "action": summary, "revision": t.thread.revision},
            {"role": "assistant", "text": t.answer[:1800], "revision": t.thread.revision},
        ]
    )[-8:]
    t.m.active = None
    await t.persist(t.thread, True)
    if t.thread.state in router.APPROVAL and t.m.receipt and t.m.decision and not t.m.operation:
        emit(dict(type="preview_ready", preview=t.m.receipt))
        emit(
            dict(
                type="approval_required",
                stage=t.thread.state,
                decision_id=str(t.m.decision),
                total=t.m.receipt["cart"]["total"],
            )
        )
    for part in t.answer.splitlines(keepends=True):
        emit(dict(type="message_delta", text=part))
        await asyncio.sleep(0)
    emit(
        dict(
            type="turn_completed",
            conversation=public(t.thread),
            tool_calls=t.calls,
            usage=t.metrics,
        )
    )
    return state


def workflow():
    graph = StateGraph(Flow)
    for node in (understand, resolve, decide, execute, respond):
        graph.add_node(node)
    graph.add_edge(START, "understand")
    graph.add_edge("understand", "resolve")
    graph.add_edge("resolve", "decide")
    graph.add_conditional_edges("decide", lambda s: "execute" if s["turn"].next_call else "respond")
    graph.add_edge("execute", "decide")
    graph.add_edge("respond", END)
    return graph.compile()
