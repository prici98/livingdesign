"""Primitives de resilience pour les appels sortants : Circuit Breaker, Retry, Timeout et Bulkhead."""

import logging
import threading
import time
from collections.abc import Callable
from enum import StrEnum
from typing import TypeVar

from ..core.exceptions import CircuitBreakerOpenError, DownstreamUnavailableError

logger = logging.getLogger(__name__)

T = TypeVar("T")


class CircuitState(StrEnum):
    """Etats standards d'un circuit breaker."""

    CLOSED = "CLOSED"
    OPEN = "OPEN"
    HALF_OPEN = "HALF_OPEN"


class CircuitBreaker:
    """Coupe-circuit thread-safe (CLOSED -> OPEN -> HALF_OPEN -> CLOSED).

    Apres `failure_threshold` echecs consecutifs, le circuit s'ouvre et rejette
    immediatement les appels (fail-fast) pendant `recovery_timeout_seconds`.
    """

    def __init__(
        self,
        service_name: str,
        *,
        failure_threshold: int = 3,
        recovery_timeout_seconds: float = 15.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.service_name = service_name
        self._failure_threshold = failure_threshold
        self._recovery_timeout = recovery_timeout_seconds
        self._clock = clock
        self._lock = threading.Lock()
        self._state = CircuitState.CLOSED
        self._consecutive_failures = 0
        self._opened_at: float | None = None

    @property
    def state(self) -> CircuitState:
        with self._lock:
            self._maybe_transition_to_half_open()
            return self._state

    def _maybe_transition_to_half_open(self) -> None:
        if (
            self._state == CircuitState.OPEN
            and self._opened_at is not None
            and (self._clock() - self._opened_at) >= self._recovery_timeout
        ):
            self._state = CircuitState.HALF_OPEN
            logger.info("CircuitBreaker[%s] transition OPEN -> HALF_OPEN", self.service_name)

    def before_call(self) -> None:
        """Verifie si l'appel est autorise ; leve CircuitBreakerOpenError si le circuit est ouvert."""
        with self._lock:
            self._maybe_transition_to_half_open()
            if self._state == CircuitState.OPEN:
                raise CircuitBreakerOpenError(self.service_name)

    def record_success(self) -> None:
        """Reinitialise les compteurs et referme le circuit apres un appel reussi."""
        with self._lock:
            if self._state != CircuitState.CLOSED:
                logger.info("CircuitBreaker[%s] transition %s -> CLOSED", self.service_name, self._state.value)
            self._state = CircuitState.CLOSED
            self._consecutive_failures = 0
            self._opened_at = None

    def record_failure(self) -> None:
        """Enregistre un echec transitoire et ouvre le circuit si le seuil est atteint."""
        with self._lock:
            self._consecutive_failures += 1
            if self._state == CircuitState.HALF_OPEN or self._consecutive_failures >= self._failure_threshold:
                if self._state != CircuitState.OPEN:
                    logger.warning(
                        "CircuitBreaker[%s] transition %s -> OPEN after %s failures",
                        self.service_name,
                        self._state.value,
                        self._consecutive_failures,
                    )
                self._state = CircuitState.OPEN
                self._opened_at = self._clock()


class ResilientCaller:
    """Execute un appel sortant en combinant Bulkhead, CircuitBreaker et Retry avec backoff."""

    def __init__(
        self,
        service_name: str,
        *,
        circuit_breaker: CircuitBreaker,
        max_retries: int = 2,
        backoff_base_seconds: float = 0.2,
        max_concurrent: int = 20,
        sleeper: Callable[[float], None] = time.sleep,
    ) -> None:
        self.service_name = service_name
        self.circuit_breaker = circuit_breaker
        self._max_retries = max_retries
        self._backoff_base = backoff_base_seconds
        self._semaphore = threading.BoundedSemaphore(max_concurrent)
        self._sleeper = sleeper

    def call(
        self,
        operation: Callable[[], T],
        *,
        transient_exceptions: tuple[type[Exception], ...],
    ) -> T:
        """Execute `operation` avec isolation bulkhead, coupe-circuit et retries sur erreurs transitoires."""
        self.circuit_breaker.before_call()

        acquired = self._semaphore.acquire(blocking=False)
        if not acquired:
            raise DownstreamUnavailableError(self.service_name, "Bulkhead sature (trop d'appels simultanes)")

        try:
            last_error: Exception | None = None
            attempts = self._max_retries + 1
            for attempt in range(attempts):
                # Re-verifie le circuit avant chaque tentative
                self.circuit_breaker.before_call()
                try:
                    result = operation()
                    self.circuit_breaker.record_success()
                    return result
                except transient_exceptions as exc:
                    last_error = exc
                    self.circuit_breaker.record_failure()
                    logger.warning(
                        "Transient failure calling %s (attempt %s/%s): %s",
                        self.service_name,
                        attempt + 1,
                        attempts,
                        exc,
                    )
                    if attempt < attempts - 1 and self.circuit_breaker.state != CircuitState.OPEN:
                        self._sleeper(self._backoff_base * (2**attempt))

            raise DownstreamUnavailableError(self.service_name, str(last_error))
        finally:
            self._semaphore.release()
