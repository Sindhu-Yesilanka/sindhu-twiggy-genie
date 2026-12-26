"""Read-only operations shared by HTTP and the local MCP experiment."""
from .catalog import Catalog, Profile
from .schemas import MenuResponse, RestaurantSearchParams, RestaurantSearchResponse


def search_catalogue(catalog: Catalog, params: RestaurantSearchParams) -> RestaurantSearchResponse:
    # Public search criteria only. Authenticated callers must use stored permissions.
    location = (params.lat, params.lng) if params.lat is not None else None
    profile = Profile(params.city, params.diet, params.allergens, params.budget, location)
    filters = params.model_dump(exclude={"city", "diet", "allergens", "budget", "lat", "lng"})
    matches = catalog.search_restaurants(profile, **filters)
    results = [{"restaurant": m["restaurant"], "best_match": m} for m in matches]
    return RestaurantSearchResponse(restaurants=results, count=len(results),
                                    eta_source="delivery_pin" if location else "city_estimate")


def read_menu(catalog: Catalog, restaurant_id: str) -> MenuResponse:
    restaurant = catalog.restaurant(restaurant_id)
    dishes = catalog.menu(restaurant_id)
    return MenuResponse(restaurant_id=restaurant_id, is_open=restaurant["is_open"],
                        count=len(dishes), dishes=dishes)
