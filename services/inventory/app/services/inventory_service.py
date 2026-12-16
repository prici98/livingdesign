"""Couche applicative (cas d'usage) du microservice Inventory."""

import logging
from uuid import UUID

from ..core.exceptions import ProductStockNotFoundError, ReservationNotFoundError
from ..events.publisher import StockEventPublisherProtocol
from ..models.inventory import (
    LowStockAlertRecord,
    ReservationRecord,
    ReservationStatus,
    WarehouseFillRateRecord,
    WarehouseRecord,
    WarehouseStockItemRecord,
)
from ..repositories.inventory_repository import InventoryRepositoryProtocol

logger = logging.getLogger(__name__)


class InventoryService:
    """Orchestre les operations de stock, entrepots et reservations Saga."""

    def __init__(
        self,
        repository: InventoryRepositoryProtocol,
        event_publisher: StockEventPublisherProtocol | None = None,
    ) -> None:
        self._repository = repository
        self._event_publisher = event_publisher

    def _emit_stock_updated(self, *, product_id: int, warehouse_id: int) -> None:
        """Publie l'etat courant du stock sur Kafka apres une mutation PostgreSQL."""
        if self._event_publisher is None:
            return
        # Protege le flux metier contre toute panne Kafka ou lecture secondaire apres commit SQL.
        try:
            items = self._repository.get_stock_by_product(product_id)
            match = next((item for item in items if item.warehouse_id == warehouse_id), None)
            if match is None:
                return
            self._event_publisher.publish_stock_updated(
                product_id=product_id,
                warehouse_id=warehouse_id,
                quantity=match.quantity,
                reserved=match.reserved,
                low_stock_threshold=match.low_stock_threshold,
            )
        except Exception:
            logger.exception(
                "Error while emitting stock-updated for product_id=%s warehouse_id=%s",
                product_id,
                warehouse_id,
            )

    def create_stock(
        self,
        *,
        product_id: int,
        warehouse_id: int,
        quantity: int,
        low_stock_threshold: int = 5,
    ) -> WarehouseStockItemRecord:
        """Initialise le stock d'un nouveau produit dans un entrepot et publie sur Kafka."""
        record = self._repository.create_stock(
            product_id=product_id,
            warehouse_id=warehouse_id,
            quantity=quantity,
            low_stock_threshold=low_stock_threshold,
        )
        logger.info(
            "Stock created product_id=%s warehouse_id=%s qty=%s threshold=%s",
            product_id,
            warehouse_id,
            record.quantity,
            record.low_stock_threshold,
        )
        self._emit_stock_updated(product_id=product_id, warehouse_id=warehouse_id)
        return record

    def update_stock(
        self,
        *,
        product_id: int,
        warehouse_id: int,
        quantity: int,
        low_stock_threshold: int | None = None,
    ) -> WarehouseStockItemRecord:
        """Ajuste le niveau de stock physique et/ou le seuil d'alerte puis publie sur Kafka."""
        record = self._repository.update_stock(
            product_id=product_id,
            warehouse_id=warehouse_id,
            quantity=quantity,
            low_stock_threshold=low_stock_threshold,
        )
        logger.info(
            "Stock updated product_id=%s warehouse_id=%s qty=%s threshold=%s",
            product_id,
            warehouse_id,
            record.quantity,
            record.low_stock_threshold,
        )
        self._emit_stock_updated(product_id=product_id, warehouse_id=warehouse_id)
        return record

    def get_product_stock(self, product_id: int) -> list[WarehouseStockItemRecord]:
        """Retourne le stock par entrepot d'un produit ou leve ProductStockNotFoundError."""
        items = self._repository.get_stock_by_product(product_id)
        if not items:
            raise ProductStockNotFoundError(product_id)
        return items

    def get_low_stock_alerts(self) -> list[LowStockAlertRecord]:
        """Liste les produits dont le stock disponible atteint ou passe sous le seuil."""
        return self._repository.list_low_stock()

    def get_warehouses(self) -> list[WarehouseRecord]:
        """Liste l'ensemble des entrepots logistiques."""
        return self._repository.list_warehouses()

    def get_warehouses_fill_rate(self) -> list[WarehouseFillRateRecord]:
        """Retourne le taux de remplissage et l'alerte saturation de chaque entrepot."""
        return self._repository.list_warehouses_fill_rate()

    def create_reservation(
        self,
        *,
        reservation_id: UUID,
        order_id: int,
        product_id: int,
        warehouse_id: int,
        quantity: int,
    ) -> tuple[ReservationRecord, bool]:
        """Reserve du stock de maniere idempotente pour une commande (etape 1 Saga)."""
        record, created = self._repository.create_reservation(
            reservation_id=reservation_id,
            order_id=order_id,
            product_id=product_id,
            warehouse_id=warehouse_id,
            quantity=quantity,
        )
        if created:
            logger.info(
                "Reservation created id=%s order_id=%s product_id=%s warehouse_id=%s qty=%s",
                record.id,
                record.order_id,
                record.product_id,
                record.warehouse_id,
                record.quantity,
            )
            self._emit_stock_updated(product_id=record.product_id, warehouse_id=record.warehouse_id)
        else:
            logger.info("Idempotent reservation replay id=%s status=%s", record.id, record.status.value)
        return record, created

    def get_reservation(self, reservation_id: UUID) -> ReservationRecord:
        """Recupere une reservation par UUID ou leve ReservationNotFoundError."""
        record = self._repository.get_reservation_by_id(reservation_id)
        if record is None:
            raise ReservationNotFoundError(reservation_id)
        return record

    def get_reservations_for_order(self, order_id: int) -> list[ReservationRecord]:
        """Liste les reservations associees a une commande."""
        return self._repository.list_reservations_by_order(order_id)

    def release_reservation(self, reservation_id: UUID) -> ReservationRecord:
        """Libere une reservation (compensation Saga en cas d'echec paiement)."""
        record = self._repository.transition_reservation(
            reservation_id=reservation_id,
            target_status=ReservationStatus.RELEASED,
        )
        logger.info("Reservation released id=%s order_id=%s", record.id, record.order_id)
        self._emit_stock_updated(product_id=record.product_id, warehouse_id=record.warehouse_id)
        return record

    def commit_reservation(self, reservation_id: UUID) -> ReservationRecord:
        """Confirme une reservation (sortie definitive du stock apres paiement)."""
        record = self._repository.transition_reservation(
            reservation_id=reservation_id,
            target_status=ReservationStatus.COMMITTED,
        )
        logger.info("Reservation committed id=%s order_id=%s", record.id, record.order_id)
        self._emit_stock_updated(product_id=record.product_id, warehouse_id=record.warehouse_id)
        return record
