"""Entites et enumerations du domaine Orders, alignees sur PostgreSQL orders.orders."""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


class OrderStatus(StrEnum):
    """Statuts de cycle de vie d'une commande (contrainte CHECK PostgreSQL)."""

    PENDING = "PENDING"
    PAID = "PAID"
    PREPARING = "PREPARING"
    SHIPPED = "SHIPPED"
    DELIVERED = "DELIVERED"
    CANCELLED = "CANCELLED"
    PAYMENT_FAILED = "PAYMENT_FAILED"


@dataclass(frozen=True)
class OrderItemRecord:
    """Ligne de commande persistee dans orders.order_items."""

    product_id: int
    quantity: int
    unit_price_cents: int


@dataclass(frozen=True)
class OrderRecord:
    """Commande complete avec ses lignes associees."""

    id: int
    customer_id: int
    status: OrderStatus
    total_cents: int
    created_at: datetime
    items: list[OrderItemRecord]
