"""Regles metier pures du service Inventory (stock disponible et machine a etats Saga)."""

from enum import StrEnum

from ..models.inventory import ReservationStatus


class TransitionOutcome(StrEnum):
    """Resultat de la verification d'une transition d'etat Saga."""

    APPLY = "APPLY"
    ALREADY_APPLIED = "ALREADY_APPLIED"
    FORBIDDEN = "FORBIDDEN"


def calculate_available(quantity: int, reserved: int) -> int:
    """Calcule la quantite reellement vendable (quantity - reserved)."""
    if quantity < 0 or reserved < 0:
        raise ValueError("Les quantites physiques et reservees doivent etre >= 0")
    if reserved > quantity:
        raise ValueError("Le stock reserve ne peut jamais depasser le stock physique")
    return quantity - reserved


def can_reserve(quantity: int, reserved: int, requested: int) -> bool:
    """Indique si la quantite demandee peut etre reservee sans depasser le stock disponible."""
    if requested <= 0:
        raise ValueError("La quantite demandee doit etre strictement positive")
    return calculate_available(quantity, reserved) >= requested


def evaluate_reservation_transition(
    current: ReservationStatus,
    target: ReservationStatus,
) -> TransitionOutcome:
    """Evalue la validite d'une transition d'etat Saga (idempotence incluse).

    Regles :
    - RESERVED -> RELEASED ou COMMITTED : APPLY (transition valide)
    - RELEASED -> RELEASED ou COMMITTED -> COMMITTED : ALREADY_APPLIED (rejeu idempotent)
    - RELEASED -> COMMITTED ou COMMITTED -> RELEASED : FORBIDDEN (409 Conflict)
    """
    if target == ReservationStatus.RESERVED:
        if current == ReservationStatus.RESERVED:
            return TransitionOutcome.ALREADY_APPLIED
        return TransitionOutcome.FORBIDDEN

    if current == target:
        return TransitionOutcome.ALREADY_APPLIED

    if current == ReservationStatus.RESERVED:
        return TransitionOutcome.APPLY

    return TransitionOutcome.FORBIDDEN
