# Catalogue de données — LivingDesign

Généré par le pipeline du lakehouse le 13/12/2026 à 01:55 UTC (description : `data-platform/lakehouse/catalog.yaml`, état : historique Delta).

| Table | Zone | Description | Source | Responsable | Données personnelles | Lignes | Version | Mise à jour |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `raw/ikea/furniture_details` | raw | Produits IKEA bruts (nom, description, prix en texte) | Kaggle, furniture_details.csv | Pricilia (équipe data) | non | 15071 | 10 | 2026-12-13T01:50:56 |
| `raw/ikea/furniture_measurements` | raw | Mesures brutes des produits (396 colonnes) | Kaggle, furniture_measurements.csv | Pricilia (équipe data) | non | 7281 | 9 | 2026-12-13T01:51:16 |
| `raw/postgres/orders_customers` | raw | Instantané des clients | PostgreSQL orders.customers (rôle lake_reader) | Pricilia (équipe data) ; source tenue par le service orders | oui : nom, email (accès restreint à raw) | 3000 | 7 | 2026-12-13T01:51:22 |
| `raw/postgres/orders_orders` | raw | Instantané des commandes | PostgreSQL orders.orders | Pricilia (équipe data) ; source tenue par le service orders | non | 20000 | 7 | 2026-12-13T01:51:27 |
| `raw/postgres/orders_order_items` | raw | Instantané des lignes de commande | PostgreSQL orders.order_items | Pricilia (équipe data) ; source tenue par le service orders | non | 34974 | 7 | 2026-12-13T01:51:31 |
| `raw/postgres/payments_payments` | raw | Instantané des paiements | PostgreSQL payments.payments | Pricilia (équipe data) ; source tenue par le service payments | non | 20000 | 7 | 2026-12-13T01:51:36 |
| `raw/postgres/inventory_stock` | raw | Instantané du stock par entrepôt | PostgreSQL inventory.stock | Pricilia (équipe data) ; source tenue par le service inventory | non | 15425 | 7 | 2026-12-13T01:51:43 |
| `raw/postgres/inventory_warehouses` | raw | Instantané des entrepôts | PostgreSQL inventory.warehouses | Pricilia (équipe data) ; source tenue par le service inventory | non | 4 | 7 | 2026-12-13T01:51:49 |
| `raw/kafka_events` | raw | Événements Kafka bruts (clics, commandes, stock), écrits en continu | Kafka, job Spark Structured Streaming | Pricilia (équipe data) | non (identifiants de session seulement) | 2806 | 2 | 2026-12-13T01:50:39 |
| `staging/products` | staging | Produits nettoyés, prix en centimes, catégorie, product_id identique au catalogue | raw/ikea/furniture_details | Pricilia (équipe data) | non | 7736 | 7 | 2026-12-13T01:52:10 |
| `staging/customers` | staging | Clients pseudonymisés (email remplacé par un code, nom retiré) | raw/postgres/orders_customers | Pricilia (équipe data) | non (pseudonymisées) | 3000 | 7 | 2026-12-13T01:52:44 |
| `staging/orders` | staging | Commandes contrôlées (statut connu, total positif, client existant) | raw/postgres/orders_orders | Pricilia (équipe data) | non | 20000 | 7 | 2026-12-13T01:52:54 |
| `staging/order_items` | staging | Lignes de commande contrôlées (quantité positive, commande existante) | raw/postgres/orders_order_items | Pricilia (équipe data) | non | 34974 | 7 | 2026-12-13T01:53:09 |
| `staging/clickstream` | staging | Clics dédoublonnés, lus depuis les événements Kafka | raw/kafka_events | Pricilia (équipe data) | non | 2117 | 1 | 2026-12-13T01:53:38 |
| `curated/products` | curated | Référentiel produits fiable | staging/products | Pricilia (équipe data) | non | 7736 | 6 | 2026-12-13T01:53:49 |
| `curated/sales` | curated | Table de faits des ventes (une ligne par produit vendu), mise à jour par MERGE | staging/orders + order_items + products + customers | Pricilia (équipe data) | non (customer_key pseudonymisé) | 67330 | 6 | 2026-12-13T01:54:06 |
| `curated/stock` | curated | Stock disponible par produit et entrepôt | staging/stock + warehouses | Pricilia (équipe data) | non | 15425 | 6 | 2026-12-13T01:54:15 |
| `consumption/revenue_daily_by_category` | consumption | Chiffre d'affaires par jour et catégorie (onglet Vue d'ensemble) | curated/sales | Pricilia (équipe data) ; utilisé par l'équipe BI | non | 1833 | 7 | 2026-12-13T01:54:24 |
| `consumption/top_products` | consumption | Les 20 produits qui rapportent le plus | curated/sales + products | Pricilia (équipe data) ; utilisé par le marketing | non | 20 | 2 | 2026-12-13T01:54:31 |
| `consumption/warehouse_fill_rate` | consumption | Taux de remplissage des entrepôts (onglet Logistique) | curated/stock | Pricilia (équipe data) ; utilisé par la logistique | non | 4 | 2 | 2026-12-13T01:54:41 |
| `consumption/category_views_daily` | consumption | Vues de pages par jour et catégorie | staging/clickstream | Pricilia (équipe data) ; utilisé par le marketing | non | 9 | 0 | 2026-12-13T01:54:46 |
| `quarantine/quality_report` | quarantine | Bilan de chaque contrôle qualité (lignes valides, rejetées, raisons) | étape staging du pipeline | Pricilia (équipe data) | non | 44 | 6 | 2026-12-13T01:53:42 |
