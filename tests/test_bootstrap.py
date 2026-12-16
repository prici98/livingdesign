"""Tests unitaires du demarrage en une commande (ops/bootstrap.py) et de catalog.yaml."""

import importlib.util
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
BOOTSTRAP_PATH = ROOT / "ops" / "bootstrap.py"
_spec = importlib.util.spec_from_file_location("livingdesign_bootstrap", BOOTSTRAP_PATH)
assert _spec is not None and _spec.loader is not None
_bootstrap = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_bootstrap)


def test_bootstrap_orders_migration_before_postgres_seed() -> None:
    steps = _bootstrap.build_bootstrap_steps(
        skip_ingest=False,
        skip_seed=False,
        with_lakehouse=True,
        has_clean_products=False,
    )
    joined = [" ".join(step.command) for step in steps]
    assert any("ingest_dataset.py" in cmd for cmd in joined)
    assert any("docker compose -f infra/docker-compose.yml up -d --build" in cmd for cmd in joined)

    idx_migrate = next(i for i, c in enumerate(joined) if "migrate.py" in c)
    idx_seed_pg = next(i for i, c in enumerate(joined) if "generate_fake_data.py" in c)
    idx_seed_auth = next(i for i, c in enumerate(joined) if "seed_auth.py" in c)
    idx_lakehouse = next(i for i, c in enumerate(joined) if "--profile lakehouse" in c)
    assert idx_migrate < idx_seed_pg < idx_seed_auth < idx_lakehouse


def test_bootstrap_dry_run_succeeds_without_running_commands() -> None:
    exit_code = _bootstrap.main(["--dry-run", "--with-lakehouse"])
    assert exit_code == 0


def test_lakehouse_catalog_yaml_includes_staging_stock_warehouses_and_data_catalog() -> None:
    catalog_path = ROOT / "data-platform" / "lakehouse" / "catalog.yaml"
    data = yaml.safe_load(catalog_path.read_text(encoding="utf-8"))
    tables = {entry["table"] for entry in data["datasets"]}
    assert "staging/stock" in tables
    assert "staging/warehouses" in tables
    assert "consumption/data_catalog" in tables
