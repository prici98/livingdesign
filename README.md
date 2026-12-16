# LivingDesign — plateforme e-commerce de mobilier et décoration

Plateforme data end-to-end : bases SQL/NoSQL, microservices et API, streaming temps réel, lakehouse, observabilité.
Dataset de départ : produits IKEA (Kaggle).

## Organisation du dépôt (architecture validée)

```
livingdesign/
├── services/          microservices & UI : orders, auth, inventory, payments, catalog, dashboard, dashboard-ui, storefront
├── gateway/           API Gateway (NGINX, port 8080)
├── contracts/         contrats OpenAPI, GraphQL et événements Kafka
├── libs/              code partagé (livingdesign_commons)
├── db/                création (init), migrations, EXPLAIN et remplissage (seed) de PostgreSQL et MongoDB
├── data-platform/     jobs batch, streaming (Kafka + Spark), lakehouse (SeaweedFS S3 + Delta)
├── infra/             docker-compose (bases, services, observabilité), Prometheus, Grafana
├── tests/             tests de contrats, métriques, infrastructure et bout en bout
├── docs/              ADR (001 à 006), matrice RBAC, EXPLAIN, partitionnement, data catalog
├── ops/               bootstrap (ops/bootstrap.py), sauvegardes/restauration et diagrammes d'architecture (ops/architecture/)
└── .github/workflows/ intégration continue (ruff + pytest)
```

Chaque dossier a son propre README qui explique son rôle.

## Démarrer (depuis la racine du projet)

Prérequis : [uv](https://docs.astral.sh/uv/) et Docker Desktop.

1. Placer les fichiers Kaggle (`furniture_details.csv` et `furniture_measurements.csv`) dans `data-platform/data/raw/`.
2. Copier `infra/.env.example` en `infra/.env` et renseigner tous les secrets (mots de passe DB/S3/Grafana, `JWT_SECRET`, `SERVICE_API_KEY`, et optionnellement `GEMINI_API_KEY` pour activer `gemini-3.1-flash-lite` dans l'Assistant IA).
3. Lancer toute la plateforme **en une seule commande** (nettoyage dataset si nécessaire, Docker Compose, attente de la Gateway, migrations de partitionnement avant le seed, chargement MongoDB/PostgreSQL et comptes RBAC) :

```bash
uv sync
uv run python ops/bootstrap.py                # ou : make up
# Optionnel : inclure le pipeline Lakehouse Delta dès le premier démarrage
uv run python ops/bootstrap.py --with-lakehouse
```

<details>
<summary>Détail manuel étape par étape (exécuté automatiquement par ops/bootstrap.py)</summary>

```bash
uv run python data-platform/jobs-spark/ingest_dataset.py     # nettoie le dataset Kaggle -> data-platform/data/clean/
docker compose -f infra/docker-compose.yml up -d --build     # lance bases, Kafka, S3, microservices, Gateway, observabilité
uv run python services/orders/migrations/migrate.py          # partitionne orders par mois (requis avant le seed)
uv run python db/mongo/seed/load_catalog.py                  # charge le catalogue produits dans MongoDB
uv run python db/postgres/seed/generate_fake_data.py         # génère entrepôts, stock, clients, commandes, paiements
uv run python db/postgres/seed/seed_auth.py                  # crée les comptes RBAC de démo (internes + clients)
```

</details>

### Lancer le streaming, le lakehouse et les vérifications

```bash
# Simuler du trafic temps réel dans Kafka (clics, commandes, stock -> Spark Streaming -> analytics)
uv run python data-platform/streaming/producer.py --seconds 120 --rate 20

# Exécuter le pipeline Lakehouse (raw -> staging -> curated -> consumption -> docs/data-catalog.md)
docker compose -f infra/docker-compose.yml --profile lakehouse run --rm lakehouse

# Qualité et tests
uv run ruff check .
uv run pytest
```

## Interfaces locales

| Service | URL | Rôle |
|---|---|---|
| Tableau de bord Streamlit (`dashboard-ui`) | http://localhost:8501 | Back-office interne (vues, KPIs, formulaires et Assistant IA filtrés selon le rôle RBAC) |
| Boutique Client (`storefront`) | http://localhost:8502 | Vitrine e-commerce (catalogue libre, connexion client pour commander et suivre ses commandes) |
| API Gateway (NGINX) | http://localhost:8080 | Point d'entrée unique (`/api/v1/...`, `/api/graphql`, `/health`) |
| Grafana | http://localhost:3000 | Tableaux de bord temps réel et logistique |
| Prometheus | http://localhost:9090 | Métriques (`/metrics`), onglets Targets et Alerts |
| Jaeger (OpenTelemetry) | http://localhost:16686 | Traces distribuées des microservices (OTLP HTTP `:4318`) |
| Spark Streaming UI | http://localhost:4040 | Suivi des micro-lots Structured Streaming |
| SeaweedFS (S3) Admin | http://localhost:23646 | Inspection des buckets Lakehouse (`raw`, `staging`, `curated`, `consumption`, `quarantine`) |

Travail en binôme (branches, pull requests, dépendances) : voir [CONTRIBUTING.md](CONTRIBUTING.md).

## Feuille de route

| Étape | Contenu | État |
|---|---|---|
| 1 | Nettoyage du dataset (`data-platform/jobs-spark`) | Terminé |
| 2 | Bases PostgreSQL et MongoDB (`db/`, `infra/`) | Terminé |
| 3 | EXPLAIN, partitionnement (`services/orders/migrations`), sauvegarde / restauration (`ops/`) | Terminé |
| 4 | Contrats puis microservices (`contracts/`, `services/`) | Terminé |
| 5 | Gateway NGINX, authentification JWT/RBAC et Dashboard UI (`gateway/`, `services/auth`, `services/dashboard-ui`) | Terminé |
| 6 | Kafka et Spark Structured Streaming (`data-platform/streaming`) | Terminé |
| 7 | Lakehouse S3 / SeaweedFS + Delta Lake (`data-platform/lakehouse`) | Terminé |
| 8 | Observabilité (Prometheus, Grafana, service `dashboard`), CI et tests de bout en bout | Terminé |
| Bonus | Boutique client (`services/storefront`, `:8502`) & Assistant IA multi-conversations (`gemini-3.1-flash-lite`, RBAC) | Terminé |
