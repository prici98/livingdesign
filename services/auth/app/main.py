"""Point d'entree ASGI FastAPI du microservice Auth (port 8005)."""

from fastapi import FastAPI
from livingdesign_commons.metrics import install_metrics
from livingdesign_commons.tracing import install_tracing

from .api.routes import router
from .core.config import get_auth_settings
from .core.exceptions import register_exception_handlers
from .core.logging import configure_logging


def create_app() -> FastAPI:
    settings = get_auth_settings()
    configure_logging(settings.log_level)

    application = FastAPI(
        title="LivingDesign - Auth Service API",
        version="1.0.0",
        description="Microservice d'authentification JWT (bcrypt) et d'administration RBAC.",
    )
    register_exception_handlers(application)
    install_metrics(application, service_name="auth")
    install_tracing(application, service_name="auth")
    application.include_router(router)
    return application


app = create_app()
