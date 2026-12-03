"""Accès au schéma analytics de PostgreSQL : requêtes SQL et rien d'autre."""

from typing import Any

import psycopg
from psycopg.rows import dict_row


class AnalyticsRepository:
    """Lit les tables écrites par le job Spark Streaming et par le pipeline du lakehouse."""

    def __init__(self, dsn: str) -> None:
        self._dsn = dsn

    def _query(self, sql: str, params: tuple = ()) -> list[dict[str, Any]]:
        # dict_row : chaque ligne devient un dictionnaire {colonne: valeur}.
        with psycopg.connect(self._dsn, row_factory=dict_row) as conn:
            return conn.execute(sql, params).fetchall()

    def today_totals(self) -> dict[str, Any]:
        rows = self._query("""
            SELECT COALESCE(sum(orders), 0) AS orders, COALESCE(sum(paid_orders), 0) AS paid_orders,
                   COALESCE(sum(revenue_cents), 0) AS revenue_cents
            FROM analytics.orders_per_minute
            WHERE window_start >= date_trunc('day', now())""")
        return rows[0]

    def last_hour(self) -> list[dict[str, Any]]:
        return self._query("""
            SELECT window_start, orders, revenue_cents FROM analytics.orders_per_minute
            WHERE window_start >= now() - interval '1 hour' ORDER BY window_start""")

    def recent_alerts(self, limit: int, alert_type: str | None = None) -> list[dict[str, Any]]:
        return self._query("""
            SELECT alert_id, alert_type, severity, product_id, warehouse_id, message, value, threshold,
                   occurred_at, detected_at
            FROM analytics.alerts
            WHERE %s::text IS NULL OR alert_type = %s
            ORDER BY detected_at DESC LIMIT %s""", (alert_type, alert_type, limit))

    def alert_latency(self) -> list[dict[str, Any]]:
        return self._query("SELECT alert_type, alerts, avg_seconds, max_seconds FROM analytics.alert_latency")

    def warehouses(self) -> list[dict[str, Any]]:
        # Table écrite par le lakehouse : elle n'existe qu'après son premier lancement.
        exists = self._query("SELECT to_regclass('analytics.lake_warehouse_fill_rate') IS NOT NULL AS ok")[0]["ok"]
        if not exists:
            return []
        return self._query("""
            SELECT warehouse, city, units_stored, capacity_units, fill_pct, status
            FROM analytics.lake_warehouse_fill_rate ORDER BY fill_pct DESC""")

    def top_categories_last_hour(self, limit: int = 5) -> list[dict[str, Any]]:
        return self._query("""
            SELECT category, sum(views) AS views FROM analytics.category_views_per_minute
            WHERE window_start >= now() - interval '1 hour'
            GROUP BY category ORDER BY views DESC LIMIT %s""", (limit,))

    def last_update_age_seconds(self) -> float | None:
        row = self._query("""
            SELECT extract(epoch FROM now() - max(updated_at)) AS age FROM analytics.orders_per_minute""")[0]
        return None if row["age"] is None else float(row["age"])
