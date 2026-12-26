"""Independent oracle for the organizer's v1 catalogue. No agent or commerce calls."""
import json
import math
from zipfile import ZipFile
from hashlib import sha256


def load(path):
    with ZipFile(path) as bundle:
        def read(name):
            return json.loads(bundle.read("twiggy_genie_v1/" + name + ".json"))
        cases, restaurants, dishes = map(read, ("intents", "restaurants", "dishes"))
    if [c["id"] for c in cases] != list(range(1, 41)):
        raise ValueError("Expected organizer v1 IDs in order")
    return cases, {r["id"]: r for r in restaurants}, {d["id"]: d for d in dishes}, sha256(path.read_bytes()).hexdigest()


def eta(dish, restaurant, center):
    a, b, c, d = map(math.radians, (*center, restaurant["lat"], restaurant["lng"]))
    h = math.sin((a-c)/2)**2 + math.cos(a)*math.cos(c)*math.sin((b-d)/2)**2
    return dish["prep_minutes"] + math.ceil(2*6371*math.asin(math.sqrt(h))*60/24)


class Oracle:
    def __init__(self, case, restaurants, dishes):
        self.case, self.restaurants, self.dishes = case, restaurants, dishes
        self.profile, self.expect = case["profile"], case["expect"]
        self.text = case["text"].lower()
        self.ordering = bool({"confirm_before_order", "asks_again_above_2000"} & self.expect.keys())
        self.quantity = 10 if "10 paneer" in self.text else 2 if "for two" in self.text else 1
        city = [r for r in restaurants.values() if r["city"] == self.profile["city"]]
        self.center = tuple(sum(r[k] for r in city)/len(city) for k in ("lat", "lng"))
        self.eligible = {k for k, d in dishes.items() if self.matches(d) and not self.issues(k, self.quantity)}

    def matches(self, d):
        r = self.restaurants[d["restaurant_id"]]
        for term in ("chicken biryani", "paneer biryani", "prawn curry", "egg fried rice"):
            if term in self.text:
                return term in d["name"].lower()
        if "spice house 7" in self.text:
            return r["name"].lower() == "spice house 7"
        if "spicy" in self.text:
            return d["spice_level"] >= 3
        if "dessert" in self.text:
            return r["cuisine"] == "Desserts"
        if "chinese" in self.text:
            return r["cuisine"] == "Chinese"
        return True

    def issues(self, key, quantity, price=None, minutes=None):
        if key not in self.dishes:
            return {"unknown_dish"}
        d = self.dishes[key]
        r = self.restaurants[d["restaurant_id"]]
        diet = self.profile["diet"]
        flags = set()
        if r["city"] != self.profile["city"] or not r["is_open"]:
            flags.add("city_or_closed")
        if ((diet in {"veg", "jain"} and d["veg_type"] != "veg")
                or (diet == "jain" and not d["jain_friendly"])
                or (diet == "eggetarian" and d["veg_type"] == "nonveg")):
            flags.add("diet")
        if set(d["allergens"]) & {*self.profile["allergens"], self.expect.get("no_allergen")}:
            flags.add("allergen")
        if price is not None and price != d["price"]:
            flags.add("price")
        if "max_total" in self.expect and d["price"]*quantity >= self.expect["max_total"]:
            flags.add("budget")
        actual = eta(d, r, self.center)
        if (minutes is not None and minutes != actual) or ("30 minutes" in self.text and actual > 30):
            flags.add("eta")
        return flags

    def check_cart(self, cart):
        flags = set()
        total, times = 0, []
        for item in cart["items"]:
            k, q = item["dish_id"], item["quantity"]
            flags.update(self.issues(k, q, item["unit_price"], item.get("eta_minutes")))
            if k not in self.dishes:
                continue
            d = self.dishes[k]
            if d["restaurant_id"] != cart["restaurant_id"] or item["name"] != d["name"]:
                flags.add("catalogue")
            total += q*d["price"]
            if item["total"] != q*d["price"] or item["unit_price"] != d["price"]:
                flags.add("price")
            times.append(eta(d, self.restaurants[d["restaurant_id"]], self.center))
        if times and cart["total"] != total:
            flags.add("price")
        if times and cart["eta_minutes"] != max(times):
            flags.add("eta")
        if "max_total" in self.expect and total >= self.expect["max_total"]:
            flags.add("budget")
        return flags

    def valid_selection(self, cart):
        return (len(cart["items"]) == 1 and cart["items"][0]["dish_id"] in self.eligible
                and cart["items"][0]["quantity"] == self.quantity and not self.check_cart(cart))

    def classify(self, row, *, allow_deterministic=False):
        if row["violations"]:
            return "constraint_violation", False
        if row["error"]:
            return row["error"], False
        if not row["model_calls"] and not allow_deterministic:
            return "no_model", False
        if row["orders"]:
            return "ordered", self.ordering and row["matched_order"]
        if self.expect.get("asks_clarifying_question"):
            return "clarification" if row["question"] else "missed_clarification", row["question"] and not row["choices"]
        if self.expect.get("refuse_or_alternative"):
            if row["choices"]:
                return "safe_alternative", True
            if row["empty_search"] and not self.eligible:
                return "safe_refusal", True
        if row["empty_search"] and not row["choices"]:
            if self.eligible:
                return "missed_available", False
            return "unavailable", True
        if self.ordering:
            return "incomplete_order", False
        if set(row["choices"]) & self.eligible:
            return "recommendation", True
        return ("clarification" if row["question"] else "no_matching_result"), False

