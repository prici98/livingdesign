"""Tests unitaires du module Prometheus partage (metriques RED et normalisation de routes)."""

from fastapi import FastAPI
from fastapi.testclient import TestClient

from livingdesign_commons.metrics import install_metrics


def test_install_metrics_records_red_metrics_and_normalizes_path() -> None:
    app = FastAPI()
    install_metrics(app, service_name="demo-service")

    @app.get("/v1/items/{item_id}")
    def get_item(item_id: int) -> dict[str, int]:
        return {"id": item_id}

    client = TestClient(app)
    assert client.get("/v1/items/42").status_code == 200
    assert client.get("/v1/items/99").status_code == 200

    metrics_res = client.get("/metrics")
    assert metrics_res.status_code == 200
    body = metrics_res.text

    # Les deux appels doivent etre agreges sous le template /v1/items/{item_id} (pas /42 ni /99)
    expected_counter = (
        'http_requests_total{method="GET",path="/v1/items/{item_id}",'
        'service="demo-service",status_code="200"} 2.0'
    )
    assert expected_counter in body
    assert "/v1/items/42" not in body
    assert "http_request_duration_seconds_bucket" in body
    assert "http_requests_in_progress" in body
