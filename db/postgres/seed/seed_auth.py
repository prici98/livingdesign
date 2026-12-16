"""Seed idempotent des comptes RBAC de demonstration dans PostgreSQL (schema auth).

Cree les 6 comptes de demonstration correspondant aux roles de docs/rbac-matrix.md :
  - admin@livingdesign.example           (role: admin)
  - analyst@livingdesign.example         (role: analyst)
  - logistics@livingdesign.example       (role: logistics)
  - catalog@livingdesign.example         (role: catalog_manager)
  - client@livingdesign.example          (role: customer, customer_id=1)
  - client2@livingdesign.example         (role: customer, customer_id=2)

S'assure aussi que les 6 roles RBAC (dont service_account et customer) existent dans auth.roles
et que la colonne auth.users.customer_id est presente (compatibilite bases deja initialisees).

Les mots de passe peuvent etre surcharges via infra/.env ou l'environnement
(DEMO_ADMIN_PASSWORD, DEMO_ANALYST_PASSWORD, DEMO_LOGISTICS_PASSWORD, DEMO_CATALOG_PASSWORD,
DEMO_CUSTOMER_PASSWORD, DEMO_CUSTOMER2_PASSWORD).
"""

import logging
import os
from collections.abc import Mapping
from dataclasses import dataclass

import psycopg
from livingdesign_commons.security import hash_password

from services.auth.app.core.config import get_auth_settings

logger = logging.getLogger(__name__)

RBAC_ROLES: tuple[tuple[str, str], ...] = (
    ("admin", "Gere la plateforme et les utilisateurs"),
    ("catalog_manager", "Cree et modifie les produits et les prix"),
    ("logistics", "Gere les stocks et les entrepots, lit les commandes"),
    ("analyst", "Lecture seule : tableaux de bord et rapports"),
    ("service_account", "Compte technique inter-services (appels API machine-to-machine)"),
    ("customer", "Client boutique : consulte le catalogue, commande et lit ses propres commandes"),
)


@dataclass(frozen=True)
class DemoAccount:
    """Definition d'un compte utilisateur de demonstration et de son role RBAC."""

    email: str
    password: str
    role: str
    customer_id: int | None = None


def build_demo_accounts(env: Mapping[str, str] | None = None) -> list[DemoAccount]:
    """Construit les comptes de demonstration internes et clients en lisant les surcharges d'environnement."""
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
        DemoAccount(
            email="client@livingdesign.example",
            password=source.get("DEMO_CUSTOMER_PASSWORD", "CustomerPass123!"),
            role="customer",
            customer_id=1,
        ),
        DemoAccount(
            email="client2@livingdesign.example",
            password=source.get("DEMO_CUSTOMER2_PASSWORD", "Customer2Pass123!"),
            role="customer",
            customer_id=2,
        ),
    ]


def seed_auth_users(dsn: str, accounts: list[DemoAccount]) -> int:
    """Insere les 6 roles RBAC, les comptes et leurs associations de maniere idempotente."""
    inserted = 0
    # Intercepte les erreurs de connexion PostgreSQL pour fournir un diagnostic exploitable.
    try:
        with psycopg.connect(dsn) as conn, conn.cursor() as cur:
            # Mise a niveau idempotente pour les bases initialisees avant l'ajout de customer_id.
            cur.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS customer_id INTEGER UNIQUE")
            for role_name, description in RBAC_ROLES:
                cur.execute(
                    "INSERT INTO roles (name, description) VALUES (%s, %s) ON CONFLICT (name) DO NOTHING",
                    (role_name, description),
                )
            for account in accounts:
                password_hash = hash_password(account.password)
                cur.execute(
                    """
                    INSERT INTO users (email, password_hash, customer_id)
                    VALUES (%s, %s, %s)
                    ON CONFLICT (email) DO UPDATE
                    SET customer_id = COALESCE(users.customer_id, EXCLUDED.customer_id)
                    """,
                    (account.email, password_hash, account.customer_id),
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
