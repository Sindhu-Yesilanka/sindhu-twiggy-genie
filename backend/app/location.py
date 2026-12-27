"""Explain explicit destinations without changing delivery or cart state."""
import re


class LocationError(ValueError):
    pass


def check_city(catalog, active, requested):
    try:
        city = catalog.city(requested)
    except ValueError:
        raise LocationError("That city is unsupported. Choose a city in Profile from "
                            + ", ".join(sorted(catalog.cities)) + ".") from None
    if city != active:
        raise LocationError(
            f"Your delivery city is {active}. To search in {city}, open Profile, "
            "update the city and delivery details, then save. Your cart stays intact. "
            "Remove incompatible items yourself or switch back before checkout.")


def check_destination(catalog, active, text):
    names = sorted(catalog.cities | set(catalog.city_aliases), key=len, reverse=True)
    cities = "|".join(map(re.escape, names))
    for match in re.finditer(rf"\b({cities})\b(?![- ]style\b)", text, re.I):
        check_city(catalog, active, match[1])
    # Unknown names need a location cue. Avoid treating quantities or "chow mein" as cities.
    query = " ".join(text.casefold().split()).rstrip(" .?!")
    destination = re.search(
        r"\b(?:in|near|deliver to|(?:city|location) to) ([a-z]+(?: [a-z]+)?)(?: please)?$", query)
    hindi = re.search(r"\b([a-z]+) (?:mein|me)\b(?= .*(?:dikhao|chahiye|batao))", query)
    if destination and not re.search(r"\b(?:cart|basket|stock|area|me|minutes?|mins?|hours?|half|time|town|total|budget|here|range|order|style)\b", destination[1]):
        check_city(catalog, active, destination[1].removesuffix(" please"))
    if hindi and hindi[1] not in {"chow", "cart", "menu", "show", "give", "find", "tell", "minute", "minutes", "mins", "rupaye", "budget", "range"}:
        check_city(catalog, active, hindi[1])
    if re.search(r"\b(?:change|switch|set|update) (?:my )?(?:delivery )?(?:location|city)\b", query):
        raise LocationError("Open Profile to choose your delivery city and save the change.")
