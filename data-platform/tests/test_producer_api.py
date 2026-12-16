"""Tests unitaires du producteur Kafka (lecture du stock via API Stock, sans acces SQL direct)."""

import importlib.util
from pathlib import Path

import httpx

PRODUCER_PATH = Path(__file__).resolve().parents[1] / "streaming" / "producer.py"
_spec = importlib.util.spec_from_file_location("streaming_producer", PRODUCER_PATH)
assert _spec is not None and _spec.loader is not None
_producer = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_producer)


def test_producer_reads_stock_via_inventory_api_with_service_key_and_no_sql() -> None:
    source_code = PRODUCER_PATH.read_text(encoding="utf-8")
    assert "psycopg" not in source_code

    seen_headers: list[str | None] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_headers.append(request.headers.get("x-api-key"))
        if request.url.path == "/api/v1/stock/low-stock":
            return httpx.Response(200, json=[{"product_id": 2, "available": 3, "threshold": 7}])
        if request.url.path == "/api/v1/stock/1":
            return httpx.Response(
                200,
                json={"product_id": 1, "warehouses": [{"warehouse_id": 1, "quantity": 20, "reserved": 2}]},
            )
        if request.url.path == "/api/v1/stock/2":
            return httpx.Response(
                200,
                json={"product_id": 2, "warehouses": [{"warehouse_id": 3, "quantity": 4, "reserved": 1}]},
            )
        return httpx.Response(404)

    products = [
        {"product_id": 1, "status": "active"},
        {"product_id": 2, "status": "active"},
        {"product_id": 3, "status": "inactive"},
    ]
    client = httpx.Client(transport=httpx.MockTransport(handler))
    stock = _producer.load_stock(
        products,
        gateway_url="http://gateway:8080",
        service_api_key="svc-key-test",
        sample_products=0,
        http_client=client,
    )

    assert stock[(1, 1)] == {"quantity": 20, "reserved": 2, "threshold": 5}
    assert stock[(2, 3)] == {"quantity": 4, "reserved": 1, "threshold": 7}
    assert all(h == "svc-key-test" for h in seen_headers)
