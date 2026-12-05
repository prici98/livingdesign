"""Normalisation du payload DashboardSummary (services/dashboard) pour l'interface Streamlit."""

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class OverviewMetrics:
    """Indicateurs normalises prets a afficher dans l'onglet Vue d'ensemble."""

    orders_today: int
    paid_orders_today: int
    revenue_cents_today: int
    avg_basket_cents: int
    payment_failure_rate_pct: float
    data_freshness_seconds: float | None
    last_hour: list[dict[str, Any]]
    alerts: list[dict[str, Any]]
    alert_latency: list[dict[str, Any]]
    top_categories_last_hour: list[dict[str, Any]]
    warehouses: list[dict[str, Any]] = field(default_factory=list)


def parse_dashboard_summary(payload: Any) -> OverviewMetrics:
    """Extrait les indicateurs du schema imbrique DashboardSummary avec valeurs par defaut sures."""
    data = payload if isinstance(payload, dict) else {}
    today = data.get("today") if isinstance(data.get("today"), dict) else {}

    orders_today = int(today.get("orders", 0) or 0)
    paid_orders_today = int(today.get("paid_orders", 0) or 0)
    revenue_cents_today = int(today.get("revenue_cents", 0) or 0)
    avg_basket_cents = revenue_cents_today // paid_orders_today if paid_orders_today > 0 else 0
    failure_rate = float(today.get("payment_failure_rate", 0.0) or 0.0)

    raw_freshness = data.get("data_freshness_seconds")
    freshness = float(raw_freshness) if raw_freshness is not None else None

    return OverviewMetrics(
        orders_today=orders_today,
        paid_orders_today=paid_orders_today,
        revenue_cents_today=revenue_cents_today,
        avg_basket_cents=avg_basket_cents,
        payment_failure_rate_pct=round(failure_rate * 100.0, 1),
        data_freshness_seconds=freshness,
        last_hour=list(data.get("last_hour") or []),
        alerts=list(data.get("alerts") or []),
        alert_latency=list(data.get("alert_latency") or []),
        top_categories_last_hour=list(data.get("top_categories_last_hour") or []),
        warehouses=list(data.get("warehouses") or []),
    )
