"""Tests de non-regression sur les migrations SQL de partitionnement du schema orders."""

from pathlib import Path

MIGRATIONS_DIR = Path(__file__).resolve().parents[1] / "migrations"


def test_orders_migrations_are_ordered_and_create_month_partition_targets_orders() -> None:
    sql_files = sorted(p.name for p in MIGRATIONS_DIR.glob("[0-9][0-9][0-9]_*.sql"))
    assert sql_files == [
        "001_partition_orders_by_month.sql",
        "002_fix_create_month_partition.sql",
    ]

    # Dans 001, apres le RENAME TO orders, la derniere definition doit cibler orders.orders.
    sql_001 = (MIGRATIONS_DIR / "001_partition_orders_by_month.sql").read_text(encoding="utf-8")
    after_rename = sql_001.split("ALTER TABLE orders_partitioned RENAME TO orders;", maxsplit=1)[1]
    assert "PARTITION OF orders.orders " in after_rename
    assert "PARTITION OF orders.orders_partitioned" not in after_rename

    # Dans 002 (patch pour bases deja migrees), la fonction cible uniquement orders.orders.
    sql_002 = (MIGRATIONS_DIR / "002_fix_create_month_partition.sql").read_text(encoding="utf-8")
    assert "PARTITION OF orders.orders " in sql_002
    assert "PARTITION OF orders.orders_partitioned" not in sql_002
