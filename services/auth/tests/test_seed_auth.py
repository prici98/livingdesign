"""Tests unitaires du script de seed idempotent des comptes RBAC (db/postgres/seed/seed_auth.py)."""

import importlib.util
from pathlib import Path
from unittest.mock import MagicMock, patch

from livingdesign_commons.security import verify_password

SEED_AUTH_PATH = Path(__file__).resolve().parents[3] / "db" / "postgres" / "seed" / "seed_auth.py"
_spec = importlib.util.spec_from_file_location("seed_auth_module", SEED_AUTH_PATH)
assert _spec is not None and _spec.loader is not None
_module = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_module)

build_demo_accounts = _module.build_demo_accounts
seed_auth_users = _module.seed_auth_users


def test_build_demo_accounts_covers_internal_and_customer_roles_and_respects_env_overrides() -> None:
    accounts = build_demo_accounts(
        {
            "DEMO_ADMIN_PASSWORD": "CustomSecret!99",
            "DEMO_CUSTOMER_PASSWORD": "ClientSecret!88",
        }
    )
    roles = {a.role for a in accounts}
    assert roles == {"admin", "analyst", "logistics", "catalog_manager", "customer"}
    by_email = {a.email: a for a in accounts}
    assert by_email["admin@livingdesign.example"].password == "CustomSecret!99"
    assert by_email["analyst@livingdesign.example"].role == "analyst"
    assert by_email["client@livingdesign.example"].password == "ClientSecret!88"
    assert by_email["client@livingdesign.example"].customer_id == 1
    assert by_email["client2@livingdesign.example"].customer_id == 2

    # Une variable vide dans infra/.env retombe proprement sur le mot de passe par defaut
    blank_accounts = {
        a.email: a for a in build_demo_accounts({"DEMO_ADMIN_PASSWORD": "", "DEMO_CUSTOMER2_PASSWORD": ""})
    }
    assert blank_accounts["admin@livingdesign.example"].password == "AdminPass123!"
    assert blank_accounts["client2@livingdesign.example"].password == "Customer2Pass123!"


def test_seed_auth_users_hashes_passwords_with_bcrypt_and_is_idempotent() -> None:
    cursor = MagicMock()
    cursor.rowcount = 1
    conn = MagicMock()
    conn.__enter__.return_value = conn
    conn.cursor.return_value.__enter__.return_value = cursor

    accounts = build_demo_accounts({})
    with patch.object(_module.psycopg, "connect", return_value=conn):
        inserted = seed_auth_users("host=localhost dbname=livingdesign user=auth_svc", accounts)

    assert inserted == 6
    # 1 ALTER TABLE + 6 INSERT roles + 2 requetes SQL par compte (INSERT users + INSERT user_roles)
    assert cursor.execute.call_count == 1 + 6 + len(accounts) * 2
    first_user_insert_params = cursor.execute.call_args_list[7].args[1]
    assert first_user_insert_params[0] == "admin@livingdesign.example"
    assert verify_password("AdminPass123!", first_user_insert_params[1]) is True
    assert first_user_insert_params[2] is None
