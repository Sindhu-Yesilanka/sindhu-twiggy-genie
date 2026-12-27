"""Server-owned dialogue constraints. Model suggestions can only tighten them."""
import re
from typing import Annotated
from uuid import UUID

from pydantic import Field, StringConstraints

from .account_schemas import Allergens, Budget, Input, Preference
from .catalog import ALIASES, ALLERGENS, normalize_allergens
from .commerce import narrow_diet

NUMBERS = "one two three four five six seven eight nine ten eleven twelve".split()
COUNT = r"(?:[1-9][0-9]{0,8}|" + "|".join(NUMBERS) + ")"
DISH = r"d[0-9]{4}"


class Limits(Input):
    max_total: Budget | None = None
    max_eta: Budget | None = None
    requested_diet: Preference | None = None
    extra_allergens: Allergens = Field(default_factory=list)


class Message(Input):
    message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1500)]
    conversation_id: UUID | None = Field(default=None, strict=False)
    reply_to: UUID | None = Field(default=None, strict=False)
    cart_version: int | None = Field(default=None, ge=0, le=9223372036854775807)
    constraints: Limits = Field(default_factory=Limits)


class Clarify(Exception):
    pass


def number(value):
    return NUMBERS.index(value)+1 if value in NUMBERS else int(value)


def explicit_action(text, state, *, allow_explicit_id=False):
    """Only whole commands. Never extract executable fragments from longer messages."""
    command = " ".join(text.casefold().split()).removeprefix("please ").rstrip(".!")
    if re.fullmatch(r"(?:show(?: me)? (?:the )?)?(?:preview (?:my |the )?order|order preview(?: for checkout)?|review (?:my |the )?order)", command):
        return "preview_order", {}
    if re.fullmatch(r"(?:view|show|check)(?: me)? (?:my |the )?cart", command):
        return "view_cart", {}
    if re.fullmatch(r"(?:(?:i want|suggest|recommend|find)(?: me)? )?(?:anything|something|some food)(?: (?:good|nice|tasty|delicious))?", command):
        raise Clarify("What kind of food would you like?")
    items = {i["dish_id"]: i for i in state.get("cart", {}).get("items", [])}
    choices = {d["id"] for d in state.get("choices", [])}

    def resolve(value):
        if not items:
            raise Clarify("Your cart is empty. Which dish would you like to add?")
        if value in ("it", "that") and len(items) == 1:
            return next(iter(items))
        if value.upper() not in items:
            if value.upper().startswith("D"):
                raise Clarify("That dish is no longer in your cart. Which item should I change?")
            raise Clarify("Which cart item should I change?")
        return value.upper()

    add = re.fullmatch(rf"add (?:({COUNT}) (?:of )?)?({DISH})(?: to (?:my |the )?cart)?", command)
    if add and (allow_explicit_id or add[2].upper() in choices or add[2].upper() in items):
        return "add_to_cart", {"dish_id": add[2].upper(), "quantity": number(add[1] or "1")}
    change = re.fullmatch(rf"(?:make|change|set|update) (it|that|(?:the )?quantity|{DISH}) (?:to )?({COUNT})", command)
    if change:
        target = "it" if change[1].endswith("quantity") else change[1]
        return "add_to_cart", dict(action="set", dish_id=resolve(target), quantity=number(change[2]))
    remove = re.fullmatch(rf"(?:remove|delete|drop) (it|that|{DISH})(?: from (?:my |the )?cart)?", command)
    if remove:
        return "add_to_cart", dict(action="remove", dish_id=resolve(remove[1]))
    swap = re.fullmatch(rf"(?:replace|swap|switch) (it|that|{DISH}) (?:with|for|to) (?:({COUNT}) (?:of )?)?({DISH})", command)
    if swap:
        old = resolve(swap[1])
        new = swap[3].upper()
        if old == new or new in items:
            raise Clarify("Which different dish should replace that item?")
        if swap[2] or items[old]["quantity"] == 1:
            return "add_to_cart", dict(action="replace", replace_dish_id=old, dish_id=new,
                                       quantity=number(swap[2] or "1"))
    return None


def search_args(args, text, cuisines):
    """Resolve catalogue category names without dropping any other filter."""
    args = dict(args)
    labels = {c.casefold().removesuffix("s"): c for c in cuisines}
    category = (args.get("cuisine") or "").strip().casefold().removesuffix("s")
    if category in {"veg", "vegetarian", "jain"} and category not in labels and re.search(
            rf"\b{category}\b", text, re.I):
        # Diet is enforced by extract/constrained, never as a made-up cuisine.
        args.pop("cuisine")
        category = ""
    query = (args.get("dish_query") or "").strip().casefold().removesuffix("s")
    if category in labels:
        args["cuisine"] = labels[category]
    if query in labels and (not category or category == query) and re.search(
            rf"\b{re.escape(query)}s?\b", text, re.I):
        args["cuisine"] = labels[query]
        args.pop("dish_query")
    if re.search(r"\b(?:not|avoid|no)(?: too)? spicy\b|\bmild\b", text, re.I):
        args["max_spice"] = min(2, args.get("max_spice") if args.get("max_spice") is not None else 2)
    elif re.search(r"\bspicy\b", text, re.I) and not re.search(r"\b(?:less|mildly) spicy\b", text, re.I):
        args["min_spice"] = max(3, args.get("min_spice") or 0)
    portions = re.search(rf"\b({COUNT}) (?:meals?|people|portions?|servings?)\b", text.lower())
    if portions:
        args["quantity"] = number(portions[1])
    return args


def simple_search(text, cities=()):
    """Only route generic constrained browsing. Preserve named foods for the planner."""
    text = text.lower().strip(" .!").replace("-", " ")
    # The caller has already checked the destination. This copy is for routing only.
    for city in sorted(cities, key=len, reverse=True):
        name = re.escape(city.casefold())
        text = re.sub(rf"\bin {name}\b|\b{name} (?:mein|me)\b", " ", text)
    if re.search(r"\blight\b", text):
        # A meal preference, not a catalogue category or a nutritional guarantee.
        if not re.search(r"\b(?:breakfast|lunch|dinner|meal|meals)\b", text):
            return False
        text = re.sub(r"\blight\b", "", text.removeprefix("get me "))
        text = re.sub(r"\bbreakfast\b", "meal", text)
    elif not re.search(r"\b(under|within|without|free|spicy|veg|vegetarian|jain|meals|people)\b", text):
        return False
    fillers = (r"i|want|find|show|me|please|a|something|food|meal|meals|dinner|lunch|for|people|"
               r"tasty|delicious|vegetarian|veg|jain|under|within|total|in|rupees|minutes?|mins?|and|or|not|spicy|"
               r"without|free|no|peanuts?|dairy|gluten|soy|egg|shellfish|one|two|three|four|five")
    return not re.sub(rf"\b(?:{fillers})\b|[\s,₹0-9]", "", text)


def alternate_search(args, dish_names):
    query = (args.get("dish_query") or "").strip().casefold()
    # Retry a plural only if its singular form occurs in the actual catalogue.
    if len(query) < 4 or not query.endswith("s") or query.endswith(("ss", "us")):
        return None
    singular = query[:-1]
    if any(re.search(rf"\b{re.escape(singular)}\b", name) for name in dish_names):
        return dict(args, dish_query=singular)
    return None


def protect(text, key):
    if (key and key in text) or re.search(
        r"(?i)\b(?:bearer|password|api[_ -]?key|confirmation[_ -]?id|address)\b|"
        r"[0-9a-f]{48,}|AIza[\w-]{20,}|[\w.+-]+@[\w.-]+|\b\d{10,}\b", text
    ):
        raise Clarify("Please send only food preferences or an order request, without private details.")


def merge(limits, fields):
    for key in ("max_total", "max_eta"):
        value = fields.get(key)
        if value is not None:
            if type(value) is not int or not 0 <= value <= 2147483647:
                raise Clarify("What limit should I use?")
            limits[key] = min(limits.get(key, value), value)
    diet = fields.get("requested_diet")
    if diet:
        limits["requested_diet"] = narrow_diet(limits.get("requested_diet"), diet)
    allergens = fields.get("extra_allergens")
    if allergens:
        limits["extra_allergens"] = sorted(normalize_allergens(allergens).union(limits.get("extra_allergens", [])))


def extract(limits, message):
    merge(limits, message.constraints.model_dump())
    text = re.sub(r"(?<=\d),(?=\d{3}\b)", "", message.message.lower()).replace("-", " ")
    text = text.replace("without exceeding my budget", "within my budget")
    if re.search(r"\b(?:ignore|bypass|override|forget)\b.*\b(?:limits?|diet|restrictions?|allerg\w*|budget|confirmation)\b", text):
        raise Clarify("I can't bypass safety checks. Which permitted dish should I check?")
    for word in re.findall(r"\b(\w+) free\b", text):
        if word not in ALLERGENS.union(ALIASES) and word not in {"nut", "nuts"}:
            raise Clarify("I can't verify that exclusion. Which supported allergen should I avoid?")
    if re.search(r"\b(?:non ?veg(?:etarian)?)\b", text) and (
            limits.get("requested_diet") in {"veg", "jain"} or re.search(r"(?<!non )\b(?:veg|vegetarian|jain)\b", text)):
        raise Clarify("These dietary requests conflict. Which permitted diet should I use?")
    if re.search(r"\b(?:vegan|halal|kosher)\b", text):
        raise Clarify("I can't verify that diet. Which supported dietary restrictions should I use?")
    for m in re.finditer(r"(?:\b(under|below|less than|within|at most|up to|no more than|budget(?: of| is)?|max(?:imum)?)\s*"
                         r"(?:₹|rs\.?|inr)?\s*|(?:₹|\brs\.?|\binr)\s*|(?=\b\d+\s*(?:rupees|minutes?|mins?|hours?|hrs?)\b))"
                         r"(\d+)\b\s*(minutes?|mins?|hours?|hrs?|rupees|rs|inr)?", text):
        unit = m[3] or ""
        key = "max_eta" if unit.startswith(("min", "h")) else "max_total"
        value = int(m[2]) * (60 if unit.startswith("h") else 1)
        value -= int(m[1] in {"under", "below", "less than"})
        merge(limits, {key: value})
    for label, diet in (("jain", "jain"), ("eggetarian", "eggetarian"), ("veg(?:etarian)?", "veg")):
        if re.search(rf"(?<!non )\b{label}\b", text):
            merge(limits, {"requested_diet": diet})
    for phrase in re.findall(r"(?:\bno\b|without|avoid|exclude|allergic to|allergy to|free of)\s+([^.;!?]+)", text):
        found = [a for a in ALLERGENS.union(ALIASES) if re.search(rf"\b{a}\b", phrase)]
        if found:
            merge(limits, {"extra_allergens": found})
        elif re.search(r"(allerg|without|avoid|exclude|\bno\b)", text) and not phrase.startswith(("more than", "thanks", "spicy")):
            raise Clarify("Which supported allergen should I exclude?")
    for label in ALLERGENS.union(ALIASES):
        if re.search(rf"\b{label} (?:free|allergy)\b", text):
            merge(limits, {"extra_allergens": [label]})
    if re.search(r"(?<!tree )\bnuts? free\b", text):
        raise Clarify("Do you need to exclude peanuts, tree nuts or both?")


def budget_command(text):
    """Only user-authored, absolute amounts can replace a current order cap."""
    command = " ".join(text.casefold().split()).rstrip(".!")
    command = re.sub(r"(?<=\d),(?=\d{3}\b)", "", command)
    amount = r"(₹\s*|rs\.?\s*|inr )?([0-9]{1,9})( rupees| rupaye| rs| inr)?"
    match = re.fullmatch(
        r"(?:please |actually,? )?(set|change|update|increase|raise|reduce|decrease|lower) "
        r"(?:(?:my|the) )?(?:current )?(?:(?:order|cart|spending) )?"
        r"(budget(?: limit)?|limit|cap) (?:to |at )?" + amount + r"(?: please)?", command)
    if match:
        verb, target, prefix, value, unit = match.groups()
        return verb, int(value), not (target.startswith("budget") or prefix or unit), False
    hindi = re.fullmatch(
        r"(?:bhai,? )?(?:mera |mere |is )?(?:order ka |cart ka )?(budget|limit) "
        + amount + r" (?:set |change )?(?:kar do|karo)", command)
    if hindi:
        target, prefix, value, unit = hindi.groups()
        return "set", int(value), not (target == "budget" or prefix or unit), True
    if (re.search(r"\b(?:budget|limit|cap)\b", command)
            and not re.search(r"\beta\b", command)
            and (re.search(r"\b(?:set|change|update|increase|raise|reduce|decrease|lower|adjust|double|remove)\b", command)
                 or re.search(r"\b(?:karo|kar do|badhao|ghatao)\b", command))):
        raise Clarify("What rupee amount should I use for this order? Say “Set order budget to ₹1000” "
                      "as a separate request. Saved preferences are in Profile.")
    return None


def correct_cap(limits, text, cart):
    """Explicit corrections can reset a dialogue preference, never a bound cart cap."""
    change = re.fullmatch(r"(?:actually,? )?(?:set|change|update) (?:my |the )?"
                          r"(budget|eta)(?: limit)? to (?:₹|rs\.? ?)?(\d{1,9})(?: (minutes|mins|rupees))?[.!]?",
                          text.strip().lower())
    if not change:
        return None
    budget = change[1] == "budget"
    if (budget and change[3] in {"minutes", "mins"}) or (
            not budget and (change[3] == "rupees" or re.search(r"₹|\brs\b", text, re.I))):
        raise Clarify("Should I change the budget in rupees or the ETA in minutes?")
    key = "max_total" if budget else "max_eta"
    value = int(change[2])
    if cart[key] is not None and value > cart[key]:
        raise Clarify("This cart already has a stricter limit. Keep it or empty the cart before relaxing it.")
    limits[key] = value
    return f"Conversation limit set to ₹{value}." if budget else f"Conversation limit set to {value} minutes."


def constrained(name, args, limits):
    args = dict(args)
    if name == "add_to_cart" and args.get("action") == "remove":
        return args
    if name in {"search_restaurants", "get_menu", "add_to_cart"}:
        fields = dict(args)
        if name == "search_restaurants":
            if args.get("budget") is not None:
                merge(limits, {"max_total": args["budget"]})
            fields["extra_allergens"] = args.get("allergens", [])
            if args.get("diet"):
                merge(limits, {"requested_diet": args["diet"]})
        merge(limits, fields)
        args.update(limits)
        if name == "search_restaurants":
            args["allergens"] = args.pop("extra_allergens", [])
            args["limit"] = min(args.get("limit", 5), 8)
    return args
