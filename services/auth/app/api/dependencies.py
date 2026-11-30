"""Injection de dependances FastAPI pour le microservice Auth."""

from ..core.config import get_auth_settings
from ..repositories.auth_repository import PostgresAuthRepository
from ..services.auth_service import AuthService


def get_auth_service() -> AuthService:
    settings = get_auth_settings()
    repository = PostgresAuthRepository(dsn=settings.database_dsn)
    return AuthService(
        repository=repository,
        jwt_secret=settings.jwt_secret.get_secret_value(),
        access_token_minutes=settings.access_token_minutes,
    )
