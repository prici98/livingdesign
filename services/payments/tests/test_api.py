"""Tests d'API HTTP du microservice Payments avec repository en memoire."""

from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from livingdesign_commons.security import create_access_token

from services.payments.app.api.dependencies import get_payment_service
from services.payments.app.core.config import get_payments_settings
from services.payments.app.main import create_app
from services.payments.app.models.payment import FailureReason, PaymentRecord, PaymentStatus
from services.payments.app.services.payment_service import PaymentService


class InMemoryPaymentRepository:
    """Double de test en memoire implementant PaymentRepositoryProtocol."""

    def __init__(self) -> None:
        self._by_id: dict[int, PaymentRecord] = {}
        self._by_key: dict[UUID, PaymentRecord] = {}
        self._next_id = 1

    def create_idempotent(
        self,
        *,
        order_id: int,
        amount_cents: int,
        status: PaymentStatus,
        idempotency_key: UUID,
        failure_reason: FailureReason | None,
    ) -> tuple[PaymentRecord, bool]:
        if idempotency_key in self._by_key:
            return self._by_key[idempotency_key], False

        record = PaymentRecord(
            id=self._next_id,
            order_id=order_id,
            amount_cents=amount_cents,
            status=status,
            idempotency_key=idempotency_key,
            failure_reason=failure_reason,
            created_at=datetime.now(UTC),
        )
        self._by_id[record.id] = record
        self._by_key[idempotency_key] = record
        self._next_id += 1
        return record, True

    def get_by_id(self, payment_id: int) -> PaymentRecord | None:
        return self._by_id.get(payment_id)

    def list_by_order_id(self, order_id: int) -> list[PaymentRecord]:
        return [r for r in self._by_id.values() if r.order_id == order_id]


@pytest.fixture
def client() -> TestClient:
    repo = InMemoryPaymentRepository()
    app = create_app()
    app.dependency_overrides[get_payment_service] = lambda: PaymentService(repository=repo)
    api_key = get_payments_settings().service_api_key.get_secret_value()
    return TestClient(app, headers={"X-API-Key": api_key})


def test_health_endpoint(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "healthy"}


def test_create_payment_success_and_idempotent_replay(client: TestClient) -> None:
    key = str(uuid4())
    payload = {"order_id": 101, "amount_cents": 14_900}

    first = client.post("/v1/payments", json=payload, headers={"Idempotency-Key": key})
    assert first.status_code == 201
    first_body = first.json()
    assert first_body["status"] == "SUCCESS"
    assert first_body["failure_reason"] is None
    assert first_body["idempotency_key"] == key

    # Rejeu avec la meme cle : doit renvoyer 200 OK et exactement le meme paiement
    replay = client.post("/v1/payments", json=payload, headers={"Idempotency-Key": key})
    assert replay.status_code == 200
    assert replay.json()["id"] == first_body["id"]


def test_create_payment_above_limit_records_failed(client: TestClient) -> None:
    key = str(uuid4())
    payload = {"order_id": 202, "amount_cents": 350_000}

    response = client.post("/v1/payments", json=payload, headers={"Idempotency-Key": key})
    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "FAILED"
    assert body["failure_reason"] == "AMOUNT_EXCEEDS_LIMIT"


def test_idempotency_key_mismatch_returns_problem_details_400(client: TestClient) -> None:
    header_key = str(uuid4())
    body_key = str(uuid4())
    payload = {"order_id": 101, "amount_cents": 5_000, "idempotency_key": body_key}

    response = client.post("/v1/payments", json=payload, headers={"Idempotency-Key": header_key})
    assert response.status_code == 400
    assert response.headers["content-type"].startswith("application/problem+json")
    assert response.json()["status"] == 400


def test_missing_idempotency_key_header_returns_422(client: TestClient) -> None:
    response = client.post("/v1/payments", json={"order_id": 101, "amount_cents": 5_000})
    assert response.status_code == 422
    assert response.headers["content-type"].startswith("application/problem+json")


def test_get_payment_by_id_and_not_found(client: TestClient) -> None:
    key = str(uuid4())
    created = client.post(
        "/v1/payments",
        json={"order_id": 55, "amount_cents": 9_900},
        headers={"Idempotency-Key": key},
    )
    payment_id = created.json()["id"]

    found = client.get(f"/v1/payments/{payment_id}")
    assert found.status_code == 200
    assert found.json()["order_id"] == 55

    missing = client.get("/v1/payments/99999")
    assert missing.status_code == 404
    assert missing.headers["content-type"].startswith("application/problem+json")


def test_get_payments_by_order_id_and_not_found(client: TestClient) -> None:
    client.post("/v1/payments", json={"order_id": 77, "amount_cents": 4_500}, headers={"Idempotency-Key": str(uuid4())})

    found = client.get("/v1/payments/order/77")
    assert found.status_code == 200
    assert len(found.json()) == 1
    assert found.json()[0]["order_id"] == 77

    missing = client.get("/v1/payments/order/88888")
    assert missing.status_code == 404
    assert missing.headers["content-type"].startswith("application/problem+json")


def test_payments_rbac_401_and_403() -> None:
    repo = InMemoryPaymentRepository()
    app = create_app()
    app.dependency_overrides[get_payment_service] = lambda: PaymentService(repository=repo)
    anon = TestClient(app)

    no_auth = anon.post(
        "/v1/payments",
        json={"order_id": 1, "amount_cents": 1000},
        headers={"Idempotency-Key": str(uuid4())},
    )
    assert no_auth.status_code == 401

    secret = get_payments_settings().jwt_secret.get_secret_value()
    logistics_tok = create_access_token(subject="3", roles=["logistics"], secret=secret)
    forbidden = anon.post(
        "/v1/payments",
        json={"order_id": 1, "amount_cents": 1000},
        headers={"Authorization": f"Bearer {logistics_tok}", "Idempotency-Key": str(uuid4())},
    )
    assert forbidden.status_code == 403
    assert forbidden.headers["content-type"].startswith("application/problem+json")
