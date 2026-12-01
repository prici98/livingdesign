"""Couche applicative (cas d'usage) du microservice Inventory."""

import logging
from uuid import UUID

from ..core.exceptions import ProductStockNotFoundError, ReservationNotFoundError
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

    def __init__(self, repository: InventoryRepositoryProtocol) -> None:
        self._repository = repository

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
        return record

    def commit_reservation(self, reservation_id: UUID) -> ReservationRecord:
        """Confirme une reservation (sortie definitive du stock apres paiement)."""
        record = self._repository.transition_reservation(
            reservation_id=reservation_id,
            target_status=ReservationStatus.COMMITTED,
        )
        logger.info("Reservation committed id=%s order_id=%s", record.id, record.order_id)
        return record
