"""Tests unitaires de la resilience : Circuit Breaker, Retry et Bulkhead."""

import threading

import pytest

from services.orders.app.clients.resilience import CircuitBreaker, CircuitState, ResilientCaller
from services.orders.app.core.exceptions import CircuitBreakerOpenError, DownstreamUnavailableError


def test_circuit_breaker_opens_recovers_and_closes() -> None:
    now = [100.0]
    cb = CircuitBreaker(
        "inventory-service",
        failure_threshold=3,
        recovery_timeout_seconds=10.0,
        clock=lambda: now[0],
    )

    assert cb.state == CircuitState.CLOSED

    # 3 echecs consecutifs ouvrent le circuit
    cb.record_failure()
    cb.record_failure()
    assert cb.state == CircuitState.CLOSED
    cb.record_failure()
    assert cb.state == CircuitState.OPEN

    # Fail-fast tant que le delai de recuperation n'est pas ecoule
    with pytest.raises(CircuitBreakerOpenError):
        cb.before_call()

    # Apres 10 secondes, le circuit passe en HALF_OPEN pour tester la reprise
    now[0] += 10.0
    assert cb.state == CircuitState.HALF_OPEN
    cb.before_call()

    # Un appel reussi referme completement le circuit
    cb.record_success()
    assert cb.state == CircuitState.CLOSED


def test_resilient_caller_retries_then_succeeds() -> None:
    cb = CircuitBreaker("payments-service", failure_threshold=3)
    caller = ResilientCaller(
        "payments-service",
        circuit_breaker=cb,
        max_retries=2,
        sleeper=lambda _: None,
    )
    attempts = {"count": 0}

    def flaky_operation() -> str:
        attempts["count"] += 1
        if attempts["count"] < 2:
            raise ConnectionError("timeout reseau")
        return "ok"

    result = caller.call(flaky_operation, transient_exceptions=(ConnectionError,))
    assert result == "ok"
    assert attempts["count"] == 2
    assert cb.state == CircuitState.CLOSED


def test_resilient_caller_opens_circuit_on_persistent_outage() -> None:
    cb = CircuitBreaker("inventory-service", failure_threshold=2, recovery_timeout_seconds=30.0)
    caller = ResilientCaller(
        "inventory-service",
        circuit_breaker=cb,
        max_retries=1,
        sleeper=lambda _: None,
    )

    def broken_service() -> None:
        raise ConnectionError("service down")

    with pytest.raises(DownstreamUnavailableError):
        caller.call(broken_service, transient_exceptions=(ConnectionError,))

    assert cb.state == CircuitState.OPEN

    # L'appel suivant echoue immediatement sans contacter le service aval
    with pytest.raises(CircuitBreakerOpenError):
        caller.call(broken_service, transient_exceptions=(ConnectionError,))


def test_resilient_caller_bulkhead_rejects_excess_concurrency() -> None:
    cb = CircuitBreaker("catalog-service", failure_threshold=5)
    caller = ResilientCaller(
        "catalog-service",
        circuit_breaker=cb,
        max_retries=0,
        max_concurrent=1,
    )
    entered = threading.Event()
    release = threading.Event()

    def slow_call() -> str:
        entered.set()
        release.wait(timeout=2.0)
        return "done"

    results: list[str] = []
    worker = threading.Thread(target=lambda: results.append(caller.call(slow_call, transient_exceptions=())))
    worker.start()
    assert entered.wait(timeout=2.0)

    # Un second appel concurrent doit etre rejete immediatement par le Bulkhead (max=1)
    with pytest.raises(DownstreamUnavailableError, match="Bulkhead sature"):
        caller.call(lambda: "second", transient_exceptions=())

    release.set()
    worker.join(timeout=2.0)
    assert results == ["done"]
