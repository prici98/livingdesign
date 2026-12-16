"""Couche d'acces aux donnees PostgreSQL pour le schema orders (transaction unique)."""

from typing import Protocol
from uuid import UUID

from ..db.session import get_db_connection
from ..models.order import OrderItemRecord, OrderRecord, OrdersSummary, OrderStatus


class OrdersRepositoryProtocol(Protocol):
    """Interface abstraite du repository Orders (principe d'inversion des dependances)."""

    def find_by_idempotency_key(self, idempotency_key: UUID) -> OrderRecord | None:
        ...

    def create_order_atomic(
        self,
        *,
        idempotency_key: UUID,
        customer_id: int,
        status: OrderStatus,
        items: list[OrderItemRecord],
    ) -> OrderRecord:
        ...

    def update_status(self, order_id: int, status: OrderStatus) -> OrderRecord:
        ...

    def get_by_id(self, order_id: int) -> OrderRecord | None:
        ...

    def list_orders(
        self,
        *,
        customer_id: int | None = None,
        status: OrderStatus | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> list[OrderRecord]:
        ...

    def count_orders(
        self,
        *,
        customer_id: int | None = None,
        status: OrderStatus | None = None,
    ) -> int:
        ...

    def summarize_orders(
        self,
        *,
        customer_id: int | None = None,
        status: OrderStatus | None = None,
    ) -> OrdersSummary:
        ...


class PostgresOrdersRepository:
    """Implementation PostgreSQL transactionnelle du repository Orders (role orders_svc)."""

    def __init__(self, dsn: str) -> None:
        self._dsn = dsn

    def _load_items(self, cur, order_id: int) -> list[OrderItemRecord]:
        cur.execute(
            """
            SELECT product_id, quantity, unit_price_cents
            FROM order_items
            WHERE order_id = %s
            ORDER BY id ASC
            """,
            (order_id,),
        )
        return [
            OrderItemRecord(
                product_id=row["product_id"],
                quantity=row["quantity"],
                unit_price_cents=row["unit_price_cents"],
            )
            for row in cur.fetchall()
        ]

    def _has_order_created_at_column(self, cur) -> bool:
        """Detecte si la migration 001 (partitionnement mensuel) a ete appliquee."""
        cur.execute(
            """
            SELECT 1
            FROM information_schema.columns
            WHERE table_schema = 'orders'
              AND table_name = 'order_items'
              AND column_name = 'order_created_at'
            """
        )
        return cur.fetchone() is not None

    def find_by_idempotency_key(self, idempotency_key: UUID) -> OrderRecord | None:
        with get_db_connection(self._dsn) as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT o.id, o.customer_id, o.status, o.total_cents, o.created_at
                FROM idempotency_keys k
                JOIN orders o ON o.id = k.order_id
                WHERE k.key = %s
                """,
                (idempotency_key,),
            )
            row = cur.fetchone()
            if row is None:
                return None
            items = self._load_items(cur, row["id"])
            return OrderRecord(
                id=row["id"],
                customer_id=row["customer_id"],
                status=OrderStatus(row["status"]),
                total_cents=row["total_cents"],
                created_at=row["created_at"],
                items=items,
            )

    def create_order_atomic(
        self,
        *,
        idempotency_key: UUID,
        customer_id: int,
        status: OrderStatus,
        items: list[OrderItemRecord],
    ) -> OrderRecord:
        """Enregistre la commande, ses lignes et sa cle d'idempotence dans UNE seule transaction ACID."""
        total_cents = sum(item.quantity * item.unit_price_cents for item in items)
        with get_db_connection(self._dsn) as conn, conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO orders (customer_id, status, total_cents)
                VALUES (%s, %s, %s)
                RETURNING id, customer_id, status, total_cents, created_at
                """,
                (customer_id, status.value, total_cents),
            )
            order_row = cur.fetchone()
            order_id = order_row["id"]
            created_at = order_row["created_at"]

            partitioned = self._has_order_created_at_column(cur)
            for item in items:
                if partitioned:
                    cur.execute(
                        """
                        INSERT INTO order_items (order_id, product_id, quantity, unit_price_cents, order_created_at)
                        VALUES (%s, %s, %s, %s, %s)
                        """,
                        (order_id, item.product_id, item.quantity, item.unit_price_cents, created_at),
                    )
                else:
                    cur.execute(
                        """
                        INSERT INTO order_items (order_id, product_id, quantity, unit_price_cents)
                        VALUES (%s, %s, %s, %s)
                        """,
                        (order_id, item.product_id, item.quantity, item.unit_price_cents),
                    )

            if partitioned:
                cur.execute(
                    """
                    INSERT INTO idempotency_keys (key, order_id, order_created_at)
                    VALUES (%s, %s, %s)
                    """,
                    (idempotency_key, order_id, created_at),
                )
            else:
                cur.execute(
                    """
                    INSERT INTO idempotency_keys (key, order_id)
                    VALUES (%s, %s)
                    """,
                    (idempotency_key, order_id),
                )

            return OrderRecord(
                id=order_id,
                customer_id=order_row["customer_id"],
                status=OrderStatus(order_row["status"]),
                total_cents=order_row["total_cents"],
                created_at=created_at,
                items=items,
            )

    def update_status(self, order_id: int, status: OrderStatus) -> OrderRecord:
        with get_db_connection(self._dsn) as conn, conn.cursor() as cur:
            cur.execute(
                """
                UPDATE orders
                SET status = %s
                WHERE id = %s
                RETURNING id, customer_id, status, total_cents, created_at
                """,
                (status.value, order_id),
            )
            row = cur.fetchone()
            items = self._load_items(cur, order_id)
            return OrderRecord(
                id=row["id"],
                customer_id=row["customer_id"],
                status=OrderStatus(row["status"]),
                total_cents=row["total_cents"],
                created_at=row["created_at"],
                items=items,
            )

    def get_by_id(self, order_id: int) -> OrderRecord | None:
        with get_db_connection(self._dsn) as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT id, customer_id, status, total_cents, created_at FROM orders WHERE id = %s",
                (order_id,),
            )
            row = cur.fetchone()
            if row is None:
                return None
            items = self._load_items(cur, order_id)
            return OrderRecord(
                id=row["id"],
                customer_id=row["customer_id"],
                status=OrderStatus(row["status"]),
                total_cents=row["total_cents"],
                created_at=row["created_at"],
                items=items,
            )

    @staticmethod
    def _build_filter_sql(
        *,
        customer_id: int | None = None,
        status: OrderStatus | None = None,
    ) -> tuple[str, list]:
        """Construit dynamiquement la clause WHERE et ses parametres (DRY pour list et count)."""
        clauses: list[str] = []
        params: list = []
        if customer_id is not None:
            clauses.append("customer_id = %s")
            params.append(customer_id)
        if status is not None:
            clauses.append("status = %s")
            params.append(status.value)
        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        return where_sql, params

    def _load_items_batch(self, cur, order_ids: list[int]) -> dict[int, list[OrderItemRecord]]:
        """Charge les lignes de plusieurs commandes en une seule requete (evite le N+1)."""
        if not order_ids:
            return {}
        cur.execute(
            """
            SELECT order_id, product_id, quantity, unit_price_cents
            FROM order_items
            WHERE order_id = ANY(%s)
            ORDER BY order_id ASC, id ASC
            """,
            (order_ids,),
        )
        grouped: dict[int, list[OrderItemRecord]] = {oid: [] for oid in order_ids}
        for row in cur.fetchall():
            grouped.setdefault(row["order_id"], []).append(
                OrderItemRecord(
                    product_id=row["product_id"],
                    quantity=row["quantity"],
                    unit_price_cents=row["unit_price_cents"],
                )
            )
        return grouped

    def count_orders(
        self,
        *,
        customer_id: int | None = None,
        status: OrderStatus | None = None,
    ) -> int:
        return self.summarize_orders(customer_id=customer_id, status=status).total_count

    def summarize_orders(
        self,
        *,
        customer_id: int | None = None,
        status: OrderStatus | None = None,
    ) -> OrdersSummary:
        where_sql, params = self._build_filter_sql(customer_id=customer_id, status=status)
        sql = f"""
            SELECT
                COUNT(*) AS total,
                COUNT(*) FILTER (
                    WHERE status IN ('PAID', 'PREPARING', 'SHIPPED', 'DELIVERED')
                ) AS paid_count,
                COUNT(*) FILTER (WHERE status = 'PAYMENT_FAILED') AS failed_count,
                COALESCE(
                    SUM(total_cents) FILTER (
                        WHERE status IN ('PAID', 'PREPARING', 'SHIPPED', 'DELIVERED')
                    ),
                    0
                ) AS paid_revenue_cents
            FROM orders
            {where_sql}
        """
        with get_db_connection(self._dsn) as conn, conn.cursor() as cur:
            cur.execute(sql, tuple(params))
            row = cur.fetchone()
            if row is None:
                return OrdersSummary(total_count=0, paid_count=0, failed_count=0, paid_revenue_cents=0)
            return OrdersSummary(
                total_count=int(row["total"]),
                paid_count=int(row["paid_count"]),
                failed_count=int(row["failed_count"]),
                paid_revenue_cents=int(row["paid_revenue_cents"]),
            )

    def list_orders(
        self,
        *,
        customer_id: int | None = None,
        status: OrderStatus | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> list[OrderRecord]:
        where_sql, params = self._build_filter_sql(customer_id=customer_id, status=status)
        sql = f"""
            SELECT id, customer_id, status, total_cents, created_at
            FROM orders
            {where_sql}
            ORDER BY created_at DESC, id DESC
            LIMIT %s OFFSET %s
        """
        params.extend([limit, offset])

        with get_db_connection(self._dsn) as conn, conn.cursor() as cur:
            cur.execute(sql, tuple(params))
            rows = cur.fetchall()
            items_by_order = self._load_items_batch(cur, [row["id"] for row in rows])
            return [
                OrderRecord(
                    id=row["id"],
                    customer_id=row["customer_id"],
                    status=OrderStatus(row["status"]),
                    total_cents=row["total_cents"],
                    created_at=row["created_at"],
                    items=items_by_order.get(row["id"], []),
                )
                for row in rows
            ]
