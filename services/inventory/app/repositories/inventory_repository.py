"""Couche d'acces aux donnees PostgreSQL pour le schema inventory (stock, entrepots, Saga)."""

from typing import Protocol
from uuid import UUID

from ..core.exceptions import (
    InsufficientStockError,
    InvalidReservationTransitionError,
    InvalidStockQuantityError,
    ProductStockNotFoundError,
    ReservationNotFoundError,
    StockAlreadyExistsError,
    WarehouseNotFoundError,
)
from ..db.session import get_db_connection
from ..domain.rules import (
    TransitionOutcome,
    calculate_available,
    can_reserve,
    evaluate_reservation_transition,
)
from ..models.inventory import (
    LowStockAlertRecord,
    ReservationRecord,
    ReservationStatus,
    WarehouseFillRateRecord,
    WarehouseRecord,
    WarehouseStatus,
    WarehouseStockItemRecord,
)


class InventoryRepositoryProtocol(Protocol):
    """Interface abstraite du repository Inventory (principe d'inversion des dependances)."""

    def get_stock_by_product(self, product_id: int) -> list[WarehouseStockItemRecord]:
        ...

    def create_stock(
        self,
        *,
        product_id: int,
        warehouse_id: int,
        quantity: int,
        low_stock_threshold: int = 5,
    ) -> WarehouseStockItemRecord:
        ...

    def update_stock(
        self,
        *,
        product_id: int,
        warehouse_id: int,
        quantity: int,
        low_stock_threshold: int | None = None,
    ) -> WarehouseStockItemRecord:
        ...

    def list_low_stock(self) -> list[LowStockAlertRecord]:
        ...

    def list_warehouses(self) -> list[WarehouseRecord]:
        ...

    def list_warehouses_fill_rate(self) -> list[WarehouseFillRateRecord]:
        ...

    def get_reservation_by_id(self, reservation_id: UUID) -> ReservationRecord | None:
        ...

    def list_reservations_by_order(self, order_id: int) -> list[ReservationRecord]:
        ...

    def create_reservation(
        self,
        *,
        reservation_id: UUID,
        order_id: int,
        product_id: int,
        warehouse_id: int,
        quantity: int,
    ) -> tuple[ReservationRecord, bool]:
        ...

    def transition_reservation(
        self,
        *,
        reservation_id: UUID,
        target_status: ReservationStatus,
    ) -> ReservationRecord:
        ...


def _row_to_reservation(row: dict) -> ReservationRecord:
    raw_id = row["id"]
    res_uuid = raw_id if isinstance(raw_id, UUID) else UUID(str(raw_id))
    return ReservationRecord(
        id=res_uuid,
        order_id=row["order_id"],
        product_id=row["product_id"],
        warehouse_id=row["warehouse_id"],
        quantity=row["quantity"],
        status=ReservationStatus(row["status"]),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


class PostgresInventoryRepository:
    """Implementation PostgreSQL atomique du repository Inventory (role inventory_svc)."""

    def __init__(self, dsn: str) -> None:
        self._dsn = dsn

    def get_stock_by_product(self, product_id: int) -> list[WarehouseStockItemRecord]:
        sql = """
            SELECT s.warehouse_id, w.name AS warehouse_name, s.quantity, s.reserved, s.low_stock_threshold
            FROM stock s
            JOIN warehouses w ON w.id = s.warehouse_id
            WHERE s.product_id = %s
            ORDER BY s.warehouse_id ASC
        """
        with get_db_connection(self._dsn) as conn, conn.cursor() as cur:
            cur.execute(sql, (product_id,))
            rows = cur.fetchall()
            return [
                WarehouseStockItemRecord(
                    warehouse_id=row["warehouse_id"],
                    warehouse_name=row["warehouse_name"],
                    quantity=row["quantity"],
                    reserved=row["reserved"],
                    low_stock_threshold=int(row["low_stock_threshold"]),
                )
                for row in rows
            ]

    def create_stock(
        self,
        *,
        product_id: int,
        warehouse_id: int,
        quantity: int,
        low_stock_threshold: int = 5,
    ) -> WarehouseStockItemRecord:
        """Initialise le stock d'un produit dans un entrepot existant."""
        with get_db_connection(self._dsn) as conn, conn.cursor() as cur:
            cur.execute("SELECT name FROM warehouses WHERE id = %s", (warehouse_id,))
            wh_row = cur.fetchone()
            if wh_row is None:
                raise WarehouseNotFoundError(warehouse_id)

            cur.execute(
                """
                INSERT INTO stock (product_id, warehouse_id, quantity, reserved, low_stock_threshold)
                VALUES (%s, %s, %s, 0, %s)
                ON CONFLICT (product_id, warehouse_id) DO NOTHING
                RETURNING warehouse_id, quantity, reserved, low_stock_threshold
                """,
                (product_id, warehouse_id, quantity, low_stock_threshold),
            )
            created = cur.fetchone()
            if created is None:
                raise StockAlreadyExistsError(product_id, warehouse_id)

            return WarehouseStockItemRecord(
                warehouse_id=created["warehouse_id"],
                warehouse_name=wh_row["name"],
                quantity=created["quantity"],
                reserved=created["reserved"],
                low_stock_threshold=int(created["low_stock_threshold"]),
            )

    def update_stock(
        self,
        *,
        product_id: int,
        warehouse_id: int,
        quantity: int,
        low_stock_threshold: int | None = None,
    ) -> WarehouseStockItemRecord:
        """Ajuste la quantite physique et le seuil d'alerte d'une entree de stock."""
        with get_db_connection(self._dsn) as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT s.reserved, s.low_stock_threshold, w.name AS warehouse_name
                FROM stock s
                JOIN warehouses w ON w.id = s.warehouse_id
                WHERE s.product_id = %s AND s.warehouse_id = %s
                FOR UPDATE OF s
                """,
                (product_id, warehouse_id),
            )
            row = cur.fetchone()
            if row is None:
                raise ProductStockNotFoundError(product_id, warehouse_id=warehouse_id)

            reserved = int(row["reserved"])
            if quantity < reserved:
                raise InvalidStockQuantityError(product_id, warehouse_id, quantity, reserved)

            next_threshold = low_stock_threshold if low_stock_threshold is not None else int(row["low_stock_threshold"])
            cur.execute(
                """
                UPDATE stock
                SET quantity = %s, low_stock_threshold = %s, updated_at = NOW()
                WHERE product_id = %s AND warehouse_id = %s
                RETURNING warehouse_id, quantity, reserved, low_stock_threshold
                """,
                (quantity, next_threshold, product_id, warehouse_id),
            )
            updated = cur.fetchone()
            return WarehouseStockItemRecord(
                warehouse_id=updated["warehouse_id"],
                warehouse_name=row["warehouse_name"],
                quantity=updated["quantity"],
                reserved=updated["reserved"],
                low_stock_threshold=int(updated["low_stock_threshold"]),
            )

    def list_low_stock(self) -> list[LowStockAlertRecord]:
        sql = "SELECT product_id, available, threshold FROM low_stock ORDER BY available ASC, product_id ASC"
        with get_db_connection(self._dsn) as conn, conn.cursor() as cur:
            cur.execute(sql)
            rows = cur.fetchall()
            return [
                LowStockAlertRecord(
                    product_id=row["product_id"],
                    available=int(row["available"]),
                    threshold=int(row["threshold"]),
                )
                for row in rows
            ]

    def list_warehouses(self) -> list[WarehouseRecord]:
        sql = "SELECT id, name, city, capacity_units FROM warehouses ORDER BY id ASC"
        with get_db_connection(self._dsn) as conn, conn.cursor() as cur:
            cur.execute(sql)
            rows = cur.fetchall()
            return [
                WarehouseRecord(
                    id=row["id"],
                    name=row["name"],
                    city=row["city"],
                    capacity_units=row["capacity_units"],
                )
                for row in rows
            ]

    def list_warehouses_fill_rate(self) -> list[WarehouseFillRateRecord]:
        sql = """
            SELECT id, name, city, capacity_units, units_stored, fill_pct, status
            FROM warehouse_fill_rate
            ORDER BY id ASC
        """
        with get_db_connection(self._dsn) as conn, conn.cursor() as cur:
            cur.execute(sql)
            rows = cur.fetchall()
            return [
                WarehouseFillRateRecord(
                    id=row["id"],
                    name=row["name"],
                    city=row["city"],
                    capacity_units=row["capacity_units"],
                    units_stored=int(row["units_stored"]),
                    fill_pct=float(row["fill_pct"]),
                    status=WarehouseStatus(row["status"]),
                )
                for row in rows
            ]

    def get_reservation_by_id(self, reservation_id: UUID) -> ReservationRecord | None:
        sql = """
            SELECT id, order_id, product_id, warehouse_id, quantity, status, created_at, updated_at
            FROM reservations
            WHERE id = %s
        """
        with get_db_connection(self._dsn) as conn, conn.cursor() as cur:
            cur.execute(sql, (reservation_id,))
            row = cur.fetchone()
            return _row_to_reservation(row) if row is not None else None

    def list_reservations_by_order(self, order_id: int) -> list[ReservationRecord]:
        sql = """
            SELECT id, order_id, product_id, warehouse_id, quantity, status, created_at, updated_at
            FROM reservations
            WHERE order_id = %s
            ORDER BY created_at DESC
        """
        with get_db_connection(self._dsn) as conn, conn.cursor() as cur:
            cur.execute(sql, (order_id,))
            rows = cur.fetchall()
            return [_row_to_reservation(row) for row in rows]

    def create_reservation(
        self,
        *,
        reservation_id: UUID,
        order_id: int,
        product_id: int,
        warehouse_id: int,
        quantity: int,
    ) -> tuple[ReservationRecord, bool]:
        """Cree une reservation Saga idempotente avec verrou pessimiste FOR UPDATE sur stock."""
        with get_db_connection(self._dsn) as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, order_id, product_id, warehouse_id, quantity, status, created_at, updated_at
                FROM reservations
                WHERE id = %s
                """,
                (reservation_id,),
            )
            existing = cur.fetchone()
            if existing is not None:
                return _row_to_reservation(existing), False

            # Verrouillage ligne FOR UPDATE pour empecher la survente concurrente (overselling)
            cur.execute(
                """
                SELECT quantity, reserved
                FROM stock
                WHERE product_id = %s AND warehouse_id = %s
                FOR UPDATE
                """,
                (product_id, warehouse_id),
            )
            stock_row = cur.fetchone()
            if stock_row is None:
                raise ProductStockNotFoundError(product_id, warehouse_id=warehouse_id)

            physical = stock_row["quantity"]
            reserved = stock_row["reserved"]
            if not can_reserve(physical, reserved, quantity):
                raise InsufficientStockError(
                    product_id=product_id,
                    warehouse_id=warehouse_id,
                    requested=quantity,
                    available=calculate_available(physical, reserved),
                )

            cur.execute(
                """
                UPDATE stock
                SET reserved = reserved + %s, updated_at = NOW()
                WHERE product_id = %s AND warehouse_id = %s
                """,
                (quantity, product_id, warehouse_id),
            )
            cur.execute(
                """
                INSERT INTO reservations (id, order_id, product_id, warehouse_id, quantity, status)
                VALUES (%s, %s, %s, %s, %s, 'RESERVED')
                RETURNING id, order_id, product_id, warehouse_id, quantity, status, created_at, updated_at
                """,
                (reservation_id, order_id, product_id, warehouse_id, quantity),
            )
            created_row = cur.fetchone()
            return _row_to_reservation(created_row), True

    def transition_reservation(
        self,
        *,
        reservation_id: UUID,
        target_status: ReservationStatus,
    ) -> ReservationRecord:
        """Execute une transition Saga (RELEASED ou COMMITTED) atomique et idempotente."""
        with get_db_connection(self._dsn) as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, order_id, product_id, warehouse_id, quantity, status, created_at, updated_at
                FROM reservations
                WHERE id = %s
                FOR UPDATE
                """,
                (reservation_id,),
            )
            row = cur.fetchone()
            if row is None:
                raise ReservationNotFoundError(reservation_id)

            current_record = _row_to_reservation(row)
            outcome = evaluate_reservation_transition(current_record.status, target_status)

            if outcome == TransitionOutcome.ALREADY_APPLIED:
                return current_record

            if outcome == TransitionOutcome.FORBIDDEN:
                raise InvalidReservationTransitionError(
                    reservation_id=reservation_id,
                    current_status=current_record.status.value,
                    target_status=target_status.value,
                )

            if target_status == ReservationStatus.RELEASED:
                cur.execute(
                    """
                    UPDATE stock
                    SET reserved = reserved - %s, updated_at = NOW()
                    WHERE product_id = %s AND warehouse_id = %s
                    """,
                    (current_record.quantity, current_record.product_id, current_record.warehouse_id),
                )
            elif target_status == ReservationStatus.COMMITTED:
                cur.execute(
                    """
                    UPDATE stock
                    SET quantity = quantity - %s, reserved = reserved - %s, updated_at = NOW()
                    WHERE product_id = %s AND warehouse_id = %s
                    """,
                    (
                        current_record.quantity,
                        current_record.quantity,
                        current_record.product_id,
                        current_record.warehouse_id,
                    ),
                )

            cur.execute(
                """
                UPDATE reservations
                SET status = %s, updated_at = NOW()
                WHERE id = %s
                RETURNING id, order_id, product_id, warehouse_id, quantity, status, created_at, updated_at
                """,
                (target_status.value, reservation_id),
            )
            updated_row = cur.fetchone()
            return _row_to_reservation(updated_row)
