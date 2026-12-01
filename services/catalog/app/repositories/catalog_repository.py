"""Couche d'acces aux donnees MongoDB pour la collection catalog."""

from datetime import UTC, datetime
from typing import Any, Literal, Protocol

from livingdesign_commons.models.product import Product
from pymongo.collection import Collection
from pymongo.errors import DuplicateKeyError

from ..models.catalog import ProductDocument, ProductFilter, ProductPageResult


class CatalogRepositoryProtocol(Protocol):
    """Interface abstraite du repository Catalog (principe d'inversion des dependances)."""

    def get_by_id(self, product_id: int) -> ProductDocument | None:
        ...

    def list_products(self, filters: ProductFilter, limit: int, offset: int) -> ProductPageResult:
        ...

    def search_products(self, query: str, limit: int) -> list[ProductDocument]:
        ...

    def create_product(self, product: Product) -> ProductDocument:
        ...

    def update_price(
        self,
        product_id: int,
        price_cents: int,
        previous_price_cents: int | None,
    ) -> ProductDocument | None:
        ...

    def set_status(
        self,
        product_id: int,
        status: Literal["active", "inactive"],
    ) -> ProductDocument | None:
        ...


def _doc_to_entity(doc: dict[str, Any]) -> ProductDocument:
    """Convertit un document MongoDB brut en ProductDocument valide par Pydantic."""
    clean = {k: v for k, v in doc.items() if k not in ("_id", "indexed_at")}
    product = Product.model_validate(clean)
    return ProductDocument(product=product, indexed_at=doc.get("indexed_at"))


class MongoCatalogRepository:
    """Implementation MongoDB du repository Catalog (collection livingdesign.catalog)."""

    def __init__(self, collection: Collection) -> None:
        self._collection = collection

    def get_by_id(self, product_id: int) -> ProductDocument | None:
        doc = self._collection.find_one({"product_id": product_id})
        return _doc_to_entity(doc) if doc is not None else None

    def list_products(self, filters: ProductFilter, limit: int, offset: int) -> ProductPageResult:
        mongo_query: dict[str, Any] = {}
        if filters.category is not None:
            mongo_query["category"] = filters.category.value
        if filters.status is not None:
            mongo_query["status"] = filters.status

        price_filter: dict[str, int] = {}
        if filters.min_price_cents is not None:
            price_filter["$gte"] = filters.min_price_cents
        if filters.max_price_cents is not None:
            price_filter["$lte"] = filters.max_price_cents
        if price_filter:
            mongo_query["price_cents"] = price_filter

        if filters.search:
            mongo_query["$text"] = {"$search": filters.search}

        total = self._collection.count_documents(mongo_query)
        cursor = self._collection.find(mongo_query).sort("product_id", 1).skip(offset).limit(limit)
        items = [_doc_to_entity(doc) for doc in cursor]
        return ProductPageResult(items=items, total_count=total, limit=limit, offset=offset)

    def search_products(self, query: str, limit: int) -> list[ProductDocument]:
        """Exploite l'index textuel pondere txt_search (name: 3, product_type: 3, description: 1)."""
        cursor = (
            self._collection.find(
                {"$text": {"$search": query}},
                {"score": {"$meta": "textScore"}},
            )
            .sort([("score", {"$meta": "textScore"})])
            .limit(limit)
        )
        return [_doc_to_entity(doc) for doc in cursor]

    def create_product(self, product: Product) -> ProductDocument:
        indexed_at = datetime.now(UTC)
        payload = product.model_dump(mode="python")
        payload["category"] = product.category.value
        payload["indexed_at"] = indexed_at
        # Intercepte les doublons sur l'index unique uq_product_id pour renvoyer une erreur claire.
        try:
            self._collection.insert_one(payload)
        except DuplicateKeyError as exc:
            raise ValueError(f"Un produit avec product_id={product.product_id} existe deja.") from exc
        return ProductDocument(product=product, indexed_at=indexed_at)

    def update_price(
        self,
        product_id: int,
        price_cents: int,
        previous_price_cents: int | None,
    ) -> ProductDocument | None:
        updated = self._collection.find_one_and_update(
            {"product_id": product_id},
            {"$set": {"price_cents": price_cents, "previous_price_cents": previous_price_cents}},
            return_document=True,
        )
        return _doc_to_entity(updated) if updated is not None else None

    def set_status(
        self,
        product_id: int,
        status: Literal["active", "inactive"],
    ) -> ProductDocument | None:
        updated = self._collection.find_one_and_update(
            {"product_id": product_id},
            {"$set": {"status": status}},
            return_document=True,
        )
        return _doc_to_entity(updated) if updated is not None else None
