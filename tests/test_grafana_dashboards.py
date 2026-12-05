"""Verifie la validite JSON et la coherence PromQL des tableaux de bord Grafana."""

import json
from pathlib import Path

DASHBOARDS_DIR = Path(__file__).resolve().parents[1] / "infra" / "observability" / "grafana" / "dashboards"


def test_all_grafana_dashboards_are_valid_json() -> None:
    files = sorted(DASHBOARDS_DIR.glob("*.json"))
    names = {f.name for f in files}
    assert {"flux-temps-reel.json", "sante-des-services.json"}.issubset(names)
    for path in files:
        data = json.loads(path.read_text(encoding="utf-8"))
        assert isinstance(data.get("panels"), list) and len(data["panels"]) > 0


def test_services_health_dashboard_uses_unified_prometheus_metrics() -> None:
    data = json.loads((DASHBOARDS_DIR / "sante-des-services.json").read_text(encoding="utf-8"))
    exprs = " ".join(
        target.get("expr", "")
        for panel in data.get("panels", [])
        for target in panel.get("targets", [])
    )
    assert 'up{job="services"}' in exprs
    assert "http_requests_total" in exprs
    assert "http_request_duration_seconds_bucket" in exprs
    assert 'status_code=~"5.."' in exprs
