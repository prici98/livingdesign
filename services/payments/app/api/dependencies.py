"""Injection de dependances FastAPI pour le microservice Payments."""

from ..core.config import get_payments_settings
from ..repositories.payment_repository import PostgresPaymentRepository
from ..services.payment_service import PaymentService


def get_payment_service() -> PaymentService:
    """Instancie PaymentService relie a PostgreSQL via les parametres d'environnement."""
    settings = get_payments_settings()
    repository = PostgresPaymentRepository(dsn=settings.database_dsn)
    return PaymentService(
        repository=repository,
        max_amount_cents=settings.max_payment_amount_cents,
    )
