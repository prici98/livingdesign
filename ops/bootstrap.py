"""Demarrage complet de la plateforme LivingDesign en une seule commande.

Usage :
    uv run python ops/bootstrap.py
    uv run python ops/bootstrap.py --with-lakehouse
    uv run python ops/bootstrap.py --dry-run
"""

import argparse
import logging
import subprocess
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[1]
ENV_FILE = ROOT / "infra" / ".env"
CLEAN_PRODUCTS = ROOT / "data-platform" / "data" / "clean" / "products.jsonl"


@dataclass(frozen=True)
class BootstrapStep:
    """Etape ordonnee du demarrage complet de la plateforme."""

    name: str
    command: tuple[str, ...]


def build_bootstrap_steps(
    *,
    skip_ingest: bool = False,
    skip_seed: bool = False,
    with_lakehouse: bool = False,
    has_clean_products: bool = False,
) -> list[BootstrapStep]:
    """Construit la sequence ordonnee des commandes de demarrage (migration avant seed)."""
    steps: list[BootstrapStep] = []
    if not skip_ingest and not has_clean_products:
        steps.append(
            BootstrapStep(
                name="Nettoyage du dataset Kaggle",
                command=("uv", "run", "python", "data-platform/jobs-spark/ingest_dataset.py"),
            )
        )

    steps.append(
        BootstrapStep(
            name="Demarrage Docker Compose (bases, Kafka, S3, microservices, Gateway, observabilite)",
            command=("docker", "compose", "-f", "infra/docker-compose.yml", "up", "-d", "--build"),
        )
    )

    if not skip_seed:
        steps.extend(
            [
                BootstrapStep(
                    name="Migrations PostgreSQL (partitionnement orders par mois)",
                    command=("uv", "run", "python", "services/orders/migrations/migrate.py"),
                ),
                BootstrapStep(
                    name="Chargement du catalogue MongoDB",
                    command=("uv", "run", "python", "db/mongo/seed/load_catalog.py"),
                ),
                BootstrapStep(
                    name="Generation des donnees PostgreSQL (entrepots, stock, clients, commandes, paiements)",
                    command=("uv", "run", "python", "db/postgres/seed/generate_fake_data.py"),
                ),
                BootstrapStep(
                    name="Creation des comptes RBAC de demonstration (internes et clients)",
                    command=("uv", "run", "python", "db/postgres/seed/seed_auth.py"),
                ),
            ]
        )

    if with_lakehouse:
        steps.append(
            BootstrapStep(
                name="Execution du pipeline Lakehouse (raw -> staging -> curated -> consumption)",
                command=(
                    "docker",
                    "compose",
                    "-f",
                    "infra/docker-compose.yml",
                    "--profile",
                    "lakehouse",
                    "run",
                    "--rm",
                    "lakehouse",
                ),
            )
        )
    return steps


def wait_for_gateway(url: str = "http://localhost:8080/health", *, timeout_seconds: int = 120) -> None:
    """Attend que la Gateway NGINX reponde HTTP 200 avant d'executer les migrations et seeds."""
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        # Ignore les erreurs reseau transitoires pendant le demarrage des conteneurs Docker.
        try:
            with urllib.request.urlopen(url, timeout=3) as resp:
                if resp.status == 200:
                    logger.info("API Gateway operationnelle (%s).", url)
                    return
        except (urllib.error.URLError, TimeoutError, OSError):
            pass
        time.sleep(2)
    raise TimeoutError(f"La Gateway NGINX n'a pas repondu sur {url} apres {timeout_seconds} s.")


def run_bootstrap(args: argparse.Namespace) -> int:
    """Execute la sequence complete et retourne le code de sortie processus."""
    if not args.dry_run and not ENV_FILE.is_file():
        logger.error(
            "Fichier %s introuvable. Copiez infra/.env.example vers infra/.env et renseignez les secrets.",
            ENV_FILE,
        )
        return 1

    steps = build_bootstrap_steps(
        skip_ingest=args.skip_ingest,
        skip_seed=args.skip_seed,
        with_lakehouse=args.with_lakehouse,
        has_clean_products=CLEAN_PRODUCTS.is_file(),
    )

    for idx, step in enumerate(steps, start=1):
        cmd_str = " ".join(step.command)
        logger.info("[%s/%s] %s -> %s", idx, len(steps), step.name, cmd_str)
        if args.dry_run:
            continue
        # Stoppe immediatement en cas d'echec d'une etape pour eviter un etat partiel incoherent.
        try:
            subprocess.run(step.command, cwd=ROOT, check=True)
        except subprocess.CalledProcessError as exc:
            logger.error("Echec de l'etape '%s' (code %s).", step.name, exc.returncode)
            return exc.returncode or 1

        if step.command[:2] == ("docker", "compose") and "up" in step.command:
            wait_for_gateway(timeout_seconds=args.wait_seconds)

    logger.info("Plateforme LivingDesign prete : Back-Office http://localhost:8501 | Boutique http://localhost:8502")
    return 0


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Demarrage complet de LivingDesign en une commande.")
    parser.add_argument("--skip-ingest", action="store_true", help="Ignore le nettoyage du dataset Kaggle.")
    parser.add_argument("--skip-seed", action="store_true", help="Ignore les migrations et seeds de bases.")
    parser.add_argument("--with-lakehouse", action="store_true", help="Execute aussi le pipeline Lakehouse Delta.")
    parser.add_argument("--dry-run", action="store_true", help="Affiche les etapes sans les executer.")
    parser.add_argument("--wait-seconds", type=int, default=120, help="Delai max d'attente de la Gateway (secondes).")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    return run_bootstrap(parse_args(argv))


if __name__ == "__main__":
    sys.exit(main())
