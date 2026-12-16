"""Resolveurs GraphQL (Query & Mutation) du microservice Catalog."""

import strawberry
from livingdesign_commons.models.product import Product, SoldPer
from strawberry.types import Info

from ..domain.rules import to_domain_category
from ..models.catalog import ProductFilter
from ..schemas.graphql_types import (
    CategoryGQL,
    CreateProductInputGQL,
    ProductFilterInputGQL,
    ProductGQL,
    ProductPageGQL,
    ProductStatusGQL,
)
from ..services.catalog_service import CatalogService
from .permissions import (
    CATALOG_READERS,
    CATALOG_WRITERS,
    allow_public_or_graphql_roles,
    require_graphql_roles,
)


def _get_service(info: Info) -> CatalogService:
    """Recupere l'instance CatalogService injectee dans le contexte GraphQL."""
    return info.context["catalog_service"]


@strawberry.type
class Query:
    @strawberry.field
    def product(self, info: Info, id: int) -> ProductGQL | None:
        """Recherche un produit unique par son product_id (lecture publique ou authentifiee)."""
        allow_public_or_graphql_roles(info, CATALOG_READERS, action="Query.product")
        doc = _get_service(info).get_product(id)
        return ProductGQL.from_document(doc) if doc is not None else None

    @strawberry.field
    def products(
        self,
        info: Info,
        filter: ProductFilterInputGQL | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> ProductPageGQL:
        """Retourne une page de produits avec filtrage multicriteres (lecture publique ou authentifiee)."""
        allow_public_or_graphql_roles(info, CATALOG_READERS, action="Query.products")
        domain_filter = ProductFilter(
            category=to_domain_category(filter.category.name) if filter and filter.category else None,
            status=filter.status.value if filter and filter.status else None,
            min_price_cents=filter.min_price_cents if filter else None,
            max_price_cents=filter.max_price_cents if filter else None,
            search=filter.search if filter else None,
        )
        page = _get_service(info).list_products(filters=domain_filter, limit=limit, offset=offset)
        return ProductPageGQL.from_page(page)

    @strawberry.field
    def categories(self, info: Info) -> list[CategoryGQL]:
        """Liste toutes les categories officielles du catalogue (lecture publique ou authentifiee)."""
        allow_public_or_graphql_roles(info, CATALOG_READERS, action="Query.categories")
        return list(CategoryGQL)

    @strawberry.field
    def search_products(self, info: Info, query: str, limit: int = 10) -> list[ProductGQL]:
        """Recherche textuelle rapide exploitant l'index MongoDB txt_search."""
        allow_public_or_graphql_roles(info, CATALOG_READERS, action="Query.searchProducts")
        docs = _get_service(info).search_products(query=query, limit=limit)
        return [ProductGQL.from_document(doc) for doc in docs]


@strawberry.type
class Mutation:
    @strawberry.mutation
    def create_product(self, info: Info, input: CreateProductInputGQL) -> ProductGQL:
        """Cree un nouveau produit valide par le modele Pydantic livingdesign_commons.Product."""
        require_graphql_roles(info, CATALOG_WRITERS, action="Mutation.createProduct")
        sold_per = None
        if input.sold_per_quantity is not None and input.sold_per_unit is not None:
            sold_per = SoldPer(quantity=input.sold_per_quantity, unit=input.sold_per_unit)

        product = Product(
            product_id=input.product_id,
            source_uid=input.source_uid,
            name=input.name,
            product_type=input.product_type,
            description=input.description,
            category=to_domain_category(input.category.name),
            price_cents=input.price_cents,
            previous_price_cents=input.previous_price_cents,
            sold_per=sold_per,
            status=input.status.value,
            attributes=dict(input.attributes) if isinstance(input.attributes, dict) else {},
        )
        created = _get_service(info).create_product(product)
        return ProductGQL.from_document(created)

    @strawberry.mutation
    def update_product_price(self, info: Info, product_id: int, price_cents: int) -> ProductGQL:
        """Met a jour le prix d'un produit existant."""
        require_graphql_roles(info, CATALOG_WRITERS, action="Mutation.updateProductPrice")
        updated = _get_service(info).update_product_price(product_id=product_id, price_cents=price_cents)
        return ProductGQL.from_document(updated)

    @strawberry.mutation
    def set_product_status(
        self,
        info: Info,
        product_id: int,
        status: ProductStatusGQL,
    ) -> ProductGQL:
        """Active ou desactive un produit du catalogue public."""
        require_graphql_roles(info, CATALOG_WRITERS, action="Mutation.setProductStatus")
        updated = _get_service(info).set_product_status(product_id=product_id, status=status.value)
        return ProductGQL.from_document(updated)


schema = strawberry.Schema(query=Query, mutation=Mutation)
