"""Instrumentation Prometheus partagee pour tous les microservices LivingDesign.

Expose GET /metrics avec des labels strictement homogenes entre services :
  - http_requests_total{service, method, path, status_code}
  - http_request_duration_seconds{service, method, path}
  - http_requests_in_progress{service, method, path}

Les chemins dynamiques sont normalises via le template de route FastAPI
(ex. /v1/orders/{order_id}) pour eviter l'explosion de cardinalite dans Prometheus.
"""

import time

from fastapi import FastAPI, Request, Response
from prometheus_client import CONTENT_TYPE_LATEST, CollectorRegistry, Counter, Gauge, Histogram, generate_latest

DEFAULT_LATENCY_BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0)


def _resolve_route_template(request: Request) -> str:
    """Retourne le modele de route (ex. /v1/payments/{payment_id}) pour borner la cardinalite."""
    route = request.scope.get("route")
    if route is not None and hasattr(route, "path"):
        return str(route.path)
    return request.url.path


def install_metrics(app: FastAPI, *, service_name: str) -> CollectorRegistry:
    """Installe le middleware RED Prometheus et la route publique GET /metrics sur une app FastAPI."""
    registry = CollectorRegistry()

    requests_total = Counter(
        "http_requests_total",
        "Nombre total de requetes HTTP traitees par le service",
        ["service", "method", "path", "status_code"],
        registry=registry,
    )
    request_duration = Histogram(
        "http_request_duration_seconds",
        "Duree de traitement des requetes HTTP en secondes",
        ["service", "method", "path"],
        buckets=DEFAULT_LATENCY_BUCKETS,
        registry=registry,
    )
    requests_in_progress = Gauge(
        "http_requests_in_progress",
        "Nombre de requetes HTTP en cours de traitement",
        ["service", "method"],
        registry=registry,
    )

    @app.middleware("http")
    async def prometheus_middleware(request: Request, call_next) -> Response:
        if request.url.path == "/metrics":
            return await call_next(request)

        method = request.method
        start = time.perf_counter()
        status_code = 500
        requests_in_progress.labels(service=service_name, method=method).inc()

        # Mesure la latence et le statut meme si une exception non geree interrompt le handler.
        try:
            response = await call_next(request)
            status_code = response.status_code
            return response
        finally:
            elapsed = time.perf_counter() - start
            requests_in_progress.labels(service=service_name, method=method).dec()
            route_path = _resolve_route_template(request)
            requests_total.labels(
                service=service_name,
                method=method,
                path=route_path,
                status_code=str(status_code),
            ).inc()
            request_duration.labels(
                service=service_name,
                method=method,
                path=route_path,
            ).observe(elapsed)

    @app.get("/metrics", include_in_schema=False)
    def metrics_endpoint() -> Response:
        """Point de terminaison scrape par Prometheus."""
        return Response(content=generate_latest(registry), media_type=CONTENT_TYPE_LATEST)

    return registry
