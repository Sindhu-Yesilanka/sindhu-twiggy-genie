"""Dataset-backed catalogue for the Twiggy Genie simulator.

No LLM is needed to validate catalogue constraints. Original JSON is read-only.
"""
from dataclasses import dataclass
from collections.abc import Iterable, Mapping
from math import isfinite, asin, ceil, cos, radians, sin, sqrt
from pathlib import Path
import json
import re
import zipfile

ALLERGENS = frozenset({"dairy", "gluten", "soy", "peanut", "tree_nut", "egg", "shellfish"})
ALIASES = {
    "peanuts": "peanut", "groundnut": "peanut", "groundnuts": "peanut",
    "tree nuts": "tree_nut", "tree nut": "tree_nut", "tree_nuts": "tree_nut",
    "eggs": "egg", "soybean": "soy", "soybeans": "soy", "soya": "soy",
    "milk": "dairy", "prawns": "shellfish", "shrimp": "shellfish",
    "prawn": "shellfish", "crab": "shellfish",
}
DIETS = {"veg", "jain", "eggetarian", "nonveg"}
SAFE_RESTAURANT_FIELDS = ("id", "name", "city", "cuisine", "lat", "lng", "rating", "open_hours", "is_open", "price_band")
SAFE_DISH_FIELDS = ("id", "restaurant_id", "name", "veg_type", "jain_friendly", "spice_level", "allergens", "price", "prep_minutes", "rating")

def _number(value, name, minimum, maximum=None, *, integer=False):
    if type(value) is not int and (integer or type(value) is not float or not isfinite(value)):
        raise ValueError(f"Invalid {name}")
    if value < minimum or (maximum is not None and value > maximum):
        raise ValueError(f"Invalid {name}")


def _coordinates(location):
    if not isinstance(location, (list, tuple)) or len(location) != 2:
        raise ValueError("Expected latitude and longitude")
    lat, lng = location
    _number(lat, "latitude", -90, 90)
    _number(lng, "longitude", -180, 180)
    return lat, lng


def delivery_pin(address):
    """Optional explicit WGS84 pin on a single-line delivery address. Never geocode text."""
    if not address or "[geo:" not in address.lower():
        return None
    pair = re.fullmatch(r"(.+?) \[geo:(-?\d+(?:\.\d+)?),(-?\d+(?:\.\d+)?)\]", address)
    if not pair or "[geo:" in pair[1].lower() or not pair[1].strip():
        raise ValueError("Invalid delivery pin")
    return _coordinates((float(pair[2]), float(pair[3])))


def _lookup(records, key, entity):
    if not isinstance(key, str) or key not in records:
        raise ValueError(f"Unknown {entity} ID")
    return records[key]


def normalize_allergens(values):
    if isinstance(values, (str, bytes, Mapping)) or not isinstance(values, Iterable):
        raise ValueError("Expected a collection of allergens")
    if isinstance(values, frozenset) and values <= ALLERGENS:
        return values
    result = set()
    for value in values:
        if not isinstance(value, str):
            raise ValueError("Expected allergen text")
        key = value.strip().lower().replace("-", " ")
        canonical = ALIASES.get(key, key)
        if canonical not in ALLERGENS:
            raise ValueError(f"Unknown allergen category: {value!r}; clarification required")
        result.add(canonical)
    return frozenset(result)

def normalize_diet(value):
    if not isinstance(value, str):
        raise ValueError("Expected diet text")
    value = value.strip().lower()
    if value not in DIETS:
        raise ValueError("Unknown diet")
    return value

def normalize_query(value):
    if not isinstance(value, str):
        raise ValueError("Expected search text")
    normalized = " ".join(re.findall(r"[a-z0-9]+", value.lower()))
    if value and not normalized:
        raise ValueError("No searchable text")
    return normalized

def requires_extra_confirmation(total):
    """Catalogue item-total flag only. Checkout must enforce approval on the final total."""
    _number(total, "total", 0, integer=True)
    return total > 2000


def distance_km(lat1, lng1, lat2, lng2):
    a = sin(radians(lat2-lat1)/2)**2 + cos(radians(lat1))*cos(radians(lat2))*sin(radians(lng2-lng1)/2)**2
    return 6371 * 2 * asin(sqrt(max(0, min(1, a))))

@dataclass(frozen=True)
class Profile:
    city: str
    diet: str
    allergens: Iterable[str] = ()
    budget: int = 500
    location: tuple[float, float] | None = None

    def __post_init__(self):
        if not isinstance(self.city, str) or not self.city.strip():
            raise ValueError("Expected city text")
        _number(self.budget, "budget", 0, integer=True)
        if self.location is not None:
            object.__setattr__(self, "location", _coordinates(self.location))
        object.__setattr__(self, "diet", normalize_diet(self.diet))
        object.__setattr__(self, "allergens", normalize_allergens(self.allergens))


class Catalog:
    def __init__(self, restaurants, dishes):
        if not restaurants or not dishes:
            raise ValueError("Catalogue requires restaurants and dishes")
        self._restaurants = {r["id"]: {k:r[k] for k in SAFE_RESTAURANT_FIELDS} for r in restaurants}
        self._dishes = {d["id"]: {k:d[k] for k in SAFE_DISH_FIELDS} for d in dishes}
        if len(self._restaurants) != len(restaurants) or len(self._dishes) != len(dishes):
            raise ValueError("Duplicate dataset IDs")
        if any(d["restaurant_id"] not in self._restaurants for d in dishes):
            raise ValueError("Orphan dish")
        self.cities = {r["city"] for r in restaurants}
        self.city_aliases = {"bangalore": "bengaluru", "bombay": "mumbai",
                             "new delhi": "delhi", "madras": "chennai"}
        self.cuisines = frozenset(r["cuisine"] for r in restaurants)
        self.dish_names = frozenset(normalize_query(d["name"]) for d in dishes)
        for r in restaurants:
            if type(r["is_open"]) is not bool:
                raise ValueError("Invalid availability")
            _coordinates((r["lat"], r["lng"]))
            _number(r["rating"], "restaurant rating", 0, 5)
        self.city_centroids = {
            city: tuple(sum(r[k] for r in restaurants if r["city"] == city) / sum(r["city"] == city for r in restaurants) for k in ("lat", "lng"))
            for city in self.cities
        }
        for d in dishes:
            if type(d["jain_friendly"]) is not bool or not isinstance(d["allergens"], list):
                raise ValueError("Invalid dietary fields")
            if d["veg_type"] not in {"veg", "egg", "nonveg"} or (d["jain_friendly"] and d["veg_type"] != "veg"):
                raise ValueError(f"Invalid dietary classification: {d['id']}")
            normalize_allergens(d["allergens"])
            _number(d["spice_level"], "spice", 0, 5, integer=True)
            _number(d["price"], "price", 1, integer=True)
            _number(d["prep_minutes"], "prep time", 1, integer=True)
            _number(d["rating"], "dish rating", 0, 5)

    @classmethod
    def from_zip(cls, path: str | Path):
        with zipfile.ZipFile(path) as archive:
            def load(filename):
                matches = [p for p in archive.namelist() if p.rsplit("/", 1)[-1] == filename]
                if len(matches) != 1:
                    raise ValueError(f"Expected exactly one {filename}")
                return json.loads(archive.read(matches[0]))
            return cls(load("restaurants.json"), load("dishes.json"))

    def city(self, value):
        if not isinstance(value, str):
            raise ValueError("Expected city text")
        key = value.strip().casefold()
        key = self.city_aliases.get(key, key)
        match = next((c for c in self.cities if c.casefold() == key), None)
        if not match:
            raise ValueError("Unsupported city")
        return match

    def restaurant(self, restaurant_id):
        return dict(_lookup(self._restaurants, restaurant_id, "restaurant"))

    def check_address(self, city, address):
        point = delivery_pin(address)
        if point:
            # Reject obvious city mix-ups. This is not a street or service-area lookup.
            closest = min(self.city_centroids, key=lambda c: distance_km(*point, *self.city_centroids[c]))
            if closest != city:
                raise ValueError("Check delivery city")

    def dish(self, dish_id):
        d = _lookup(self._dishes, dish_id, "dish")
        return {**d, "allergens": list(d["allergens"])}

    def menu(self, restaurant_id):
        """Public browsing includes closed restaurants and all dietary categories."""
        self.restaurant(restaurant_id)
        return [self.dish(d["id"]) for d in self._dishes.values()
                if d["restaurant_id"] == restaurant_id]

    def search_restaurants(self, profile, *, limit=20, **filters):
        """Keep each restaurant's highest-ranked match before limiting results."""
        _number(limit, "restaurant limit", 1, integer=True)
        best = {}
        for match in self.search(profile, limit=len(self._dishes), **filters):
            best.setdefault(match["restaurant"]["id"], match)
            if len(best) == limit:
                break
        return list(best.values())

    def line_total(self, dish_id, quantity):
        _number(quantity, "quantity", 1, integer=True)
        return _lookup(self._dishes, dish_id, "dish")["price"] * quantity

    def eta_minutes(self, profile, dish_id, speed_kmh=24):
        _number(speed_kmh, "speed", 0)
        if speed_kmh == 0:
            raise ValueError("Delivery speed must be positive")
        d = _lookup(self._dishes, dish_id, "dish")
        r = self._restaurants[d["restaurant_id"]]
        city = self.city(profile.city)
        if r["city"] != city:
            raise ValueError("Restaurant outside delivery city")
        lat, lng = profile.location if profile.location is not None else self.city_centroids[city]
        return d["prep_minutes"] + ceil(distance_km(lat, lng, r["lat"], r["lng"]) * 60 / speed_kmh)

    def violations(self, profile, dish_id, extra_allergens=(), requested_diet=None):
        d = _lookup(self._dishes, dish_id, "dish")
        r = self._restaurants[d["restaurant_id"]]
        reasons = []
        if r["city"] != self.city(profile.city):
            reasons.append("outside_city")
        if not r["is_open"]:
            reasons.append("restaurant_closed")
        diets = [normalize_diet(profile.diet)]
        if requested_diet is not None:
            diets.append(normalize_diet(requested_diet))
        for diet in diets:
            if (diet == "veg" and d["veg_type"] != "veg") or (diet == "jain" and (d["veg_type"] != "veg" or not d["jain_friendly"])) or (diet == "eggetarian" and d["veg_type"] == "nonveg"):
                reasons.append("diet_violation")
        blocked = profile.allergens | normalize_allergens(extra_allergens)
        overlap = blocked & normalize_allergens(d["allergens"])
        if overlap:
            reasons.extend(f"allergen:{a}" for a in sorted(overlap))
        return list(dict.fromkeys(reasons))

    def search(
        self, profile, *, dish_query="", restaurant_query="", cuisine=None,
        max_total=None, quantity=1, max_eta=None, min_spice=None, max_spice=None, min_rating=None,
        extra_allergens=(), requested_diet=None, dish_category=None, limit=20,
    ):
        """Matches all filters against the same real dish; never silently relaxes constraints.

        requested_diet further restricts profile permissions. dish_category requires an exact veg_type.
        This is an item-only simulator price, before any future explicit fees.
        Default budget is a preference, not an implicit authorization to spend.
        """
        if type(quantity) is not int or quantity < 1 or type(limit) is not int or limit < 1:
            raise ValueError("Positive integer quantity and limit required")
        if max_total is not None:
            _number(max_total, "max total", 0, integer=True)
        if max_eta is not None:
            _number(max_eta, "max ETA", 0, integer=True)
        if min_spice is not None:
            _number(min_spice, "min spice", 0, 5, integer=True)
        if max_spice is not None:
            _number(max_spice, "max spice", 0, 5, integer=True)
        if min_rating is not None:
            _number(min_rating, "min rating", 0, 5)
        if dish_category not in (None, "veg", "egg", "nonveg"):
            raise ValueError("Unknown dish category")
        cuisine_query = normalize_query(cuisine) if cuisine is not None else ""
        extra_allergens = normalize_allergens(extra_allergens)
        if requested_diet is not None:
            normalize_diet(requested_diet)
        city = self.city(profile.city)
        dq, rq = normalize_query(dish_query), normalize_query(restaurant_query)
        matches = []
        for d in self._dishes.values():
            r = self._restaurants[d["restaurant_id"]]
            if r["city"] != city or not r["is_open"]:
                continue
            if dish_category is not None and d["veg_type"] != dish_category:
                continue
            if dq and dq not in normalize_query(d["name"]):
                continue
            if rq and rq not in normalize_query(r["name"]):
                continue
            if cuisine_query and cuisine_query != normalize_query(r["cuisine"]):
                continue
            if self.violations(profile, d["id"], extra_allergens, requested_diet):
                continue
            total = self.line_total(d["id"], quantity)
            if max_total is not None and total > max_total:
                continue
            if min_spice is not None and d["spice_level"] < min_spice:
                continue
            if max_spice is not None and d["spice_level"] > max_spice:
                continue
            if min_rating is not None and r["rating"] < min_rating:
                continue
            eta = self.eta_minutes(profile, d["id"])
            if max_eta is not None and eta > max_eta:
                continue
            matches.append({
                "dish": self.dish(d["id"]),
                "restaurant": self.restaurant(r["id"]),
                "quantity": quantity,
                "total": total,
                "eta_minutes": eta,
                "above_default_budget": total > profile.budget,
                "requires_extra_confirmation": requires_extra_confirmation(total),
            })
        return sorted(matches, key=lambda m: (m["above_default_budget"], -m["dish"]["rating"], m["eta_minutes"], m["total"], m["dish"]["id"]))[:limit]
