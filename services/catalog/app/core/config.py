"""Configuration du microservice Catalog, chargee depuis les variables d'environnement."""

from functools import lru_cache
from pathlib import Path
from urllib.parse import quote_plus

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


def _find_env_file() -> Path | None:
    """Recherche infra/.env en remontant l'arborescence pour le developpement local."""
    for folder in [Path.cwd(), *Path.cwd().parents]:
        candidate = folder / "infra" / ".env"
        if candidate.is_file():
            return candidate
    return None


class CatalogSettings(BaseSettings):
    """Parametres d'execution et de connexion MongoDB pour catalog-service."""

    model_config = SettingsConfigDict(
        env_file=_find_env_file(),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    service_name: str = "catalog-service"
    log_level: str = "INFO"

    # Connexion MongoDB dediee a l'utilisateur catalog_svc (principe du moindre privilege)
    mongo_host: str = "localhost"
    mongo_port: int = 27017
    mongo_db: str = "livingdesign"
    catalog_db_user: str = "catalog_svc"
    catalog_db_password: SecretStr = SecretStr("")
    catalog_collection: str = "catalog"

    # Secrets JWT et cle API inter-services (alignes sur les autres microservices)
    jwt_secret: SecretStr = SecretStr("dev-jwt-secret-change-me-minimum-32-chars")
    service_api_key: SecretStr = SecretStr("dev-service-account-key")

    @property
    def mongo_uri(self) -> str:
        """Construit l'URI MongoDB securisee pour le service catalogue."""
        user = quote_plus(self.catalog_db_user)
        password = quote_plus(self.catalog_db_password.get_secret_value())
        return f"mongodb://{user}:{password}@{self.mongo_host}:{self.mongo_port}/{self.mongo_db}"


@lru_cache
def get_catalog_settings() -> CatalogSettings:
    """Retourne l'instance singleton de configuration du service."""
    return CatalogSettings()
