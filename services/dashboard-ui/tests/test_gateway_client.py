"""Tests unitaires du client GatewayClient (auth JWT, Saga, GraphQL, erreurs RFC 9457)."""

import importlib.util
from pathlib import Path

import httpx

API_CLIENT_PATH = Path(__file__).resolve().parents[1] / "app" / "api_client.py"
_spec = importlib.util.spec_from_file_location("dashboard_api_client", API_CLIENT_PATH)
assert _spec is not None and _spec.loader is not None
_module = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_module)
GatewayClient = _module.GatewayClient


def test_login_and_bearer_token_propagation() -> None:
    captured_headers: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v1/auth/login":
            return httpx.Response(200, json={"access_token": "jwt-demo-token", "token_type": "bearer"})
        captured_headers.update(dict(request.headers))
        return httpx.Response(200, json=[{"id": 1, "status": "PAID", "total_cents": 14900}])

    http_client = httpx.Client(transport=httpx.MockTransport(handler))
    client = GatewayClient("http://gateway:8080", http_client=http_client)

    login_res = client.login("admin@livingdesign.example", "AdminPass123!")
    assert login_res.ok is True
    assert login_res.data["access_token"] == "jwt-demo-token"

    authed = GatewayClient("http://gateway:8080", access_token="jwt-demo-token", http_client=http_client)
    orders_res = authed.list_orders(status="PAID")
    assert orders_res.ok is True
    assert captured_headers.get("authorization") == "Bearer jwt-demo-token"


def test_create_order_sends_idempotency_key_and_handles_503_problem_details() -> None:
    seen_key: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_key.append(request.headers.get("idempotency-key", ""))
        return httpx.Response(
            503,
            headers={"content-type": "application/problem+json"},
            json={
                "type": "https://livingdesign.internal/errors/circuit-breaker-open",
                "title": "Circuit breaker ouvert",
                "status": 503,
                "detail": "inventory-service indisponible.",
            },
        )

    http_client = httpx.Client(transport=httpx.MockTransport(handler))
    client = GatewayClient("http://gateway:8080", access_token="tok", http_client=http_client)

    res = client.create_order(
        customer_id=1,
        items=[{"product_id": 10, "warehouse_id": 1, "quantity": 2}],
        idempotency_key="123e4567-e89b-12d3-a456-426614174000",
    )
    assert seen_key == ["123e4567-e89b-12d3-a456-426614174000"]
    assert res.ok is False
    assert res.status_code == 503
    assert res.error_title == "Circuit breaker ouvert"


def test_graphql_error_payload_is_surfaced_cleanly() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"data": None, "errors": [{"message": "Produit introuvable"}]})

    http_client = httpx.Client(transport=httpx.MockTransport(handler))
    client = GatewayClient("http://gateway:8080", http_client=http_client)

    res = client.query_catalog("query { product(id: 999) { name } }")
    assert res.ok is False
    assert res.error_title == "Erreur GraphQL"
    assert "Produit introuvable" in (res.error_detail or "")


def test_network_outage_returns_graceful_error_result() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("Connection refused")

    http_client = httpx.Client(transport=httpx.MockTransport(handler))
    client = GatewayClient("http://gateway:8080", http_client=http_client)

    res = client.probe_health("/health")
    assert res.ok is False
    assert res.status_code == 0
    assert res.error_title == "Passerelle indisponible"
