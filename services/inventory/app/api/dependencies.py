"""Injection de dependances FastAPI pour le microservice Inventory."""

from functools import lru_cache

from ..core.config import get_inventory_settings
from ..events.publisher import KafkaStockEventPublisher
from ..repositories.inventory_repository import PostgresInventoryRepository
from ..services.inventory_service import InventoryService


@lru_cache
def get_stock_event_publisher() -> KafkaStockEventPublisher:
    """Retourne un producteur Kafka partage pour publier stock-updated."""
    settings = get_inventory_settings()
    return KafkaStockEventPublisher(
        bootstrap_servers=settings.kafka_bootstrap,
        topic=settings.kafka_stock_topic,
    )


def get_inventory_service() -> InventoryService:
    """Instancie InventoryService relie a PostgreSQL et au producteur Kafka."""
    settings = get_inventory_settings()
    repository = PostgresInventoryRepository(dsn=settings.database_dsn)
    return InventoryService(
        repository=repository,
        event_publisher=get_stock_event_publisher(),
    )
