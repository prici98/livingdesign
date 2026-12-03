"""Configuration du microservice Payments, chargee depuis les variables d'environnement."""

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


class PaymentsSettings(BaseSettings):
    """Parametres d'execution et de connexion PostgreSQL pour payments-service."""

    model_config = SettingsConfigDict(
        env_file=_find_env_file(),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    service_name: str = "payments-service"
    log_level: str = "INFO"

    # Connexion PostgreSQL dediee au role payments_svc (principe du moindre privilege)
    postgres_host: str = "localhost"
    postgres_port: int = 5432
    postgres_db: str = "livingdesign"
    payments_db_user: str = "payments_svc"
    payments_db_password: SecretStr = SecretStr("")

    # Regle metier ADR-001 : plafond maximal autorise en centimes (3 000 EUR = 300 000 centimes)
    max_payment_amount_cents: int = 300_000

    # Securite RBAC (JWT + compte technique inter-services)
    jwt_secret: SecretStr = SecretStr("dev-jwt-secret-change-me-minimum-32-chars")
    service_api_key: SecretStr = SecretStr("dev-service-account-key")

    @property
    def database_dsn(self) -> str:
        """Construit la chaine de connexion psycopg pour le schema payments."""
        return (
            f"host={self.postgres_host} "
            f"port={self.postgres_port} "
            f"dbname={self.postgres_db} "
            f"user={self.payments_db_user} "
            f"password={self.payments_db_password.get_secret_value()}"
        )


@lru_cache
def get_payments_settings() -> PaymentsSettings:
    """Retourne l'instance singleton de configuration du service."""
    return PaymentsSettings()
