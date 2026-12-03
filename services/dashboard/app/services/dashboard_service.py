"""Assemble la réponse du tableau de bord à partir du dépôt analytics."""

from datetime import UTC, datetime
from typing import Protocol

from ..schemas.dashboard import (
    Alert,
    AlertLatency,
    CategoryViews,
    DashboardSummary,
    MinutePoint,
    TodayTotals,
    WarehouseFill,
)


class AnalyticsSource(Protocol):
    """Ce dont le service a besoin : le vrai dépôt PostgreSQL, ou un faux dans les tests."""

    def today_totals(self) -> dict: ...
    def last_hour(self) -> list[dict]: ...
    def recent_alerts(self, limit: int, alert_type: str | None = None) -> list[dict]: ...
    def alert_latency(self) -> list[dict]: ...
    def warehouses(self) -> list[dict]: ...
    def top_categories_last_hour(self, limit: int = 5) -> list[dict]: ...
    def last_update_age_seconds(self) -> float | None: ...


class DashboardService:
    def __init__(self, source: AnalyticsSource) -> None:
        self._source = source

    def summary(self, alerts_limit: int = 10) -> DashboardSummary:
        totals = self._source.today_totals()
        orders = int(totals["orders"])
        return DashboardSummary(
            generated_at=datetime.now(UTC),
            data_freshness_seconds=self._source.last_update_age_seconds(),
            today=TodayTotals(
                orders=orders,
                paid_orders=int(totals["paid_orders"]),
                revenue_cents=int(totals["revenue_cents"]),
                payment_failure_rate=round(1 - int(totals["paid_orders"]) / orders, 4) if orders else 0.0,
            ),
            last_hour=[MinutePoint(**r) for r in self._source.last_hour()],
            alerts=[Alert(**r) for r in self._source.recent_alerts(alerts_limit)],
            alert_latency=[AlertLatency(**{**r, "avg_seconds": float(r["avg_seconds"]),
                                           "max_seconds": float(r["max_seconds"])})
                           for r in self._source.alert_latency()],
            warehouses=[WarehouseFill(**{**r, "fill_pct": float(r["fill_pct"])}) for r in self._source.warehouses()],
            top_categories_last_hour=[CategoryViews(**r) for r in self._source.top_categories_last_hour()],
        )

    def alerts(self, limit: int, alert_type: str | None) -> list[Alert]:
        return [Alert(**r) for r in self._source.recent_alerts(limit, alert_type)]
