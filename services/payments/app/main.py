"""Point d'entree ASGI FastAPI du microservice Payments (port 8003)."""

from fastapi import FastAPI
from livingdesign_commons.metrics import install_metrics
from livingdesign_commons.tracing import install_tracing

from .api.routes import router
from .core.config import get_payments_settings
from .core.exceptions import register_exception_handlers
from .core.logging import configure_logging


def create_app() -> FastAPI:
    """Fabrique l'application FastAPI configuree (logs, gestion d'erreurs, routes)."""
    settings = get_payments_settings()
    configure_logging(settings.log_level)

    application = FastAPI(
        title="LivingDesign - Payments Service API",
        version="1.0.0",
        description="Microservice de paiement idempotent LivingDesign (refus > 3 000 EUR).",
    )
    register_exception_handlers(application)
    install_metrics(application, service_name="payments")
    install_tracing(application, service_name="payments")
    application.include_router(router)
    return application


app = create_app()
