"""Tests de bout en bout de l'orchestrateur Saga Orders et conformite du contrat Kafka order-created."""

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator
from livingdesign_commons.security import create_access_token

from services.orders.app.api.dependencies import get_order_saga_service
from services.orders.app.clients.service_clients import PaymentOutcome
from services.orders.app.core.config import get_orders_settings
from services.orders.app.core.exceptions import CircuitBreakerOpenError
from services.orders.app.events.publisher import build_order_created_event
from services.orders.app.main import create_app
from services.orders.app.models.order import OrderItemRecord, OrderRecord, OrdersSummary, OrderStatus
from services.orders.app.services.order_saga_service import OrderSagaService

ROOT = Path(__file__).resolve().parents[3]
SCHEMA_PATH = ROOT / "contracts" / "events" / "order-created.schema.json"
ORDER_CREATED_SCHEMA = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
ORDER_EVENT_VALIDATOR = Draft202012Validator(ORDER_CREATED_SCHEMA)


class InMemoryOrdersRepository:
    def __init__(self) -> None:
        self._orders: dict[int, OrderRecord] = {}
        self._by_key: dict[UUID, int] = {}
        self._next_id = 1

    def find_by_idempotency_key(self, idempotency_key: UUID) -> OrderRecord | None:
        oid = self._by_key.get(idempotency_key)
        return self._orders.get(oid) if oid is not None else None

    def create_order_atomic(
        self,
        *,
        idempotency_key: UUID,
        customer_id: int,
        status: OrderStatus,
        items: list[OrderItemRecord],
    ) -> OrderRecord:
        total = sum(i.quantity * i.unit_price_cents for i in items)
        record = OrderRecord(
            id=self._next_id,
            customer_id=customer_id,
            status=status,
            total_cents=total,
            created_at=datetime.now(UTC),
            items=items,
        )
        self._orders[record.id] = record
        self._by_key[idempotency_key] = record.id
        self._next_id += 1
        return record

    def update_status(self, order_id: int, status: OrderStatus) -> OrderRecord:
        current = self._orders[order_id]
        updated = OrderRecord(
            id=current.id,
            customer_id=current.customer_id,
            status=status,
            total_cents=current.total_cents,
            created_at=current.created_at,
            items=current.items,
        )
        self._orders[order_id] = updated
        return updated

    def get_by_id(self, order_id: int) -> OrderRecord | None:
        return self._orders.get(order_id)

    def list_orders(
        self,
        *,
        customer_id: int | None = None,
        status: OrderStatus | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> list[OrderRecord]:
        items = list(self._orders.values())
        if customer_id is not None:
            items = [o for o in items if o.customer_id == customer_id]
        if status is not None:
            items = [o for o in items if o.status == status]
        items.sort(key=lambda o: (o.created_at, o.id), reverse=True)
        return items[offset : offset + limit]

    def count_orders(
        self,
        *,
        customer_id: int | None = None,
        status: OrderStatus | None = None,
    ) -> int:
        return self.summarize_orders(customer_id=customer_id, status=status).total_count

    def summarize_orders(
        self,
        *,
        customer_id: int | None = None,
        status: OrderStatus | None = None,
    ) -> OrdersSummary:
        items = list(self._orders.values())
        if customer_id is not None:
            items = [o for o in items if o.customer_id == customer_id]
        if status is not None:
            items = [o for o in items if o.status == status]
        paid_statuses = {
            OrderStatus.PAID,
            OrderStatus.PREPARING,
            OrderStatus.SHIPPED,
            OrderStatus.DELIVERED,
        }
        paid = [o for o in items if o.status in paid_statuses]
        failed = [o for o in items if o.status == OrderStatus.PAYMENT_FAILED]
        return OrdersSummary(
            total_count=len(items),
            paid_count=len(paid),
            failed_count=len(failed),
            paid_revenue_cents=sum(o.total_cents for o in paid),
        )


class FakeCatalogClient:
    def __init__(self, prices: dict[int, int]) -> None:
        self._prices = prices

    def get_product_price_cents(self, product_id: int) -> int:
        return self._prices[product_id]


class FakeInventoryClient:
    def __init__(self, *, fail_with_cb: bool = False) -> None:
        self.reserved: list[UUID] = []
        self.committed: list[UUID] = []
        self.released: list[UUID] = []
        self._fail_with_cb = fail_with_cb

    def reserve(
        self,
        *,
        reservation_id: UUID,
        order_id: int,
        product_id: int,
        warehouse_id: int,
        quantity: int,
    ) -> None:
        if self._fail_with_cb:
            raise CircuitBreakerOpenError("inventory-service")
        self.reserved.append(reservation_id)

    def commit(self, reservation_id: UUID) -> None:
        self.committed.append(reservation_id)

    def release(self, reservation_id: UUID) -> None:
        self.released.append(reservation_id)


class FakePaymentsClient:
    def __init__(self, *, max_amount_cents: int = 300_000) -> None:
        self._max = max_amount_cents
        self.calls = 0

    def process_payment(
        self,
        *,
        order_id: int,
        amount_cents: int,
        idempotency_key: UUID,
    ) -> PaymentOutcome:
        self.calls += 1
        if amount_cents > self._max:
            return PaymentOutcome(status="FAILED", failure_reason="AMOUNT_EXCEEDS_LIMIT")
        return PaymentOutcome(status="SUCCESS", failure_reason=None)


class FakeEventPublisher:
    def __init__(self) -> None:
        self.published: list[dict[str, Any]] = []

    def publish_order_created(self, order: OrderRecord) -> dict[str, Any]:
        event = build_order_created_event(order)
        self.published.append(event)
        return event


@pytest.fixture
def saga_env():
    repo = InMemoryOrdersRepository()
    catalog = FakeCatalogClient(prices={1042: 14_900, 9999: 400_000})
    inventory = FakeInventoryClient()
    payments = FakePaymentsClient()
    publisher = FakeEventPublisher()
    service = OrderSagaService(
        repository=repo,
        catalog_client=catalog,
        inventory_client=inventory,
        payments_client=payments,
        event_publisher=publisher,
    )
    app = create_app()
    app.dependency_overrides[get_order_saga_service] = lambda: service
    api_key = get_orders_settings().service_api_key.get_secret_value()
    return TestClient(app, headers={"X-API-Key": api_key}), inventory, payments, publisher


def test_saga_paid_order_commits_stock_and_validates_kafka_schema(saga_env) -> None:
    client, inventory, payments, publisher = saga_env
    key = str(uuid4())
    payload = {"customer_id": 42, "items": [{"product_id": 1042, "quantity": 2, "warehouse_id": 1}]}

    response = client.post("/v1/orders", json=payload, headers={"Idempotency-Key": key})
    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "PAID"
    assert body["total_cents"] == 29_800
    assert len(inventory.reserved) == 1
    assert len(inventory.committed) == 1
    assert len(inventory.released) == 0

    # L'evenement Kafka order-created doit respecter strictement contracts/events/order-created.schema.json
    assert len(publisher.published) == 1
    ORDER_EVENT_VALIDATOR.validate(publisher.published[0])

    # Rejeu idempotent : 200 OK, aucune nouvelle reservation ni nouveau paiement
    replay = client.post("/v1/orders", json=payload, headers={"Idempotency-Key": key})
    assert replay.status_code == 200
    assert replay.json()["id"] == body["id"]
    assert len(inventory.reserved) == 1
    assert payments.calls == 1


def test_saga_payment_failed_compensates_stock_and_validates_kafka_schema(saga_env) -> None:
    client, inventory, _, publisher = saga_env
    key = str(uuid4())
    # Produit 9999 a 4 000 EUR > plafond de 3 000 EUR
    payload = {"customer_id": 42, "items": [{"product_id": 9999, "quantity": 1, "warehouse_id": 1}]}

    response = client.post("/v1/orders", json=payload, headers={"Idempotency-Key": key})
    assert response.status_code == 201
    assert response.json()["status"] == "PAYMENT_FAILED"
    assert len(inventory.reserved) == 1
    assert len(inventory.committed) == 0
    assert len(inventory.released) == 1

    # L'evenement PAYMENT_FAILED doit aussi respecter strictement order-created.schema.json
    ORDER_EVENT_VALIDATOR.validate(publisher.published[0])


def test_circuit_breaker_open_returns_503_problem_details() -> None:
    repo = InMemoryOrdersRepository()
    service = OrderSagaService(
        repository=repo,
        catalog_client=FakeCatalogClient(prices={1042: 14_900}),
        inventory_client=FakeInventoryClient(fail_with_cb=True),
        payments_client=FakePaymentsClient(),
        event_publisher=FakeEventPublisher(),
    )
    app = create_app()
    app.dependency_overrides[get_order_saga_service] = lambda: service
    api_key = get_orders_settings().service_api_key.get_secret_value()
    client = TestClient(app, headers={"X-API-Key": api_key})

    response = client.post(
        "/v1/orders",
        json={"customer_id": 42, "items": [{"product_id": 1042, "quantity": 1, "warehouse_id": 1}]},
        headers={"Idempotency-Key": str(uuid4())},
    )
    assert response.status_code == 503
    assert response.headers["content-type"].startswith("application/problem+json")


def test_list_get_and_health_endpoints(saga_env) -> None:
    client, _, _, _ = saga_env
    assert client.get("/health").status_code == 200

    client.post(
        "/v1/orders",
        json={"customer_id": 10, "items": [{"product_id": 1042, "quantity": 1, "warehouse_id": 1}]},
        headers={"Idempotency-Key": str(uuid4())},
    )
    assert len(client.get("/v1/orders?customer_id=10").json()) == 1
    assert client.get("/v1/orders/1").status_code == 200
    assert client.get("/v1/orders/9999").status_code == 404


def test_orders_rbac_401_403_and_201() -> None:
    repo = InMemoryOrdersRepository()
    service = OrderSagaService(
        repository=repo,
        catalog_client=FakeCatalogClient(prices={1042: 14_900}),
        inventory_client=FakeInventoryClient(),
        payments_client=FakePaymentsClient(),
        event_publisher=FakeEventPublisher(),
    )
    app = create_app()
    app.dependency_overrides[get_order_saga_service] = lambda: service
    anon_client = TestClient(app)

    secret = get_orders_settings().jwt_secret.get_secret_value()
    payload = {"customer_id": 42, "items": [{"product_id": 1042, "quantity": 1, "warehouse_id": 1}]}

    # Sans jeton -> 401
    no_tok = anon_client.post("/v1/orders", json=payload, headers={"Idempotency-Key": str(uuid4())})
    assert no_tok.status_code == 401
    assert no_tok.headers["content-type"].startswith("application/problem+json")

    # Jeton expire -> 401
    expired = create_access_token(subject="1", roles=["admin"], secret=secret, expires_minutes=-5)
    exp_res = anon_client.post(
        "/v1/orders",
        json=payload,
        headers={"Authorization": f"Bearer {expired}", "Idempotency-Key": str(uuid4())},
    )
    assert exp_res.status_code == 401

    # Mauvais role (analyst) sur POST /v1/orders -> 403, mais GET /v1/orders -> 200
    analyst_tok = create_access_token(subject="2", roles=["analyst"], secret=secret)
    forbidden = anon_client.post(
        "/v1/orders",
        json=payload,
        headers={"Authorization": f"Bearer {analyst_tok}", "Idempotency-Key": str(uuid4())},
    )
    assert forbidden.status_code == 403
    assert forbidden.headers["content-type"].startswith("application/problem+json")
    assert anon_client.get("/v1/orders", headers={"Authorization": f"Bearer {analyst_tok}"}).status_code == 200

    # Bon role (admin) -> 201
    admin_tok = create_access_token(subject="1", roles=["admin"], secret=secret)
    ok = anon_client.post(
        "/v1/orders",
        json=payload,
        headers={"Authorization": f"Bearer {admin_tok}", "Idempotency-Key": str(uuid4())},
    )
    assert ok.status_code == 201


def test_orders_customer_role_can_only_create_and_read_own_orders() -> None:
    repo = InMemoryOrdersRepository()
    service = OrderSagaService(
        repository=repo,
        catalog_client=FakeCatalogClient(prices={1042: 14_900}),
        inventory_client=FakeInventoryClient(),
        payments_client=FakePaymentsClient(),
        event_publisher=FakeEventPublisher(),
    )
    app = create_app()
    app.dependency_overrides[get_order_saga_service] = lambda: service
    client = TestClient(app)
    secret = get_orders_settings().jwt_secret.get_secret_value()

    cust1_headers = {
        "Authorization": f"Bearer {create_access_token(subject='10', roles=['customer'], secret=secret, customer_id=1)}"
    }
    cust2_headers = {
        "Authorization": f"Bearer {create_access_token(subject='11', roles=['customer'], secret=secret, customer_id=2)}"
    }

    # Client 1 cree une commande pour lui-meme -> 201
    own_order = client.post(
        "/v1/orders",
        json={"customer_id": 1, "items": [{"product_id": 1042, "quantity": 1, "warehouse_id": 1}]},
        headers={**cust1_headers, "Idempotency-Key": str(uuid4())},
    )
    assert own_order.status_code == 201
    order1_id = own_order.json()["id"]

    # Client 2 cree sa propre commande -> 201
    other_order = client.post(
        "/v1/orders",
        json={"customer_id": 2, "items": [{"product_id": 1042, "quantity": 2, "warehouse_id": 1}]},
        headers={**cust2_headers, "Idempotency-Key": str(uuid4())},
    )
    assert other_order.status_code == 201
    order2_id = other_order.json()["id"]

    # Client 1 tente de commander pour Client 2 -> 403 Forbidden
    spoof_create = client.post(
        "/v1/orders",
        json={"customer_id": 2, "items": [{"product_id": 1042, "quantity": 1, "warehouse_id": 1}]},
        headers={**cust1_headers, "Idempotency-Key": str(uuid4())},
    )
    assert spoof_create.status_code == 403
    assert spoof_create.headers["content-type"].startswith("application/problem+json")

    # Client 1 liste GET /v1/orders sans filtre -> recoit uniquement ses commandes
    list_res = client.get("/v1/orders", headers=cust1_headers)
    assert list_res.status_code == 200
    assert [o["id"] for o in list_res.json()] == [order1_id]

    # Client 1 filtre ?customer_id=2 -> 403 Forbidden
    assert client.get("/v1/orders?customer_id=2", headers=cust1_headers).status_code == 403

    # Client 1 lit sa commande par ID -> 200, lit la commande du Client 2 -> 403
    assert client.get(f"/v1/orders/{order1_id}", headers=cust1_headers).status_code == 200
    assert client.get(f"/v1/orders/{order2_id}", headers=cust1_headers).status_code == 403

    # Un compte customer sans customer_id dans le JWT -> 403
    orphan_headers = {
        "Authorization": f"Bearer {create_access_token(subject='12', roles=['customer'], secret=secret)}"
    }
    assert client.get("/v1/orders", headers=orphan_headers).status_code == 403


def test_list_orders_pagination_and_total_count_header() -> None:
    repo = InMemoryOrdersRepository()
    service = OrderSagaService(
        repository=repo,
        catalog_client=FakeCatalogClient(prices={1042: 10_000}),
        inventory_client=FakeInventoryClient(),
        payments_client=FakePaymentsClient(),
        event_publisher=FakeEventPublisher(),
    )
    app = create_app()
    app.dependency_overrides[get_order_saga_service] = lambda: service
    client = TestClient(app)
    secret = get_orders_settings().jwt_secret.get_secret_value()
    admin_headers = {
        "Authorization": f"Bearer {create_access_token(subject='1', roles=['admin'], secret=secret)}"
    }
    cust1_headers = {
        "Authorization": f"Bearer {create_access_token(subject='10', roles=['customer'], secret=secret, customer_id=1)}"
    }

    # Cree 5 commandes (3 pour client #1, 2 pour client #2)
    for cid in (1, 1, 1, 2, 2):
        res = client.post(
            "/v1/orders",
            json={"customer_id": cid, "items": [{"product_id": 1042, "quantity": 1, "warehouse_id": 1}]},
            headers={**admin_headers, "Idempotency-Key": str(uuid4())},
        )
        assert res.status_code == 201

    page1 = client.get("/v1/orders?limit=2&offset=0", headers=admin_headers)
    assert page1.status_code == 200
    assert page1.headers.get("X-Total-Count") == "5"
    assert page1.headers.get("X-Paid-Count") == "5"
    assert page1.headers.get("X-Failed-Count") == "0"
    assert page1.headers.get("X-Paid-Revenue-Cents") == "50000"
    assert len(page1.json()) == 2

    page3 = client.get("/v1/orders?limit=2&offset=4", headers=admin_headers)
    assert page3.status_code == 200
    assert page3.headers.get("X-Total-Count") == "5"
    assert page3.headers.get("X-Paid-Revenue-Cents") == "50000"
    assert len(page3.json()) == 1

    # Le total et les KPIs sont aussi filtres par client pour un role customer
    cust_page = client.get("/v1/orders?limit=2&offset=0", headers=cust1_headers)
    assert cust_page.status_code == 200
    assert cust_page.headers.get("X-Total-Count") == "3"
    assert cust_page.headers.get("X-Paid-Count") == "3"
    assert cust_page.headers.get("X-Paid-Revenue-Cents") == "30000"
    assert len(cust_page.json()) == 2
