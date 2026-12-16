# Architecture technique — LivingDesign

Schemas d'architecture versionnes de la plateforme data & microservices LivingDesign, exploitables directement dans le dossier technique et les supports de soutenance.

---

## 1. Architecture cible en 5 couches

```mermaid
flowchart TD
    S["1. Sources de donnees<br/>Boutique Client :8502 · Back-Office :8501 · Dataset IKEA Kaggle · Producteur Kafka"]
    RT["2. Ingestion & Temps reel (Volet 4)<br/>Apache Kafka KRaft :9092 (4 topics, 3 partitions) -> Spark Structured Streaming (fenetre 1 min, watermark 2 min, checkpoints)"]
    ST["3. Stockage OLTP & Lakehouse (Volets 1 & 2)<br/>PostgreSQL 16 (5 schemas isoles + roles dedies) · MongoDB 7 (catalog) · SeaweedFS S3 + Delta Lake (raw / staging / curated / consumption / quarantine)"]
    API["4. Plateforme Microservices, Gateway & Observabilite (Volet 3)<br/>NGINX API Gateway :8080 (auth_request 401, rate limit 429)<br/>auth :8005 · catalog :8004 (GraphQL) · orders :8001 (Saga) · inventory :8002 · payments :8003 · dashboard :8006<br/>Prometheus :9090 · Grafana :3000 · Jaeger OpenTelemetry :16686"]
    C["5. Consommateurs<br/>Clients boutique (catalogue public + login JWT pour commander) · Equipes internes (admin, catalog_manager, analyst, logistics) · Alertes temps reel"]

    S --> RT
    S --> API
    RT --> ST
    API --> ST
    API --> RT
    ST --> API
    API --> C
```

---

## 2. Microservices, API Gateway NGINX (401), RBAC 6 roles (403) et Saga

```mermaid
flowchart LR
    UI["Back-Office :8501<br/>(login JWT interne obligatoire)"]
    SF["Boutique Client :8502<br/>(catalogue public, login JWT customer pour commander)"]
    GW["API Gateway NGINX :8080<br/>Rate Limit 20 req/s (429)<br/>auth_request /_auth_verify -> 401"]

    AUTH["auth :8005<br/>POST /v1/auth/login, /refresh<br/>GET /v1/auth/verify<br/>POST /v1/admin/users, /roles"]
    CAT["catalog :8004<br/>GraphQL /graphql<br/>Queries publiques · Mutations RBAC"]
    ORD["orders :8001<br/>POST/GET /v1/orders<br/>Timeout · Retry · Circuit Breaker · Bulkhead · Saga"]
    INV["inventory :8002<br/>POST /v1/stock · PUT /v1/inventory/{id}<br/>POST /v1/reservations (/commit, /release)"]
    PAY["payments :8003<br/>POST /v1/payments (idempotent, plafond 3 000 EUR)"]
    DASH["dashboard :8006<br/>GET /v1/dashboard/summary, /alerts"]

    JAEGER["Jaeger :16686<br/>Traces OTLP :4318"]
    PROM["Prometheus :9090 + Grafana :3000<br/>/metrics RED + warehouse_fill_pct + alerts.yml"]
    KAFKA["Kafka :9092<br/>livingdesign.orders · livingdesign.stock"]

    UI -->|Bearer JWT| GW
    SF -->|Anonyme / Bearer JWT customer| GW
    GW -.->|auth_request| AUTH
    GW --> AUTH
    GW --> CAT
    GW --> ORD
    GW --> INV
    GW --> PAY
    GW --> DASH

    ORD -->|1. Prix X-API-Key| CAT
    ORD -->|2. Reserve / Commit / Release X-API-Key| INV
    ORD -->|3. Paiement idempotent X-API-Key| PAY
    ORD -->|order-created| KAFKA
    INV -->|stock-updated| KAFKA

    ORD -.->|OTLP traceparent| JAEGER
    INV -.->|OTLP| JAEGER
    PAY -.->|OTLP| JAEGER
    CAT -.->|OTLP| JAEGER
    AUTH -.->|OTLP| JAEGER
    DASH -.->|OTLP| JAEGER
    PROM -.->|scrape /metrics| ORD
    PROM -.->|scrape /metrics| DASH
```

---

## 3. Isolation des bases de donnees (Volet 1)

```mermaid
flowchart TB
    subgraph PG["PostgreSQL 16 (un role dedie par schema, aucune FK inter-schemas)"]
        O["Schema orders (role: orders_svc)<br/>customers · orders (partitionne par mois)<br/>order_items · idempotency_keys"]
        I["Schema inventory (role: inventory_svc)<br/>warehouses · stock · reservations<br/>vues low_stock & warehouse_fill_rate"]
        P["Schema payments (role: payments_svc)<br/>payments (idempotency_key UNIQUE)"]
        A["Schema auth (role: auth_svc)<br/>users (+ customer_id) · roles (6 roles) · user_roles"]
        AN["Schema analytics (role: analytics_svc)<br/>orders_per_minute · category_views_per_minute<br/>alerts · lake_*"]
    end

    subgraph MG["MongoDB 7 (role: catalog_svc)"]
        C["Collection catalog<br/>product_id (UNIQUE) · price_cents · status<br/>attributes (JSON libre) · index texte + categorie"]
    end

    O -.->|lien applicatif product_id| C
    I -.->|lien applicatif product_id| C
    P -.->|lien applicatif order_id| O
    I -.->|lien applicatif order_id| O
    A -.->|lien applicatif customer_id| O
```

---

## 4. Data Lake & Lakehouse Delta (Volet 2)

```mermaid
flowchart LR
    SRC_CSV["Dataset IKEA CSV"] --> RAW
    SRC_PG["PostgreSQL (role lecture seule lake_reader)"] --> RAW
    SRC_K["Kafka -> Spark Streaming (30 s)"] --> RAW

    RAW["Zone RAW (s3a://raw)<br/>Donnees brutes immuables<br/>(Delta Lake)"]
    STG["Zone STAGING (s3a://staging)<br/>Nettoyage · Dedoublonnage<br/>Pseudonymisation email SHA-256 sale"]
    Q["Zone QUARANTINE (s3a://quarantine)<br/>Lignes rejetees + quality_report"]
    CUR["Zone CURATED (s3a://curated)<br/>products · sales (Delta MERGE) · stock<br/>Time travel (versionAsOf)"]
    CON["Zone CONSUMPTION (s3a://consumption)<br/>revenue_daily_by_category · top_products<br/>warehouse_fill_rate · category_views_daily · data_catalog"]
    CAT_MD["docs/data-catalog.md<br/>+ PostgreSQL analytics.lake_*"]

    RAW --> STG
    STG -->|lignes invalides| Q
    STG -->|lignes valides| CUR
    CUR --> CON
    CON --> CAT_MD
```
