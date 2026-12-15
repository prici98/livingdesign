"""Configuration du tableau de bord LivingDesign."""

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class DashboardConfig:
    """URLs et delais reseau lus depuis les variables d'environnement."""

    gateway_url: str
    grafana_url: str
    timeout_seconds: float
    prometheus_url: str = "http://localhost:9090"
    gateway_public_url: str = "http://localhost:8080"


def load_config() -> DashboardConfig:
    """Charge la configuration sans jamais coder d'URL en dur pour la production."""
    gateway_url = os.getenv("GATEWAY_URL", "http://localhost:8080").rstrip("/")
    return DashboardConfig(
        gateway_url=gateway_url,
        grafana_url=os.getenv("GRAFANA_URL", "http://localhost:3000").rstrip("/"),
        timeout_seconds=float(os.getenv("DASHBOARD_HTTP_TIMEOUT", "5.0")),
        prometheus_url=os.getenv("PROMETHEUS_URL", "http://localhost:9090").rstrip("/"),
        gateway_public_url=os.getenv("GATEWAY_PUBLIC_URL", "http://localhost:8080").rstrip("/"),
    )
