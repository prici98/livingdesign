# data-platform/lakehouse/ — le Lakehouse (volet 2)

Stockage objet compatible S3 (SeaweedFS, service `s3`), tables au format **Delta Lake**, transformations avec **Spark**.

```mermaid
flowchart LR
    subgraph Sources
        CSV[CSV IKEA<br/>Kaggle]
        PG[(PostgreSQL<br/>commandes, stock,<br/>paiements)]
        K[[Kafka<br/>événements]]
    end
    subgraph raw["raw — tel quel"]
        R1[ikea/*]
        R2[postgres/*]
        R3[kafka_events]
    end
    subgraph staging["staging — nettoyé, contrôlé"]
        S1[products]
        S2[customers<br/>email → code]
        S3[orders, order_items,<br/>stock, warehouses]
        S4[clickstream]
    end
    Q[(quarantine<br/>rejets + rapport qualité)]
    subgraph curated["curated — fiable, relié"]
        C1[products]
        C2[sales<br/>MERGE]
        C3[stock]
    end
    subgraph consumption["consumption — pour les tableaux de bord"]
        U1[revenue_daily_by_category]
        U2[top_products]
        U3[warehouse_fill_rate]
        U4[category_views_daily]
    end
    CSV -- batch --> R1
    PG -- "batch (lake_reader)" --> R2
    K -- "streaming (30 s)" --> R3
    R1 --> S1
    R2 --> S2 & S3
    R3 --> S4
    S1 & S2 & S3 & S4 -. rejets .-> Q
    S1 --> C1
    S2 & S3 --> C2
    S3 --> C3
    C1 & C2 --> U1 & U2
    C3 --> U3
    S4 --> U4
    U1 & U2 & U3 & U4 --> A[(PostgreSQL<br/>analytics.lake_*)]
```

| Fichier | Rôle |
|---|---|
| `pipeline.py` | Lectures, écritures Delta, étapes `raw → staging → curated → consumption → catalog`, démo `history` |
| `transforms.py` | Les transformations elles-mêmes (testées dans `data-platform/tests/test_lakehouse_transforms.py`) |
| `catalog.yaml` | Description de chaque table : source, responsable, données personnelles, fréquence |
| `Dockerfile` | Spark 3.5.8 + Delta Lake 3.3.2 + connecteur S3 + pilote PostgreSQL |

## Ce que fait chaque zone

| Zone | Contenu | Règles |
|---|---|---|
| **raw** | CSV IKEA, instantanés des tables PostgreSQL, événements Kafka | Aucune transformation. Chaque lancement = une nouvelle version Delta |
| **staging** | Données nettoyées et typées | Contrôles qualité ; les rejets vont en **quarantine** avec leur raison ; **email client remplacé par un code** (SHA-256 salé), nom retiré |
| **curated** | Produits, table des ventes, stock | Tables reliées ; `sales` mise à jour par **MERGE** (relancer ne crée pas de doublon) |
| **consumption** | Agrégats | Copiés dans PostgreSQL (`analytics.lake_*`) pour l'écran |

## Lancer

Une seule fois : ajouter dans `infra/.env` les variables `S3_ACCESS_KEY`, `S3_SECRET_KEY`, `S3_PORT`, `LAKE_PSEUDO_SALT`
et `LAKE_READER_DB_PASSWORD` (voir `infra/.env.example`), puis :

```
docker compose -f infra/docker-compose.yml up -d
uv run python db/postgres/lake/setup_lake_reader.py
```

Le pipeline complet (premier lancement : quelques minutes, téléchargement de Delta et du connecteur S3) :

```
docker compose -f infra/docker-compose.yml --profile lakehouse run --rm lakehouse
```

Résultat : chaque zone affiche son nombre de lignes, puis `docs/data-catalog.md` est écrit.
Les fichiers sont visibles dans l'interface du stockage : http://localhost:23646

## Démonstrations pour la soutenance

**Contrôles qualité** — le bilan de chaque lancement :
```
docker compose -f infra/docker-compose.yml --profile lakehouse run --rm lakehouse staging
```
Chaque table affiche ses lignes valides, ses rejets et leurs raisons. Pour en provoquer, insérer une commande au statut
inconnu ou un client absent, puis relancer : elle part en quarantaine.

**Time travel** — relancer le pipeline une deuxième fois (nouvelle version de chaque table), puis :
```
docker compose -f infra/docker-compose.yml --profile lakehouse run --rm lakehouse history
```
L'historique de `curated/sales` s'affiche (création, puis MERGE), avec le nombre de lignes à la version 0 et aujourd'hui.

**Pseudonymisation** — `staging/customers` ne contient que `customer_id` et `customer_key` : ni nom, ni email.
Le même email donne toujours le même code, ce qui permet encore de compter les clients et relier leurs commandes.

**Batch et streaming** — `raw/kafka_events` grossit en continu tant que le job de streaming tourne
(écriture toutes les 30 s), pendant que les autres sources arrivent par lots.
