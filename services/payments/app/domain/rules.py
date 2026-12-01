"""Regles metier pures du service Payments (aucune dependance HTTP ni base de donnees)."""

from dataclasses import dataclass

from ..models.payment import FailureReason, PaymentStatus

DEFAULT_MAX_PAYMENT_AMOUNT_CENTS = 300_000


@dataclass(frozen=True)
class PaymentDecision:
    """Resultat deterministe de l'evaluation metier d'une demande de paiement."""

    status: PaymentStatus
    failure_reason: FailureReason | None = None


def evaluate_payment(
    amount_cents: int,
    max_amount_cents: int = DEFAULT_MAX_PAYMENT_AMOUNT_CENTS,
) -> PaymentDecision:
    """Evalue la regle metier ADR-001 : tout paiement > 3 000 EUR est refuse.

    Args:
        amount_cents: Montant a debiter en centimes entiers (strictement positif).
        max_amount_cents: Plafond autorise en centimes entiers (defaut : 300 000 = 3 000 EUR).

    Returns:
        PaymentDecision indiquant SUCCESS ou FAILED avec AMOUNT_EXCEEDS_LIMIT.
    """
    if amount_cents <= 0:
        raise ValueError("amount_cents doit etre strictement positif")

    if amount_cents > max_amount_cents:
        return PaymentDecision(
            status=PaymentStatus.FAILED,
            failure_reason=FailureReason.AMOUNT_EXCEEDS_LIMIT,
        )

    return PaymentDecision(status=PaymentStatus.SUCCESS, failure_reason=None)
