"""Injection de dependances FastAPI (avec clients resilients singletons pour les circuit breakers)."""

from functools import lru_cache

from ..clients.service_clients import (
    HttpCatalogClient,
    HttpInventoryClient,
    HttpPaymentsClient,
    build_resilient_caller,
)
from ..core.config import get_orders_settings
from ..events.publisher import KafkaOrderEventPublisher
from ..repositories.orders_repository import PostgresOrdersRepository
from ..services.order_saga_service import OrderSagaService


@lru_cache
def get_order_saga_service() -> OrderSagaService:
    """Instancie OrderSagaService en conservant l'etat des circuit breakers entre requetes."""
    settings = get_orders_settings()
    api_key = settings.service_api_key.get_secret_value()

    catalog_caller = build_resilient_caller(
        "catalog-service",
        failure_threshold=settings.cb_failure_threshold,
        recovery_seconds=settings.cb_recovery_seconds,
        max_retries=settings.http_max_retries,
        max_concurrent=settings.bulkhead_max_concurrent,
    )
    inventory_caller = build_resilient_caller(
        "inventory-service",
        failure_threshold=settings.cb_failure_threshold,
        recovery_seconds=settings.cb_recovery_seconds,
        max_retries=settings.http_max_retries,
        max_concurrent=settings.bulkhead_max_concurrent,
    )
    payments_caller = build_resilient_caller(
        "payments-service",
        failure_threshold=settings.cb_failure_threshold,
        recovery_seconds=settings.cb_recovery_seconds,
        max_retries=settings.http_max_retries,
        max_concurrent=settings.bulkhead_max_concurrent,
    )

    return OrderSagaService(
        repository=PostgresOrdersRepository(dsn=settings.database_dsn),
        catalog_client=HttpCatalogClient(
            settings.catalog_url,
            api_key=api_key,
            timeout_seconds=settings.http_timeout_seconds,
            caller=catalog_caller,
        ),
        inventory_client=HttpInventoryClient(
            settings.inventory_url,
            api_key=api_key,
            timeout_seconds=settings.http_timeout_seconds,
            caller=inventory_caller,
        ),
        payments_client=HttpPaymentsClient(
            settings.payments_url,
            api_key=api_key,
            timeout_seconds=settings.http_timeout_seconds,
            caller=payments_caller,
        ),
        event_publisher=KafkaOrderEventPublisher(
            bootstrap_servers=settings.kafka_bootstrap,
            topic=settings.kafka_orders_topic,
        ),
    )
