"""Extract literal safety requirements locally and resolve IDs against MCP results."""

import re
from decimal import Decimal

from business_logic.recommendations import similar, sweet

from .schemas import FoodLine, Intent

BUDGET_QUESTION = "What maximum basket total in rupees should I use?"
NUT_QUESTION = "Should I exclude peanuts, tree nuts, or both?"
ALLERGY_QUESTION = (
    "Which ingredient should I exclude? I can check only the supplied allergen labels."
)
DIETS = ("jain", "veg", "eggetarian", "nonveg")
ALLERGIES = {
    "peanut": r"peanuts?|groundnuts?|moongfali",
    "tree_nut": r"tree[ _-]?nuts?|almonds?|cashews?|walnuts?",
    "dairy": r"dairy|milk|lactose|cheese|doodh|dudh",
    "gluten": "gluten",
    "egg": "eggs?",
    "soy": "soy|soya",
    "shellfish": "shellfish|prawns?|shrimp|crab",
}
NUMBERS = {
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "ek": 1,
    "do": 2,
    "teen": 3,
    "chaar": 4,
}
NUMBER = r"\d+|" + "|".join(NUMBERS)
AMOUNT = r"(?:₹|rs\.?|inr)?\s*(\d+(?:\.\d+)?)"
DISH = r"\bd[0-9]{4}\b"


def clean(text):
    normalized = " ".join(text.casefold().split()).strip(" .!?")
    normalized = re.sub(r"(?<=\d),(?=\d{3}\b)", "", normalized).replace("’", "'")
    normalized = re.sub(r"\b(?:zyada |jada )?spicy (?:mat (?:dena|banana)|nahi(?: chahiye)?)\b", "mild", normalized)
    normalized = re.sub(r"^i have (?:an? )?(.+?) allerg(?:y|ies)$", r"i am allergic to \1", normalized)
    normalized = re.sub(r"\bsomet(?:h)?ing\b", "something", normalized)
    # A time-qualified placeholder followed by a craving is one browse request.
    # Leave the original number and comparison available to constraints().
    normalized = re.sub(
        r"^((?:show|find|list)(?: me)?) (?:something|anything) "
        r"((?:under|within|below|in|less than) \d+\s*(?:minutes?|mins?))(?: delivery)?"
        r" (?:and|,)? *(?:something |anything )?([a-z]+(?: dish)?)$",
        r"\1 something \3 \2", normalized,
    )
    # Handle spelling variants only in a first-person allergy declaration.
    return re.sub(r"\b((?:i'm|i am) )all[a-z]{1,6}(?:gic|tic) (?:with|to) ", r"\1allergic to ", normalized)


def number(value):
    return NUMBERS.get(value) if not value.isdecimal() else int(value)


def simple(intent, query=None, quantity=None, reference=None, preference="none"):
    return Intent(
        intent=intent,
        query=query,
        quantity=quantity,
        reference=reference,
        preference=preference,
        language="en",
    )


def food_scope(text):
    """Remove numeric constraints only for parsing food, after constraints() reads them."""
    text = re.sub(
        r"\b(?:(?:delivered|arriving|arrive|ready) )?(?:in|within|under|below|less than|at most) "
        r"\d+\s*(?:minutes?|mins?|minut)\b", "", text
    )
    text = re.sub(rf"\b(?:under|below|within|up to|at most|less than) *{AMOUNT}(?![\d.])", "", text)
    return text.strip(" ,").removesuffix(" and").rstrip(" ,")


def craving(text):
    return re.fullmatch(
        r"(?:(?:please )?(?:i need|i want|i'd like|show(?: me)?|find(?: me)?|recommend|mujhe|"
        r"i(?: am|'m) (?:in the mood for|craving|feeling like)) )?"
        r"(?:(?:something |some |a )?(?:sweets?|desserts?|light|spicy|mild|meal|lunch|dinner|breakfast)"
        r"(?: food| meal| dish)?|kuch (?:meetha|spicy))"
        rf"(?: please| dikhao| chahiye)?(?: (?:under|below|within|up to|at most) {AMOUNT})?", text
    )


def order_body(text):
    """Separate checkout wording from the food request without removing constraints."""
    # Only discard a conversational lead-in when it contains no food or restrictions.
    text = re.sub(r"^(?:(?:i(?: am|[’']m) (?:hungry|starving)|don[’']?t ask(?: me)? anything)[,.! ]+)+", "", text)
    match = re.fullmatch(
        r"(?:(?:can|could|would) you )?(?:please )?(?:order(?: me)?|add|get me|bring me) (.+?)"
        r"((?:[,.]? (?:please|anything is fine|you (?:choose|pick)|pick for me|"
        r"don['’]?t ask(?: me)?(?: anything)?|(?:just )?(?:directly )?go to (?:the )?"
        r"(?:payment(?: page)?|checkout))){0,4})", text
    )
    return match.groups() if match else ("", "")


def portions(text, query):
    """Check a model's count against a single explicit serving unit."""
    counts = re.findall(
        rf"\b({NUMBER}|pair) (?:(?:plates?|portions?|servings?|bowls?) )?(?:of )?{re.escape(query)}s?\b",
        text,
    )
    if len(counts) == 1:
        return 2 if counts[0] == "pair" else number(counts[0])
    return None


def food_lines(terms):
    """Parse only literal portions. The model cannot choose arbitrary counts."""
    if not 2 <= len(terms) <= 8:
        return ()
    lines = []
    for term in terms:
        term = re.sub(r"^pair of ", "2 ", term)
        match = re.fullmatch(
            rf"(?:({NUMBER}) (?:portions? of |plates? of |plates? )?)?([a-z][a-z -]{{1,99}})", term
        )
        if not match:
            return ()
        count = number(match[1]) if match[1] else 1
        if not 1 <= count <= 99:
            return ()
        lines.append(FoodLine(query=match[2], quantity=count))
    return tuple(lines)


def verified_foods(text, lines):
    """Require model phrases in order, from distinct spans of the original request."""
    if not 2 <= len(lines) <= 8:
        return ()
    end = 0
    for line in lines:
        if not re.fullmatch(r"[a-z][a-z -]{1,99}", line.query) or not 1 <= line.quantity <= 99:
            return ()
        match = re.compile(rf"\b{re.escape(line.query)}\b").search(text, end)
        if not match:
            return ()
        end = match.end()
    return tuple(line.query for line in lines)


KNOWN = "(?:" + "|".join(ALLERGIES.values()) + ")"
EXCLUSIONS = rf"{KNOWN}(?:(?:, | and | or | aur ){KNOWN})*"
EXCLUSION_VERB = r"(?:(?:(?:i am|i'm) )?(?:also )?allergic to|without|with no|no|avoid|exclude|bina)"


def strip_bound_exclusion(text):
    """Only remove fully recognized clauses after recording their safety limits."""
    text = re.sub(rf"[,.] +{KNOWN}[- ]free$", "", text)
    text = re.sub(rf",? {KNOWN} mat (?:daal|dal)(?:na|o)?$", "", text)
    text = re.sub(rf"^{EXCLUSION_VERB} {EXCLUSIONS}[,.] +", "", text)
    # A second sentence can contain another exclusion for the same meal.
    text = re.sub(rf"[.,] +{EXCLUSION_VERB} {EXCLUSIONS}$", "", text)
    return re.sub(rf"(?:,? |^){EXCLUSION_VERB} {EXCLUSIONS}(?= (?:under|below|within|up to|at most) |$)", "", text)


def line_diet(term):
    match = re.fullmatch(r"(veg(?:etarian)?|non[ -]?veg(?:etarian)?)(?: (.+))?", term)
    if match:
        return ("nonveg" if match[1].startswith("non") else "veg"), match[2] or "dish"
    return None, term


def mixed_lines(terms):
    lines = [line_diet(line.query) for line in food_lines(terms)]
    return any(diet == "veg" for diet, _ in lines) and any(
        diet == "nonveg" or (not diet and re.search(r"\b(chicken|mutton|fish|prawns?)\b", food))
        for diet, food in lines
    )


# Restaurant ranking modifies discovery, never the dish name or purchase authority.
RATED_RESTAURANT = re.compile(
    r"\s+from (?:a |the )?(?:highest|top|best)[ -]rated (?:restaurant|place|outlet)"
    r"(?: (?:that |which )?(?:can deliver|delivers|delivering))?(?=$|[ ,])"
)


def combined_order(text):
    """Keep conjunctions intact until every requested item has been checked."""
    body, _ = order_body(text)
    # Drop a trailing price-only sentence from the dish names. The original
    # message still supplies the binding amount in constraints().
    body = re.sub(rf"[.!] +(?:keep (?:it|everything) )?(?:under|within|below|at most) {AMOUNT}$", "", body)
    header = re.match(rf"({NUMBER}) (?:different )?(?:dishes|items)(?: from (?:the )?same restaurant)?[:, ]+", body)
    if header:
        body = body[header.end():]
    if not body:
        match = re.match(r"^(?:i would like|i'd like|i want|please get|mujhe|can i get|show(?: me)?|find(?: me)?) (.+)$", text)
        body = match[1] if match else ""
    # A final Hinglish order verb scopes the whole list, not the last dish.
    if not body and text.endswith(" order kar do") and not re.search(r"\b(?:mat|nahi|agar|ya)\b", text):
        body = text.removesuffix(" order kar do").removeprefix("mere liye ")
    if not body or body.startswith("from ") or re.search(
        r"\b(?:if|unless|instead|except|or|cancel|confirm|replace|remove)\b", body
    ):
        return ()
    body = strip_bound_exclusion(body).removesuffix(" and")
    # Keep listed ingredients and delivery or price modifiers on their own line.
    join = rf"with(?! (?:a budget|budget|extra|delivery|no|without)\b| {KNOWN}(?:$|,| and | under | within | below | with ))"
    parts = re.split(rf"\s*(?:,(?!\d)|\b(?:and|aur|plus|along with|{join})\b)\s*", body)
    terms = []
    for part in parts:
        # Comma-separated restrictions describe the order, not extra dishes.
        if re.fullmatch(rf"{AMOUNT} (?:ke andar|tak)(?: dikhao| chahiye)?", part):
            continue
        if re.match(r"^(?:no |without |exclude |avoid |allergic |i am |i'm |bina )", part):
            continue
        if re.fullmatch(r"(?:veg(?:etarian)?|non[ -]?veg(?:etarian)?|jain|eggetarian)", part):
            continue
        part = re.sub(r"^(?:also |that |one |a |an |something (?!with ))+", "", part)
        part = food_scope(part)
        # Availability wording qualifies a dish, not its menu name.
        part = re.sub(r" (?:that you have|you have|available)$", "", part)
        part = re.sub(r"^any (?=\w)", "", part)
        part = strip_bound_exclusion(part)
        part = re.sub(r" (?:please|chahiye|kar do)$", "", part)
        if terms and " with " in terms[-1] and re.fullmatch(KNOWN, part):
            terms[-1] += " with " + part
        elif part and not re.fullmatch(r"(?:it )?(?:(?:must|should) )?(?:come|arrive|be delivered)|also", part):
            terms.append(part)
    if header and len(terms) != number(header[1]):
        return ()
    if (not header and len(terms) == 2 and terms[-1] in {"spicy", "mild", "light"}
            and not re.search(r"\b(?:and|aur|plus) (?:one|a|an|ek) ", body)):
        return ()
    ingredient = len(terms) == 1 and re.search(rf" with {KNOWN}$", terms[0])
    return tuple(terms) if len(terms) >= 2 or ingredient else ()


def checkout_request(text, *, local=False):
    """Recognize explicit selection requests. A model cannot set this permission."""
    body, suffix = order_body(text)
    if not body:
        return None
    body = food_scope(body)
    if re.search(r"\b(?:if|unless|except|instead|without|avoid|confirm|cancel|not|don't|from|or|and)\b", body):
        return None
    # Reuse the same category semantics for browsing and checkout.
    if craving(body) or re.fullmatch(
        r"(?:me )?(?:something|anything|whatever|some food)(?: to eat)?", body
    ):
        return simple("add")
    if suffix.strip(" ,.") in {"", "please"}:
        # Keep free-form interpretation with the provider when enabled. Without
        # consent, only an explicit literal order can start a named-item review.
        if not local or not re.search(r"\border\b", text):
            return None
        literal = recovery_search(body)
        if not literal or not re.fullmatch(rf"(?:(?:a|an|the|{NUMBER}) )?{re.escape(literal.query)}", body):
            return None
    else:
        literal = recovery_search(re.sub(r"^(?:something )?(?:spicy |light |mild )?", "", body))
    if literal:
        return simple("add", literal.query, literal.quantity)


def deterministic(text):
    """Only exact user commands can authorize a destructive operation."""
    text = re.sub(r"^(?:yes|haan)[, ]+(?:(?:but|lekin) )?", "", text)
    if re.fullmatch(r"(?:under|below|within|up to|at most|budget|limit)\s*" + AMOUNT, text):
        return simple("limits")
    scope = food_scope(text)
    browse = rf"(?:show|find|list)(?: me)? (?:(?:{NUMBER}) )?(?:veg(?:etarian)? |jain |eggetarian )?"
    if re.fullmatch(browse + "options", scope):
        return simple("search")
    if scope != text and re.fullmatch(browse + r"(?:dishes|meals|food|items|something|anything)", scope):
        return simple("search")
    if craving(food_scope(text)):
        return simple("search")
    if text in {"basket", "cart", "show my basket", "view cart", "show my cart", "what's in my basket", "my cart"}:
        return simple("cart")
    if text in {
        "checkout",
        "preview",
        "preview order",
        "show receipt",
        "review my order",
        "review order",
    }:
        return simple("preview")
    if text in {
        "track",
        "track order",
        "where is it",
        "where is my order",
        "track my order",
        "order status",
        "mera order kahan hai",
        "order kidhar hai",
    }:
        return simple("track")
    if text in {"cancel", "cancel it", "cancel my order", "cancel order", "cancel the order"}:
        return simple("cancel")
    if text in {"something nice", "anything", "something good"}:
        return simple("clarify")
    if m := re.fullmatch(
        rf"(?:make it |make that |set (?:it )?to |isko |ise )?({NUMBER})(?: portions?| kar do| karna)?",
        text,
    ):
        return simple("set", quantity=number(m[1]))
    if m := re.fullmatch(rf"add ({NUMBER}) more", text):
        return simple("add", quantity=number(m[1]))
    if m := re.fullmatch(r"(?:remove|delete) (?:the )?(.+)", text):
        return simple("remove", reference=m[1])
    if "less spicy" in text or "kam spicy" in text or "milder" in text:
        return simple("replace", preference="milder")
    if text in {
        "kuch sasta dikhao",
        "thoda sasta",
        "cheaper",
        "something cheaper",
        "find something cheaper",
    }:
        return simple("replace", preference="cheaper")
    if m := re.fullmatch(rf"(?:add|order|get) (?:({NUMBER}) )?({DISH})", text):
        return simple("add", m[2], number(m[1]) if m[1] else 1)
    if m := re.fullmatch(r"(?:show |get )?(?:the )?menu (?:for |of )?(r\d{3})", text):
        return simple("menu", m[1])


def recovery_search(text):
    """Parse only a complete literal browse request. No edits, pronouns or guessing."""
    text = re.sub(r"^((?:(?:i need|i want|show me|find me|order|add) )?)something ", r"\1", text)
    text = strip_bound_exclusion(text)
    m = re.fullmatch(
        rf"(?:(?:can|could|would) (?:you|i) )?(?:(?:please )?(?:i want|i need|i'd like|show(?: me)?|find(?: me)?|get(?: me)?|bring me|order|add|mujhe|see) )?"
        rf"(?:({NUMBER}) (?:portions? of )?)?([a-z]+(?: [a-z]+){{0,3}}?)"
        rf"(?: please| dikhao| chahiye)?(?: (?:under|below|within|up to|at most) {AMOUNT})?", text
    )
    if not m or re.search(
        r"\b(no|not|nahi|avoid|without|bina|except|more|and|aur|or|only|from|for|instead|"
        r"replace|remove|switch|confirm|cancel|it|that|same|one|other|do|spicy|less|cheaper|"
        r"first|second|last|with|under|budget|minutes|extra|change|allergy|free)\b", m[2]
    ):
        return None
    query = food_query(m[2])
    if query and 3 <= len(query) <= 100 and query in m[2] and not re.search(r"\b(me|something|anything|more|instead)\b", query):
        return simple("search", query, number(m[1]) if m[1] else 1)


def unknown_exclusion(scope):
    # A recognized ingredient must not hide an unsupported one in a list.
    known = "|".join(ALLERGIES.values())
    start = re.search(r"\b(?:without|avoid|exclude|no|bina|allergic to)\b", scope)
    if not start:
        return False
    scope = scope[start.start():]
    for part in re.split(r"\s+(?:or|and|aur|ya)\s+|,\s*", scope):
        if re.fullmatch(r"(?:(?:i am |i'm )?(?:veg(?:etarian)?|jain|nonveg|eggetarian)|spicy|mild)", part):
            continue
        if re.match(r"^(?:under|below|within|up to|in |before|at most|\d)", part):
            continue
        if not re.search(rf"\b(?:{known})\b", part):
            return True
    return False


def constraints(text, *, item_diets=False):
    requested = {}
    problem = None
    diets = re.sub(r"non[ -]?veg(?:etarian)?", "nonveg", text)
    diets = re.sub(r"\bvegetarian\b", "veg", diets)
    mentioned = [d for d in DIETS if re.search(rf"\b{d}\b", diets)]
    if item_diets and not re.search(r"\b(?:i am|i'm|only|strictly) (?:veg|jain)\b|[,;] *(?:veg|jain)\b", diets):
        if "jain" in mentioned or "eggetarian" in mentioned:
            problem = "Please specify which dishes need that dietary restriction."
    elif len(mentioned) > 1 or re.search(
        r"\bveg\b.*\b(?:and|aur|plus)\b.*\b(?:chicken|mutton|fish|prawn)\b|"
        r"\b(?:chicken|mutton|fish|prawn)\b.*\b(?:and|aur|plus)\b.*\bveg\b", diets
    ):
        problem = "Let's choose one dish at a time from the same restaurant. Which dish first?"
    elif mentioned:
        requested["diet"] = mentioned[0]
    # A negative price comparison isn't an ingredient exclusion.
    text = re.sub(r"\b(?:no more than|not more than|don't want to spend more than)\b", "at most", text)
    text = re.sub(r"((?:₹|rs)?\s*\d+(?:\.\d+)?) se (?:zyada|jada) nahi\b", r"at most \1", text)
    text = re.sub(r"\b(1|one|two|three|four|five|six|seven|eight|nine) hundred\b",
                  lambda m: str(number(m[1]) * 100), text)
    if re.search(r"\bvegan\b", text):
        problem = "Vegan ingredients cannot be verified from these labels. Which supported restrictions should I use?"
    negative_pattern = r"allergic to|allerg|without|exclude|avoid|\bno\b|[- ]free\b|nahi|bilkul|can't eat|\bbina\b|\bmat (?:daal|dal)"
    negative = re.search(negative_pattern, text)
    if negative:
        scope = (
            text[negative.start() :]
            if negative[0] in {"without", "exclude", "avoid", "no", "bina", "can't eat", "allergic to"}
            else text
        )
        # A new food clause after a complete allergy declaration starts a new scope.
        clauses = re.split(r"[,.] +(?=i want |(?:please )?(?:order |get me |show |find |bring |add ))", scope)
        scope = clauses[0]
        for clause in clauses[1:]:
            if marker := re.search(negative_pattern, clause):
                scope += ", " + clause[marker.start():]
        exclusions = []
        for name, pattern in ALLERGIES.items():
            if re.search(rf"\b(?:{pattern})\b", scope):
                exclusions.append(name)
        if exclusions:
            requested["exclude_allergens"] = sorted(exclusions)
        if re.search(r"\bnuts?\b", re.sub(r"tree[ _-]?nuts?", "", scope)):
            problem = NUT_QUESTION
        elif not exclusions or unknown_exclusion(scope):
            problem = ALLERGY_QUESTION
    minutes = r"(?:(under|below|less than) )?(\d+)\s*(?:minutes?|mins?|minut)\b"
    text = re.sub(r"\b(" + "|".join(NUMBERS) + r") (?=minutes?\b|mins?\b)", lambda m: str(number(m[1])) + " ", text)
    if m := re.search(minutes, text):
        eta = int(m[2]) - int(bool(m[1]))
        if 0 <= eta <= 1440:
            requested["max_eta_minutes"] = eta
        else:
            problem = "What delivery limit in minutes should I use, up to 1440?"
    money_text = re.sub(minutes, "", text)
    money_text = re.sub(r"(?<=\d),(?=\d{3}\b)", "", money_text)
    m = re.search(
        r"\b(under|below|less than|within|up to|upto|at most|max(?:imum)?|budget(?: to| of| is)?|limit(?: to)?)\s*"
        + AMOUNT,
        money_text,
    )
    if not m:
        m = re.search(r"()(?:₹|rs\.?|inr)\s*(\d+(?:\.\d+)?)", money_text)
    if not m:
        m = re.search(r"()" + AMOUNT + r"\s*(?:ke andar|tak|rupees)\b", money_text)
    if m:
        value = Decimal(m[2])
        if (
            value.as_tuple().exponent < -2
            or value > Decimal("92233720368547758.07")
            or re.match(r"[,\.]\d|[a-z]", money_text[m.end() :])
        ):
            problem = "What exact total in rupees should I use, with at most two decimal places?"
        else:
            requested.update(
                max_total=str(value),
                strict_total=m[1] in {"under", "below", "less than"} or "ke andar" in text,
            )
    elif re.search(r"₹|\bbudget\b|\bunder\b", money_text):
        problem = BUDGET_QUESTION
    return requested, problem


def tighten(saved, delta):
    result = dict(saved)
    if "diet" in delta:
        result["diet"] = min(delta["diet"], saved.get("diet", "nonveg"), key=DIETS.index)
    if "exclude_allergens" in delta:
        result["exclude_allergens"] = sorted(
            set(saved.get("exclude_allergens", [])) | set(delta["exclude_allergens"])
        )
    if "max_eta_minutes" in delta:
        result["max_eta_minutes"] = min(
            saved["max_eta_minutes"] if saved.get("max_eta_minutes") is not None else 1440,
            delta["max_eta_minutes"],
        )
    if "max_total" in delta:
        new = Decimal(delta["max_total"])
        old = Decimal(saved.get("max_total", "Infinity"))
        if new < old or (new == old and delta["strict_total"]):
            result.update(max_total=delta["max_total"], strict_total=delta["strict_total"])
    return result


def target(items, text, last=None):
    explicit = [i for i in items if i["dish_id"].lower() in text]
    if explicit or re.search(DISH, text):
        return explicit[0] if len(explicit) == 1 else None
    ordinals = {"first": 0, "pehla": 0, "second": 1, "dusra": 1, "third": 2}
    refs = [v for key, v in ordinals.items() if re.search(rf"\b{key}\b", text)]
    if refs:
        return items[refs[0]] if len(refs) == 1 and refs[0] < len(items) else None
    tokens = set(re.findall(r"\w+", text)) - {
        "it",
        "the",
        "one",
        "that",
        "this",
        "for",
        "two",
        "my",
        "please",
        "something",
        "less",
        "spicy",
        "more",
        "a",
    }
    matches = [i for i in items if tokens & set(re.findall(r"\w+", i["name"].casefold()))]
    if matches:
        return matches[0] if len(matches) == 1 else None
    if len(items) == 1 and (
        re.search(r"\b(it|that|this|more|do|kar|sasta|cheaper|milder)\b", text)
        or re.fullmatch(r"\d+|less spicy|kam spicy", text)
    ):
        return items[0]
    if text in {"it", "that", "this"}:
        return next((i for i in items if i["dish_id"] == last), None)


def food_query(query):
    """Meal labels describe a search, not literal strings in a dish name."""
    query = re.sub(r"^(?:a|an|the) ", "", query)
    query = re.sub(r"^(?:spicy|light|fast) +", "", query)
    generic = {
        "veg",
        "vegetarian",
        "nonveg",
        "jain",
        "eggetarian",
        "spicy",
        "light",
        "something",
        "food",
        "meal",
        "dinner",
        "lunch",
        "breakfast",
        "dessert",
        "desserts",
        "sweet",
        "sweets",
        "meetha",
        "tasty",
        "hearty",
        "filling",
        "mild",
        "dishes",
        "dish",
    }
    if set(query.split()) <= generic:
        return None
    return re.sub(r" (?:food|dishes|meal)$", "", query)


def light(name):
    # Culinary cue only. The catalogue contains no nutritional measurements.
    return bool(re.search(r"salad|khichdi|idli|upma|sprouts|bhel", name, re.I))


def candidates(result, filters, query=None, *, alternative_for=None, category=None, fast=False, limit=5):
    """Preserve existing MCP rank. Never include blocked menu rows."""
    term = (query or "").strip().casefold()
    choices = []
    for restaurant in result.get("restaurants", []):
        if not restaurant["is_open"]:
            continue
        # MCP also matches partial restaurant names. A food request must not
        # pick an unrelated dish merely because its restaurant contains the word.
        whole_menu = (
            not term
            or term in (restaurant["name"].casefold(), restaurant["restaurant_id"].casefold())
            or term in restaurant["cuisine"].casefold()
        )
        for d in restaurant["dishes"]:
            if (
                not whole_menu
                and term != d["dish_id"].casefold()
                and term not in d["name"].casefold()
            ):
                continue
            if d["issue"] or not filters.get("min_spice", 0) <= d["spice_level"] <= filters.get(
                "max_spice", 5
            ):
                continue
            choices.append(
                dict(d, restaurant_id=restaurant["restaurant_id"], restaurant=restaurant["name"],
                     restaurant_rating=restaurant["rating"])
            )
    if category == "dessert":
        choices = [d for d in choices if sweet(d["name"])]
    if category in ("meal", "light"):
        choices = [d for d in choices if not sweet(d["name"])]
    if category == "light":
        # A culinary suggestion only. There are no calorie labels in v1.
        choices = [d for d in choices if light(d["name"])]
    if fast:
        choices.sort(key=lambda d: d["basket_eta_minutes"])
    if alternative_for:
        choices = similar(alternative_for, choices)
    return choices[:limit]
