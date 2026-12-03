"""Configuration du microservice Orders (orchestrateur Saga + resilience + Kafka)."""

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


class OrdersSettings(BaseSettings):
    """Parametres d'execution, base de donnees, clients aval et resilience pour orders-service."""

    model_config = SettingsConfigDict(
        env_file=_find_env_file(),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    service_name: str = "orders-service"
    log_level: str = "INFO"

    # PostgreSQL (role orders_svc limite au schema orders)
    postgres_host: str = "localhost"
    postgres_port: int = 5432
    postgres_db: str = "livingdesign"
    orders_db_user: str = "orders_svc"
    orders_db_password: SecretStr = SecretStr("")

    # URLs des services avals orchestres par la Saga
    catalog_url: str = "http://localhost:8004"
    inventory_url: str = "http://localhost:8002"
    payments_url: str = "http://localhost:8003"
    jwt_secret: SecretStr = SecretStr("dev-jwt-secret-change-me-minimum-32-chars")
    service_api_key: SecretStr = SecretStr("dev-service-account-key")

    # Kafka (publication order-created conforme a contracts/events/order-created.schema.json)
    kafka_bootstrap: str = "localhost:9094"
    kafka_orders_topic: str = "livingdesign.orders"

    # Parametres de resilience (timeout, retry, circuit breaker, bulkhead)
    http_timeout_seconds: float = 3.0
    http_max_retries: int = 2
    cb_failure_threshold: int = 3
    cb_recovery_seconds: float = 15.0
    bulkhead_max_concurrent: int = 20

    @property
    def database_dsn(self) -> str:
        return (
            f"host={self.postgres_host} "
            f"port={self.postgres_port} "
            f"dbname={self.postgres_db} "
            f"user={self.orders_db_user} "
            f"password={self.orders_db_password.get_secret_value()}"
        )


@lru_cache
def get_orders_settings() -> OrdersSettings:
    """Retourne l'instance singleton de configuration du service."""
    return OrdersSettings()
