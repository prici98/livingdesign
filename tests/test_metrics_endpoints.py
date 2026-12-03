"""Verifie que les 5 microservices exposent GET /metrics avec des labels Prometheus homogenes."""

import pytest
from fastapi.testclient import TestClient

from services.auth.app.main import create_app as create_auth_app
from services.catalog.app.main import create_app as create_catalog_app
from services.inventory.app.main import create_app as create_inventory_app
from services.orders.app.main import create_app as create_orders_app
from services.payments.app.main import create_app as create_payments_app


@pytest.mark.parametrize(
    ("service_name", "factory"),
    [
        ("orders", create_orders_app),
        ("inventory", create_inventory_app),
        ("payments", create_payments_app),
        ("catalog", create_catalog_app),
        ("auth", create_auth_app),
    ],
)
def test_every_microservice_exposes_prometheus_metrics(service_name: str, factory) -> None:
    client = TestClient(factory())

    # Genere au moins une requete pour peupler les series temporelles du service
    health = client.get("/health")
    assert health.status_code == 200

    metrics = client.get("/metrics")
    assert metrics.status_code == 200
    body = metrics.text
    assert f'service="{service_name}"' in body
    assert 'http_requests_total{method="GET",path="/health",' in body
    assert "http_request_duration_seconds_bucket" in body
