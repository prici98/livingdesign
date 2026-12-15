"""Tests de bout en bout (E2E) traversant les 4 microservices reels : catalog -> inventory -> payments -> orders.

Couvre les 3 scenarios obligatoires du cahier des charges :
  1. Commande payee (flux nominal complet + validation des contrats Kafka order-created et stock-updated).
  2. Commande refusee (> 3 000 EUR) avec compensation Saga (stock reserve entierement rendu).
  3. Rejeu idempotent de la meme commande (HTTP 200, une seule reservation et un seul paiement).
"""

import json
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator

from services.catalog.app.core.config import get_catalog_settings
from services.catalog.app.main import create_app as create_catalog_app
from services.catalog.app.services.catalog_service import CatalogService
from services.catalog.tests.test_graphql_api import InMemoryCatalogRepository
from services.inventory.app.api.dependencies import get_inventory_service
from services.inventory.app.core.config import get_inventory_settings
from services.inventory.app.events.publisher import build_stock_updated_event
from services.inventory.app.main import create_app as create_inventory_app
from services.inventory.app.services.inventory_service import InventoryService
from services.inventory.tests.test_api import InMemoryInventoryRepository
from services.orders.app.api.dependencies import get_order_saga_service
from services.orders.app.clients.service_clients import PaymentOutcome
from services.orders.app.core.config import get_orders_settings
from services.orders.app.core.exceptions import InsufficientStockError, ProductNotFoundError
from services.orders.app.events.publisher import build_order_created_event
from services.orders.app.main import create_app as create_orders_app
from services.orders.app.models.order import OrderRecord
from services.orders.app.services.order_saga_service import OrderSagaService
from services.orders.tests.test_saga_api import InMemoryOrdersRepository
from services.payments.app.api.dependencies import get_payment_service
from services.payments.app.core.config import get_payments_settings
from services.payments.app.main import create_app as create_payments_app
from services.payments.app.services.payment_service import PaymentService
from services.payments.tests.test_api import InMemoryPaymentRepository

ROOT = Path(__file__).resolve().parents[1]
ORDER_SCHEMA = json.loads((ROOT / "contracts" / "events" / "order-created.schema.json").read_text(encoding="utf-8"))
STOCK_SCHEMA = json.loads((ROOT / "contracts" / "events" / "stock-updated.schema.json").read_text(encoding="utf-8"))
ORDER_VALIDATOR = Draft202012Validator(ORDER_SCHEMA)
STOCK_VALIDATOR = Draft202012Validator(STOCK_SCHEMA)


class _TestClientCatalogAdapter:
    """Appelle reellement l'API GraphQL /graphql de catalog-service."""

    def __init__(self, client: TestClient) -> None:
        self._client = client

    def get_product_price_cents(self, product_id: int) -> int:
        query = "query($id: Int!) { product(id: $id) { productId priceCents status } }"
        res = self._client.post("/graphql", json={"query": query, "variables": {"id": product_id}})
        product = res.json()["data"]["product"]
        if product is None or product["status"] != "ACTIVE":
            raise ProductNotFoundError(product_id)
        return int(product["priceCents"])


class _TestClientInventoryAdapter:
    """Appelle reellement les routes REST /v1/reservations de inventory-service."""

    def __init__(self, client: TestClient) -> None:
        self._client = client

    def reserve(
        self,
        *,
        reservation_id: UUID,
        order_id: int,
        product_id: int,
        warehouse_id: int,
        quantity: int,
    ) -> None:
        res = self._client.post(
            "/v1/reservations",
            json={
                "id": str(reservation_id),
                "order_id": order_id,
                "product_id": product_id,
                "warehouse_id": warehouse_id,
                "quantity": quantity,
            },
        )
        if res.status_code == 409:
            raise InsufficientStockError(product_id, warehouse_id)
        assert res.status_code in (200, 201), res.text

    def commit(self, reservation_id: UUID) -> None:
        res = self._client.post(f"/v1/reservations/{reservation_id}/commit")
        assert res.status_code == 200, res.text

    def release(self, reservation_id: UUID) -> None:
        res = self._client.post(f"/v1/reservations/{reservation_id}/release")
        assert res.status_code == 200, res.text


class _TestClientPaymentsAdapter:
    """Appelle reellement POST /v1/payments de payments-service."""

    def __init__(self, client: TestClient) -> None:
        self._client = client

    def process_payment(
        self,
        *,
        order_id: int,
        amount_cents: int,
        idempotency_key: UUID,
    ) -> PaymentOutcome:
        res = self._client.post(
            "/v1/payments",
            json={"order_id": order_id, "amount_cents": amount_cents},
            headers={"Idempotency-Key": str(idempotency_key)},
        )
        assert res.status_code in (200, 201), res.text
        body = res.json()
        return PaymentOutcome(status=body["status"], failure_reason=body.get("failure_reason"))


class _CapturingPublisher:
    def __init__(self) -> None:
        self.events: list[dict[str, Any]] = []

    def publish_order_created(self, order: OrderRecord) -> dict[str, Any]:
        event = build_order_created_event(order)
        self.events.append(event)
        return event


@pytest.fixture
def e2e_platform():
    # 1. Catalog GraphQL reel (produit 1 = KIVIK a 599,00 EUR)
    catalog_repo = InMemoryCatalogRepository()
    catalog_service = CatalogService(repository=catalog_repo)
    catalog_headers = {"X-API-Key": get_catalog_settings().service_api_key.get_secret_value()}
    catalog_client = TestClient(create_catalog_app(service_factory=lambda: catalog_service), headers=catalog_headers)

    # 2. Inventory REST reel (on ajoute le produit 1 dans l'entrepot 1 avec 20 unites)
    inventory_repo = InMemoryInventoryRepository()
    inventory_repo._stock[(1, 1)] = {"quantity": 20, "reserved": 0, "threshold": 5}
    inventory_app = create_inventory_app()
    inventory_app.dependency_overrides[get_inventory_service] = lambda: InventoryService(repository=inventory_repo)
    inventory_headers = {"X-API-Key": get_inventory_settings().service_api_key.get_secret_value()}
    inventory_client = TestClient(inventory_app, headers=inventory_headers)

    # 3. Payments REST reel (plafond ADR-001 = 300 000 centimes = 3 000 EUR)
    payments_repo = InMemoryPaymentRepository()
    payments_app = create_payments_app()
    payments_app.dependency_overrides[get_payment_service] = lambda: PaymentService(repository=payments_repo)
    payments_headers = {"X-API-Key": get_payments_settings().service_api_key.get_secret_value()}
    payments_client = TestClient(payments_app, headers=payments_headers)

    # 4. Orders REST reel relie aux 3 services precedents
    publisher = _CapturingPublisher()
    orders_repo = InMemoryOrdersRepository()
    orders_service = OrderSagaService(
        repository=orders_repo,
        catalog_client=_TestClientCatalogAdapter(catalog_client),
        inventory_client=_TestClientInventoryAdapter(inventory_client),
        payments_client=_TestClientPaymentsAdapter(payments_client),
        event_publisher=publisher,
    )
    orders_app = create_orders_app()
    orders_app.dependency_overrides[get_order_saga_service] = lambda: orders_service
    orders_headers = {"X-API-Key": get_orders_settings().service_api_key.get_secret_value()}
    orders_client = TestClient(orders_app, headers=orders_headers)

    return orders_client, inventory_client, payments_client, publisher


def test_e2e_paid_order_and_idempotent_replay(e2e_platform) -> None:
    orders_client, inventory_client, payments_client, publisher = e2e_platform
    key = str(uuid4())
    payload = {"customer_id": 42, "items": [{"product_id": 1, "warehouse_id": 1, "quantity": 2}]}

    # 1. Commande payee (2 x 599 EUR = 1 198 EUR <= 3 000 EUR)
    res = orders_client.post("/v1/orders", json=payload, headers={"Idempotency-Key": key})
    assert res.status_code == 201
    order = res.json()
    assert order["status"] == "PAID"
    assert order["total_cents"] == 119_800

    # Le stock physique et disponible doit avoir diminue exactement de 2 (20 -> 18)
    stock = inventory_client.get("/v1/stock/1").json()
    assert stock["total_physical_quantity"] == 18
    assert stock["total_reserved"] == 0
    assert stock["total_available"] == 18

    # Validation stricte des 2 contrats Kafka (order-created & stock-updated)
    assert len(publisher.events) == 1
    ORDER_VALIDATOR.validate(publisher.events[0])
    stock_event = build_stock_updated_event(
        product_id=1,
        warehouse_id=1,
        quantity=18,
        reserved=0,
        low_stock_threshold=5,
    )
    STOCK_VALIDATOR.validate(stock_event)

    # 2. Rejeu idempotent de la meme commande : HTTP 200, stock inchange (18), 1 seul paiement
    replay = orders_client.post("/v1/orders", json=payload, headers={"Idempotency-Key": key})
    assert replay.status_code == 200
    assert replay.json()["id"] == order["id"]
    assert inventory_client.get("/v1/stock/1").json()["total_available"] == 18
    assert len(payments_client.get(f"/v1/payments/order/{order['id']}").json()) == 1


def test_e2e_payment_refused_over_3000_eur_compensates_stock(e2e_platform) -> None:
    orders_client, inventory_client, payments_client, publisher = e2e_platform
    initial_stock = inventory_client.get("/v1/stock/1").json()
    assert initial_stock["total_available"] == 20

    # 6 x 599 EUR = 3 594 EUR > plafond de 3 000 EUR -> paiement refuse -> compensation Saga
    payload = {"customer_id": 42, "items": [{"product_id": 1, "warehouse_id": 1, "quantity": 6}]}
    res = orders_client.post("/v1/orders", json=payload, headers={"Idempotency-Key": str(uuid4())})
    assert res.status_code == 201
    order = res.json()
    assert order["status"] == "PAYMENT_FAILED"

    # Le paiement echoue est trace en base avec AMOUNT_EXCEEDS_LIMIT
    payments = payments_client.get(f"/v1/payments/order/{order['id']}").json()
    assert len(payments) == 1
    assert payments[0]["status"] == "FAILED"
    assert payments[0]["failure_reason"] == "AMOUNT_EXCEEDS_LIMIT"

    # Compensation Saga : le stock disponible est integralement restitue (toujours 20)
    after_stock = inventory_client.get("/v1/stock/1").json()
    assert after_stock["total_physical_quantity"] == 20
    assert after_stock["total_reserved"] == 0
    assert after_stock["total_available"] == 20

    # L'evenement PAYMENT_FAILED respecte aussi le schema Kafka
    ORDER_VALIDATOR.validate(publisher.events[0])
