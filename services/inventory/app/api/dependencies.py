"""Injection de dependances FastAPI pour le microservice Inventory."""

from ..core.config import get_inventory_settings
from ..repositories.inventory_repository import PostgresInventoryRepository
from ..services.inventory_service import InventoryService


def get_inventory_service() -> InventoryService:
    """Instancie InventoryService relie a PostgreSQL via les parametres d'environnement."""
    settings = get_inventory_settings()
    repository = PostgresInventoryRepository(dsn=settings.database_dsn)
    return InventoryService(repository=repository)
