"""Couche applicative (cas d'usage) du microservice Payments."""

import logging
from uuid import UUID

from ..core.exceptions import (
    IdempotencyConflictError,
    OrderPaymentsNotFoundError,
    PaymentNotFoundError,
)
from ..domain.rules import DEFAULT_MAX_PAYMENT_AMOUNT_CENTS, evaluate_payment
from ..models.payment import PaymentRecord
from ..repositories.payment_repository import PaymentRepositoryProtocol

logger = logging.getLogger(__name__)


class PaymentService:
    """Orchestre les cas d'usage de paiement entre le domaine pur et le repository."""

    def __init__(
        self,
        repository: PaymentRepositoryProtocol,
        max_amount_cents: int = DEFAULT_MAX_PAYMENT_AMOUNT_CENTS,
    ) -> None:
        self._repository = repository
        self._max_amount_cents = max_amount_cents

    def process_payment(
        self,
        *,
        order_id: int,
        amount_cents: int,
        idempotency_key: UUID,
        body_idempotency_key: UUID | None = None,
    ) -> tuple[PaymentRecord, bool]:
        """Traite une demande de paiement de maniere idempotente.

        Retourne un tuple (PaymentRecord, created) ou created=True signifie une nouvelle
        transaction (HTTP 201) et created=False un rejeu idempotent (HTTP 200).
        """
        if body_idempotency_key is not None and body_idempotency_key != idempotency_key:
            raise IdempotencyConflictError(
                "La cle Idempotency-Key du header ne correspond pas a idempotency_key du corps."
            )

        decision = evaluate_payment(amount_cents, max_amount_cents=self._max_amount_cents)
        record, created = self._repository.create_idempotent(
            order_id=order_id,
            amount_cents=amount_cents,
            status=decision.status,
            idempotency_key=idempotency_key,
            failure_reason=decision.failure_reason,
        )

        if created:
            logger.info(
                "Payment created id=%s order_id=%s amount_cents=%s status=%s reason=%s",
                record.id,
                record.order_id,
                record.amount_cents,
                record.status.value,
                record.failure_reason.value if record.failure_reason else "NONE",
            )
        else:
            logger.info(
                "Idempotent replay id=%s idempotency_key=%s status=%s",
                record.id,
                record.idempotency_key,
                record.status.value,
            )

        return record, created

    def get_payment(self, payment_id: int) -> PaymentRecord:
        """Recupere un paiement par identifiant ou leve PaymentNotFoundError."""
        record = self._repository.get_by_id(payment_id)
        if record is None:
            raise PaymentNotFoundError(payment_id)
        return record

    def get_payments_for_order(self, order_id: int) -> list[PaymentRecord]:
        """Recupere les paiements d'une commande ou leve OrderPaymentsNotFoundError."""
        records = self._repository.list_by_order_id(order_id)
        if not records:
            raise OrderPaymentsNotFoundError(order_id)
        return records
