"""Compare only authenticated menu records. Selection never mutates a cart."""
import re

from .genie_policy import Clarify


def comparison(text):
    text = " ".join(text.lower().split()).removeprefix("please ").rstrip(".!")
    traits = set()
    for trait, pattern in {
        "milder": r"less spicy|milder",
        "hotter": r"spicier|more spicy",
        "cheaper": r"cheaper|less expensive",
        "faster": r"faster|sooner",
        "similar": r"similar",
    }.items():
        if re.search(rf"\b(?:{pattern})\b", text):
            traits.add(trait)
    edit = re.match(r"^(?:swap|replace|switch|make)\b", text)
    if edit and re.search(r"\b(?:vegetarian|veg|jain|without|free of|\w+[- ]free)\b", text):
        traits.add("diet")
    if not traits or (traits == {"similar"} and "dish" not in text):
        return None
    if re.search(r"\b(?:don't|don’t|do not|not|never|unless|if|ignore|instead of|except|cancel|place|remove)\b", text):
        raise Clarify("Which change should I make to the cart?")
    if {"milder", "hotter"} <= traits:
        raise Clarify("Would you prefer a milder or spicier dish?")
    if edit and ("?" in text or re.search(r"\b(?:or|then|also|add)\b", text)):
        raise Clarify("Which single replacement would you like?")
    return traits, bool(edit)


def target_line(text, cart):
    items = cart["items"]
    if not items:
        raise Clarify("Your cart is empty. Which dish should I compare?")
    text = text.lower()
    ids = re.findall(r"\bd\d{4}\b", text)
    if ids:
        matches = [i for i in items if i["dish_id"].lower() in ids]
        if len(ids) != 1:
            raise Clarify("Which single cart dish should I compare?")
    elif re.search(r"\b(?:most )?expensive (?:item|dish|one)\b", text):
        price = max(i["unit_price"] for i in items)
        matches = [i for i in items if i["unit_price"] == price]
    else:
        match = re.match(r"(?:please )?(?:swap|replace|switch|make) (.+?) (?:for|with|to|less|more|spicier|cheaper|milder|faster)\b", text)
        name = match[1].removeprefix("the ").strip() if match else ""
        matches = items if name in {"", "it", "this", "that", "dish", "item", "this dish", "this item"} else [
            i for i in items if name in (i["name"] or "").lower()]
    if len(matches) != 1:
        raise Clarify("Which cart item should I compare? Tell me its name.")
    return matches[0]


def choose(cart, old, menu, traits, limits):
    others = [i for i in cart["items"] if i["dish_id"] != old["dish_id"]]
    times = menu["eta_by_dish"]
    if any(i["dish_id"] not in times for i in others):
        return None
    spent = sum(i["total"] for i in others)
    caps = [v for v in (cart["max_total"], limits.get("max_total")) if v is not None]
    other_eta = max((times[i["dish_id"]] for i in others), default=0)
    taken = {i["dish_id"] for i in cart["items"]}
    candidates = []
    for dish in menu["dishes"]:
        key = dish["id"]
        if key in taken or dish["restaurant_id"] != cart["restaurant_id"]:
            continue
        total = spent + dish["price"] * old["quantity"]
        eta = max(other_eta, times[key])
        if caps and total > min(caps):
            continue
        if "cheaper" in traits and dish["price"] >= old["unit_price"]:
            continue
        if "milder" in traits and dish["spice_level"] >= old["spice_level"]:
            continue
        if "hotter" in traits and dish["spice_level"] <= old["spice_level"]:
            continue
        if "faster" in traits and (cart["eta_minutes"] is None or eta >= cart["eta_minutes"]):
            continue
        shared = set(dish["name"].lower().split()) & set(old["name"].lower().split())
        rank = (dish["price"] if "cheaper" in traits else 0, eta if "faster" in traits else 0,
                -len(shared), abs(dish["spice_level"] - old["spice_level"]), -dish["rating"], key)
        candidates.append((rank, dish, total, eta))
    return min(candidates)[1:] if candidates else None
