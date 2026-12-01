"""Injection de dependances pour le microservice Catalog."""

from ..core.config import get_catalog_settings
from ..db.mongo import get_catalog_collection
from ..repositories.catalog_repository import MongoCatalogRepository
from ..services.catalog_service import CatalogService


def get_catalog_service() -> CatalogService:
    """Instancie CatalogService relie a la collection MongoDB livingdesign.catalog."""
    settings = get_catalog_settings()
    collection = get_catalog_collection(settings)
    repository = MongoCatalogRepository(collection=collection)
    return CatalogService(repository=repository)
