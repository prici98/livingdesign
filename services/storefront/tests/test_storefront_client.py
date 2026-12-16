"""Tests unitaires du client boutique StorefrontGatewayClient (catalogue public, JWT client, stock BFF)."""

import importlib.util
from pathlib import Path

import httpx
from livingdesign_commons.security import create_access_token

CLIENT_PATH = Path(__file__).resolve().parents[1] / "app" / "client.py"
_spec = importlib.util.spec_from_file_location("storefront_client", CLIENT_PATH)
assert _spec is not None and _spec.loader is not None
_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_mod)

SESSION_PATH = Path(__file__).resolve().parents[1] / "app" / "auth_session.py"
_sess_spec = importlib.util.spec_from_file_location("storefront_auth_session", SESSION_PATH)
assert _sess_spec is not None and _sess_spec.loader is not None
_sess_mod = importlib.util.module_from_spec(_sess_spec)
_sess_spec.loader.exec_module(_sess_mod)

StorefrontGatewayClient = _mod.StorefrontGatewayClient
select_best_warehouse = _mod.select_best_warehouse
build_customer_session = _sess_mod.build_customer_session


def test_select_best_warehouse_picks_highest_available_stock() -> None:
    avail = select_best_warehouse(
        {
            "product_id": 5,
            "total_available": 15,
            "warehouses": [
                {"warehouse_id": 1, "available": 3},
                {"warehouse_id": 4, "available": 12},
                {"warehouse_id": 2, "available": 0},
            ],
        }
    )
    assert avail.product_id == 5
    assert avail.total_available == 15
    assert avail.best_warehouse_id == 4
    assert avail.best_warehouse_available == 12


def test_storefront_client_uses_public_catalog_bff_stock_and_customer_jwt_for_orders() -> None:
    seen: list[tuple[str, str, str | None, str | None, str | None]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(
            (
                request.method,
                request.url.path,
                request.headers.get("authorization"),
                request.headers.get("x-api-key"),
                request.headers.get("idempotency-key"),
            )
        )
        if request.url.path == "/api/graphql":
            return httpx.Response(
                200,
                json={"data": {"products": {"totalCount": 1, "hasNextPage": False, "items": [{"productId": 1}]}}},
            )
        if request.url.path == "/api/v1/stock/1":
            return httpx.Response(
                200,
                json={"product_id": 1, "total_available": 8, "warehouses": [{"warehouse_id": 2, "available": 8}]},
            )
        if request.url.path == "/api/v1/auth/login":
            return httpx.Response(
                200,
                json={"access_token": "jwt-customer-token", "refresh_token": "jwt-refresh", "expires_in": 900},
            )
        if request.url.path == "/api/v1/orders" and request.method == "GET":
            return httpx.Response(200, json=[{"id": 42, "customer_id": 1, "status": "PAID", "total_cents": 14900}])
        return httpx.Response(201, json={"id": 42, "customer_id": 1, "status": "PAID", "total_cents": 14900})

    http_client = httpx.Client(transport=httpx.MockTransport(handler))
    client = StorefrontGatewayClient(
        "http://gateway:8080",
        service_api_key="secret-svc-key",
        http_client=http_client,
    )

    # 1. Consultation catalogue anonyme : ni Authorization ni X-API-Key
    products_res = client.list_active_products(category="LUMINAIRES")
    assert products_res.ok is True
    assert seen[-1][2] is None
    assert seen[-1][3] is None

    # 2. Stock temps reel via compte technique BFF (X-API-Key)
    stock_map = client.get_availability_batch([1])
    assert stock_map[1].best_warehouse_id == 2
    assert stock_map[1].total_available == 8
    assert seen[-1][2] is None
    assert seen[-1][3] == "secret-svc-key"

    # 3. Login client public -> JWT
    login_res = client.login(email="client@livingdesign.example", password="CustomerPass123!")
    assert login_res.ok is True
    customer_jwt = login_res.data["access_token"]

    # 4. Commande et historique client : uniquement Bearer JWT, jamais X-API-Key
    order_res = client.place_order(
        customer_id=1,
        items=[{"product_id": 1, "warehouse_id": 2, "quantity": 1}],
        access_token=customer_jwt,
        idempotency_key="11111111-1111-1111-1111-111111111111",
    )
    assert order_res.ok is True
    assert order_res.data["status"] == "PAID"
    assert seen[-1][2] == "Bearer jwt-customer-token"
    assert seen[-1][3] is None
    assert seen[-1][4] == "11111111-1111-1111-1111-111111111111"

    history_res = client.list_customer_orders(access_token=customer_jwt)
    assert history_res.ok is True
    assert seen[-1][2] == "Bearer jwt-customer-token"
    assert seen[-1][3] is None


def test_build_customer_session_extracts_roles_and_customer_id_from_jwt() -> None:
    token = create_access_token(
        subject="7",
        roles=["customer"],
        secret="unit-test-secret-key-minimum-32-bytes",
        customer_id=2,
    )
    session = build_customer_session(
        email="client2@livingdesign.example",
        access_token=token,
        refresh_token="refresh-tok",
    )
    assert session.sub == "7"
    assert session.roles == ("customer",)
    assert session.customer_id == 2
    assert session.is_expired is False


def test_storefront_client_handles_gateway_outage_gracefully() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("Connection refused")

    client = StorefrontGatewayClient(
        "http://gateway:8080",
        service_api_key="key",
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    res = client.list_active_products()
    assert res.ok is False
    assert res.status_code == 0
    assert res.error_message is not None


def test_storefront_client_translates_http_errors_into_friendly_french() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v1/auth/login":
            return httpx.Response(401, json={"detail": "Invalid credentials"})
        if request.url.path == "/api/v1/orders":
            return httpx.Response(409, json={"detail": "Insufficient stock for SKU 42"})
        return httpx.Response(500, json={"detail": "Internal SQL traceback"})

    client = StorefrontGatewayClient(
        "http://gateway:8080",
        service_api_key="key",
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    r401 = client.login(email="a@b.fr", password="wrong")
    assert r401.ok is False and r401.status_code == 401
    assert "Invalid credentials" not in (r401.error_message or "")

    r409 = client.place_order(
        customer_id=1,
        items=[{"product_id": 1, "warehouse_id": 1, "quantity": 9}],
        access_token="t",
    )
    assert r409.ok is False and r409.status_code == 409
    assert "SKU 42" not in (r409.error_message or "")
    assert "panier" in (r409.error_message or "").lower()

    r500 = client.list_active_products()
    assert r500.ok is False and r500.status_code == 500
    assert "SQL" not in (r500.error_message or "")


def test_storefront_client_paginates_customer_orders_with_total_count() -> None:
    seen_queries: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_queries.append(str(request.url.params))
        return httpx.Response(
            200,
            headers={"X-Total-Count": "27"},
            json=[{"id": 15, "customer_id": 1, "status": "PAID", "total_cents": 12000}],
        )

    client = StorefrontGatewayClient(
        "http://gateway:8080",
        service_api_key="key",
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    res = client.list_customer_orders(access_token="jwt-tok", limit=10, offset=20)
    assert res.ok is True
    assert res.total_count == 27
    assert "limit=10" in seen_queries[0] and "offset=20" in seen_queries[0]
