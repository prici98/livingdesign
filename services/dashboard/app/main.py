"""Point d'entree FastAPI du service tableau de bord (port 8006).

Lit uniquement le schema analytics, rempli par le job Spark Streaming (temps reel)
et par le pipeline du lakehouse (agregats). Alimente les onglets Vue d'ensemble et Logistique.
"""

from fastapi import FastAPI
from livingdesign_commons.metrics import install_metrics
from prometheus_client import Gauge
from livingdesign_commons.tracing import install_tracing

from .api.routes import router
from .core.exceptions import register_exception_handlers
from .core.logging import configure_logging


def create_app() -> FastAPI:
    configure_logging()
    application = FastAPI(
        title="LivingDesign - Dashboard Service API",
        version="1.0.0",
        description="Chiffres temps reel et agregats du lakehouse pour le tableau de bord.",
    )
    register_exception_handlers(application)
    registry = install_metrics(application, service_name="dashboard")
    install_tracing(application, service_name="dashboard")
    application.state.warehouse_fill_gauge = Gauge(
        "livingdesign_warehouse_fill_pct",
        "Taux de remplissage courant d'un entrepot en pourcentage (seuil alerte 90 %)",
        ["warehouse", "city"],
        registry=registry,
    )
    application.include_router(router)
    return application


app = create_app()
