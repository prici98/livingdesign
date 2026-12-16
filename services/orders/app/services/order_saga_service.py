"""Orchestrateur du pattern Saga pour le microservice Orders."""

import logging
from dataclasses import dataclass
from uuid import UUID, uuid5

from ..clients.service_clients import (
    CatalogClientProtocol,
    InventoryClientProtocol,
    PaymentsClientProtocol,
)
from ..core.exceptions import OrderNotFoundError
from ..events.publisher import OrderEventPublisherProtocol
from ..models.order import OrderItemRecord, OrderRecord, OrdersSummary, OrderStatus
from ..repositories.orders_repository import OrdersRepositoryProtocol

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class RequestedOrderItem:
    """Article demande en entree avant resolution du prix catalogue."""

    product_id: int
    quantity: int
    warehouse_id: int


class OrderSagaService:
    """Orchestre le cycle de vie d'une commande : catalog -> inventory -> payments -> Kafka."""

    def __init__(
        self,
        *,
        repository: OrdersRepositoryProtocol,
        catalog_client: CatalogClientProtocol,
        inventory_client: InventoryClientProtocol,
        payments_client: PaymentsClientProtocol,
        event_publisher: OrderEventPublisherProtocol,
    ) -> None:
        self._repository = repository
        self._catalog = catalog_client
        self._inventory = inventory_client
        self._payments = payments_client
        self._publisher = event_publisher

    def create_order(
        self,
        *,
        idempotency_key: UUID,
        customer_id: int,
        requested_items: list[RequestedOrderItem],
    ) -> tuple[OrderRecord, bool]:
        """Execute la Saga de creation de commande de maniere idempotente.

        Retourne (OrderRecord, created) ou created=False indique un rejeu idempotent (HTTP 200).
        """
        existing = self._repository.find_by_idempotency_key(idempotency_key)
        if existing is not None:
            logger.info("Idempotent order replay order_id=%s key=%s", existing.id, idempotency_key)
            return existing, False

        # Etape 1 : recuperation des prix officiels depuis catalog-service (jamais fournis par le client)
        priced_items: list[OrderItemRecord] = []
        for req in requested_items:
            unit_price = self._catalog.get_product_price_cents(req.product_id)
            priced_items.append(
                OrderItemRecord(
                    product_id=req.product_id,
                    quantity=req.quantity,
                    unit_price_cents=unit_price,
                )
            )

        # Etape 2 : creation atomique en base PostgreSQL (orders + order_items + idempotency_keys)
        order = self._repository.create_order_atomic(
            idempotency_key=idempotency_key,
            customer_id=customer_id,
            status=OrderStatus.PENDING,
            items=priced_items,
        )

        # Etape 3 : reservation du stock pour chaque article (UUID deterministe par ligne)
        reserved_ids: list[UUID] = []
        # Gere tout echec en cours de reservation en compensant les reservations deja prises.
        try:
            for req in requested_items:
                res_id = uuid5(idempotency_key, f"reserve:{req.product_id}:{req.warehouse_id}")
                self._inventory.reserve(
                    reservation_id=res_id,
                    order_id=order.id,
                    product_id=req.product_id,
                    warehouse_id=req.warehouse_id,
                    quantity=req.quantity,
                )
                reserved_ids.append(res_id)
        except Exception:
            self._compensate_reservations(reserved_ids, order.id)
            self._repository.update_status(order.id, OrderStatus.CANCELLED)
            raise

        # Etape 4 : execution idempotente du paiement
        payment_key = uuid5(idempotency_key, "payment")
        # Gere une panne de payments-service en liberant le stock reserve (compensation Saga).
        try:
            payment = self._payments.process_payment(
                order_id=order.id,
                amount_cents=order.total_cents,
                idempotency_key=payment_key,
            )
        except Exception:
            self._compensate_reservations(reserved_ids, order.id)
            self._repository.update_status(order.id, OrderStatus.PAYMENT_FAILED)
            raise

        # Etape 5 : finalisation Saga (commit si paiement valide, release si refuse)
        if payment.status == "SUCCESS":
            for res_id in reserved_ids:
                self._inventory.commit(res_id)
            final_order = self._repository.update_status(order.id, OrderStatus.PAID)
            logger.info(
                "Saga succeeded order_id=%s status=PAID total_cents=%s",
                final_order.id,
                final_order.total_cents,
            )
        else:
            self._compensate_reservations(reserved_ids, order.id)
            final_order = self._repository.update_status(order.id, OrderStatus.PAYMENT_FAILED)
            logger.info(
                "Saga compensated order_id=%s status=PAYMENT_FAILED reason=%s",
                final_order.id,
                payment.failure_reason,
            )

        # Etape 6 : publication de l'evenement Kafka order-created
        self._publisher.publish_order_created(final_order)
        return final_order, True

    def _compensate_reservations(self, reservation_ids: list[UUID], order_id: int) -> None:
        """Libere toutes les reservations prises afin d'eviter tout stock bloque orphelin."""
        for res_id in reservation_ids:
            # Gere un echec ponctuel de compensation en journalisant l'alerte sans masquer l'erreur source.
            try:
                self._inventory.release(res_id)
            except Exception:
                logger.exception(
                    "Failed to release reservation_id=%s during Saga compensation for order_id=%s",
                    res_id,
                    order_id,
                )

    def get_order(self, order_id: int) -> OrderRecord:
        """Retourne une commande par identifiant ou leve OrderNotFoundError."""
        record = self._repository.get_by_id(order_id)
        if record is None:
            raise OrderNotFoundError(order_id)
        return record

    def list_orders(
        self,
        *,
        customer_id: int | None = None,
        status: OrderStatus | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> list[OrderRecord]:
        """Liste les commandes avec filtres et pagination."""
        return self._repository.list_orders(
            customer_id=customer_id,
            status=status,
            limit=limit,
            offset=offset,
        )

    def count_orders(
        self,
        *,
        customer_id: int | None = None,
        status: OrderStatus | None = None,
    ) -> int:
        """Compte le nombre total de commandes correspondant aux filtres actifs."""
        return self._repository.count_orders(
            customer_id=customer_id,
            status=status,
        )

    def summarize_orders(
        self,
        *,
        customer_id: int | None = None,
        status: OrderStatus | None = None,
    ) -> OrdersSummary:
        """Calcule les indicateurs globaux (total, payees, refusees, CA) pour les filtres actifs."""
        return self._repository.summarize_orders(
            customer_id=customer_id,
            status=status,
        )
