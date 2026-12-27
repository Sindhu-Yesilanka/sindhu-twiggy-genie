"""Bounded model planning with application-only approval and grounded responses."""
import json
from copy import deepcopy
import re
from datetime import datetime, timezone
from time import perf_counter
from uuid import uuid4

from jsonschema import Draft202012Validator

from . import hinglish
from .commerce import CartError
from .location import LocationError, check_destination
from .genie_model import QUESTIONS
from .genie_policy import (
    Clarify, alternate_search, budget_command, constrained, correct_cap, explicit_action, extract, merge,
    protect, search_args, simple_search,
)
from .substitutions import choose, comparison, target_line

NAMES = {"search_restaurants", "get_menu", "add_to_cart", "view_cart", "preview_order",
         "place_order", "track_order", "cancel_order"}
YES = {"yes", "confirm", "yes please", "yes confirm", "approve", "yes place it"}
EDIT_VERBS = {"add": "add|order|get|want|take|buy|put|choose|include",
              "remove": "remove|delete|drop|clear", "replace": "replace|swap|instead|switch",
              "set": "make|change|set|increase|reduce|decrease|update|double"}
EDIT = re.compile(r"\b(?:" + "|".join(EDIT_VERBS.values()) + r")\b", re.I)
NEGATED = re.compile(r"\b(?:never|don't|don’t|do not|not|avoid adding|without adding)\b", re.I)
LABELS = {
    "search_restaurants": "Searching restaurants", "get_menu": "Checking the menu",
    "view_cart": "Checking your cart", "preview_order": "Preparing your order preview",
    "place_order": "Submitting your approval", "track_order": "Checking order status",
    "cancel_order": "Cancelling your order",
}


def cart_problem(reasons):
    if any(code.startswith("allergen:") for code in reasons):
        return "That dish conflicts with an excluded allergen. Choose another dish."
    explanations = {
        "diet_violation": "This dish conflicts with your diet. Choose an eligible dish.",
        "eta_exceeded": "This cart exceeds the delivery time limit. Choose a faster dish.",
        "mixed_restaurants": "Choose from the same restaurant or remove the current items first.",
        "outside_city": "Check your delivery city in Profile or remove the incompatible items.",
        "restaurant_closed": "That restaurant is closed. Choose an open restaurant.",
        "stale_version": "Your cart changed. Review it before trying again.",
        "invalid_quantity": "Choose a valid whole-number quantity.",
        "target_already_in_cart": "That dish is already in your cart. Change its quantity instead.",
    }
    return next((explanations[r] for r in reasons if r in explanations),
                "I couldn't change the cart. Check the current items and choose again.")


def model_cart(cart):
    return {key: cart[key] for key in ("items", "restaurant_id", "total", "eta_minutes", "blocked")}


def summary(cart):
    lines = ", ".join(f"{i['quantity']} × {i['name']}" for i in cart["items"])
    if not lines:
        return "Your cart is empty."
    if cart["blocked"]:
        return "This cart is blocked. Please resolve the listed conflicts."
    basis = "Delivery pin" if cart.get("eta_source") == "delivery_pin" else "City"
    return f"{lines}. Total ₹{cart['total']}. {basis} estimate: {cart['eta_minutes']} minutes."


class Agent:
    def __init__(self, turn, client, settings, model_factory, emit, metrics, catalog=None, *, set_budget=None):
        self.turn = turn
        self.client = client
        self.settings = settings
        self.model_factory = model_factory
        self.emit = emit
        self.metrics = metrics
        self.catalog = catalog
        self.set_budget = set_budget
        self.hindi = False
        self.state = turn.context
        self.limits = self.state.setdefault("limits", {})

    def results(self, data, args):
        # Enrich only the browser event. Keep the MCP output schema intact.
        filters = {k: args[k] for k in ("min_spice", "max_spice", "min_rating", "cuisine",
                                        "dish_category") if args.get(k) is not None}
        event = dict(data, filters={**self.limits, **filters})
        if self.catalog and "restaurant_id" in data:
            event["restaurant"] = self.catalog.restaurant(data["restaurant_id"])
        self.emit("results", event)

    def say(self, text):
        for line in text.splitlines(keepends=True):
            self.emit("text", {"delta": line})

    async def tool(self, name, args, *, announce_cart=True):
        if self.metrics["tool_calls"] >= 12:
            raise Clarify("I reached the tool limit. Which step should I continue with?")
        self.metrics["tool_calls"] += 1
        label = LABELS.get(name, "Updating your cart")
        self.emit("tool_start", {"name": name, "label": label})
        start = perf_counter()
        ok = False
        write = name in {"place_order", "add_to_cart", "cancel_order"}
        if write:
            self.state["unresolved_write"] = name
            if name == "cancel_order" and args.get("order_id"):
                self.state["recover_order"] = {"order_id": args["order_id"]}
            if name == "place_order" and self.state.get("cart", {}).get("version"):
                self.state["recover_order"] = {"cart_version": self.state["cart"]["version"]}
        try:
            result = await self.client.call_tool(name, args)
            data = result.structuredContent
            ok = not result.isError and isinstance(data, dict)
            if write and (ok or (result.isError and isinstance(data, dict)
                                 and data.get("error") not in {None, "unavailable"})):
                self.state.pop("unresolved_write", None)
                self.state.pop("recover_order", None)
        finally:
            self.emit("tool_end", {"name": name, "ok": ok, "latency_ms": round((perf_counter()-start)*1000)})
        if not ok:
            code = (data or {}).get("error", "tool_error")
            if name == "search_restaurants" and (data or {}).get("conflicts") == ["outside_city"]:
                raise Clarify(data["message"])
            self.emit("conflict", {"code": code, "conflicts": (data or {}).get("conflicts", [])})
            if self.state.get("unresolved_write"):
                raise Clarify("I couldn't verify the change. Check your cart and orders before retrying.")
            if name == "track_order" and "cart_version" in args:
                raise Clarify("I couldn't verify an order for that preview. Check order history before retrying.")
            if {"stale_version", "item_not_found"}.intersection((data or {}).get("conflicts", [])):
                await self.tool("view_cart", {})
                raise Clarify("Your cart changed. Which item would you like to edit now?")
            if name == "place_order":
                raise Clarify("That approval is no longer valid. Please request a fresh preview.")
            if name == "add_to_cart" and code == "cart_conflict":
                reasons = data["conflicts"]
                if "budget_exceeded" in reasons:
                    prefix = "Budget se zyada hai. " if self.hindi else "Over budget. "
                    raise Clarify(prefix + data["message"] + " Your cart is unchanged.")
                raise Clarify(cart_problem(reasons))
            raise Clarify("I couldn't complete that request. Which item or restriction should we review?")
        if name in {"view_cart", "add_to_cart"}:
            self.state["cart"] = data
            if announce_cart:
                self.emit("cart", data)
        if "order_id" in data:
            self.state["order_id"] = data["order_id"]
            self.emit("order", data)
        return data

    async def check(self, cart):
        limits = self.limits
        if not cart["items"]:
            raise Clarify("Your cart is empty. Which dish would you like?")
        if (cart["blocked"] or cart["total"] > limits.get("max_total", cart["total"])
                or cart["eta_minutes"] > limits.get("max_eta", cart["eta_minutes"])):
            raise Clarify("This cart doesn't meet your requirements. Which item should we change?")
        if limits.get("extra_allergens") or limits.get("requested_diet"):
            menu = await self.tool("get_menu", dict(limits, restaurant_id=cart["restaurant_id"]))
            if not {i["dish_id"] for i in cart["items"]} <= {d["id"] for d in menu["dishes"]}:
                raise Clarify("Which item should we remove to meet your dietary restrictions?")

    async def preview(self):
        cart = await self.tool("view_cart", {})
        await self.check(cart)
        data = await self.tool("preview_order", {})
        if data["cart"]["version"] != cart["version"]:
            raise Clarify("Your cart changed. Please request a fresh preview.")
        await self.challenge(data)

    async def challenge(self, data):
        cart = data["cart"]
        await self.check(cart)
        self.state["cart"] = cart
        self.emit("cart", cart)
        reply = str(uuid4())
        self.turn.pending = dict(id=data["confirmation_id"], reply=reply, stage=data["stage"],
                                 expires=data["expires_at"], version=cart["version"], limits=deepcopy(self.limits))
        self.emit("preview", {"cart": cart, "reply_to": reply, "stage": data["stage"],
                              "expires_at": data["expires_at"]})
        self.say(summary(cart) + "\n")
        self.say("This exceeds ₹2,000. Do you approve this amount a second time?"
                 if data["stage"] == "EXTRA_APPROVAL_REQUIRED" else "Do you confirm this simulated order?")

    async def approve(self, pending, message, hindi=False):
        if (not pending or pending.get("limits") != self.limits or str(message.reply_to) != pending["reply"]
                or datetime.now(timezone.utc) >= datetime.fromisoformat(pending["expires"])):
            raise Clarify("Please request a fresh preview before confirming.")
        cart = await self.tool("view_cart", {})
        if cart["version"] != pending["version"]:
            raise Clarify("Your cart changed. Please request a fresh preview.")
        await self.check(cart)
        data = await self.tool("place_order", {
            "confirmation_id": pending["id"],
            "approve_high_value": pending["stage"] == "EXTRA_APPROVAL_REQUIRED",
        })
        if data.get("stage") == "EXTRA_APPROVAL_REQUIRED":
            return await self.challenge(data)
        self.say(f"Simulated order ₹{data['total']} ka place ho gaya." if hindi else
                 f"Simulated order {data['order_id']} placed for ₹{data['total']}.")
        self.state.pop("choices", None)
        await self.tool("view_cart", {})

    def authorize(self, name, args, text):
        if name in {"add_to_cart", "cancel_order"} and NEGATED.search(text):
            raise Clarify("Which change should I make?")
        if name == "cancel_order" and not re.match(r"^(?:please )?cancel\b", text, re.I):
            raise Clarify("Which order do you want to cancel?")
        if name in {"track_order", "cancel_order"}:
            if not args.get("order_id") or "cart_version" in args:
                raise Clarify("Which order do you mean?")
            if args["order_id"] != self.state.get("order_id") and args["order_id"] not in text:
                raise Clarify("Which order do you mean?")
        if name != "add_to_cart":
            return
        action = args.get("action", "add")
        if action not in EDIT_VERBS or not re.search(rf"\b({EDIT_VERBS[action]})\b", text, re.I):
            raise Clarify("Which cart change would you like?")
        items = self.state.get("cart", {}).get("items", [])
        choices = self.state.get("choices", [])
        key = args["dish_id"]
        known = {i["dish_id"] for i in items} | {i["id"] for i in choices}
        explicit = set(re.findall(r"\bD\d{4}\b", text.upper()))
        if (explicit and key not in explicit and action != "replace") or (key not in known and key not in explicit):
            raise Clarify("Which dish would you like?")
        if action == "replace":
            old = args.get("replace_dish_id")
            if old not in {i["dish_id"] for i in items} or (explicit - {old} and explicit - {old} != {key}):
                raise Clarify("Which dish should replace the current item?")
        elif len(explicit) > 1:
            raise Clarify("Which dish should I change first?")
        if action in {"remove", "set", "replace"} and len(items) > 1:
            target = args.get("replace_dish_id", key)
            matches = [i["dish_id"] for i in items if i["dish_id"] in explicit or
                       (i["name"] and i["name"].casefold() in text.casefold())]
            if matches != [target]:
                raise Clarify("Which item should I change?")
        if action in {"add", "replace"} and len(choices) > 1 and key not in text.upper():
            matches = [i for i in choices if i["name"].lower() in text.lower()]
            if len(matches) != 1 or matches[0]["id"] != key:
                raise Clarify("Which dish should I add? Choose a result or tell me its name.")
        args["expected_version"] = self.state["cart"]["version"]

    async def refresh_edit(self, text):
        before = {i["dish_id"] for i in self.state.get("cart", {}).get("items", [])}
        cart = await self.tool("view_cart", {}, announce_cart=False)
        after = {i["dish_id"] for i in cart["items"]}
        if before and before != after and re.search(r"\b(it|that|this|quantity)\b", text, re.I):
            self.emit("cart", cart)
            raise Clarify("Your cart changed. Which dish should I edit?" if after else
                          "Your cart is now empty. Which dish would you like to add?")

    async def substitute(self, text, traits, edit):
        cart = self.state["cart"]
        self.emit("cart", cart)
        if cart["total"] is None:
            raise Clarify("Which unavailable item should I remove first?")
        old = target_line(text, cart)
        menu = await self.tool("get_menu", dict(self.limits, restaurant_id=cart["restaurant_id"]))
        selection = choose(cart, old, menu, traits, self.limits)
        if not selection:
            return self.say("No other dish at this restaurant meets those requirements. Your cart is unchanged.")
        dish, total, eta = selection
        label = (f"{old['name']} → {dish['name']}. "
                 f"Spice {old['spice_level']}/5 → {dish['spice_level']}/5. "
                 f"₹{old['unit_price']} → ₹{dish['price']} each.")
        if not edit:
            return self.say(f"{label} Estimated cart total ₹{total}, {eta} minutes. "
                            "Your cart is unchanged. Ask me to swap for a matching alternative.")
        # The complete proposal is revalidated under the profile lock in CartService.
        result = await self.tool("add_to_cart", dict(
            self.limits, action="replace", replace_dish_id=old["dish_id"], dish_id=dish["id"],
            quantity=old["quantity"], expected_version=cart["version"]))
        self.say(label + "\n" + summary(result))

    async def recover(self):
        await self.tool("view_cart", {})
        lookup = self.state.get("recover_order")
        self.state.pop("unresolved_write")
        self.state.pop("recover_order", None)
        if lookup:
            order = await self.tool("track_order", lookup)
            return self.say(f"Order {order['order_id']} is {order['status']}. I didn't retry the change.")
        self.say("I refreshed your cart without repeating the change. Check your cart and order history.")

    async def change_budget(self, message, command):
        verb, value, bare, hindi = command
        cart = await self.tool("view_cart", {})
        caps = [v for v in (cart["max_total"], self.limits.get("max_total")) if v is not None]
        if bare and (not caps or cart["max_eta"] is not None or "max_eta" in self.limits):
            raise Clarify("Do you mean the order budget in rupees or the delivery time in minutes?")
        if message.cart_version is not None and message.cart_version != cart["version"]:
            raise Clarify("Your cart changed. Check the updated cart before setting a budget.")
        if caps and ((verb in {"increase", "raise"} and value < min(caps)) or
                     (verb in {"lower", "reduce", "decrease"} and value > min(caps))):
            raise Clarify(f"The current limit is ₹{min(caps)}. What budget should I set?")
        if message.constraints.max_total is not None and value > message.constraints.max_total:
            raise Clarify("That exceeds the supplied spending limit. Which budget should I use?")
        if cart["items"]:
            if not self.set_budget:
                raise Clarify("I can't update this cart. Review its limit before changing quantities.")
            try:
                cart = await self.set_budget(cart["version"], value)
            except CartError as exc:
                if "budget_exceeded" in exc.reasons:
                    raise Clarify(f"Your cart totals ₹{exc.proposal.total}, above ₹{value}. "
                                  "Reduce quantities first. The limit is unchanged.") from None
                raise Clarify(cart_problem(exc.reasons)) from None
            self.state["cart"] = cart
            self.emit("cart", cart)
        self.limits["max_total"] = value
        if hindi:
            return self.say(f"Is order ka budget ₹{value} hai. Profile nahi badli.")
        return self.say(f"Order budget set to ₹{value}. Your saved budget is unchanged.")

    async def run(self, message):
        pending, self.turn.pending = self.turn.pending, None
        text = message.message
        protect(text, self.settings.gemini_api_key.get_secret_value() if self.settings.gemini_api_key else "")
        if self.state.get("unresolved_write"):
            return await self.recover()
        if self.catalog and getattr(self.turn, "city", None):
            try:
                check_destination(self.catalog, self.turn.city, text)
            except LocationError as exc:
                return self.say(str(exc))
        command = budget_command(text)
        if command:
            if message.reply_to and (not pending or str(message.reply_to) != pending["reply"]):
                raise Clarify("That preview is no longer active. Please check the current cart.")
            if message.constraints.model_fields_set - {"max_total"}:
                raise Clarify("Please send the order budget separately from other restrictions.")
            return await self.change_budget(message, command)
        hindi = self.hindi = bool(hinglish.MARKER.search(text))
        text, routed = hinglish.route(text, self.state)
        if hindi:
            message = message.model_copy(update={"message": text})
        updated = deepcopy(self.limits)
        extract(updated, message)
        self.limits.update(updated)
        reply = text.casefold().strip(" .!")
        if hindi and reply == "no":
            return self.say("Theek hai, order place nahi kiya.")
        if reply in YES:
            return await self.approve(pending, message, hindi)
        if pending and reply in {"no", "stop", "cancel"}:
            return self.say("Preview dismissed. Request a new preview when ready.")
        if message.reply_to and (not pending or str(message.reply_to) != pending["reply"]):
            raise Clarify("That preview is no longer active. Please review your cart.")
        compare = comparison(text)
        budget = bool(re.search(r"\b(?:my|remaining) budget\b", reply))
        refresh = bool(compare or budget or EDIT.search(text) and not NEGATED.search(text)
                       and not re.search(r"\b(preview|order)\b", reply))
        if refresh:
            await self.refresh_edit(text)
            correction = correct_cap(self.limits, text, self.state["cart"])
            if correction:
                merge(self.limits, message.constraints.model_dump())
                return self.say(correction)
        if budget and self.state["cart"].get("max_total") is None and "max_total" not in self.limits:
            merge(self.limits, {"max_total": self.state["cart"]["default_budget"]})
        similar_extra = compare and not compare[1] and "similar" in compare[0] and "remaining budget" in reply
        if similar_extra or reply == "add another item without exceeding my budget":
            cart = self.state["cart"]
            if not cart["items"]:
                raise Clarify("Which dish would you like to start with?")
            await self.check(cart)
            menu = await self.tool("get_menu", dict(self.limits, restaurant_id=cart["restaurant_id"]))
            cap = min(v for v in (cart["max_total"], self.limits.get("max_total")) if v is not None)
            used = {i["dish_id"] for i in cart["items"]}
            options = [d for d in menu["dishes"] if d["id"] not in used and d["price"] + cart["total"] <= cap]
            if similar_extra:
                original = target_line(text, cart)
                words = set(original["name"].casefold().split())
                options = [d for d in options if words.intersection(d["name"].casefold().split())]
            if not options:
                return self.say("No additional dish fits the remaining budget. Your cart is unchanged.")
            self.state["choices"] = options
            times = {d["id"]: menu["eta_by_dish"][d["id"]] for d in options}
            self.results(dict(menu, dishes=options, count=len(options), eta_by_dish=times), {})
            return self.say(f"₹{cap - cart['total']} remains. Which dish should I add?")
        if compare:
            return await self.substitute(text, *compare)
        try:
            direct = routed or explicit_action(text, self.state, allow_explicit_id=True)
            if direct and direct[0] == "preview_order":
                return await self.preview()
            cities = self.catalog.cities | set(self.catalog.city_aliases) if self.catalog else ()
            if not direct and simple_search(text, cities):
                if re.search(r"\blight\b", text, re.I):
                    self.say("The menu has no nutrition data. I can check your other requirements, but can't verify lightness.\n")
                direct = ("search_restaurants", {})
        except Clarify:
            if refresh:
                self.emit("cart", self.state["cart"])
            raise
        if not direct and re.fullmatch(r"(?:add|remove|replace|swap|order)(?: it| that| something)?[.!?]*", reply) and not self.state.get("choices"):
            return self.say("Which dish would you like?")
        tools = (await self.client.list_tools()).tools
        schemas = {tool.name: tool.inputSchema for tool in tools}
        if set(schemas) != NAMES:
            raise Clarify("The commerce service is unavailable.")
        if not direct:
            context = dict(self.state)
            if "cart" in context:
                context["cart"] = model_cart(context["cart"])
            model = self.model_factory(self.settings, tools, {"message": text, "context": context})
        seen = set()
        answered = False
        for _ in range(5):
            if direct:
                name, args = direct
            else:
                self.metrics["phase"] = "provider"
                name, args = await model.step(self.metrics, self.say)
                self.metrics["phase"] = "commerce"
            if not name:
                if args == "STREAMED":
                    return
                if args in QUESTIONS:
                    return self.say(args)
                if not answered:
                    return self.say("Which dish would you like?")
                return
            if hindi and not direct and name not in {"get_menu", "search_restaurants", "view_cart"}:
                raise Clarify("Pehle ek dish select karein. Cart mein koi change nahi hua.")
            if name == "place_order" or name not in schemas:
                raise Clarify("Only your reply to an actual order preview can confirm an order.")
            if not Draft202012Validator(schemas[name]).is_valid(args):
                self.metrics["decision"] = "invalid_arguments"
                raise Clarify("Which dish or quantity should I use?")
            if name == "add_to_cart" and not refresh and not NEGATED.search(text):
                await self.refresh_edit(text)
            self.authorize(name, args, text)
            if (name == "add_to_cart" and args.get("action", "add") == "add"
                    and message.cart_version is not None and message.cart_version != args["expected_version"]):
                # A repeated incremental command from an old UI snapshot must not add twice.
                self.emit("cart", self.state["cart"])
                raise Clarify("Your cart has changed. Check the quantity before adding more.")
            args = constrained(name, args, self.limits)
            if name == "search_restaurants" and self.catalog:
                args = search_args(args, text, self.catalog.cuisines)
            signature = json.dumps([name, args], sort_keys=True)
            if signature in seen:
                raise Clarify("Which dish would you like to use?")
            seen.add(signature)
            if name == "preview_order":
                return await self.preview()
            data = await self.tool(name, args)
            if name == "search_restaurants" and not data["count"] and self.catalog:
                alternate = alternate_search(args, self.catalog.dish_names)
                if alternate:
                    args = alternate
                    data = await self.tool(name, args)
            if name in {"track_order", "cancel_order"}:
                if hindi:
                    return self.say(f"Aapke simulated order ka status: {data['status']}.")
                return self.say(f"Simulated order {data['order_id']} is {data['status']}.")
            if name in {"add_to_cart", "view_cart"}:
                self.say(("Aapka cart · " if hindi else "") + summary(data) + "\n")
                if name == "add_to_cart" or direct:
                    return
                observation = model_cart(data)
            else:
                if routed and text == hinglish.ALTERNATIVE:
                    matches = [m for m in data["restaurants"]
                               if "paneer" not in m["best_match"]["dish"]["name"].casefold()]
                    data = dict(data, restaurants=matches, count=len(matches))
                dishes = data.get("dishes", [m["best_match"]["dish"] for m in data.get("restaurants", [])])
                choices = [{k: d[k] for k in ("id", "restaurant_id", "name", "price")} for d in dishes]
                self.state["choices"] = choices
                self.results(data, args)
                if not choices:
                    if hindi:
                        return self.say("In filters mein kuch nahi mila. Kaunsi preference badlein?")
                    return self.say("No matches meet these requirements. Which preference should we revisit?")
                qty = args.get("quantity", 1)
                lead = choices[0]
                portion = f" for {qty}" if qty > 1 else ""
                if hindi:
                    return self.say(f"{lead['name']} ₹{lead['price'] * qty} mein mil raha hai. Kaunsa option pasand hai?")
                self.say(f"{lead['name']} fits your search at ₹{lead['price'] * qty}{portion}. "
                         "You can add it or explore another option." if len(choices) > 1 else
                         f"I found one match, {lead['name']} at ₹{lead['price'] * qty}{portion}.")
                observation = {"choices": choices}
                if direct:
                    return
            answered = True
            # A simple browse request is complete. Avoid a second remote call just to say DONE.
            if not re.search(r"\b(add|order|put|buy|take|replace|swap|remove|set|change|make|"
                             r"preview|checkout|cancel|track|then|compare|also)\b", text, re.I):
                return
            model.observe(name, observation)
        raise Clarify("Which step should we continue with?")
