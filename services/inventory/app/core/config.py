"""Configuration du microservice Inventory, chargee depuis les variables d'environnement."""

from functools import lru_cache
from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


def _find_env_file() -> Path | None:
    """Recherche infra/.env en remontant l'arborescence pour le developpement local."""
    for folder in [Path.cwd(), *Path.cwd().parents]:
        candidate = folder / "infra" / ".env"
        if candidate.is_file():
            return candidate
    return None


class InventorySettings(BaseSettings):
    """Parametres d'execution et de connexion PostgreSQL pour inventory-service."""

    model_config = SettingsConfigDict(
        env_file=_find_env_file(),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    service_name: str = "inventory-service"
    log_level: str = "INFO"

    # Connexion PostgreSQL dediee au role inventory_svc (principe du moindre privilege)
    postgres_host: str = "localhost"
    postgres_port: int = 5432
    postgres_db: str = "livingdesign"
    inventory_db_user: str = "inventory_svc"
    inventory_db_password: SecretStr = SecretStr("")

    # Securite RBAC (JWT + compte technique inter-services)
    jwt_secret: SecretStr = SecretStr("dev-jwt-secret-change-me-minimum-32-chars")
    service_api_key: SecretStr = SecretStr("dev-service-account-key")

    # Kafka (publication stock-updated vers livingdesign.stock)
    kafka_bootstrap: str = "localhost:9094"
    kafka_stock_topic: str = "livingdesign.stock"

    @property
    def database_dsn(self) -> str:
        """Construit la chaine de connexion psycopg pour le schema inventory."""
        return (
            f"host={self.postgres_host} "
            f"port={self.postgres_port} "
            f"dbname={self.postgres_db} "
            f"user={self.inventory_db_user} "
            f"password={self.inventory_db_password.get_secret_value()}"
        )


@lru_cache
def get_inventory_settings() -> InventorySettings:
    """Retourne l'instance singleton de configuration du service."""
    return InventorySettings()
