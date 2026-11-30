"""Couche applicative (cas d'usage) du microservice Catalog."""

import logging
from typing import Literal

from livingdesign_commons.models.product import Product

from ..domain.rules import validate_pagination, validate_price_update
from ..models.catalog import ProductDocument, ProductFilter, ProductPageResult
from ..repositories.catalog_repository import CatalogRepositoryProtocol

logger = logging.getLogger(__name__)


class CatalogService:
    """Orchestre les operations de lecture, recherche et administration du catalogue."""

    def __init__(self, repository: CatalogRepositoryProtocol) -> None:
        self._repository = repository

    def get_product(self, product_id: int) -> ProductDocument | None:
        """Retourne un produit par product_id ou None s'il n'existe pas."""
        return self._repository.get_by_id(product_id)

    def list_products(
        self,
        *,
        filters: ProductFilter | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> ProductPageResult:
        """Liste les produits pagines avec filtres optionnels."""
        valid_limit, valid_offset = validate_pagination(limit, offset)
        active_filters = filters or ProductFilter()
        return self._repository.list_products(active_filters, limit=valid_limit, offset=valid_offset)

    def search_products(self, query: str, limit: int = 10) -> list[ProductDocument]:
        """Execute une recherche plein texte sur le catalogue."""
        cleaned = query.strip()
        if not cleaned:
            return []
        valid_limit, _ = validate_pagination(limit, 0)
        return self._repository.search_products(cleaned, limit=valid_limit)

    def create_product(self, product: Product) -> ProductDocument:
        """Enregistre un nouveau produit valide par le modele Pydantic Product."""
        created = self._repository.create_product(product)
        logger.info(
            "Product created product_id=%s category=%s price_cents=%s",
            product.product_id,
            product.category.value,
            product.price_cents,
        )
        return created

    def update_product_price(self, product_id: int, price_cents: int) -> ProductDocument:
        """Met a jour le prix d'un produit en gerant automatiquement previous_price_cents."""
        existing = self._repository.get_by_id(product_id)
        if existing is None:
            raise ValueError(f"Produit introuvable : product_id={product_id}")

        new_price, previous_price = validate_price_update(
            new_price_cents=price_cents,
            current_price_cents=existing.product.price_cents,
        )
        updated = self._repository.update_price(product_id, new_price, previous_price)
        if updated is None:
            raise ValueError(f"Produit introuvable lors de la mise a jour : product_id={product_id}")

        logger.info(
            "Product price updated product_id=%s price_cents=%s previous_price_cents=%s",
            product_id,
            new_price,
            previous_price,
        )
        return updated

    def set_product_status(
        self,
        product_id: int,
        status: Literal["active", "inactive"],
    ) -> ProductDocument:
        """Active ou desactive un produit du catalogue public."""
        updated = self._repository.set_status(product_id, status)
        if updated is None:
            raise ValueError(f"Produit introuvable : product_id={product_id}")

        logger.info("Product status updated product_id=%s status=%s", product_id, status)
        return updated
