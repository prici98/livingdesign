"""Configuration du tableau de bord LivingDesign."""

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class DashboardConfig:
    """URLs, delais reseau et configuration Gemini lus depuis les variables d'environnement."""

    gateway_url: str
    grafana_url: str
    timeout_seconds: float
    prometheus_url: str = "http://localhost:9090"
    prometheus_internal_url: str = "http://localhost:9090"
    jaeger_url: str = "http://localhost:16686"
    gateway_public_url: str = "http://localhost:8080"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.1-flash-lite"


def load_config() -> DashboardConfig:
    """Charge la configuration sans jamais coder d'URL ou de secret en dur."""
    gateway_url = os.getenv("GATEWAY_URL", "http://localhost:8080").rstrip("/")
    prom_public = os.getenv("PROMETHEUS_URL", "http://localhost:9090").rstrip("/")
    prom_internal = os.getenv("PROMETHEUS_INTERNAL_URL", prom_public).rstrip("/")
    return DashboardConfig(
        gateway_url=gateway_url,
        grafana_url=os.getenv("GRAFANA_URL", "http://localhost:3000").rstrip("/"),
        timeout_seconds=float(os.getenv("DASHBOARD_HTTP_TIMEOUT", "5.0")),
        prometheus_url=prom_public,
        prometheus_internal_url=prom_internal,
        jaeger_url=os.getenv("JAEGER_URL", "http://localhost:16686").rstrip("/"),
        gateway_public_url=os.getenv("GATEWAY_PUBLIC_URL", "http://localhost:8080").rstrip("/"),
        gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
        gemini_model=os.getenv("GEMINI_MODEL", "gemini-3.1-flash-lite").strip() or "gemini-3.1-flash-lite",
    )
