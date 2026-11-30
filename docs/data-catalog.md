# Catalogue de données — LivingDesign

Généré par le pipeline du lakehouse le 30/11/2026 à 22:56 UTC (description : `data-platform/lakehouse/catalog.yaml`, état : historique Delta).

| Table | Zone | Description | Source | Responsable | Données personnelles | Lignes | Version | Mise à jour |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `raw/ikea/furniture_details` | raw | Produits IKEA bruts (nom, description, prix en texte) | Kaggle, furniture_details.csv | Pricilia (équipe data) | non | 15071 | 6 | 2026-11-30T22:54:35 |
| `raw/ikea/furniture_measurements` | raw | Mesures brutes des produits (396 colonnes) | Kaggle, furniture_measurements.csv | Pricilia (équipe data) | non | 7281 | 5 | 2026-11-30T22:54:42 |
| `raw/postgres/orders_customers` | raw | Instantané des clients | PostgreSQL orders.customers (rôle lake_reader) | Pricilia (équipe data) ; source tenue par le service orders | oui : nom, email (accès restreint à raw) | 20000 | 5 | 2026-11-30T22:54:45 |
| `raw/postgres/orders_orders` | raw | Instantané des commandes | PostgreSQL orders.orders | Pricilia (équipe data) ; source tenue par le service orders | non | 20000 | 5 | 2026-11-30T22:54:51 |
| `raw/postgres/orders_order_items` | raw | Instantané des lignes de commande | PostgreSQL orders.order_items | Pricilia (équipe data) ; source tenue par le service orders | non | 35172 | 5 | 2026-11-30T22:54:55 |
| `raw/postgres/payments_payments` | raw | Instantané des paiements | PostgreSQL payments.payments | Pricilia (équipe data) ; source tenue par le service payments | non | 20000 | 5 | 2026-11-30T22:54:58 |
| `raw/postgres/inventory_stock` | raw | Instantané du stock par entrepôt | PostgreSQL inventory.stock | Pricilia (équipe data) ; source tenue par le service inventory | non | 15425 | 5 | 2026-11-30T22:55:00 |
| `raw/postgres/inventory_warehouses` | raw | Instantané des entrepôts | PostgreSQL inventory.warehouses | Pricilia (équipe data) ; source tenue par le service inventory | non | 4 | 5 | 2026-11-30T22:55:03 |
| `staging/products` | staging | Produits nettoyés, prix en centimes, catégorie, product_id identique au catalogue | raw/ikea/furniture_details | Pricilia (équipe data) | non | 7736 | 5 | 2026-11-30T22:55:11 |
| `staging/customers` | staging | Clients pseudonymisés (email remplacé par un code, nom retiré) | raw/postgres/orders_customers | Pricilia (équipe data) | non (pseudonymisées) | 20000 | 5 | 2026-11-30T22:55:31 |
| `staging/orders` | staging | Commandes contrôlées (statut connu, total positif, client existant) | raw/postgres/orders_orders | Pricilia (équipe data) | non | 20000 | 5 | 2026-11-30T22:55:36 |
| `staging/order_items` | staging | Lignes de commande contrôlées (quantité positive, commande existante) | raw/postgres/orders_order_items | Pricilia (équipe data) | non | 35172 | 5 | 2026-11-30T22:55:44 |
| `curated/products` | curated | Référentiel produits fiable | staging/products | Pricilia (équipe data) | non | 7736 | 4 | 2026-11-30T22:56:01 |
| `curated/sales` | curated | Table de faits des ventes (une ligne par produit vendu), mise à jour par MERGE | staging/orders + order_items + products + customers | Pricilia (équipe data) | non (customer_key pseudonymisé) | 33742 | 4 | 2026-11-30T22:56:11 |
| `curated/stock` | curated | Stock disponible par produit et entrepôt | staging/stock + warehouses | Pricilia (équipe data) | non | 15425 | 4 | 2026-11-30T22:56:17 |
| `consumption/revenue_daily_by_category` | consumption | Chiffre d'affaires par jour et catégorie (onglet Vue d'ensemble) | curated/sales | Pricilia (équipe data) ; utilisé par l'équipe BI | non | 1617 | 5 | 2026-11-30T22:56:20 |
| `consumption/top_products` | consumption | Les 20 produits qui rapportent le plus | curated/sales + products | Pricilia (équipe data) ; utilisé par le marketing | non | 20 | 1 | 2026-11-30T22:56:26 |
| `consumption/warehouse_fill_rate` | consumption | Taux de remplissage des entrepôts (onglet Logistique) | curated/stock | Pricilia (équipe data) ; utilisé par la logistique | non | 4 | 1 | 2026-11-30T22:56:30 |
| `quarantine/quality_report` | quarantine | Bilan de chaque contrôle qualité (lignes valides, rejetées, raisons) | étape staging du pipeline | Pricilia (équipe data) | non | 30 | 4 | 2026-11-30T22:55:58 |
