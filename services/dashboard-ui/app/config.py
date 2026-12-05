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


def load_config() -> DashboardConfig:
    """Charge la configuration sans jamais coder d'URL en dur pour la production."""
    return DashboardConfig(
        gateway_url=os.getenv("GATEWAY_URL", "http://localhost:8080").rstrip("/"),
        grafana_url=os.getenv("GRAFANA_URL", "http://localhost:3000").rstrip("/"),
        timeout_seconds=float(os.getenv("DASHBOARD_HTTP_TIMEOUT", "5.0")),
        prometheus_url=os.getenv("PROMETHEUS_URL", "http://localhost:9090").rstrip("/"),
    )
