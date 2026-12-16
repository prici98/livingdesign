"""Verifie la coherence statique entre Docker Compose, la Gateway NGINX et Prometheus."""

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def _load_all_compose_services() -> set[str]:
    """Charge l'ensemble des noms de services declares dans les fichiers Docker Compose."""
    compose_files = [
        ROOT / "infra" / "docker-compose.yml",
        ROOT / "infra" / "compose" / "services.yml",
        ROOT / "infra" / "compose" / "observability.yml",
    ]
    services: set[str] = set()
    for path in compose_files:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        services.update((data.get("services") or {}).keys())
    return services


def test_compose_declares_dashboard_and_observability_stack() -> None:
    services = _load_all_compose_services()
    expected = {"dashboard", "prometheus", "grafana", "kafka-exporter", "gateway", "s3"}
    assert expected.issubset(services), f"Services manquants dans Compose : {expected - services}"


def test_prometheus_targets_exist_in_compose() -> None:
    services = _load_all_compose_services()
    prom_cfg = yaml.safe_load(
        (ROOT / "infra" / "observability" / "prometheus" / "prometheus.yml").read_text(encoding="utf-8")
    )
    for scrape in prom_cfg.get("scrape_configs", []):
        for static_cfg in scrape.get("static_configs", []):
            for target in static_cfg.get("targets", []):
                host = target.split(":", 1)[0]
                assert host in services, f"Cible Prometheus '{target}' absente de Docker Compose"


def test_nginx_routes_dashboard_api() -> None:
    nginx_conf = (ROOT / "gateway" / "nginx.conf").read_text(encoding="utf-8")
    assert "resolver 127.0.0.11" in nginx_conf
    assert "set $dashboard_upstream dashboard:8006;" in nginx_conf
    assert "location /api/v1/dashboard" in nginx_conf


def test_nginx_enforces_jwt_verification_via_auth_request() -> None:
    nginx_conf = (ROOT / "gateway" / "nginx.conf").read_text(encoding="utf-8")
    assert "location = /_auth_verify" in nginx_conf
    assert "set $auth_upstream      auth:8005;" in nginx_conf
    assert "proxy_pass              http://$auth_upstream/v1/auth/verify;" in nginx_conf
    assert "auth_request /_auth_verify;" in nginx_conf
    assert "location @unauthorized" in nginx_conf
    assert "application/problem+json" in nginx_conf


def test_postgres_init_scripts_are_lexicographically_ordered() -> None:
    sql_files = sorted(p.name for p in (ROOT / "db" / "postgres" / "init").glob("*.sql"))
    assert sql_files == [
        "01_livingdesign.sql",
        "02_livingdesign_analytics.sql",
        "03_livingdesign_lake.sql",
    ]
