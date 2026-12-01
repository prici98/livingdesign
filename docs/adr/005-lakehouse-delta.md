# ADR-005 — Lakehouse : stockage S3, Delta Lake et Spark
**Statut** : acceptée

## Contexte
Le volet 2 demande un stockage de type S3, quatre zones (raw, staging, curated, consumption), des transformations Spark,
un format de table qui garde les versions, des contrôles qualité, un catalogue et la pseudonymisation des emails clients.
Les données viennent de trois sources : le dataset IKEA (fichiers), PostgreSQL (tables opérationnelles), Kafka (événements).

## Options étudiées
| Sujet | Options | Choix |
|---|---|---|
| Stockage objet | MinIO, SeaweedFS, dossier local | **SeaweedFS** : compatible S3 comme MinIO, images Docker officielles maintenues. MinIO a archivé son édition communautaire et retiré ses images publiques (2025-2026) |
| Format de table | Delta Lake, Apache Iceberg, Parquet simple | **Delta Lake** : intégration directe à Spark 3.5, MERGE, historique et time travel sans service de catalogue supplémentaire. Iceberg demande un catalogue (REST, Hive) en plus. Parquet simple n'a ni versions ni transactions |
| Moteur | Spark, pandas, dbt | **Spark** : déjà utilisé pour le streaming, passe à l'échelle |
| Lecture de PostgreSQL | API des services, accès direct en lecture seule | **Rôle `lake_reader`** en lecture seule sur orders, inventory, payments |

## Décision
- Buckets `raw`, `staging`, `curated`, `consumption` et `quarantine`, tables Delta, pipeline `data-platform/lakehouse/pipeline.py`.
- Ingestion en **batch** (CSV, PostgreSQL) et en **streaming** (le job Kafka écrit les événements bruts dans `raw/kafka_events`).
- Contrôles qualité à l'entrée de staging ; chaque ligne rejetée va en quarantaine avec sa raison ; bilan dans `quarantine/quality_report`.
- **Pseudonymisation** : `customer_key = SHA-256(sel secret + email)` dès staging ; le nom est retiré. Seule la zone raw contient
  des données personnelles.
- `curated/sales` est mise à jour par MERGE : relancer le pipeline ne crée jamais de doublon.
- Catalogue : `catalog.yaml` (description, source, responsable) complété par l'état réel des tables → `docs/data-catalog.md`.
- Les agrégats de consumption sont copiés dans `analytics.lake_*` pour l'écran.

## Conséquences
- (+) Toute table peut être relue telle qu'elle était à une version précédente (`versionAsOf`), ou restaurée.
- (+) La même logique de nettoyage que `ingest_dataset.py` : les `product_id` du lake sont ceux de MongoDB et PostgreSQL
  (vérifié : 7 736 produits identiques).
- (−) Le rôle `lake_reader` est une exception à « un service ne lit que son schéma ». Justification : le lake n'est pas un
  service métier mais une copie analytique, en lecture seule, sans accès à `auth`.
- (−) La zone raw contient des emails clients : à protéger (accès réservé à l'équipe data, durée de conservation limitée).
- (−) Une seule instance SeaweedFS, sans réplication : suffisant pour la démonstration.
