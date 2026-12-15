"""Configuration de la boutique client LivingDesign (BFF cote serveur)."""

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class StorefrontConfig:
    """Parametres reseau et cle machine-to-machine (jamais exposee cote navigateur)."""

    gateway_url: str
    service_api_key: str
    backoffice_url: str
    timeout_seconds: float


def load_config() -> StorefrontConfig:
    """Charge la configuration depuis les variables d'environnement."""
    return StorefrontConfig(
        gateway_url=os.getenv("GATEWAY_URL", "http://localhost:8080").rstrip("/"),
        service_api_key=os.getenv("SERVICE_API_KEY", "dev-service-account-key"),
        backoffice_url=os.getenv("BACKOFFICE_URL", "http://localhost:8501").rstrip("/"),
        timeout_seconds=float(os.getenv("STOREFRONT_HTTP_TIMEOUT", "5.0")),
    )
