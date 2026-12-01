"""Entites et enumerations du domaine Payments, alignees sur le schema PostgreSQL et OpenAPI."""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from uuid import UUID


class PaymentStatus(StrEnum):
    """Statut d'une transaction financiere (colonne payments.status)."""

    PENDING = "PENDING"
    SUCCESS = "SUCCESS"
    FAILED = "FAILED"


class FailureReason(StrEnum):
    """Motif normalise de refus lorsque status vaut FAILED."""

    AMOUNT_EXCEEDS_LIMIT = "AMOUNT_EXCEEDS_LIMIT"
    INSUFFICIENT_FUNDS = "INSUFFICIENT_FUNDS"
    CARD_DECLINED = "CARD_DECLINED"
    SYSTEM_ERROR = "SYSTEM_ERROR"


@dataclass(frozen=True)
class PaymentRecord:
    """Representation immuable d'un paiement stocke dans payments.payments."""

    id: int
    order_id: int
    amount_cents: int
    status: PaymentStatus
    idempotency_key: UUID
    failure_reason: FailureReason | None
    created_at: datetime
