"""Tests d'API GraphQL du microservice Catalog avec repository en memoire."""

from datetime import UTC, datetime
from typing import Literal

import pytest
from fastapi.testclient import TestClient
from livingdesign_commons.models.product import Category, Product
from livingdesign_commons.security import create_access_token

from services.catalog.app.core.config import get_catalog_settings
from services.catalog.app.main import create_app
from services.catalog.app.models.catalog import ProductDocument, ProductFilter, ProductPageResult
from services.catalog.app.services.catalog_service import CatalogService


class InMemoryCatalogRepository:
    """Double de test en memoire implementant CatalogRepositoryProtocol."""

    def __init__(self) -> None:
        now = datetime.now(UTC)
        self._items: dict[int, ProductDocument] = {
            1: ProductDocument(
                product=Product(
                    product_id=1,
                    source_uid="IKEA-001",
                    name="KIVIK",
                    product_type="Canape 3 places",
                    description="Canape confortable avec accoudoirs larges",
                    category=Category.CANAPES,
                    price_cents=59_900,
                    status="active",
                    attributes={"width_cm": 228, "seat_height_cm": 45},
                ),
                indexed_at=now,
            ),
            2: ProductDocument(
                product=Product(
                    product_id=2,
                    source_uid="IKEA-002",
                    name="HEKTAR",
                    product_type="Lampe de travail",
                    description="Lampe industrielle gris fonce",
                    category=Category.LUMINAIRES,
                    price_cents=4_990,
                    status="active",
                    attributes={"power_w": 8.6},
                ),
                indexed_at=now,
            ),
        }

    def get_by_id(self, product_id: int) -> ProductDocument | None:
        return self._items.get(product_id)

    def list_products(self, filters: ProductFilter, limit: int, offset: int) -> ProductPageResult:
        matched: list[ProductDocument] = []
        for doc in self._items.values():
            p = doc.product
            if filters.category is not None and p.category != filters.category:
                continue
            if filters.status is not None and p.status != filters.status:
                continue
            if filters.min_price_cents is not None and p.price_cents < filters.min_price_cents:
                continue
            if filters.max_price_cents is not None and p.price_cents > filters.max_price_cents:
                continue
            if filters.search:
                haystack = f"{p.name} {p.product_type} {p.description}".lower()
                if filters.search.lower() not in haystack:
                    continue
            matched.append(doc)

        matched.sort(key=lambda d: d.product.product_id)
        page_items = matched[offset : offset + limit]
        return ProductPageResult(items=page_items, total_count=len(matched), limit=limit, offset=offset)

    def search_products(self, query: str, limit: int) -> list[ProductDocument]:
        q = query.lower()
        found = [
            doc
            for doc in self._items.values()
            if q in f"{doc.product.name} {doc.product.product_type} {doc.product.description}".lower()
        ]
        return found[:limit]

    def create_product(self, product: Product) -> ProductDocument:
        if product.product_id in self._items:
            raise ValueError(f"Un produit avec product_id={product.product_id} existe deja.")
        doc = ProductDocument(product=product, indexed_at=datetime.now(UTC))
        self._items[product.product_id] = doc
        return doc

    def update_price(
        self,
        product_id: int,
        price_cents: int,
        previous_price_cents: int | None,
    ) -> ProductDocument | None:
        doc = self._items.get(product_id)
        if doc is None:
            return None
        updated_product = doc.product.model_copy(
            update={"price_cents": price_cents, "previous_price_cents": previous_price_cents}
        )
        updated_doc = ProductDocument(product=updated_product, indexed_at=doc.indexed_at)
        self._items[product_id] = updated_doc
        return updated_doc

    def set_status(
        self,
        product_id: int,
        status: Literal["active", "inactive"],
    ) -> ProductDocument | None:
        doc = self._items.get(product_id)
        if doc is None:
            return None
        updated_product = doc.product.model_copy(update={"status": status})
        updated_doc = ProductDocument(product=updated_product, indexed_at=doc.indexed_at)
        self._items[product_id] = updated_doc
        return updated_doc


def _auth_header(roles: list[str], *, subject: str = "1") -> dict[str, str]:
    secret = get_catalog_settings().jwt_secret.get_secret_value()
    token = create_access_token(subject=subject, roles=roles, secret=secret)
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def raw_client() -> TestClient:
    repo = InMemoryCatalogRepository()
    service = CatalogService(repository=repo)
    app = create_app(service_factory=lambda: service)
    return TestClient(app)


@pytest.fixture
def client(raw_client: TestClient) -> TestClient:
    raw_client.headers.update(_auth_header(["admin"]))
    return raw_client


def test_health_endpoint(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "healthy"}


def test_query_product_and_categories(client: TestClient) -> None:
    query = """
    query {
      categories
      product(id: 1) {
        productId
        name
        category
        priceCents
        attributes { name value }
      }
    }
    """
    response = client.post("/graphql", json={"query": query})
    assert response.status_code == 200
    data = response.json()["data"]
    assert len(data["categories"]) == 9
    assert data["product"]["name"] == "KIVIK"
    assert data["product"]["category"] == "CANAPES_FAUTEUILS"
    assert len(data["product"]["attributes"]) == 2


def test_query_products_with_filter_and_search(client: TestClient) -> None:
    query = """
    query {
      products(filter: { category: LUMINAIRES, maxPriceCents: 10000 }) {
        totalCount
        hasNextPage
        items { productId name }
      }
      searchProducts(query: "canape") {
        productId
        name
      }
    }
    """
    response = client.post("/graphql", json={"query": query})
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["products"]["totalCount"] == 1
    assert data["products"]["items"][0]["name"] == "HEKTAR"
    assert len(data["searchProducts"]) == 1
    assert data["searchProducts"][0]["name"] == "KIVIK"


def test_mutations_create_update_price_and_status(client: TestClient) -> None:
    create_mutation = """
    mutation {
      createProduct(input: {
        productId: 3,
        sourceUid: "IKEA-003",
        name: "BILLY",
        productType: "Bibliotheque",
        description: "Bibliotheque blanche modulable",
        category: RANGEMENT,
        priceCents: 7900,
        attributes: { height_cm: 202 }
      }) {
        productId
        name
        category
        status
      }
    }
    """
    created = client.post("/graphql", json={"query": create_mutation})
    assert created.status_code == 200
    assert created.json()["data"]["createProduct"]["name"] == "BILLY"

    price_mutation = """
    mutation {
      updateProductPrice(productId: 1, priceCents: 49900) {
        priceCents
        previousPriceCents
      }
    }
    """
    updated_price = client.post("/graphql", json={"query": price_mutation})
    assert updated_price.status_code == 200
    assert updated_price.json()["data"]["updateProductPrice"] == {
        "priceCents": 49_900,
        "previousPriceCents": 59_900,
    }

    status_mutation = """
    mutation {
      setProductStatus(productId: 1, status: INACTIVE) {
        productId
        status
      }
    }
    """
    updated_status = client.post("/graphql", json={"query": status_mutation})
    assert updated_status.status_code == 200
    assert updated_status.json()["data"]["setProductStatus"]["status"] == "INACTIVE"


def test_graphql_rbac_allows_public_read_and_enforces_401_403_on_mutations(raw_client: TestClient) -> None:
    secret = get_catalog_settings().jwt_secret.get_secret_value()

    # 1. Sans jeton -> lecture catalogue publique autorisee (clients non connectes), mutation refusee (401)
    public_read = raw_client.post("/graphql", json={"query": "query { categories }"})
    assert public_read.status_code == 200
    assert public_read.json().get("errors") is None
    assert len(public_read.json()["data"]["categories"]) == 9

    unauth_mutation = raw_client.post(
        "/graphql",
        json={"query": "mutation { updateProductPrice(productId: 1, priceCents: 19900) { priceCents } }"},
    )
    assert unauth_mutation.status_code == 200
    assert unauth_mutation.json()["errors"][0]["extensions"]["code"] == "UNAUTHENTICATED"

    # 2. Jeton expire sur une query -> UNAUTHENTICATED (401) meme sur la lecture
    expired = create_access_token(subject="cust-1", roles=["customer"], secret=secret, expires_minutes=-5)
    expired_read = raw_client.post(
        "/graphql",
        json={"query": "query { categories }"},
        headers={"Authorization": f"Bearer {expired}"},
    )
    assert expired_read.json()["errors"][0]["extensions"]["code"] == "UNAUTHENTICATED"

    # 3. Role customer -> lecture autorisee mais mutation refusee (FORBIDDEN / 403)
    customer_headers = _auth_header(["customer"], subject="cust-1")
    cust_read = raw_client.post(
        "/graphql",
        json={"query": "query { product(id: 1) { name } }"},
        headers=customer_headers,
    )
    assert cust_read.json().get("errors") is None
    assert cust_read.json()["data"]["product"]["name"] == "KIVIK"

    cust_write = raw_client.post(
        "/graphql",
        json={"query": "mutation { setProductStatus(productId: 1, status: INACTIVE) { status } }"},
        headers=customer_headers,
    )
    assert cust_write.json()["errors"][0]["extensions"]["code"] == "FORBIDDEN"

    # 4. Role analyst -> lecture autorisee mais mutation refusee (FORBIDDEN / 403)
    analyst_headers = _auth_header(["analyst"], subject="analyst-1")
    read_ok = raw_client.post("/graphql", json={"query": "query { categories }"}, headers=analyst_headers)
    assert read_ok.json().get("errors") is None
    assert len(read_ok.json()["data"]["categories"]) == 9

    write_denied = raw_client.post(
        "/graphql",
        json={"query": "mutation { updateProductPrice(productId: 1, priceCents: 19900) { priceCents } }"},
        headers=analyst_headers,
    )
    assert write_denied.json()["errors"][0]["extensions"]["code"] == "FORBIDDEN"

    # 5. Role catalog_manager -> mutation autorisee
    mgr_headers = _auth_header(["catalog_manager"], subject="cm-1")
    write_ok = raw_client.post(
        "/graphql",
        json={"query": "mutation { updateProductPrice(productId: 1, priceCents: 44900) { priceCents } }"},
        headers=mgr_headers,
    )
    assert write_ok.json().get("errors") is None
    assert write_ok.json()["data"]["updateProductPrice"]["priceCents"] == 44_900

    # 6. X-API-Key (service_account, ex. orders -> catalog) -> lecture autorisee, mutation interdite
    api_key = get_catalog_settings().service_api_key.get_secret_value()
    svc_read = raw_client.post(
        "/graphql",
        json={"query": "query { product(id: 1) { productId priceCents } }"},
        headers={"X-API-Key": api_key},
    )
    assert svc_read.json().get("errors") is None
    assert svc_read.json()["data"]["product"]["priceCents"] == 44_900

    svc_write = raw_client.post(
        "/graphql",
        json={"query": "mutation { setProductStatus(productId: 1, status: INACTIVE) { status } }"},
        headers={"X-API-Key": api_key},
    )
    assert svc_write.json()["errors"][0]["extensions"]["code"] == "FORBIDDEN"
