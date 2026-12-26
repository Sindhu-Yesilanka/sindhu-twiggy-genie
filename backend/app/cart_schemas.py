"""REST and commerce service contracts."""
from typing import Annotated, Literal

from pydantic import BaseModel, Field

from .account_schemas import Allergens, Input, Preference
from .schemas import Diet

DishId = Annotated[str, Field(pattern=r"^D[0-9]{4}$")]
Quantity = Annotated[int, Field(ge=1, le=2147483647)]


class ChangeQuantity(Input):
    quantity: Quantity
    max_eta: int | None = Field(default=None, ge=0, le=2147483647)
    max_total: int | None = Field(default=None, ge=0, le=9223372036854775807)
    extra_allergens: Allergens = Field(default_factory=list)
    requested_diet: Preference | None = None
    expected_version: int | None = Field(default=None, ge=0)


class AddItem(ChangeQuantity):
    dish_id: DishId
    quantity: Quantity = 1


class Line(BaseModel):
    spice_level: int | None = None
    dish_id: str
    quantity: int
    name: str | None = None
    unit_price: int | None = None
    total: int | None = None
    eta_minutes: int | None = None
    conflicts: list[str] = Field(default_factory=list)


class CartView(BaseModel):
    eta_source: Literal["delivery_pin", "city_estimate"]
    restaurant_id: str | None
    version: int
    items: list[Line]
    total: int | None
    eta_minutes: int | None
    default_budget: int
    max_eta: int | None
    max_total: int | None
    requested_diet: Diet | None
    extra_allergens: list[str]
    above_default_budget: bool | None
    requires_extra_confirmation: bool | None
    conflicts: list[str]
    blocked: bool
