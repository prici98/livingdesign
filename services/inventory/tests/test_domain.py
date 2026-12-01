"""Tests unitaires purs des regles metier du service Inventory (stock et machine a etats Saga)."""

import pytest

from services.inventory.app.domain.rules import (
    TransitionOutcome,
    calculate_available,
    can_reserve,
    evaluate_reservation_transition,
)
from services.inventory.app.models.inventory import ReservationStatus


def test_calculate_available_stock() -> None:
    assert calculate_available(quantity=25, reserved=5) == 20
    assert calculate_available(quantity=10, reserved=10) == 0


def test_calculate_available_rejects_inconsistent_values() -> None:
    with pytest.raises(ValueError):
        calculate_available(quantity=-1, reserved=0)
    with pytest.raises(ValueError):
        calculate_available(quantity=5, reserved=6)


def test_can_reserve_checks_available_capacity() -> None:
    assert can_reserve(quantity=10, reserved=3, requested=7) is True
    assert can_reserve(quantity=10, reserved=3, requested=8) is False


def test_saga_transitions_valid_idempotent_and_forbidden() -> None:
    # Transitions valides depuis RESERVED
    assert (
        evaluate_reservation_transition(ReservationStatus.RESERVED, ReservationStatus.RELEASED)
        == TransitionOutcome.APPLY
    )
    assert (
        evaluate_reservation_transition(ReservationStatus.RESERVED, ReservationStatus.COMMITTED)
        == TransitionOutcome.APPLY
    )

    # Rejeux idempotents
    assert (
        evaluate_reservation_transition(ReservationStatus.RELEASED, ReservationStatus.RELEASED)
        == TransitionOutcome.ALREADY_APPLIED
    )
    assert (
        evaluate_reservation_transition(ReservationStatus.COMMITTED, ReservationStatus.COMMITTED)
        == TransitionOutcome.ALREADY_APPLIED
    )

    # Transitions interdites (conflit d'etat 409)
    assert (
        evaluate_reservation_transition(ReservationStatus.RELEASED, ReservationStatus.COMMITTED)
        == TransitionOutcome.FORBIDDEN
    )
    assert (
        evaluate_reservation_transition(ReservationStatus.COMMITTED, ReservationStatus.RELEASED)
        == TransitionOutcome.FORBIDDEN
    )
