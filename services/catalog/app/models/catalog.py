"""Entites et structures de requete du domaine Catalog."""

from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from livingdesign_commons.models.product import Category, Product


@dataclass(frozen=True)
class ProductDocument:
    """Enveloppe autour du modele Pydantic partage Product avec la date d'indexation MongoDB."""

    product: Product
    indexed_at: datetime | None = None


@dataclass(frozen=True)
class ProductFilter:
    """Criteres de filtrage multicriteres pour la recherche dans le catalogue."""

    category: Category | None = None
    status: Literal["active", "inactive"] | None = None
    min_price_cents: int | None = None
    max_price_cents: int | None = None
    search: str | None = None


@dataclass(frozen=True)
class ProductPageResult:
    """Resultat pagine renvoye par le repository."""

    items: list[ProductDocument]
    total_count: int
    limit: int
    offset: int

    @property
    def has_next_page(self) -> bool:
        return (self.offset + len(self.items)) < self.total_count
