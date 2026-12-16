"""Tests de l'API du tableau de bord : contenu de la réponse et contrôle des rôles (401 / 403 / 200)."""

from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from livingdesign_commons.security import create_access_token

from services.dashboard.app.api.dependencies import get_dashboard_service
from services.dashboard.app.main import create_app
from services.dashboard.app.services.dashboard_service import DashboardService

SECRET = "secret-de-test-au-moins-32-caracteres!!"
NOW = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)


class FakeAnalytics:
    """Remplace PostgreSQL : renvoie des données fixes."""

    def today_totals(self):
        return {"orders": 200, "paid_orders": 190, "revenue_cents": 1_234_500}

    def last_hour(self):
        return [{"window_start": NOW, "orders": 12, "revenue_cents": 80_000}]

    def recent_alerts(self, limit, alert_type=None):
        alerts = [
            {"alert_id": "LOW_STOCK:e1", "alert_type": "LOW_STOCK", "severity": "CRITICAL", "product_id": 7,
             "warehouse_id": 2, "message": "Produit 7 : 0 disponible(s)", "value": 0, "threshold": 5,
             "occurred_at": NOW, "detected_at": NOW},
            {"alert_id": "ORDER_SPIKE:x", "alert_type": "ORDER_SPIKE", "severity": "WARNING", "product_id": None,
             "warehouse_id": None, "message": "60 commandes", "value": 60, "threshold": 40,
             "occurred_at": NOW, "detected_at": NOW},
        ]
        return [a for a in alerts if alert_type in (None, a["alert_type"])][:limit]

    def alert_latency(self):
        return [{"alert_type": "LOW_STOCK", "alerts": 23, "avg_seconds": 2.4, "max_seconds": 4.1}]

    def warehouses(self):
        return [{"warehouse": "LD-PARIS", "city": "Paris", "units_stored": 930, "capacity_units": 1000,
                 "fill_pct": 93.0, "status": "SATURATION_PROCHE"}]

    def top_categories_last_hour(self, limit=5):
        return [{"category": "Luminaires", "views": 120}]

    def last_update_age_seconds(self):
        return 3.5


@pytest.fixture
def client(monkeypatch) -> TestClient:
    monkeypatch.setenv("JWT_SECRET", SECRET)                 # require_role lit JWT_SECRET
    app = create_app()
    app.dependency_overrides[get_dashboard_service] = lambda: DashboardService(FakeAnalytics())
    return TestClient(app)


def bearer(*roles: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token(subject='u1', roles=list(roles), secret=SECRET)}"}


def test_resume_complet_pour_un_analyste(client):
    response = client.get("/v1/dashboard/summary", headers=bearer("analyst"))
    assert response.status_code == 200
    body = response.json()
    assert body["today"] == {"orders": 200, "paid_orders": 190, "revenue_cents": 1_234_500,
                             "payment_failure_rate": 0.05}
    assert body["warehouses"][0]["status"] == "SATURATION_PROCHE"
    assert len(body["alerts"]) == 2 and body["data_freshness_seconds"] == 3.5


def test_sans_jeton_401(client):
    res = client.get("/v1/dashboard/summary")
    assert res.status_code == 401
    assert res.headers["content-type"].startswith("application/problem+json")


def test_compte_technique_403(client):
    # La matrice des droits n'autorise pas les comptes techniques sur le tableau de bord.
    res = client.get("/v1/dashboard/summary", headers=bearer("service_account"))
    assert res.status_code == 403
    assert res.headers["content-type"].startswith("application/problem+json")


def test_filtre_des_alertes_logistique(client):
    response = client.get("/v1/dashboard/alerts?alert_type=LOW_STOCK", headers=bearer("logistics"))
    assert response.status_code == 200
    assert [a["alert_type"] for a in response.json()] == ["LOW_STOCK"]


def test_metrics_et_health_sans_jeton(client):
    assert client.get("/health").json() == {"status": "ok"}
    client.get("/v1/dashboard/summary", headers=bearer("admin"))
    metrics_text = client.get("/metrics").text
    assert "http_requests_total" in metrics_text
    assert "livingdesign_warehouse_fill_pct" in metrics_text


def test_catalog_manager_ne_voit_ni_commandes_ni_finances_ni_entrepots(client):
    res = client.get("/v1/dashboard/summary", headers=bearer("catalog_manager"))
    assert res.status_code == 200
    body = res.json()
    assert body["today"] == {"orders": 0, "paid_orders": 0, "revenue_cents": 0, "payment_failure_rate": 0.0}
    assert body["last_hour"] == []
    assert body["warehouses"] == []
    assert body["alert_latency"] == []
    assert [a["alert_type"] for a in body["alerts"]] == ["LOW_STOCK"]
    assert body["top_categories_last_hour"] == [{"category": "Luminaires", "views": 120}]

    # /v1/dashboard/alerts filtre aussi ORDER_SPIKE pour catalog_manager
    alerts_all = client.get("/v1/dashboard/alerts", headers=bearer("catalog_manager"))
    assert alerts_all.status_code == 200
    assert [a["alert_type"] for a in alerts_all.json()] == ["LOW_STOCK"]
    alerts_spike = client.get("/v1/dashboard/alerts?alert_type=ORDER_SPIKE", headers=bearer("catalog_manager"))
    assert alerts_spike.status_code == 200
    assert alerts_spike.json() == []


def test_logistics_voit_volume_commandes_et_entrepots_sans_ca_financier(client):
    res = client.get("/v1/dashboard/summary", headers=bearer("logistics"))
    assert res.status_code == 200
    body = res.json()
    assert body["today"]["orders"] == 200
    assert body["today"]["revenue_cents"] == 0
    assert body["today"]["payment_failure_rate"] == 0.0
    assert len(body["last_hour"]) == 1
    assert body["last_hour"][0]["orders"] == 12
    assert body["last_hour"][0]["revenue_cents"] == 0
    assert len(body["warehouses"]) == 1
    assert len(body["alerts"]) == 2
    assert body["alert_latency"] == []
