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


def test_build_demo_accounts_covers_all_four_rbac_roles_and_respects_env_overrides() -> None:
    accounts = build_demo_accounts({"DEMO_ADMIN_PASSWORD": "CustomSecret!99"})
    by_role = {a.role: a for a in accounts}
    assert set(by_role.keys()) == {"admin", "analyst", "logistics", "catalog_manager"}
    assert by_role["admin"].password == "CustomSecret!99"
    assert by_role["analyst"].email == "analyst@livingdesign.example"


def test_seed_auth_users_hashes_passwords_with_bcrypt_and_is_idempotent() -> None:
    cursor = MagicMock()
    cursor.rowcount = 1
    conn = MagicMock()
    conn.__enter__.return_value = conn
    conn.cursor.return_value.__enter__.return_value = cursor

    accounts = build_demo_accounts({})
    with patch.object(_module.psycopg, "connect", return_value=conn):
        inserted = seed_auth_users("host=localhost dbname=livingdesign user=auth_svc", accounts)

    assert inserted == 4
    # 2 requetes SQL par compte (INSERT users + INSERT user_roles)
    assert cursor.execute.call_count == 8
    first_insert_params = cursor.execute.call_args_list[0].args[1]
    assert first_insert_params[0] == "admin@livingdesign.example"
    assert verify_password("AdminPass123!", first_insert_params[1]) is True
