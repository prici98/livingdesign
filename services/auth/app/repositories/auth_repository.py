"""Couche d'acces PostgreSQL pour le schema auth (users, roles, user_roles)."""

from typing import Protocol

import psycopg
from psycopg.rows import dict_row

from ..core.exceptions import AuthServiceError
from ..models.auth import UserRecord


class AuthRepositoryProtocol(Protocol):
    def get_user_by_email(self, email: str) -> UserRecord | None:
        ...

    def get_user_by_id(self, user_id: int) -> UserRecord | None:
        ...

    def create_user(
        self,
        *,
        email: str,
        password_hash: str,
        roles: list[str],
        customer_id: int | None = None,
    ) -> UserRecord:
        ...

    def assign_role(self, *, user_id: int, role_name: str) -> UserRecord:
        ...


class PostgresAuthRepository:
    """Implementation PostgreSQL du repository Auth (role auth_svc)."""

    def __init__(self, dsn: str) -> None:
        self._dsn = dsn

    def _fetch_roles(self, cur, user_id: int) -> list[str]:
        cur.execute(
            """
            SELECT r.name
            FROM roles r
            JOIN user_roles ur ON ur.role_id = r.id
            WHERE ur.user_id = %s
            ORDER BY r.name ASC
            """,
            (user_id,),
        )
        return [row["name"] for row in cur.fetchall()]

    def get_user_by_email(self, email: str) -> UserRecord | None:
        with psycopg.connect(self._dsn, row_factory=dict_row) as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT id, email, password_hash, is_active, customer_id FROM users WHERE email = %s",
                (email,),
            )
            row = cur.fetchone()
            if row is None:
                return None
            return UserRecord(
                id=row["id"],
                email=row["email"],
                password_hash=row["password_hash"],
                is_active=bool(row["is_active"]),
                roles=self._fetch_roles(cur, row["id"]),
                customer_id=row["customer_id"],
            )

    def get_user_by_id(self, user_id: int) -> UserRecord | None:
        with psycopg.connect(self._dsn, row_factory=dict_row) as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT id, email, password_hash, is_active, customer_id FROM users WHERE id = %s",
                (user_id,),
            )
            row = cur.fetchone()
            if row is None:
                return None
            return UserRecord(
                id=row["id"],
                email=row["email"],
                password_hash=row["password_hash"],
                is_active=bool(row["is_active"]),
                roles=self._fetch_roles(cur, row["id"]),
                customer_id=row["customer_id"],
            )

    def create_user(
        self,
        *,
        email: str,
        password_hash: str,
        roles: list[str],
        customer_id: int | None = None,
    ) -> UserRecord:
        with psycopg.connect(self._dsn, row_factory=dict_row) as conn, conn.cursor() as cur:
            cur.execute("SELECT id FROM users WHERE email = %s", (email,))
            if cur.fetchone() is not None:
                raise AuthServiceError(
                    409,
                    "https://livingdesign.internal/errors/user-already-exists",
                    "Utilisateur deja existant",
                    f"Un compte avec l'email '{email}' existe deja.",
                )

            if customer_id is not None:
                cur.execute("SELECT id FROM users WHERE customer_id = %s", (customer_id,))
                if cur.fetchone() is not None:
                    raise AuthServiceError(
                        409,
                        "https://livingdesign.internal/errors/customer-already-linked",
                        "Client deja associe",
                        f"Le customer_id={customer_id} est deja rattache a un compte.",
                    )

            cur.execute(
                """
                INSERT INTO users (email, password_hash, customer_id)
                VALUES (%s, %s, %s)
                RETURNING id, email, password_hash, is_active, customer_id
                """,
                (email, password_hash, customer_id),
            )
            user_row = cur.fetchone()
            user_id = user_row["id"]

            for role_name in roles:
                cur.execute("INSERT INTO roles (name) VALUES (%s) ON CONFLICT (name) DO NOTHING", (role_name,))
                cur.execute("SELECT id FROM roles WHERE name = %s", (role_name,))
                role_id = cur.fetchone()["id"]
                cur.execute(
                    "INSERT INTO user_roles (user_id, role_id) VALUES (%s, %s) ON CONFLICT DO NOTHING",
                    (user_id, role_id),
                )

            return UserRecord(
                id=user_id,
                email=user_row["email"],
                password_hash=user_row["password_hash"],
                is_active=bool(user_row["is_active"]),
                roles=self._fetch_roles(cur, user_id),
                customer_id=user_row["customer_id"],
            )

    def assign_role(self, *, user_id: int, role_name: str) -> UserRecord:
        with psycopg.connect(self._dsn, row_factory=dict_row) as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT id, email, password_hash, is_active, customer_id FROM users WHERE id = %s",
                (user_id,),
            )
            user_row = cur.fetchone()
            if user_row is None:
                raise AuthServiceError(
                    404,
                    "https://livingdesign.internal/errors/user-not-found",
                    "Utilisateur introuvable",
                    f"Aucun utilisateur avec id={user_id}.",
                )

            cur.execute("SELECT id FROM roles WHERE name = %s", (role_name,))
            role_row = cur.fetchone()
            if role_row is None:
                raise AuthServiceError(
                    404,
                    "https://livingdesign.internal/errors/role-not-found",
                    "Role introuvable",
                    f"Aucun role nomme '{role_name}'.",
                )

            cur.execute(
                "INSERT INTO user_roles (user_id, role_id) VALUES (%s, %s) ON CONFLICT DO NOTHING",
                (user_id, role_row["id"]),
            )
            return UserRecord(
                id=user_row["id"],
                email=user_row["email"],
                password_hash=user_row["password_hash"],
                is_active=bool(user_row["is_active"]),
                roles=self._fetch_roles(cur, user_id),
                customer_id=user_row["customer_id"],
            )
