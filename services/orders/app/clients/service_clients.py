"""Clients HTTP/GraphQL resilients vers catalog, inventory et payments."""

from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

import httpx

from ..core.exceptions import (
    DownstreamUnavailableError,
    InsufficientStockError,
    ProductNotFoundError,
)
from .resilience import CircuitBreaker, ResilientCaller


@dataclass(frozen=True)
class PaymentOutcome:
    """Resultat d'un appel a payments-service."""

    status: str
    failure_reason: str | None = None


class CatalogClientProtocol(Protocol):
    """Interface client vers catalog-service (GraphQL)."""

    def get_product_price_cents(self, product_id: int) -> int:
        ...


class InventoryClientProtocol(Protocol):
    """Interface client vers inventory-service (REST Saga)."""

    def reserve(
        self,
        *,
        reservation_id: UUID,
        order_id: int,
        product_id: int,
        warehouse_id: int,
        quantity: int,
    ) -> None:
        ...

    def commit(self, reservation_id: UUID) -> None:
        ...

    def release(self, reservation_id: UUID) -> None:
        ...


class PaymentsClientProtocol(Protocol):
    """Interface client vers payments-service (REST idempotent)."""

    def process_payment(
        self,
        *,
        order_id: int,
        amount_cents: int,
        idempotency_key: UUID,
    ) -> PaymentOutcome:
        ...


class _TransientHttpError(Exception):
    """Erreur interne signalant un 5xx ou une panne reseau eligible au retry/circuit breaker."""


class HttpCatalogClient:
    """Client GraphQL resilient vers catalog-service."""

    def __init__(
        self,
        base_url: str,
        *,
        api_key: str,
        timeout_seconds: float,
        caller: ResilientCaller,
    ) -> None:
        self._url = f"{base_url.rstrip('/')}/graphql"
        self._headers = {"X-API-Key": api_key}
        self._timeout = timeout_seconds
        self._caller = caller

    def get_product_price_cents(self, product_id: int) -> int:
        query = """
        query GetProductPrice($id: Int!) {
          product(id: $id) {
            productId
            priceCents
            status
          }
        }
        """

        def _do_request() -> int:
            response = httpx.post(
                self._url,
                json={"query": query, "variables": {"id": product_id}},
                headers=self._headers,
                timeout=self._timeout,
            )
            if response.status_code >= 500:
                raise _TransientHttpError(f"HTTP {response.status_code}")
            data = response.json().get("data", {})
            product = data.get("product")
            if product is None or product.get("status") != "ACTIVE":
                raise ProductNotFoundError(product_id)
            return int(product["priceCents"])

        return self._caller.call(
            _do_request,
            transient_exceptions=(httpx.RequestError, _TransientHttpError),
        )


class HttpInventoryClient:
    """Client REST resilient vers inventory-service (Saga reserve / commit / release)."""

    def __init__(
        self,
        base_url: str,
        *,
        api_key: str,
        timeout_seconds: float,
        caller: ResilientCaller,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._headers = {"X-API-Key": api_key}
        self._timeout = timeout_seconds
        self._caller = caller

    def reserve(
        self,
        *,
        reservation_id: UUID,
        order_id: int,
        product_id: int,
        warehouse_id: int,
        quantity: int,
    ) -> None:
        def _do_request() -> None:
            response = httpx.post(
                f"{self._base_url}/v1/reservations",
                json={
                    "id": str(reservation_id),
                    "order_id": order_id,
                    "product_id": product_id,
                    "warehouse_id": warehouse_id,
                    "quantity": quantity,
                },
                headers=self._headers,
                timeout=self._timeout,
            )
            if response.status_code == 409:
                raise InsufficientStockError(product_id, warehouse_id)
            if response.status_code == 404:
                raise ProductNotFoundError(product_id)
            if response.status_code >= 500:
                raise _TransientHttpError(f"HTTP {response.status_code}")
            if response.status_code not in (200, 201):
                raise DownstreamUnavailableError("inventory-service", f"Unexpected HTTP {response.status_code}")

        self._caller.call(_do_request, transient_exceptions=(httpx.RequestError, _TransientHttpError))

    def commit(self, reservation_id: UUID) -> None:
        def _do_request() -> None:
            response = httpx.post(
                f"{self._base_url}/v1/reservations/{reservation_id}/commit",
                headers=self._headers,
                timeout=self._timeout,
            )
            if response.status_code >= 500:
                raise _TransientHttpError(f"HTTP {response.status_code}")

        self._caller.call(_do_request, transient_exceptions=(httpx.RequestError, _TransientHttpError))

    def release(self, reservation_id: UUID) -> None:
        def _do_request() -> None:
            response = httpx.post(
                f"{self._base_url}/v1/reservations/{reservation_id}/release",
                headers=self._headers,
                timeout=self._timeout,
            )
            if response.status_code >= 500:
                raise _TransientHttpError(f"HTTP {response.status_code}")

        self._caller.call(_do_request, transient_exceptions=(httpx.RequestError, _TransientHttpError))


class HttpPaymentsClient:
    """Client REST resilient vers payments-service."""

    def __init__(
        self,
        base_url: str,
        *,
        api_key: str,
        timeout_seconds: float,
        caller: ResilientCaller,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._headers = {"X-API-Key": api_key}
        self._timeout = timeout_seconds
        self._caller = caller

    def process_payment(
        self,
        *,
        order_id: int,
        amount_cents: int,
        idempotency_key: UUID,
    ) -> PaymentOutcome:
        def _do_request() -> PaymentOutcome:
            headers = {**self._headers, "Idempotency-Key": str(idempotency_key)}
            response = httpx.post(
                f"{self._base_url}/v1/payments",
                json={"order_id": order_id, "amount_cents": amount_cents},
                headers=headers,
                timeout=self._timeout,
            )
            if response.status_code >= 500:
                raise _TransientHttpError(f"HTTP {response.status_code}")
            body = response.json()
            return PaymentOutcome(status=body["status"], failure_reason=body.get("failure_reason"))

        return self._caller.call(_do_request, transient_exceptions=(httpx.RequestError, _TransientHttpError))


def build_resilient_caller(
    service_name: str,
    *,
    failure_threshold: int,
    recovery_seconds: float,
    max_retries: int,
    max_concurrent: int,
) -> ResilientCaller:
    """Fabrique un ResilientCaller equipe de son propre CircuitBreaker et Bulkhead."""
    cb = CircuitBreaker(
        service_name=service_name,
        failure_threshold=failure_threshold,
        recovery_timeout_seconds=recovery_seconds,
    )
    return ResilientCaller(
        service_name=service_name,
        circuit_breaker=cb,
        max_retries=max_retries,
        max_concurrent=max_concurrent,
    )
