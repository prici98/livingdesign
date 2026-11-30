"""Configuration du microservice Auth (JWT + bcrypt + PostgreSQL schema auth)."""

from functools import lru_cache
from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


def _find_env_file() -> Path | None:
    for folder in [Path.cwd(), *Path.cwd().parents]:
        candidate = folder / "infra" / ".env"
        if candidate.is_file():
            return candidate
    return None


class AuthSettings(BaseSettings):
    """Parametres d'execution et secrets lus depuis infra/.env (jamais en dur dans le code)."""

    model_config = SettingsConfigDict(
        env_file=_find_env_file(),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    service_name: str = "auth-service"
    log_level: str = "INFO"

    postgres_host: str = "localhost"
    postgres_port: int = 5432
    postgres_db: str = "livingdesign"
    auth_db_user: str = "auth_svc"
    auth_db_password: SecretStr = SecretStr("")

    jwt_secret: SecretStr = SecretStr("dev-jwt-secret-change-me-minimum-32-chars")
    service_api_key: SecretStr = SecretStr("dev-service-account-key")
    access_token_minutes: int = 15

    @property
    def database_dsn(self) -> str:
        return (
            f"host={self.postgres_host} "
            f"port={self.postgres_port} "
            f"dbname={self.postgres_db} "
            f"user={self.auth_db_user} "
            f"password={self.auth_db_password.get_secret_value()}"
        )


@lru_cache
def get_auth_settings() -> AuthSettings:
    return AuthSettings()
