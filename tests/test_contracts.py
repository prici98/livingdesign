"""Validation structurelle et syntaxique des contrats d'API."""

from pathlib import Path
from graphql import build_schema
import yaml

CONTRACTS_DIR = Path(__file__).resolve().parent.parent / "contracts"


def test_payments_openapi_spec_structure():
    """Verifie que le contrat OpenAPI versionne de payments est valide et complet."""
    spec_path = CONTRACTS_DIR / "openapi" / "payments.yaml"
    assert spec_path.is_file(), "Le fichier payments.yaml est introuvable."

    with open(spec_path, encoding="utf-8") as f:
        spec = yaml.safe_load(f)

    assert spec.get("openapi", "").startswith("3.1"), "OpenAPI doit etre en version 3.1.x"
    assert "info" in spec and "title" in spec["info"]
    assert "paths" in spec

    # Verifie les endpoints versionnes /v1 et healthcheck
    paths = spec["paths"]
    assert "/v1/payments" in paths
    assert "post" in paths["/v1/payments"]
    assert "/v1/payments/{id}" in paths
    assert "/v1/payments/order/{order_id}" in paths
    assert "/health" in paths

    # Verifie l'entete d'idempotence sur POST /v1/payments
    post_params = paths["/v1/payments"]["post"].get("parameters", [])
    header_names = [p.get("name") for p in post_params if p.get("in") == "header"]
    assert "Idempotency-Key" in header_names

    # Verifie la declaration de la securite (Bearer JWT et API Key)
    sec_schemes = spec.get("components", {}).get("securitySchemes", {})
    assert "BearerAuth" in sec_schemes
    assert "ApiKeyAuth" in sec_schemes

    # Verifie les reponses 401 et 403 sur POST /v1/payments
    responses = paths["/v1/payments"]["post"].get("responses", {})
    assert "401" in responses
    assert "403" in responses

    # Verifie les schemas critiques
    schemas = spec.get("components", {}).get("schemas", {})
    assert "Payment" in schemas
    assert "PaymentStatus" in schemas
    assert "FailureReason" in schemas
    assert "PaymentCreateRequest" in schemas
    assert "ProblemDetails" in schemas


def test_inventory_openapi_spec_structure():
    """Verifie que le contrat OpenAPI versionne de inventory est valide et complet."""
    spec_path = CONTRACTS_DIR / "openapi" / "inventory.yaml"
    assert spec_path.is_file(), "Le fichier inventory.yaml est introuvable."

    with open(spec_path, encoding="utf-8") as f:
        spec = yaml.safe_load(f)

    assert spec.get("openapi", "").startswith("3.1"), "OpenAPI doit etre en version 3.1.x"
    assert "info" in spec and "title" in spec["info"]
    assert "paths" in spec

    # Verifie les endpoints versionnes du stock, de la Saga et des entrepots
    paths = spec["paths"]
    assert "/v1/stock" in paths
    assert "post" in paths["/v1/stock"]
    assert "/v1/inventory/{id}" in paths
    assert "put" in paths["/v1/inventory/{id}"]
    assert "/v1/stock/{product_id}" in paths
    assert "/v1/stock/low-stock" in paths
    assert "/v1/reservations" in paths
    assert "post" in paths["/v1/reservations"]
    assert "/v1/reservations/{id}" in paths
    assert "/v1/reservations/order/{order_id}" in paths
    assert "/v1/reservations/{id}/release" in paths
    assert "/v1/reservations/{id}/commit" in paths
    assert "/v1/warehouses" in paths
    assert "/v1/warehouses/fill-rate" in paths
    assert "/health" in paths

    # Verifie la declaration de la securite (Bearer JWT et API Key)
    sec_schemes = spec.get("components", {}).get("securitySchemes", {})
    assert "BearerAuth" in sec_schemes
    assert "ApiKeyAuth" in sec_schemes

    # Verifie les reponses de securite 401 et 403 sur les reservations
    reservation_responses = paths["/v1/reservations"]["post"].get("responses", {})
    assert "401" in reservation_responses
    assert "403" in reservation_responses

    # Verifie les schemas cles de stock et Saga
    schemas = spec.get("components", {}).get("schemas", {})
    assert "ProductStockSummary" in schemas
    assert "LowStockAlert" in schemas
    assert "Reservation" in schemas
    assert "ReservationStatus" in schemas
    assert "ReservationCreateRequest" in schemas
    assert "Warehouse" in schemas
    assert "WarehouseFillRate" in schemas
    assert "ProblemDetails" in schemas


def test_catalog_graphql_schema_structure():
    """Verifie que le schema GraphQL de catalog est syntaxiquement valide et complet."""
    schema_path = CONTRACTS_DIR / "graphql" / "schema.graphql"
    assert schema_path.is_file(), "Le fichier schema.graphql est introuvable."

    schema_content = schema_path.read_text(encoding="utf-8")
    schema = build_schema(schema_content)

    # Verifie la presence des types cles et de l'enum de role RBAC
    type_map = schema.type_map
    assert "Product" in type_map
    assert "Category" in type_map
    assert "ProductStatus" in type_map
    assert "Role" in type_map
    assert "SoldPer" in type_map
    assert "AttributeEntry" in type_map
    assert "ProductPage" in type_map
    assert "ProductFilterInput" in type_map
    assert "CreateProductInput" in type_map

    # Verifie les queries attendues
    query_type = schema.query_type
    assert query_type is not None
    assert "product" in query_type.fields
    assert "products" in query_type.fields
    assert "categories" in query_type.fields
    assert "searchProducts" in query_type.fields

    # Verifie les mutations administratives attendues
    mutation_type = schema.mutation_type
    assert mutation_type is not None
    assert "createProduct" in mutation_type.fields
    assert "updateProductPrice" in mutation_type.fields
    assert "setProductStatus" in mutation_type.fields


def test_orders_openapi_spec_structure():
    """Verifie que le contrat OpenAPI versionne de orders est valide et complet."""
    spec_path = CONTRACTS_DIR / "openapi" / "orders.yaml"
    assert spec_path.is_file(), "Le fichier orders.yaml est introuvable."

    with open(spec_path, encoding="utf-8") as f:
        spec = yaml.safe_load(f)

    assert spec.get("openapi", "").startswith("3.1"), "OpenAPI doit etre en version 3.1.x"
    paths = spec["paths"]
    assert "/v1/orders" in paths
    assert "post" in paths["/v1/orders"]
    assert "get" in paths["/v1/orders"]
    assert "/v1/orders/{id}" in paths
    assert "/health" in paths

    # Verifie l'entete Idempotency-Key et les codes de securite/resilience
    post_params = paths["/v1/orders"]["post"].get("parameters", [])
    header_names = [p.get("name") for p in post_params if p.get("in") == "header"]
    assert "Idempotency-Key" in header_names

    responses = paths["/v1/orders"]["post"].get("responses", {})
    assert "401" in responses
    assert "403" in responses
    assert "503" in responses

    sec_schemes = spec.get("components", {}).get("securitySchemes", {})
    assert "BearerAuth" in sec_schemes
    assert "ApiKeyAuth" in sec_schemes

    schemas = spec.get("components", {}).get("schemas", {})
    assert "Order" in schemas
    assert "OrderCreateRequest" in schemas
    assert "OrderStatus" in schemas
    assert "ProblemDetails" in schemas


def test_auth_openapi_spec_structure():
    """Verifie que le contrat OpenAPI versionne de auth est valide et complet."""
    spec_path = CONTRACTS_DIR / "openapi" / "auth.yaml"
    assert spec_path.is_file(), "Le fichier auth.yaml est introuvable."

    with open(spec_path, encoding="utf-8") as f:
        spec = yaml.safe_load(f)

    assert spec.get("openapi", "").startswith("3.1"), "OpenAPI doit etre en version 3.1.x"
    paths = spec["paths"]
    assert "/v1/auth/login" in paths
    assert "/v1/auth/refresh" in paths
    assert "/v1/admin/users" in paths
    assert "/v1/admin/roles" in paths
    assert "/health" in paths

    sec_schemes = spec.get("components", {}).get("securitySchemes", {})
    assert "BearerAuth" in sec_schemes

    admin_responses = paths["/v1/admin/users"]["post"].get("responses", {})
    assert "401" in admin_responses
    assert "403" in admin_responses

    schemas = spec.get("components", {}).get("schemas", {})
    assert "LoginRequest" in schemas
    assert "TokenResponse" in schemas
    assert "UserCreateRequest" in schemas
    assert "RoleAssignRequest" in schemas
    assert "ProblemDetails" in schemas


def test_dashboard_openapi_spec_structure():
    """Verifie que le contrat OpenAPI versionne de dashboard est valide et complet."""
    spec_path = CONTRACTS_DIR / "openapi" / "dashboard.yaml"
    assert spec_path.is_file(), "Le fichier dashboard.yaml est introuvable."

    with open(spec_path, encoding="utf-8") as f:
        spec = yaml.safe_load(f)

    assert spec.get("openapi", "").startswith("3.1"), "OpenAPI doit etre en version 3.1.x"
    paths = spec["paths"]
    assert "/v1/dashboard/summary" in paths
    assert "get" in paths["/v1/dashboard/summary"]
    assert "/v1/dashboard/alerts" in paths
    assert "get" in paths["/v1/dashboard/alerts"]
    assert "/health" in paths

    sec_schemes = spec.get("components", {}).get("securitySchemes", {})
    assert "BearerAuth" in sec_schemes

    summary_responses = paths["/v1/dashboard/summary"]["get"].get("responses", {})
    assert "401" in summary_responses
    assert "403" in summary_responses

    schemas = spec.get("components", {}).get("schemas", {})
    for expected in ("DashboardSummary", "TodayTotals", "Alert", "WarehouseFill", "ProblemDetails"):
        assert expected in schemas

