"""Schemas Pydantic d'entree/sortie conformes a contracts/openapi/inventory.yaml."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, PositiveInt

from ..models.inventory import (
    LowStockAlertRecord,
    ReservationRecord,
    ReservationStatus,
    WarehouseFillRateRecord,
    WarehouseRecord,
    WarehouseStatus,
    WarehouseStockItemRecord,
)


class WarehouseResponse(BaseModel):
    """Representation JSON d'un entrepot."""

    id: int
    name: str
    city: str | None = None
    capacity_units: int

    @classmethod
    def from_record(cls, record: WarehouseRecord) -> "WarehouseResponse":
        return cls(
            id=record.id,
            name=record.name,
            city=record.city,
            capacity_units=record.capacity_units,
        )


class WarehouseFillRateResponse(BaseModel):
    """Representation JSON du taux de remplissage d'un entrepot."""

    id: int
    name: str
    city: str | None = None
    capacity_units: int
    units_stored: int
    fill_pct: float
    status: WarehouseStatus

    @classmethod
    def from_record(cls, record: WarehouseFillRateRecord) -> "WarehouseFillRateResponse":
        return cls(
            id=record.id,
            name=record.name,
            city=record.city,
            capacity_units=record.capacity_units,
            units_stored=record.units_stored,
            fill_pct=record.fill_pct,
            status=record.status,
        )


class WarehouseStockItemResponse(BaseModel):
    """Detail du stock d'un produit dans un entrepot."""

    warehouse_id: int
    warehouse_name: str
    quantity: int
    reserved: int
    available: int

    @classmethod
    def from_record(cls, record: WarehouseStockItemRecord) -> "WarehouseStockItemResponse":
        return cls(
            warehouse_id=record.warehouse_id,
            warehouse_name=record.warehouse_name,
            quantity=record.quantity,
            reserved=record.reserved,
            available=record.available,
        )


class ProductStockSummaryResponse(BaseModel):
    """Synthese de disponibilite consolidee d'un produit tous entrepots confondus."""

    product_id: int
    total_physical_quantity: int
    total_reserved: int
    total_available: int
    warehouses: list[WarehouseStockItemResponse]


class LowStockAlertResponse(BaseModel):
    """Alerte de stock critique (vue SQL low_stock)."""

    product_id: int
    available: int
    threshold: int

    @classmethod
    def from_record(cls, record: LowStockAlertRecord) -> "LowStockAlertResponse":
        return cls(
            product_id=record.product_id,
            available=record.available,
            threshold=record.threshold,
        )


class StockCreateRequest(BaseModel):
    """Corps de la requete POST /v1/stock."""

    model_config = ConfigDict(extra="forbid")

    product_id: PositiveInt
    warehouse_id: PositiveInt
    quantity: int = Field(ge=0)
    low_stock_threshold: int = Field(default=5, ge=0)


class StockUpdateRequest(BaseModel):
    """Corps de la requete PUT /v1/inventory/{id}."""

    model_config = ConfigDict(extra="forbid")

    warehouse_id: PositiveInt
    quantity: int = Field(ge=0)
    low_stock_threshold: int | None = Field(default=None, ge=0)


class ReservationCreateRequest(BaseModel):
    """Corps de la requete POST /v1/reservations."""

    model_config = ConfigDict(extra="forbid")

    id: UUID
    order_id: PositiveInt
    product_id: PositiveInt
    warehouse_id: PositiveInt
    quantity: PositiveInt


class ReservationResponse(BaseModel):
    """Representation JSON d'une reservation Saga."""

    id: UUID
    order_id: int
    product_id: int
    warehouse_id: int
    quantity: int
    status: ReservationStatus
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_record(cls, record: ReservationRecord) -> "ReservationResponse":
        return cls(
            id=record.id,
            order_id=record.order_id,
            product_id=record.product_id,
            warehouse_id=record.warehouse_id,
            quantity=record.quantity,
            status=record.status,
            created_at=record.created_at,
            updated_at=record.updated_at,
        )


class HealthResponse(BaseModel):
    """Reponse de la sonde de disponibilite GET /health."""

    status: str = "healthy"
