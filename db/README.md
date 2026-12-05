# db/ — création, optimisation et remplissage des bases

| Dossier | Contenu | Quand |
|---|---|---|
| `postgres/init/` | `01_livingdesign.sql`, `02_livingdesign_analytics.sql`, `03_livingdesign_lake.sql` : rôles, schémas, tables, index et vues | automatiquement, au 1er démarrage de PostgreSQL |
| `postgres/seed/` | `generate_fake_data.py` : entrepôts, stock, clients, commandes, paiements fictifs | à la main, **après** la migration de partitionnement |
| `postgres/explain/` | `run_explain.py`, `run_partition_explain.py` : mesures `EXPLAIN ANALYZE` | à la demande |
| `postgres/analytics/` | `setup_analytics.py` : réapplique le schéma `analytics` sur une base déjà existante | si base déjà initialisée |
| `postgres/lake/` | `setup_lake_reader.py` : réapplique le rôle `lake_reader` sur une base déjà existante | si base déjà initialisée |
| `mongo/init/` | `01_catalog.js` : utilisateur `catalog_svc`, validateur de schéma, index | automatiquement, au 1er démarrage de MongoDB |
| `mongo/seed/` | `load_catalog.py` : charge `products.jsonl` dans MongoDB | à la main, après le démarrage |

Ordre obligatoire sur une base neuve : `init` (automatique au 1er `up -d`) -> `uv run python services/orders/migrations/migrate.py` -> `seed` (`load_catalog.py` puis `generate_fake_data.py`).

Les scripts `init` ne tournent que sur un volume PostgreSQL/MongoDB vide : après une modification, lancer `docker compose -f infra/docker-compose.yml down -v` puis `up -d`.
