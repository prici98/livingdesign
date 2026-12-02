"""Schemas Pydantic d'entree/sortie conformes a contracts/openapi/orders.yaml."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, PositiveInt

from ..models.order import OrderItemRecord, OrderRecord, OrderStatus


class OrderItemRequest(BaseModel):
    """Article commande dans POST /v1/orders."""

    model_config = ConfigDict(extra="forbid")

    product_id: PositiveInt
    quantity: PositiveInt
    warehouse_id: PositiveInt


class OrderCreateRequest(BaseModel):
    """Corps de la requete POST /v1/orders."""

    model_config = ConfigDict(extra="forbid")

    customer_id: PositiveInt
    items: list[OrderItemRequest] = Field(min_length=1)


class OrderItemResponse(BaseModel):
    """Ligne d'article dans la reponse commande."""

    product_id: int
    quantity: int
    unit_price_cents: int

    @classmethod
    def from_record(cls, record: OrderItemRecord) -> "OrderItemResponse":
        return cls(
            product_id=record.product_id,
            quantity=record.quantity,
            unit_price_cents=record.unit_price_cents,
        )


class OrderResponse(BaseModel):
    """Representation JSON d'une commande conforme a contracts/openapi/orders.yaml."""

    id: int
    customer_id: int
    status: OrderStatus
    total_cents: int
    created_at: datetime
    items: list[OrderItemResponse]

    @classmethod
    def from_record(cls, record: OrderRecord) -> "OrderResponse":
        return cls(
            id=record.id,
            customer_id=record.customer_id,
            status=record.status,
            total_cents=record.total_cents,
            created_at=record.created_at,
            items=[OrderItemResponse.from_record(item) for item in record.items],
        )


class HealthResponse(BaseModel):
    """Reponse de la sonde de disponibilite GET /health."""

    status: str = "healthy"
