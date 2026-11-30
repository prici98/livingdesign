"""Schemas Pydantic d'entree et de sortie alignes sur contracts/openapi/payments.yaml."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, PositiveInt

from ..models.payment import FailureReason, PaymentRecord, PaymentStatus


class PaymentCreateRequest(BaseModel):
    """Corps de la requete POST /v1/payments."""

    model_config = ConfigDict(extra="forbid")

    order_id: PositiveInt
    amount_cents: PositiveInt
    idempotency_key: UUID | None = None


class PaymentResponse(BaseModel):
    """Representation JSON d'un paiement conforme au schema OpenAPI Payment."""

    id: int
    order_id: int
    amount_cents: int
    status: PaymentStatus
    idempotency_key: UUID
    failure_reason: FailureReason | None = None
    created_at: datetime

    @classmethod
    def from_record(cls, record: PaymentRecord) -> "PaymentResponse":
        """Convertit une entite domaine PaymentRecord en reponse API."""
        return cls(
            id=record.id,
            order_id=record.order_id,
            amount_cents=record.amount_cents,
            status=record.status,
            idempotency_key=record.idempotency_key,
            failure_reason=record.failure_reason,
            created_at=record.created_at,
        )


class HealthResponse(BaseModel):
    """Reponse de la sonde de disponibilite GET /health."""

    status: str = "healthy"
