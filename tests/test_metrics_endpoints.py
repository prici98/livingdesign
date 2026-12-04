"""Verifie que les 6 microservices exposent GET /metrics avec des labels Prometheus homogenes."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from services.auth.app.main import create_app as create_auth_app
from services.catalog.app.main import create_app as create_catalog_app
from services.dashboard.app.main import create_app as create_dashboard_app
from services.inventory.app.main import create_app as create_inventory_app
from services.orders.app.main import create_app as create_orders_app
from services.payments.app.main import create_app as create_payments_app

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize(
    ("service_name", "factory"),
    [
        ("orders", create_orders_app),
        ("inventory", create_inventory_app),
        ("payments", create_payments_app),
        ("catalog", create_catalog_app),
        ("auth", create_auth_app),
        ("dashboard", create_dashboard_app),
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
    assert 'status_code="200"' in body
    assert "http_request_duration_seconds_bucket" in body


def test_prometheus_5xx_alert_uses_consistent_status_code_label() -> None:
    alerts_yml = (ROOT / "infra" / "observability" / "prometheus" / "alerts.yml").read_text(encoding="utf-8")
    assert 'http_requests_total{status_code=~"5.."}' in alerts_yml
