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


FINANCE_ROLES = frozenset({"admin", "analyst"})
ORDERS_ROLES = frozenset({"admin", "analyst", "logistics"})
WAREHOUSE_ROLES = frozenset({"admin", "analyst", "logistics"})


class DashboardService:
    def __init__(self, source: AnalyticsSource) -> None:
        self._source = source

    @staticmethod
    def _role_flags(roles: tuple[str, ...] | None) -> tuple[bool, bool, bool]:
        """Retourne (can_see_finance, can_see_orders, can_see_warehouses) selon la matrice RBAC."""
        if roles is None:
            return True, True, True
        normalized = {r.lower() for r in roles}
        return (
            bool(normalized & FINANCE_ROLES),
            bool(normalized & ORDERS_ROLES),
            bool(normalized & WAREHOUSE_ROLES),
        )

    def summary(
        self,
        alerts_limit: int = 10,
        *,
        roles: tuple[str, ...] | None = None,
    ) -> DashboardSummary:
        can_finance, can_orders, can_warehouses = self._role_flags(roles)
        totals = self._source.today_totals()
        orders = int(totals["orders"]) if can_orders else 0
        paid_orders = int(totals["paid_orders"]) if can_finance else 0
        revenue_cents = int(totals["revenue_cents"]) if can_finance else 0
        failure_rate = round(1 - paid_orders / orders, 4) if (can_finance and orders) else 0.0

        last_hour_points: list[MinutePoint] = []
        if can_orders:
            last_hour_points = [
                MinutePoint(
                    window_start=r["window_start"],
                    orders=int(r["orders"]),
                    revenue_cents=int(r["revenue_cents"]) if can_finance else 0,
                )
                for r in self._source.last_hour()
            ]

        alert_filter = None if can_orders else "LOW_STOCK"
        alerts = [Alert(**r) for r in self._source.recent_alerts(alerts_limit, alert_filter)]

        alert_latency = (
            [
                AlertLatency(
                    **{
                        **r,
                        "avg_seconds": float(r["avg_seconds"]),
                        "max_seconds": float(r["max_seconds"]),
                    }
                )
                for r in self._source.alert_latency()
            ]
            if can_finance
            else []
        )

        warehouses = (
            [WarehouseFill(**{**r, "fill_pct": float(r["fill_pct"])}) for r in self._source.warehouses()]
            if can_warehouses
            else []
        )

        return DashboardSummary(
            generated_at=datetime.now(UTC),
            data_freshness_seconds=self._source.last_update_age_seconds(),
            today=TodayTotals(
                orders=orders,
                paid_orders=paid_orders,
                revenue_cents=revenue_cents,
                payment_failure_rate=failure_rate,
            ),
            last_hour=last_hour_points,
            alerts=alerts,
            alert_latency=alert_latency,
            warehouses=warehouses,
            top_categories_last_hour=[CategoryViews(**r) for r in self._source.top_categories_last_hour()],
        )

    def alerts(
        self,
        limit: int,
        alert_type: str | None,
        *,
        roles: tuple[str, ...] | None = None,
    ) -> list[Alert]:
        _, can_orders, _ = self._role_flags(roles)
        if not can_orders:
            if alert_type is not None and alert_type != "LOW_STOCK":
                return []
            effective_type: str | None = "LOW_STOCK"
        else:
            effective_type = alert_type
        return [Alert(**r) for r in self._source.recent_alerts(limit, effective_type)]
