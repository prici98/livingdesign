# =============================================================================
#  db/postgres/lake/setup_lake_reader.py — créer le rôle lake_reader sur une base existante
# =============================================================================
#  Exécute db/postgres/init/livingdesign_lake.sql dans le conteneur PostgreSQL,
#  en administrateur. Relançable sans risque.
#
#  Prérequis : LAKE_READER_DB_PASSWORD dans infra/.env, puis
#              docker compose -f infra/docker-compose.yml up -d
#  Lancer    : uv run python db/postgres/lake/setup_lake_reader.py
# =============================================================================

import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[3]
SQL_FILE = PROJECT_ROOT / "db" / "postgres" / "init" / "03_livingdesign_lake.sql"
COMPOSE_FILE = PROJECT_ROOT / "infra" / "docker-compose.yml"


def main() -> None:
    command = [
        "docker", "compose", "-f", str(COMPOSE_FILE), "exec", "-T", "postgres",
        "sh", "-c", 'psql -v ON_ERROR_STOP=1 -q -U "$POSTGRES_USER" -d "$POSTGRES_DB"',
    ]
    with open(SQL_FILE, "rb") as f:
        result = subprocess.run(command, stdin=f)
    if result.returncode != 0:
        sys.exit("✘ Échec. LAKE_READER_DB_PASSWORD est-il dans infra/.env, et le conteneur relancé (up -d) ?")
    print("✔ Rôle lake_reader prêt (lecture seule sur orders, inventory, payments)")


if __name__ == "__main__":
    main()
