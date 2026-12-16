"""Point d'entree ASGI FastAPI du microservice Inventory (port 8002)."""

from fastapi import FastAPI
from livingdesign_commons.metrics import install_metrics
from livingdesign_commons.tracing import install_tracing

from .api.routes import router
from .core.config import get_inventory_settings
from .core.exceptions import register_exception_handlers
from .core.logging import configure_logging


def create_app() -> FastAPI:
    """Fabrique l'application FastAPI configuree (logs, gestion d'erreurs, routes)."""
    settings = get_inventory_settings()
    configure_logging(settings.log_level)

    application = FastAPI(
        title="LivingDesign - Inventory Service API",
        version="1.0.0",
        description="Microservice de stock multi-entrepots et reservations Saga LivingDesign.",
    )
    register_exception_handlers(application)
    install_metrics(application, service_name="inventory")
    install_tracing(application, service_name="inventory")
    application.include_router(router)
    return application


app = create_app()
