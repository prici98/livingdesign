"""Configuration du service tableau de bord, lue dans les variables d'environnement (infra/.env)."""

from functools import lru_cache
from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


def _find_env_file() -> Path | None:
    """Cherche infra/.env en remontant les dossiers (développement local) ; None dans un conteneur."""
    for folder in [Path.cwd(), *Path.cwd().parents]:
        candidate = folder / "infra" / ".env"
        if candidate.is_file():
            return candidate
    return None


class DashboardSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=_find_env_file(), env_file_encoding="utf-8", extra="ignore")

    service_name: str = "dashboard-service"
    postgres_host: str = "localhost"
    postgres_port: int = 5432
    postgres_db: str = "livingdesign"
    # Lecture seule sur le schéma analytics : le service ne lit QUE les résultats du
    # streaming et du lakehouse, jamais les tables des autres services.
    analytics_db_user: str = "analytics_svc"
    analytics_db_password: SecretStr = SecretStr("")

    @property
    def database_dsn(self) -> str:
        return (f"host={self.postgres_host} port={self.postgres_port} dbname={self.postgres_db} "
                f"user={self.analytics_db_user} password={self.analytics_db_password.get_secret_value()}")


@lru_cache
def get_dashboard_settings() -> DashboardSettings:
    return DashboardSettings()
