"""Point d'entrée FastAPI du service tableau de bord (port 8006).

Lit uniquement le schéma analytics, rempli par le job Spark Streaming (temps réel)
et par le pipeline du lakehouse (agrégats). Alimente les onglets Vue d'ensemble et Logistique.
"""

import time

from fastapi import FastAPI, Request
from prometheus_client import Counter, Histogram

from .api.routes import router

REQUESTS = Counter("http_requests_total", "Requêtes HTTP reçues", ["service", "method", "route", "status"])
LATENCY = Histogram("http_request_duration_seconds", "Temps de réponse", ["service", "route"])


def create_app() -> FastAPI:
    application = FastAPI(
        title="LivingDesign - Dashboard Service API",
        version="1.0.0",
        description="Chiffres temps réel et agrégats du lakehouse pour le tableau de bord.",
    )

    @application.middleware("http")
    async def measure(request: Request, call_next):
        # Mesure chaque requête : nombre (par code de réponse) et durée, exposés sur /metrics.
        started = time.perf_counter()
        response = await call_next(request)
        route = request.scope.get("route")
        path = route.path if route else "inconnue"           # le modèle de route, pas l'URL exacte
        REQUESTS.labels("dashboard", request.method, path, str(response.status_code)).inc()
        LATENCY.labels("dashboard", path).observe(time.perf_counter() - started)
        return response

    application.include_router(router)
    return application


app = create_app()
