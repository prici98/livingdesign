"""Seed idempotent des comptes RBAC de demonstration dans PostgreSQL (schema auth).

Cree les 4 comptes de demonstration correspondant aux 4 roles de docs/rbac-matrix.md :
  - admin@livingdesign.example           (role: admin)
  - analyst@livingdesign.example         (role: analyst)
  - logistics@livingdesign.example       (role: logistics)
  - catalog@livingdesign.example         (role: catalog_manager)

Les mots de passe peuvent etre surcharges via infra/.env ou l'environnement
(DEMO_ADMIN_PASSWORD, DEMO_ANALYST_PASSWORD, DEMO_LOGISTICS_PASSWORD, DEMO_CATALOG_PASSWORD).
"""

import logging
import os
from collections.abc import Mapping
from dataclasses import dataclass

import psycopg
from livingdesign_commons.security import hash_password

from services.auth.app.core.config import get_auth_settings

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class DemoAccount:
    """Definition d'un compte utilisateur de demonstration et de son role RBAC."""

    email: str
    password: str
    role: str


def build_demo_accounts(env: Mapping[str, str] | None = None) -> list[DemoAccount]:
    """Construit les 4 comptes de demonstration en lisant les surcharges d'environnement."""
    source = env if env is not None else os.environ
    return [
        DemoAccount(
            email="admin@livingdesign.example",
            password=source.get("DEMO_ADMIN_PASSWORD", "AdminPass123!"),
            role="admin",
        ),
        DemoAccount(
            email="analyst@livingdesign.example",
            password=source.get("DEMO_ANALYST_PASSWORD", "AnalystPass123!"),
            role="analyst",
        ),
        DemoAccount(
            email="logistics@livingdesign.example",
            password=source.get("DEMO_LOGISTICS_PASSWORD", "LogisticsPass123!"),
            role="logistics",
        ),
        DemoAccount(
            email="catalog@livingdesign.example",
            password=source.get("DEMO_CATALOG_PASSWORD", "CatalogPass123!"),
            role="catalog_manager",
        ),
    ]


def seed_auth_users(dsn: str, accounts: list[DemoAccount]) -> int:
    """Insere les comptes et associe leurs roles de maniere idempotente (ON CONFLICT DO NOTHING)."""
    inserted = 0
    # Intercepte les erreurs de connexion PostgreSQL pour fournir un diagnostic exploitable.
    try:
        with psycopg.connect(dsn) as conn, conn.cursor() as cur:
            for account in accounts:
                password_hash = hash_password(account.password)
                cur.execute(
                    "INSERT INTO users (email, password_hash) VALUES (%s, %s) ON CONFLICT (email) DO NOTHING",
                    (account.email, password_hash),
                )
                if cur.rowcount == 1:
                    inserted += 1
                cur.execute(
                    """
                    INSERT INTO user_roles (user_id, role_id)
                    SELECT u.id, r.id
                    FROM users u, roles r
                    WHERE u.email = %s AND r.name = %s
                    ON CONFLICT DO NOTHING
                    """,
                    (account.email, account.role),
                )
    except psycopg.Error as exc:
        logger.error("Echec du seed auth PostgreSQL : %s", exc)
        raise
    return inserted


def main() -> None:
    """Point d'entree CLI : uv run python db/postgres/seed/seed_auth.py."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    settings = get_auth_settings()
    accounts = build_demo_accounts()
    inserted = seed_auth_users(settings.database_dsn, accounts)
    logger.info("Seed auth termine : %s nouveau(x) compte(s) cree(s) sur %s.", inserted, len(accounts))


if __name__ == "__main__":
    main()
