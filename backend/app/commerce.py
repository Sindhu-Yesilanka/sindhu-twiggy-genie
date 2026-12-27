"""Owner-scoped cart operations. The caller authenticates and owns the transaction."""
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy.orm import Session

from .cart_schemas import AddItem, CartView, ChangeQuantity, Line
from .catalog import Catalog, Profile, delivery_pin, requires_extra_confirmation
from .models import Cart, CartItem, UserProfile


def narrow_diet(*choices):
    # Catalogue permissions are nested from most to least restrictive.
    return min(choices, key=("jain", "veg", "eggetarian", "nonveg", None).index)


class CartError(Exception):
    def __init__(self, *reasons: str, proposal=None):
        self.reasons = list(reasons)
        self.proposal = proposal
        super().__init__(*reasons)


def quote(catalog: Catalog, profile: Profile, cart: Cart, quantities: dict[str, int]) -> CartView:
    """Re-evaluate every line against live catalogue facts and current profile."""
    lines = []
    reasons = set()
    for key, quantity in sorted(quantities.items()):
        line = Line(dish_id=key, quantity=quantity)
        lines.append(line)
        try:
            dish = catalog.dish(key)
        except ValueError:
            line.conflicts = ["unknown_dish"]
        else:
            line.name = dish["name"]
            line.spice_level = dish["spice_level"]
            line.unit_price = dish["price"]
            line.total = catalog.line_total(key, quantity)
            line.conflicts = catalog.violations(profile, key, cart.extra_allergens, cart.requested_diet)
            if dish["restaurant_id"] != cart.restaurant_id:
                line.conflicts.append("mixed_restaurants")
            if "outside_city" not in line.conflicts:
                line.eta_minutes = catalog.eta_minutes(profile, key)
                if cart.max_eta is not None and line.eta_minutes > cart.max_eta:
                    line.conflicts.append("eta_exceeded")
        reasons.update(line.conflicts)

    total = None if "unknown_dish" in reasons else sum(line.total for line in lines)
    if total is not None and cart.max_total is not None and total > cart.max_total:
        reasons.add("budget_exceeded")
    return CartView(
        eta_source="delivery_pin" if profile.location else "city_estimate",
        restaurant_id=cart.restaurant_id, version=cart.version, items=lines, total=total,
        eta_minutes=None if reasons else max((line.eta_minutes for line in lines), default=None),
        default_budget=profile.budget, max_total=cart.max_total, max_eta=cart.max_eta,
        requested_diet=cart.requested_diet,
        extra_allergens=cart.extra_allergens,
        above_default_budget=None if total is None else total > profile.budget,
        requires_extra_confirmation=None if total is None else requires_extra_confirmation(total),
        conflicts=sorted(reasons), blocked=bool(reasons) or not lines,
    )


class CartService:
    """Create per transaction with the UUID resolved by AuthService."""

    def __init__(self, session: Session, catalog: Catalog, owner: UUID):
        self.session = session
        self.catalog = catalog
        # The profile exists even on first add. PATCH profile takes this same lock.
        row = session.get(UserProfile, owner, with_for_update=True, populate_existing=True)
        if row is None:
            raise CartError("missing_profile")
        self.profile = Profile(row.city, row.diet, row.allergens, row.budget, delivery_pin(row.address))
        self.address = row.address
        self.profile_updated_at = row.updated_at
        self.cart = session.get(Cart, owner, populate_existing=True)
        if self.cart is None:
            self.cart = Cart(user_id=owner, version=0, extra_allergens=[])
        rows = session.scalars(sa.select(CartItem).filter_by(user_id=owner)
                               .execution_options(populate_existing=True))
        self.items = {item.dish_id: item for item in rows}

    def view(self) -> CartView:
        return quote(self.catalog, self.profile, self.cart,
                     {key: item.quantity for key, item in self.items.items()})

    def _check_version(self, expected):
        if expected is not None and expected != self.cart.version:
            raise CartError("stale_version")

    def set_order_budget(self, value: int, expected: int) -> CartView:
        """Only a complete user command may replace a bound cap. Never a tool argument."""
        self._check_version(expected)
        if not self.items or type(value) is not int or not 0 <= value <= 2147483647:
            raise CartError("invalid_budget")
        if value != self.cart.max_total:
            self.cart.max_total = value
            self.cart.version += 1
        result = self.view()
        if result.blocked:
            # Propagate out of the transaction so even the version rolls back.
            raise CartError(*result.conflicts, proposal=result)
        self.session.flush()
        return result

    def add(self, body: AddItem) -> CartView:
        existing = self.items.get(body.dish_id)
        return self._write(body.dish_id, body, body.quantity + (existing.quantity if existing else 0))

    def change(self, dish_id: str, body: ChangeQuantity) -> CartView:
        self._check_version(body.expected_version)
        if dish_id not in self.items:
            raise CartError("item_not_found")
        return self._write(dish_id, body, body.quantity)

    def replace(self, old_id: str, body: AddItem) -> CartView:
        self._check_version(body.expected_version)
        if old_id not in self.items:
            raise CartError("item_not_found")
        if body.dish_id in self.items:
            raise CartError("target_already_in_cart")
        return self._write(body.dish_id, body, body.quantity, replace_id=old_id)

    def _write(self, key, body, quantity, replace_id=None):
        self._check_version(body.expected_version)
        if quantity > 2147483647:
            raise CartError("invalid_quantity")
        try:
            restaurant = self.catalog.dish(key)["restaurant_id"]
        except ValueError:
            raise CartError("unknown_dish") from None
        cart = self.cart
        if cart.restaurant_id and restaurant != cart.restaurant_id:
            raise CartError("mixed_restaurants")

        # Only tighten restrictions on a nonempty cart. Diet sets are nested.
        limits = [v for v in (cart.max_total, body.max_total) if v is not None]
        proposal = dict(
            max_eta=min((v for v in (cart.max_eta, body.max_eta) if v is not None), default=None),
            requested_diet=narrow_diet(cart.requested_diet, body.requested_diet),
            extra_allergens=sorted(set(cart.extra_allergens).union(body.extra_allergens)),
            max_total=min(limits, default=None), restaurant_id=restaurant, version=cart.version + 1,
        )
        quantities = {k: item.quantity for k, item in self.items.items()}
        if replace_id is not None:
            del quantities[replace_id]
        quantities[key] = quantity
        result = quote(self.catalog, self.profile, Cart(**proposal), quantities)
        if result.blocked:
            raise CartError(*result.conflicts, proposal=result)
        if replace_id is not None:
            self.session.delete(self.items.pop(replace_id))
        for field, value in proposal.items():
            setattr(cart, field, value)
        self.session.add(cart)
        self.session.flush()
        item = self.items.setdefault(key, CartItem(user_id=cart.user_id, restaurant_id=restaurant, dish_id=key))
        item.quantity = quantity
        self.session.add(item)
        self.session.flush()
        return result

    def remove(self, dish_id: str, expected_version: int | None = None) -> CartView:
        self._check_version(expected_version)
        if dish_id not in self.items:
            raise CartError("item_not_found")
        self.session.delete(self.items.pop(dish_id))
        self.session.flush()  # remove the child before clearing its composite parent key
        if not self.items:
            self.cart.restaurant_id = None
            self.cart.extra_allergens = []
            self.cart.requested_diet = None
            self.cart.max_total = None
            self.cart.max_eta = None
        self.cart.version += 1
        self.session.flush()
        return self.view()

    def clear_after_placement(self):
        """Called only by checkout after recording a validated nonempty cart."""
        self.session.execute(sa.delete(CartItem).where(CartItem.user_id == self.cart.user_id))
        self.items.clear()
        self.cart.restaurant_id = None
        self.cart.extra_allergens = []
        self.cart.requested_diet = None
        self.cart.max_total = None
        self.cart.max_eta = None
        self.cart.version += 1
        self.session.flush()
