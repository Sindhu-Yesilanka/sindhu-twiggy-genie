"""HTTP contracts for public catalogue browsing."""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Diet = Literal["veg", "jain", "eggetarian", "nonveg"]
Category = Literal["veg", "egg", "nonveg"]


class RestaurantSearchParams(BaseModel):
    """Temporary public search criteria. These carry no identity or stored permissions."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    city: str = Field(min_length=1)
    diet: Diet
    allergens: list[str] = Field(default_factory=list)
    budget: int = Field(default=500, ge=0, description="Ranking preference in rupees")
    dish_query: str = ""
    restaurant_query: str = ""
    cuisine: str | None = None
    dish_category: Category | None = None
    requested_diet: Diet | None = None
    max_total: int | None = Field(default=None, ge=0)
    quantity: int = Field(default=1, ge=1)
    min_rating: float | None = Field(
        default=None, ge=0, le=5, description="Minimum restaurant rating. Ranking uses dish rating."
    )
    min_spice: int | None = Field(default=None, ge=0, le=5)
    max_spice: int | None = Field(default=None, ge=0, le=5)
    max_eta: int | None = Field(default=None, ge=0)
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)
    limit: int = Field(default=20, ge=1, le=100)

    @model_validator(mode="after")
    def paired_coordinates(self):
        if (self.lat is None) != (self.lng is None):
            raise ValueError("Supply lat and lng together")
        return self


class HealthResponse(BaseModel):
    status: Literal["ok"]
    catalogue_loaded: bool


class RestaurantResponse(BaseModel):
    id: str
    name: str
    city: str
    cuisine: str
    lat: float
    lng: float
    rating: float
    open_hours: str
    is_open: bool
    price_band: int


class DishResponse(BaseModel):
    id: str
    restaurant_id: str
    name: str
    veg_type: Category
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    price: int
    prep_minutes: int
    rating: float


class DishMatchResponse(BaseModel):
    dish: DishResponse
    quantity: int
    total: int
    eta_minutes: int
    above_default_budget: bool
    requires_extra_confirmation: bool


class RestaurantMatchResponse(BaseModel):
    restaurant: RestaurantResponse
    best_match: DishMatchResponse


class RestaurantSearchResponse(BaseModel):
    eta_source: Literal["delivery_pin", "city_estimate"] = "city_estimate"
    restaurants: list[RestaurantMatchResponse]
    count: int


class MenuResponse(BaseModel):
    restaurant_id: str
    is_open: bool
    count: int
    dishes: list[DishResponse]
