"""Tests de cablage OpenTelemetry sur tous les microservices et Jaeger dans Docker Compose."""

from pathlib import Path

import yaml

from services.auth.app.main import create_app as create_auth_app
from services.catalog.app.main import create_app as create_catalog_app
from services.dashboard.app.main import create_app as create_dashboard_app
from services.inventory.app.main import create_app as create_inventory_app
from services.orders.app.main import create_app as create_orders_app
from services.payments.app.main import create_app as create_payments_app

ROOT = Path(__file__).resolve().parents[1]


def test_all_six_microservices_install_opentelemetry_tracing() -> None:
    factories = [
        ("orders", create_orders_app),
        ("inventory", create_inventory_app),
        ("payments", create_payments_app),
        ("catalog", create_catalog_app),
        ("auth", create_auth_app),
        ("dashboard", create_dashboard_app),
    ]
    for expected_name, factory in factories:
        app = factory()
        assert getattr(app.state, "_otel_tracing_installed", False) is True
        provider = getattr(app.state, "otel_tracer_provider", None)
        assert provider is not None
        assert provider.resource.attributes.get("service.name") == expected_name


def test_compose_wires_jaeger_and_otlp_endpoint_on_all_backend_services() -> None:
    obs = yaml.safe_load((ROOT / "infra" / "compose" / "observability.yml").read_text(encoding="utf-8"))
    assert "jaeger" in obs["services"]
    assert obs["services"]["jaeger"]["environment"]["COLLECTOR_OTLP_ENABLED"] == "true"

    svcs = yaml.safe_load((ROOT / "infra" / "compose" / "services.yml").read_text(encoding="utf-8"))
    for name in ("orders", "inventory", "payments", "catalog", "auth", "dashboard"):
        env = svcs["services"][name]["environment"]
        assert env.get("OTEL_EXPORTER_OTLP_ENDPOINT") == "http://jaeger:4318/v1/traces"
