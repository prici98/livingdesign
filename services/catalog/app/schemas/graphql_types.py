"""Types Strawberry GraphQL strictement alignes sur contracts/graphql/schema.graphql."""

from datetime import datetime
from enum import Enum

import strawberry
from strawberry.scalars import JSON

from ..domain.rules import to_graphql_category_name
from ..models.catalog import ProductDocument, ProductPageResult


@strawberry.enum(name="Category")
class CategoryGQL(Enum):
    LUMINAIRES = "LUMINAIRES"
    CANAPES_FAUTEUILS = "CANAPES_FAUTEUILS"
    LITS_LITERIE = "LITS_LITERIE"
    DECORATION = "DECORATION"
    TEXTILES = "TEXTILES"
    RANGEMENT = "RANGEMENT"
    CUISINE_ARTS_TABLE = "CUISINE_ARTS_TABLE"
    TABLES_CHAISES = "TABLES_CHAISES"
    AUTRES = "AUTRES"


@strawberry.enum(name="ProductStatus")
class ProductStatusGQL(Enum):
    ACTIVE = "active"
    INACTIVE = "inactive"


@strawberry.enum(name="Role")
class RoleGQL(Enum):
    ADMIN = "admin"
    CATALOG_MANAGER = "catalog_manager"
    ANALYST = "analyst"
    LOGISTICS = "logistics"
    SERVICE_ACCOUNT = "service_account"
    CUSTOMER = "customer"


@strawberry.type(name="SoldPer")
class SoldPerGQL:
    quantity: float
    unit: str


@strawberry.type(name="AttributeEntry")
class AttributeEntryGQL:
    name: str
    value: float


@strawberry.type(name="Product")
class ProductGQL:
    product_id: int
    source_uid: str
    name: str
    product_type: str
    description: str
    category: CategoryGQL
    price_cents: int
    previous_price_cents: int | None
    sold_per: SoldPerGQL | None
    status: ProductStatusGQL
    attributes: list[AttributeEntryGQL]
    raw_attributes: JSON | None
    indexed_at: datetime | None

    @classmethod
    def from_document(cls, doc: ProductDocument) -> "ProductGQL":
        p = doc.product
        sold_per = SoldPerGQL(quantity=p.sold_per.quantity, unit=p.sold_per.unit) if p.sold_per else None
        attr_entries = [AttributeEntryGQL(name=k, value=float(v)) for k, v in p.attributes.items()]
        return cls(
            product_id=p.product_id,
            source_uid=p.source_uid,
            name=p.name,
            product_type=p.product_type,
            description=p.description,
            category=CategoryGQL[to_graphql_category_name(p.category)],
            price_cents=p.price_cents,
            previous_price_cents=p.previous_price_cents,
            sold_per=sold_per,
            status=ProductStatusGQL(p.status),
            attributes=attr_entries,
            raw_attributes=p.attributes,
            indexed_at=doc.indexed_at,
        )


@strawberry.input(name="ProductFilterInput")
class ProductFilterInputGQL:
    category: CategoryGQL | None = None
    status: ProductStatusGQL | None = None
    min_price_cents: int | None = None
    max_price_cents: int | None = None
    search: str | None = None


@strawberry.type(name="ProductPage")
class ProductPageGQL:
    items: list[ProductGQL]
    total_count: int
    limit: int
    offset: int
    has_next_page: bool

    @classmethod
    def from_page(cls, page: ProductPageResult) -> "ProductPageGQL":
        return cls(
            items=[ProductGQL.from_document(doc) for doc in page.items],
            total_count=page.total_count,
            limit=page.limit,
            offset=page.offset,
            has_next_page=page.has_next_page,
        )


@strawberry.input(name="CreateProductInput")
class CreateProductInputGQL:
    product_id: int
    source_uid: str
    name: str
    product_type: str
    description: str
    category: CategoryGQL
    price_cents: int
    previous_price_cents: int | None = None
    sold_per_quantity: float | None = None
    sold_per_unit: str | None = None
    status: ProductStatusGQL = ProductStatusGQL.ACTIVE
    attributes: JSON | None = None
