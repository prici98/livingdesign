"""Verifie la validite JSON et la coherence PromQL des tableaux de bord Grafana."""

import json
from pathlib import Path

import yaml

DASHBOARDS_DIR = Path(__file__).resolve().parents[1] / "infra" / "observability" / "grafana" / "dashboards"
ALERTS_FILE = Path(__file__).resolve().parents[1] / "infra" / "observability" / "prometheus" / "alerts.yml"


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
    assert "histogram_quantile(0.95" in exprs
    assert "histogram_quantile(0.99" in exprs
    assert "livingdesign_warehouse_fill_pct" in exprs
    assert 'status_code=~"5.."' in exprs


def test_prometheus_alerts_cover_warehouse_saturation_and_p99_latency() -> None:
    alerts_cfg = yaml.safe_load(ALERTS_FILE.read_text(encoding="utf-8"))
    alert_names = {
        rule["alert"]
        for group in alerts_cfg.get("groups", [])
        for rule in group.get("rules", [])
    }
    assert "EntrepotSaturationProche" in alert_names
    assert "ServiceLatenceP99Elevee" in alert_names
    assert "ServiceIndisponible" in alert_names
    assert "StreamingLagEleve" in alert_names
