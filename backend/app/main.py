"""Public catalogue and authenticated account API."""
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated
from zipfile import BadZipFile

from fastapi import Depends, FastAPI, HTTPException, Path as PathParam, Query, Request

from sqlalchemy.engine import Engine

from .accounts import router
from .cart_api import router as cart_router
from .order_api import router as order_router
from .orders import database_time
from .auth import AuthService
from .catalog import Catalog
from .catalog_queries import read_menu, search_catalogue
from .config import DatabaseSettings, dataset_path
from .database import application_engine
from .limits import Limits, RequestGuard
from .schemas import (
    HealthResponse, MenuResponse, RestaurantResponse, RestaurantSearchParams,
    RestaurantSearchResponse,
)

RestaurantId = Annotated[str, PathParam(pattern=r"^R[0-9]{3}$")]


def get_catalog(request: Request) -> Catalog:
    catalog = getattr(request.app.state, "catalog", None)
    if catalog is None:
        raise HTTPException(503, "Catalogue unavailable")
    return catalog


LoadedCatalog = Annotated[Catalog, Depends(get_catalog)]


def restaurant_details(catalog: Catalog, restaurant_id: str):
    try:
        return catalog.restaurant(restaurant_id)
    except ValueError as exc:
        raise HTTPException(404, "Restaurant not found") from exc


def create_rest_app(dataset: str | Path | None = None, *, engine: Engine | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        try:
            app.state.catalog = Catalog.from_zip(dataset_path(dataset))
        except (OSError, BadZipFile, ValueError, KeyError, TypeError, AttributeError) as exc:
            raise RuntimeError("Cannot load catalogue. Check TWIGGY_DATASET_ZIP and dataset contents.") from exc
        try:
            app.state.auth = AuthService()
            app.state.engine = engine if engine is not None else application_engine(DatabaseSettings())
        except ValueError:
            # Catalogue browsing remains available without database configuration.
            app.state.engine = None
        try:
            yield
        finally:
            if engine is None and app.state.engine is not None:
                app.state.engine.dispose()
            del app.state.catalog

    app = FastAPI(title="Twiggy Genie", lifespan=lifespan)
    app.state.limits = Limits()
    app.add_middleware(RequestGuard, limits=app.state.limits)
    app.include_router(router)
    app.include_router(cart_router)
    app.state.order_clock = database_time
    app.include_router(order_router)

    @app.get("/health", response_model=HealthResponse)
    def health(catalog: LoadedCatalog):
        return {"status": "ok", "catalogue_loaded": True}

    @app.get("/api/restaurants", response_model=RestaurantSearchResponse)
    def search(catalog: LoadedCatalog, params: Annotated[RestaurantSearchParams, Query()]):
        """Search open restaurants using temporary preferences for this request only."""
        try:
            return search_catalogue(catalog, params)
        except ValueError as exc:
            raise HTTPException(422, "Invalid search criteria. Check city, allergens and search text.") from exc

    @app.get("/api/restaurants/{restaurant_id}", response_model=RestaurantResponse)
    def details(restaurant_id: RestaurantId, catalog: LoadedCatalog):
        return restaurant_details(catalog, restaurant_id)

    @app.get("/api/restaurants/{restaurant_id}/menu", response_model=MenuResponse)
    def menu(restaurant_id: RestaurantId, catalog: LoadedCatalog):
        """Complete public menu, including closed restaurants. No personalized filtering."""
        try:
            return read_menu(catalog, restaurant_id)
        except ValueError as exc:
            raise HTTPException(404, "Restaurant not found") from exc

    return app


def create_app(dataset: str | Path | None = None, *, engine: Engine | None = None) -> FastAPI:
    from .mcp_http import install_mcp
    from .chat_api import install_chat

    app = create_rest_app(dataset, engine=engine)
    install_mcp(app)
    install_chat(app)
    return app


app = create_app()
