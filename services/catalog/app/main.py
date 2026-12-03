"""Point d'entree ASGI FastAPI + Strawberry GraphQL du microservice Catalog (port 8004)."""

from collections.abc import Callable

from fastapi import FastAPI
from livingdesign_commons.metrics import install_metrics
from strawberry.fastapi import GraphQLRouter

from .api.dependencies import get_catalog_service
from .api.schema import schema
from .core.config import get_catalog_settings
from .core.logging import configure_logging
from .services.catalog_service import CatalogService


def create_app(service_factory: Callable[[], CatalogService] | None = None) -> FastAPI:
    """Fabrique l'application FastAPI exposant /graphql et /health."""
    settings = get_catalog_settings()
    configure_logging(settings.log_level)

    factory = service_factory or get_catalog_service

    async def get_context() -> dict[str, CatalogService]:
        return {"catalog_service": factory()}

    graphql_app = GraphQLRouter(schema, context_getter=get_context)

    application = FastAPI(
        title="LivingDesign - Catalog Service API (GraphQL)",
        version="1.0.0",
        description="Microservice catalogue produits LivingDesign expose en GraphQL sur MongoDB.",
    )
    application.include_router(graphql_app, prefix="/graphql")
    install_metrics(application, service_name="catalog")

    @application.get("/health", summary="Verification de disponibilite")
    def health_check() -> dict[str, str]:
        return {"status": "healthy"}

    return application


app = create_app()
