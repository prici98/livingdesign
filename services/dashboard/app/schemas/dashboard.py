"""Formats des réponses de l'API du tableau de bord (modèles Pydantic, donc documentés dans /docs)."""

from datetime import datetime

from pydantic import BaseModel, Field


class TodayTotals(BaseModel):
    orders: int = Field(description="Commandes reçues aujourd'hui (UTC)")
    paid_orders: int
    revenue_cents: int = Field(description="Chiffre d'affaires des commandes payées, en centimes")
    payment_failure_rate: float = Field(description="Part des commandes non payées, entre 0 et 1")


class MinutePoint(BaseModel):
    window_start: datetime
    orders: int
    revenue_cents: int


class Alert(BaseModel):
    alert_id: str
    alert_type: str
    severity: str
    product_id: int | None
    warehouse_id: int | None
    message: str
    value: int
    threshold: int
    occurred_at: datetime
    detected_at: datetime


class AlertLatency(BaseModel):
    alert_type: str
    alerts: int
    avg_seconds: float
    max_seconds: float


class WarehouseFill(BaseModel):
    warehouse: str
    city: str | None
    units_stored: int
    capacity_units: int
    fill_pct: float
    status: str


class CategoryViews(BaseModel):
    category: str
    views: int


class DashboardSummary(BaseModel):
    """Tout ce que l'onglet Vue d'ensemble affiche, en un seul appel."""

    generated_at: datetime
    data_freshness_seconds: float | None = Field(
        description="Âge de la dernière donnée temps réel ; null si le streaming n'a encore rien écrit")
    today: TodayTotals
    last_hour: list[MinutePoint] = Field(description="Commandes et CA par minute sur la dernière heure")
    alerts: list[Alert] = Field(description="Les dernières alertes temps réel")
    alert_latency: list[AlertLatency] = Field(description="Délai entre un événement et sa détection")
    warehouses: list[WarehouseFill] = Field(description="Taux de remplissage (zone consumption du lakehouse)")
    top_categories_last_hour: list[CategoryViews]
