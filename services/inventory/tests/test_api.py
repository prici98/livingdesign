"""Tests d'API HTTP du microservice Inventory avec repository en memoire."""

from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from livingdesign_commons.security import create_access_token

from services.inventory.app.api.dependencies import get_inventory_service
from services.inventory.app.core.config import get_inventory_settings
from services.inventory.app.core.exceptions import (
    InsufficientStockError,
    InvalidReservationTransitionError,
    InvalidStockQuantityError,
    ProductStockNotFoundError,
    ReservationNotFoundError,
    StockAlreadyExistsError,
    WarehouseNotFoundError,
)
from services.inventory.app.domain.rules import (
    TransitionOutcome,
    calculate_available,
    can_reserve,
    evaluate_reservation_transition,
)
from services.inventory.app.main import create_app
from services.inventory.app.models.inventory import (
    LowStockAlertRecord,
    ReservationRecord,
    ReservationStatus,
    WarehouseFillRateRecord,
    WarehouseRecord,
    WarehouseStatus,
    WarehouseStockItemRecord,
)
from services.inventory.app.services.inventory_service import InventoryService


class InMemoryInventoryRepository:
    """Double de test en memoire implementant InventoryRepositoryProtocol."""

    def __init__(self) -> None:
        self._warehouses = [
            WarehouseRecord(id=1, name="Entrepot Nord - Lille", city="Lille", capacity_units=1000),
            WarehouseRecord(id=2, name="Entrepot Sud - Lyon", city="Lyon", capacity_units=500),
        ]
        # (product_id, warehouse_id) -> {"quantity": int, "reserved": int, "threshold": int}
        self._stock: dict[tuple[int, int], dict[str, int]] = {
            (1042, 1): {"quantity": 20, "reserved": 2, "threshold": 5},
            (1042, 2): {"quantity": 10, "reserved": 0, "threshold": 5},
            (99, 1): {"quantity": 3, "reserved": 1, "threshold": 5},
        }
        self._reservations: dict[UUID, ReservationRecord] = {}

    def get_stock_by_product(self, product_id: int) -> list[WarehouseStockItemRecord]:
        names = {w.id: w.name for w in self._warehouses}
        return [
            WarehouseStockItemRecord(
                warehouse_id=wid,
                warehouse_name=names[wid],
                quantity=data["quantity"],
                reserved=data["reserved"],
                low_stock_threshold=data["threshold"],
            )
            for (pid, wid), data in self._stock.items()
            if pid == product_id
        ]

    def create_stock(
        self,
        *,
        product_id: int,
        warehouse_id: int,
        quantity: int,
        low_stock_threshold: int = 5,
    ) -> WarehouseStockItemRecord:
        names = {w.id: w.name for w in self._warehouses}
        if warehouse_id not in names:
            raise WarehouseNotFoundError(warehouse_id)
        key = (product_id, warehouse_id)
        if key in self._stock:
            raise StockAlreadyExistsError(product_id, warehouse_id)
        self._stock[key] = {"quantity": quantity, "reserved": 0, "threshold": low_stock_threshold}
        return WarehouseStockItemRecord(
            warehouse_id=warehouse_id,
            warehouse_name=names[warehouse_id],
            quantity=quantity,
            reserved=0,
            low_stock_threshold=low_stock_threshold,
        )

    def update_stock(
        self,
        *,
        product_id: int,
        warehouse_id: int,
        quantity: int,
        low_stock_threshold: int | None = None,
    ) -> WarehouseStockItemRecord:
        names = {w.id: w.name for w in self._warehouses}
        key = (product_id, warehouse_id)
        if key not in self._stock:
            raise ProductStockNotFoundError(product_id, warehouse_id=warehouse_id)
        entry = self._stock[key]
        if quantity < entry["reserved"]:
            raise InvalidStockQuantityError(product_id, warehouse_id, quantity, entry["reserved"])
        entry["quantity"] = quantity
        if low_stock_threshold is not None:
            entry["threshold"] = low_stock_threshold
        return WarehouseStockItemRecord(
            warehouse_id=warehouse_id,
            warehouse_name=names[warehouse_id],
            quantity=entry["quantity"],
            reserved=entry["reserved"],
            low_stock_threshold=entry["threshold"],
        )

    def list_low_stock(self) -> list[LowStockAlertRecord]:
        totals: dict[int, list[tuple[int, int]]] = {}
        for (pid, _), data in self._stock.items():
            totals.setdefault(pid, []).append((data["quantity"] - data["reserved"], data["threshold"]))
        alerts: list[LowStockAlertRecord] = []
        for pid, entries in totals.items():
            available = sum(a for a, _ in entries)
            threshold = min(t for _, t in entries)
            if available <= threshold:
                alerts.append(LowStockAlertRecord(product_id=pid, available=available, threshold=threshold))
        return alerts

    def list_warehouses(self) -> list[WarehouseRecord]:
        return list(self._warehouses)

    def list_warehouses_fill_rate(self) -> list[WarehouseFillRateRecord]:
        results: list[WarehouseFillRateRecord] = []
        for w in self._warehouses:
            stored = sum(data["quantity"] for (_, wid), data in self._stock.items() if wid == w.id)
            pct = round(100.0 * stored / w.capacity_units, 1)
            status = WarehouseStatus.SATURATION_PROCHE if pct >= 90 else WarehouseStatus.NORMAL
            results.append(
                WarehouseFillRateRecord(
                    id=w.id,
                    name=w.name,
                    city=w.city,
                    capacity_units=w.capacity_units,
                    units_stored=stored,
                    fill_pct=pct,
                    status=status,
                )
            )
        return results

    def get_reservation_by_id(self, reservation_id: UUID) -> ReservationRecord | None:
        return self._reservations.get(reservation_id)

    def list_reservations_by_order(self, order_id: int) -> list[ReservationRecord]:
        return [r for r in self._reservations.values() if r.order_id == order_id]

    def create_reservation(
        self,
        *,
        reservation_id: UUID,
        order_id: int,
        product_id: int,
        warehouse_id: int,
        quantity: int,
    ) -> tuple[ReservationRecord, bool]:
        if reservation_id in self._reservations:
            return self._reservations[reservation_id], False

        key = (product_id, warehouse_id)
        if key not in self._stock:
            raise ProductStockNotFoundError(product_id, warehouse_id=warehouse_id)

        entry = self._stock[key]
        if not can_reserve(entry["quantity"], entry["reserved"], quantity):
            raise InsufficientStockError(
                product_id=product_id,
                warehouse_id=warehouse_id,
                requested=quantity,
                available=calculate_available(entry["quantity"], entry["reserved"]),
            )

        entry["reserved"] += quantity
        now = datetime.now(UTC)
        record = ReservationRecord(
            id=reservation_id,
            order_id=order_id,
            product_id=product_id,
            warehouse_id=warehouse_id,
            quantity=quantity,
            status=ReservationStatus.RESERVED,
            created_at=now,
            updated_at=now,
        )
        self._reservations[reservation_id] = record
        return record, True

    def transition_reservation(
        self,
        *,
        reservation_id: UUID,
        target_status: ReservationStatus,
    ) -> ReservationRecord:
        current = self._reservations.get(reservation_id)
        if current is None:
            raise ReservationNotFoundError(reservation_id)

        outcome = evaluate_reservation_transition(current.status, target_status)
        if outcome == TransitionOutcome.ALREADY_APPLIED:
            return current
        if outcome == TransitionOutcome.FORBIDDEN:
            raise InvalidReservationTransitionError(reservation_id, current.status.value, target_status.value)

        entry = self._stock[(current.product_id, current.warehouse_id)]
        if target_status == ReservationStatus.RELEASED:
            entry["reserved"] -= current.quantity
        elif target_status == ReservationStatus.COMMITTED:
            entry["quantity"] -= current.quantity
            entry["reserved"] -= current.quantity

        updated = ReservationRecord(
            id=current.id,
            order_id=current.order_id,
            product_id=current.product_id,
            warehouse_id=current.warehouse_id,
            quantity=current.quantity,
            status=target_status,
            created_at=current.created_at,
            updated_at=datetime.now(UTC),
        )
        self._reservations[reservation_id] = updated
        return updated


@pytest.fixture
def client() -> TestClient:
    repo = InMemoryInventoryRepository()
    app = create_app()
    app.dependency_overrides[get_inventory_service] = lambda: InventoryService(repository=repo)
    secret = get_inventory_settings().jwt_secret.get_secret_value()
    admin_tok = create_access_token(subject="1", roles=["admin"], secret=secret)
    return TestClient(app, headers={"Authorization": f"Bearer {admin_tok}"})


def test_health_endpoint(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "healthy"}


def test_get_stock_summary_and_not_found(client: TestClient) -> None:
    response = client.get("/v1/stock/1042")
    assert response.status_code == 200
    body = response.json()
    assert body["total_physical_quantity"] == 30
    assert body["total_reserved"] == 2
    assert body["total_available"] == 28
    assert len(body["warehouses"]) == 2

    missing = client.get("/v1/stock/999999")
    assert missing.status_code == 404
    assert missing.headers["content-type"].startswith("application/problem+json")


def test_low_stock_and_warehouses_endpoints(client: TestClient) -> None:
    low = client.get("/v1/stock/low-stock")
    assert low.status_code == 200
    assert len(low.json()) == 1
    assert low.json()[0]["product_id"] == 99

    warehouses = client.get("/v1/warehouses")
    assert warehouses.status_code == 200
    assert len(warehouses.json()) == 2

    fill = client.get("/v1/warehouses/fill-rate")
    assert fill.status_code == 200
    assert fill.json()[0]["status"] == "NORMAL"


def test_saga_reserve_idempotence_and_release_compensation(client: TestClient) -> None:
    res_id = str(uuid4())
    payload = {"id": res_id, "order_id": 500, "product_id": 1042, "warehouse_id": 1, "quantity": 5}

    created = client.post("/v1/reservations", json=payload)
    assert created.status_code == 201
    assert created.json()["status"] == "RESERVED"

    # Rejeu idempotent : 200 OK et le stock n'est pas reserve deux fois
    replay = client.post("/v1/reservations", json=payload)
    assert replay.status_code == 200
    assert client.get("/v1/stock/1042").json()["total_available"] == 23

    # Compensation Saga (release)
    released = client.post(f"/v1/reservations/{res_id}/release")
    assert released.status_code == 200
    assert released.json()["status"] == "RELEASED"
    assert client.get("/v1/stock/1042").json()["total_available"] == 28

    # Rejeu idempotent du release
    released_again = client.post(f"/v1/reservations/{res_id}/release")
    assert released_again.status_code == 200
    assert client.get("/v1/stock/1042").json()["total_available"] == 28

    # Commit apres release : interdit (409 Conflict)
    conflict = client.post(f"/v1/reservations/{res_id}/commit")
    assert conflict.status_code == 409
    assert conflict.headers["content-type"].startswith("application/problem+json")


def test_saga_reserve_and_commit_decrements_physical_stock(client: TestClient) -> None:
    res_id = str(uuid4())
    payload = {"id": res_id, "order_id": 501, "product_id": 1042, "warehouse_id": 2, "quantity": 4}

    assert client.post("/v1/reservations", json=payload).status_code == 201
    committed = client.post(f"/v1/reservations/{res_id}/commit")
    assert committed.status_code == 200
    assert committed.json()["status"] == "COMMITTED"

    summary = client.get("/v1/stock/1042").json()
    assert summary["total_physical_quantity"] == 26
    assert summary["total_available"] == 24

    # Release apres commit : interdit (409 Conflict)
    assert client.post(f"/v1/reservations/{res_id}/release").status_code == 409


def test_insufficient_stock_returns_409(client: TestClient) -> None:
    payload = {"id": str(uuid4()), "order_id": 502, "product_id": 1042, "warehouse_id": 2, "quantity": 99}
    response = client.post("/v1/reservations", json=payload)
    assert response.status_code == 409
    assert response.headers["content-type"].startswith("application/problem+json")


def test_inventory_rbac_401_and_403() -> None:
    repo = InMemoryInventoryRepository()
    app = create_app()
    app.dependency_overrides[get_inventory_service] = lambda: InventoryService(repository=repo)
    anon = TestClient(app)

    assert anon.get("/v1/stock/1042").status_code == 401

    secret = get_inventory_settings().jwt_secret.get_secret_value()
    analyst_tok = create_access_token(subject="2", roles=["analyst"], secret=secret)
    # Analyst can read stock & warehouses, but cannot create reservations (403)
    assert anon.get("/v1/warehouses", headers={"Authorization": f"Bearer {analyst_tok}"}).status_code == 200
    forbidden = anon.post(
        "/v1/reservations",
        json={"id": str(uuid4()), "order_id": 600, "product_id": 1042, "warehouse_id": 1, "quantity": 1},
        headers={"Authorization": f"Bearer {analyst_tok}"},
    )
    assert forbidden.status_code == 403
    assert forbidden.headers["content-type"].startswith("application/problem+json")


def test_stock_mutations_emit_kafka_stock_updated_events() -> None:
    published: list[dict[str, int]] = []

    class FakeStockPublisher:
        def publish_stock_updated(
            self,
            *,
            product_id: int,
            warehouse_id: int,
            quantity: int,
            reserved: int,
            low_stock_threshold: int = 5,
        ) -> dict[str, int]:
            event = {
                "product_id": product_id,
                "warehouse_id": warehouse_id,
                "quantity": quantity,
                "reserved": reserved,
            }
            published.append(event)
            return event

    repo = InMemoryInventoryRepository()
    service = InventoryService(repository=repo, event_publisher=FakeStockPublisher())

    res_id = uuid4()
    service.create_reservation(reservation_id=res_id, order_id=701, product_id=1042, warehouse_id=1, quantity=3)
    # Replay idempotent : aucun nouvel evenement ne doit etre publie
    service.create_reservation(reservation_id=res_id, order_id=701, product_id=1042, warehouse_id=1, quantity=3)
    service.commit_reservation(res_id)

    res_id_2 = uuid4()
    service.create_reservation(reservation_id=res_id_2, order_id=702, product_id=1042, warehouse_id=2, quantity=2)
    service.release_reservation(res_id_2)

    assert published == [
        {"product_id": 1042, "warehouse_id": 1, "quantity": 20, "reserved": 5},
        {"product_id": 1042, "warehouse_id": 1, "quantity": 17, "reserved": 2},
        {"product_id": 1042, "warehouse_id": 2, "quantity": 10, "reserved": 2},
        {"product_id": 1042, "warehouse_id": 2, "quantity": 10, "reserved": 0},
    ]


def test_create_stock_and_update_inventory_endpoints(client: TestClient) -> None:
    # 1. Creation initiale POST /v1/stock -> 201 Created
    created = client.post(
        "/v1/stock",
        json={"product_id": 7777, "warehouse_id": 1, "quantity": 50, "low_stock_threshold": 8},
    )
    assert created.status_code == 201
    assert created.json() == {
        "warehouse_id": 1,
        "warehouse_name": "Entrepot Nord - Lille",
        "quantity": 50,
        "reserved": 0,
        "available": 50,
    }

    # Doublon -> 409 Conflict
    duplicate = client.post(
        "/v1/stock",
        json={"product_id": 7777, "warehouse_id": 1, "quantity": 10},
    )
    assert duplicate.status_code == 409
    assert duplicate.headers["content-type"].startswith("application/problem+json")

    # Entrepot inconnu -> 404 Not Found
    bad_wh = client.post(
        "/v1/stock",
        json={"product_id": 7778, "warehouse_id": 999, "quantity": 10},
    )
    assert bad_wh.status_code == 404

    # 2. Mise a jour PUT /v1/inventory/{id} -> 200 OK
    updated = client.put(
        "/v1/inventory/1042",
        json={"warehouse_id": 1, "quantity": 40, "low_stock_threshold": 10},
    )
    assert updated.status_code == 200
    assert updated.json()["quantity"] == 40
    assert updated.json()["reserved"] == 2
    assert updated.json()["available"] == 38

    # Quantite inferieure au stock deja reserve (2) -> 409 Conflict
    below_reserved = client.put(
        "/v1/inventory/1042",
        json={"warehouse_id": 1, "quantity": 1},
    )
    assert below_reserved.status_code == 409

    # Produit/entrepot inexistant -> 404 Not Found
    missing = client.put(
        "/v1/inventory/8888",
        json={"warehouse_id": 1, "quantity": 10},
    )
    assert missing.status_code == 404


def test_stock_write_and_reservation_read_rbac_matches_matrix() -> None:
    repo = InMemoryInventoryRepository()
    app = create_app()
    app.dependency_overrides[get_inventory_service] = lambda: InventoryService(repository=repo)
    anon = TestClient(app)

    secret = get_inventory_settings().jwt_secret.get_secret_value()
    logistics_tok = create_access_token(subject="3", roles=["logistics"], secret=secret)
    logistics_headers = {"Authorization": f"Bearer {logistics_tok}"}
    analyst_headers = {"Authorization": f"Bearer {create_access_token(subject='2', roles=['analyst'], secret=secret)}"}
    catalog_headers = {
        "Authorization": f"Bearer {create_access_token(subject='4', roles=['catalog_manager'], secret=secret)}"
    }
    svc_headers = {"X-API-Key": get_inventory_settings().service_api_key.get_secret_value()}

    # logistics et service_account peuvent creer et mettre a jour le stock
    assert (
        anon.post(
            "/v1/stock",
            json={"product_id": 5001, "warehouse_id": 1, "quantity": 25},
            headers=logistics_headers,
        ).status_code
        == 201
    )
    assert (
        anon.put(
            "/v1/inventory/5001",
            json={"warehouse_id": 1, "quantity": 30},
            headers=svc_headers,
        ).status_code
        == 200
    )

    # analyst et catalog_manager sont refuses en 403 sur l'ecriture stock
    assert (
        anon.put(
            "/v1/inventory/5001",
            json={"warehouse_id": 1, "quantity": 10},
            headers=analyst_headers,
        ).status_code
        == 403
    )
    assert (
        anon.post(
            "/v1/stock",
            json={"product_id": 5002, "warehouse_id": 1, "quantity": 10},
            headers=catalog_headers,
        ).status_code
        == 403
    )

    # analyst peut lire les reservations d'une commande (conformement a docs/rbac-matrix.md)
    assert anon.get("/v1/reservations/order/101", headers=analyst_headers).status_code == 200
