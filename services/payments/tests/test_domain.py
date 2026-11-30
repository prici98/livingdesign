"""Tests unitaires purs des regles metier du service Payments (sans base ni HTTP)."""

import pytest

from services.payments.app.domain.rules import DEFAULT_MAX_PAYMENT_AMOUNT_CENTS, evaluate_payment
from services.payments.app.models.payment import FailureReason, PaymentStatus


def test_payment_under_limit_succeeds() -> None:
    decision = evaluate_payment(14_900)
    assert decision.status == PaymentStatus.SUCCESS
    assert decision.failure_reason is None


def test_payment_at_exact_limit_succeeds() -> None:
    decision = evaluate_payment(DEFAULT_MAX_PAYMENT_AMOUNT_CENTS)
    assert decision.status == PaymentStatus.SUCCESS
    assert decision.failure_reason is None


def test_payment_above_limit_fails_with_amount_exceeds_limit() -> None:
    decision = evaluate_payment(DEFAULT_MAX_PAYMENT_AMOUNT_CENTS + 1)
    assert decision.status == PaymentStatus.FAILED
    assert decision.failure_reason == FailureReason.AMOUNT_EXCEEDS_LIMIT


@pytest.mark.parametrize("invalid_amount", [0, -1, -500])
def test_non_positive_amount_raises_value_error(invalid_amount: int) -> None:
    with pytest.raises(ValueError, match="strictement positif"):
        evaluate_payment(invalid_amount)
