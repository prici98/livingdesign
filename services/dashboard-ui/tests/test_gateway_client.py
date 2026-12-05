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

SUMMARY_MAPPER_PATH = Path(__file__).resolve().parents[1] / "app" / "summary_mapper.py"
_mapper_spec = importlib.util.spec_from_file_location("dashboard_summary_mapper", SUMMARY_MAPPER_PATH)
assert _mapper_spec is not None and _mapper_spec.loader is not None
_mapper_module = importlib.util.module_from_spec(_mapper_spec)
_mapper_spec.loader.exec_module(_mapper_module)
parse_dashboard_summary = _mapper_module.parse_dashboard_summary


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


def test_parse_dashboard_summary_maps_nested_backend_contract() -> None:
    payload = {
        "generated_at": "2026-12-01T10:00:00Z",
        "data_freshness_seconds": 3.5,
        "today": {
            "orders": 200,
            "paid_orders": 190,
            "revenue_cents": 1_900_000,
            "payment_failure_rate": 0.05,
        },
        "last_hour": [{"window_start": "2026-12-01T09:59:00Z", "orders": 12, "revenue_cents": 80_000}],
        "alerts": [{"alert_id": "LOW_STOCK:1", "alert_type": "LOW_STOCK", "severity": "CRITICAL"}],
        "alert_latency": [{"alert_type": "LOW_STOCK", "alerts": 5, "avg_seconds": 2.4, "max_seconds": 4.1}],
        "warehouses": [],
        "top_categories_last_hour": [{"category": "Luminaires", "views": 120}],
    }

    metrics = parse_dashboard_summary(payload)
    assert metrics.orders_today == 200
    assert metrics.paid_orders_today == 190
    assert metrics.revenue_cents_today == 1_900_000
    assert metrics.avg_basket_cents == 10_000
    assert metrics.payment_failure_rate_pct == 5.0
    assert metrics.data_freshness_seconds == 3.5
    assert len(metrics.alerts) == 1
    assert len(metrics.last_hour) == 1
    assert metrics.top_categories_last_hour[0]["category"] == "Luminaires"


def test_parse_dashboard_summary_handles_empty_or_zero_orders() -> None:
    metrics = parse_dashboard_summary({"today": {"orders": 0, "paid_orders": 0, "revenue_cents": 0}})
    assert metrics.orders_today == 0
    assert metrics.avg_basket_cents == 0
    assert metrics.data_freshness_seconds is None
    assert metrics.alerts == []
    assert metrics.warehouses == []


def test_graphql_rbac_extensions_map_to_http_401_and_403() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "data": None,
                "errors": [{"message": "Acces refuse", "extensions": {"code": "FORBIDDEN"}}],
            },
        )

    http_client = httpx.Client(transport=httpx.MockTransport(handler))
    client = GatewayClient("http://gateway:8080", http_client=http_client)

    res = client.query_catalog("mutation { updateProductPrice(productId: 1, priceCents: 100) { productId } }")
    assert res.ok is False
    assert res.status_code == 403


def test_refresh_session_posts_refresh_token() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/v1/auth/refresh"
        return httpx.Response(200, json={"access_token": "new-jwt", "token_type": "bearer"})

    http_client = httpx.Client(transport=httpx.MockTransport(handler))
    client = GatewayClient("http://gateway:8080", http_client=http_client)

    res = client.refresh_session("refresh-tok")
    assert res.ok is True
    assert res.data["access_token"] == "new-jwt"


def test_get_warehouses_calls_inventory_endpoint() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/v1/warehouses"
        return httpx.Response(200, json=[{"id": 1, "name": "Paris Nord", "city": "Paris", "capacity_units": 5000}])

    http_client = httpx.Client(transport=httpx.MockTransport(handler))
    client = GatewayClient("http://gateway:8080", access_token="tok", http_client=http_client)

    res = client.get_warehouses()
    assert res.ok is True
    assert res.data[0]["name"] == "Paris Nord"


def test_admin_create_user_and_assign_role() -> None:
    calls: list[tuple[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append((request.method, request.url.path))
        if request.url.path == "/api/v1/admin/users":
            return httpx.Response(
                201,
                json={"id": 7, "email": "lea@livingdesign.example", "is_active": True, "roles": ["analyst"]},
            )
        return httpx.Response(
            200,
            json={"id": 7, "email": "lea@livingdesign.example", "is_active": True, "roles": ["analyst", "logistics"]},
        )

    http_client = httpx.Client(transport=httpx.MockTransport(handler))
    client = GatewayClient("http://gateway:8080", access_token="admin-jwt", http_client=http_client)
    created = client.create_user(email="lea@livingdesign.example", password="Password123!", roles=["analyst"])
    assert created.ok is True
    assert created.data["id"] == 7

    assigned = client.assign_role(user_id=7, role="logistics")
    assert assigned.ok is True
    assert "logistics" in assigned.data["roles"]
    assert calls == [("POST", "/api/v1/admin/users"), ("POST", "/api/v1/admin/roles")]
