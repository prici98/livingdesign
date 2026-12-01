"""Couche d'acces aux donnees PostgreSQL pour la table payments.payments."""

from typing import Protocol
from uuid import UUID

from ..db.session import get_db_connection
from ..models.payment import FailureReason, PaymentRecord, PaymentStatus


class PaymentRepositoryProtocol(Protocol):
    """Interface abstraite du repository (principe d'inversion des dependances SOLID)."""

    def create_idempotent(
        self,
        *,
        order_id: int,
        amount_cents: int,
        status: PaymentStatus,
        idempotency_key: UUID,
        failure_reason: FailureReason | None,
    ) -> tuple[PaymentRecord, bool]:
        """Insere un paiement de maniere idempotente. Retourne (record, created)."""
        ...

    def get_by_id(self, payment_id: int) -> PaymentRecord | None:
        """Recupere un paiement par son identifiant primaire."""
        ...

    def list_by_order_id(self, order_id: int) -> list[PaymentRecord]:
        """Liste tous les paiements associes a une commande."""
        ...


def _row_to_record(row: dict) -> PaymentRecord:
    """Convertit une ligne SQL dict_row en entite domaine PaymentRecord."""
    raw_key = row["idempotency_key"]
    key_uuid = raw_key if isinstance(raw_key, UUID) else UUID(str(raw_key))
    return PaymentRecord(
        id=row["id"],
        order_id=row["order_id"],
        amount_cents=row["amount_cents"],
        status=PaymentStatus(row["status"]),
        idempotency_key=key_uuid,
        failure_reason=FailureReason(row["failure_reason"]) if row["failure_reason"] else None,
        created_at=row["created_at"],
    )


class PostgresPaymentRepository:
    """Implementation PostgreSQL du repository de paiements (role payments_svc)."""

    def __init__(self, dsn: str) -> None:
        self._dsn = dsn

    def create_idempotent(
        self,
        *,
        order_id: int,
        amount_cents: int,
        status: PaymentStatus,
        idempotency_key: UUID,
        failure_reason: FailureReason | None,
    ) -> tuple[PaymentRecord, bool]:
        """Insere atomiquement un paiement en protegeant contre les acces concurrents.

        Utilise ON CONFLICT (idempotency_key) DO NOTHING pour eviter toute condition de course
        TOCTOU lorsque deux requetes identiques arrivent simultanement.
        """
        insert_sql = """
            INSERT INTO payments (order_id, amount_cents, status, idempotency_key, failure_reason)
            VALUES (%s, %s, %s, %s, %s)
            ON CONFLICT (idempotency_key) DO NOTHING
            RETURNING id, order_id, amount_cents, status, idempotency_key, failure_reason, created_at
        """
        select_sql = """
            SELECT id, order_id, amount_cents, status, idempotency_key, failure_reason, created_at
            FROM payments
            WHERE idempotency_key = %s
        """
        with get_db_connection(self._dsn) as conn, conn.cursor() as cur:
            cur.execute(
                insert_sql,
                (
                    order_id,
                    amount_cents,
                    status.value,
                    idempotency_key,
                    failure_reason.value if failure_reason else None,
                ),
            )
            inserted = cur.fetchone()
            if inserted is not None:
                return _row_to_record(inserted), True

            cur.execute(select_sql, (idempotency_key,))
            existing = cur.fetchone()
            if existing is None:
                raise RuntimeError(f"Paiement introuvable apres conflit sur idempotency_key={idempotency_key}")
            return _row_to_record(existing), False

    def get_by_id(self, payment_id: int) -> PaymentRecord | None:
        """Retourne le paiement correspondant a payment_id ou None."""
        sql = """
            SELECT id, order_id, amount_cents, status, idempotency_key, failure_reason, created_at
            FROM payments
            WHERE id = %s
        """
        with get_db_connection(self._dsn) as conn, conn.cursor() as cur:
            cur.execute(sql, (payment_id,))
            row = cur.fetchone()
            return _row_to_record(row) if row is not None else None

    def list_by_order_id(self, order_id: int) -> list[PaymentRecord]:
        """Retourne l'historique des paiements pour une commande donnee, tries par date."""
        sql = """
            SELECT id, order_id, amount_cents, status, idempotency_key, failure_reason, created_at
            FROM payments
            WHERE order_id = %s
            ORDER BY created_at DESC, id DESC
        """
        with get_db_connection(self._dsn) as conn, conn.cursor() as cur:
            cur.execute(sql, (order_id,))
            rows = cur.fetchall()
            return [_row_to_record(row) for row in rows]
