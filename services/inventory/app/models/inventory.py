"""Entites et enumerations du domaine Inventory, alignees sur PostgreSQL et OpenAPI."""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from uuid import UUID


class ReservationStatus(StrEnum):
    """Cycle de vie d'une reservation dans le pattern Saga."""

    RESERVED = "RESERVED"
    RELEASED = "RELEASED"
    COMMITTED = "COMMITTED"


class WarehouseStatus(StrEnum):
    """Statut d'occupation d'un entrepot logistique."""

    NORMAL = "NORMAL"
    SATURATION_PROCHE = "SATURATION_PROCHE"


@dataclass(frozen=True)
class WarehouseRecord:
    """Entrepot stocke dans inventory.warehouses."""

    id: int
    name: str
    city: str | None
    capacity_units: int


@dataclass(frozen=True)
class WarehouseFillRateRecord:
    """Projection issue de la vue SQL inventory.warehouse_fill_rate."""

    id: int
    name: str
    city: str | None
    capacity_units: int
    units_stored: int
    fill_pct: float
    status: WarehouseStatus


@dataclass(frozen=True)
class WarehouseStockItemRecord:
    """Stock d'un produit dans un entrepot specifique."""

    warehouse_id: int
    warehouse_name: str
    quantity: int
    reserved: int
    low_stock_threshold: int = 5

    @property
    def available(self) -> int:
        return self.quantity - self.reserved


@dataclass(frozen=True)
class LowStockAlertRecord:
    """Alerte issue de la vue SQL inventory.low_stock."""

    product_id: int
    available: int
    threshold: int


@dataclass(frozen=True)
class ReservationRecord:
    """Reservation de stock stockee dans inventory.reservations."""

    id: UUID
    order_id: int
    product_id: int
    warehouse_id: int
    quantity: int
    status: ReservationStatus
    created_at: datetime
    updated_at: datetime
