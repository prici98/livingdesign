# =============================================================================
#  data-platform/lakehouse/pipeline.py — le pipeline du Lakehouse (volet 2)
# =============================================================================
#  Fait passer les données par les 4 zones demandées par le sujet, stockées dans
#  un stockage objet S3 (SeaweedFS, compatible MinIO), au format Delta Lake :
#
#    raw          les données telles qu'elles arrivent (CSV IKEA, copies de PostgreSQL,
#                 événements Kafka écrits par le job de streaming)
#    staging      nettoyées, typées, contrôlées ; emails remplacés par un code
#    curated      fiables et reliées entre elles (table des ventes, produits, stock)
#    consumption  agrégats prêts pour les tableaux de bord (aussi copiés dans PostgreSQL)
#    quarantine   les lignes rejetées par les contrôles qualité, avec la raison
#
#  Delta Lake garde chaque version d'une table : on peut relire une table telle
#  qu'elle était hier ("time travel") — étape "history".
#
#  Lancer (depuis la racine du projet) :
#    docker compose -f infra/docker-compose.yml --profile lakehouse run --rm lakehouse            # tout
#    docker compose -f infra/docker-compose.yml --profile lakehouse run --rm lakehouse history    # time travel
#    … run --rm lakehouse raw staging      (seulement certaines étapes)
# =============================================================================

import os
import re
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

import yaml
from delta.tables import DeltaTable
from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F
from pyspark.sql.types import IntegerType, StringType, StructField, StructType, TimestampType

import transforms as T

# Spark's Python 3.10 image predates datetime.UTC.
UTC = timezone.utc  # noqa: UP017

# --- Configuration (infra/.env) ----------------------------------------------
S3_ENDPOINT = os.getenv("S3_ENDPOINT", "http://s3:8333")
LAKE_BASE = os.getenv("LAKE_BASE")                   # vide = buckets S3 ; un dossier local pour les tests
RAW_FILES = Path(os.getenv("RAW_FILES_DIR", "/data/raw"))      # les CSV IKEA (monté en lecture seule)
DOCS_DIR = Path(os.getenv("DOCS_DIR", "/docs"))                # pour écrire docs/data-catalog.md
CATALOG_FILE = Path(__file__).with_name("catalog.yaml")
SALT = os.getenv("LAKE_PSEUDO_SALT", "")
PG_URL = f"jdbc:postgresql://{os.getenv('POSTGRES_HOST', 'postgres')}:5432/{os.getenv('POSTGRES_DB', 'livingdesign')}"
RUN_ID = datetime.now(UTC).strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6]

# Les tables PostgreSQL copiées dans raw (lecture seule, rôle lake_reader).
PG_TABLES = [("orders", "customers"), ("orders", "orders"), ("orders", "order_items"),
             ("payments", "payments"), ("inventory", "stock"), ("inventory", "warehouses")]


def path(zone: str, name: str) -> str:
    """Chemin d'une table : s3a://raw/ikea/furniture_details, ou un dossier local en test."""
    return f"{LAKE_BASE}/{zone}/{name}" if LAKE_BASE else f"s3a://{zone}/{name}"


def spark_session() -> SparkSession:
    builder = (
        SparkSession.builder.appName("livingdesign-lakehouse")
        # Delta Lake : le format de table avec historique et transactions.
        .config("spark.sql.extensions", "io.delta.sql.DeltaSparkSessionExtension")
        .config("spark.sql.catalog.spark_catalog", "org.apache.spark.sql.delta.catalog.DeltaCatalog")
        .config("spark.sql.session.timeZone", "UTC")
        .config("spark.sql.shuffle.partitions", "4")
    )
    if not LAKE_BASE:
        # S3A : la façon dont Spark parle à un stockage compatible S3 (MinIO, SeaweedFS, AWS…).
        builder = (
            builder.config("spark.hadoop.fs.s3a.endpoint", S3_ENDPOINT)
            .config("spark.hadoop.fs.s3a.access.key", os.getenv("S3_ACCESS_KEY", ""))
            .config("spark.hadoop.fs.s3a.secret.key", os.getenv("S3_SECRET_KEY", ""))
            .config("spark.hadoop.fs.s3a.path.style.access", "true")       # http://s3:8333/raw/… (pas raw.s3:8333)
            .config("spark.hadoop.fs.s3a.connection.ssl.enabled", "false")
            .config("spark.hadoop.fs.s3a.impl", "org.apache.hadoop.fs.s3a.S3AFileSystem")
            .config("spark.hadoop.fs.s3a.aws.credentials.provider",
                    "org.apache.hadoop.fs.s3a.SimpleAWSCredentialsProvider")
        )
    spark = builder.getOrCreate()
    spark.sparkContext.setLogLevel("WARN")
    return spark


# --- Petites aides de lecture / écriture ---------------------------------------
def write_delta(df: DataFrame, zone: str, name: str, mode: str = "overwrite") -> int:
    """Écrit une table Delta et renvoie son nombre de lignes."""
    df = df.withColumn("_run_id", F.lit(RUN_ID))      # chaque ligne sait par quel lancement elle a été écrite
    writer = df.write.format("delta").mode(mode)
    # Le schéma peut évoluer d'un lancement à l'autre : on le remplace (overwrite) ou on l'élargit (append).
    writer = writer.option("overwriteSchema", "true") if mode == "overwrite" else writer.option("mergeSchema", "true")
    writer.save(path(zone, name))
    return df.count()


def read_delta(spark: SparkSession, zone: str, name: str) -> DataFrame:
    return spark.read.format("delta").load(path(zone, name)).drop("_run_id")


def exists(spark: SparkSession, zone: str, name: str) -> bool:
    return DeltaTable.isDeltaTable(spark, path(zone, name))


def jdbc_read(spark: SparkSession, table: str) -> DataFrame:
    return (spark.read.format("jdbc").option("url", PG_URL).option("dbtable", table)
            .option("user", "lake_reader").option("password", os.getenv("LAKE_READER_DB_PASSWORD", ""))
            .option("driver", "org.postgresql.Driver").load())


def safe_column_name(name: str) -> str:
    """Delta refuse espaces et ponctuation dans les noms de colonnes : 'Max. load/shelf' -> 'max_load_shelf'."""
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_") or "col"


def unique_column_names(names: list[str]) -> list[str]:
    """Normalise les en-têtes et suffixe les collisions sans perdre de colonnes."""
    used: set[str] = set()
    result = []
    for name in names:
        base = safe_column_name(name)
        candidate = base
        suffix = 2
        while candidate in used:
            candidate = f"{base}_{suffix}"
            suffix += 1
        used.add(candidate)
        result.append(candidate)
    return result


# =============================================================================
#  Étape 1 : raw — copier les sources telles quelles
# =============================================================================
def step_raw(spark: SparkSession) -> None:
    ingested = F.current_timestamp()
    # CSV IKEA : tout en texte, aucune transformation (seulement les noms de colonnes rendus valides).
    for name in ("furniture_details", "furniture_measurements"):
        df = (spark.read.option("header", True).option("inferSchema", False)
              .option("escape", '"')        # dans ces CSV, un guillemet dans un texte s'écrit "" (norme CSV)
              .option("multiLine", True)
              .csv(str(RAW_FILES / f"{name}.csv")))
        df = df.toDF(*unique_column_names(df.columns))
        n = write_delta(df.withColumn("_ingested_at", ingested).withColumn("_source", F.lit(f"kaggle:{name}.csv")),
                        "raw", f"ikea/{name}")
        print(f"   raw/ikea/{name:<24} {n:>7} lignes")
    # PostgreSQL : un instantané de chaque table, en lecture seule. Chaque lancement crée une
    # nouvelle VERSION Delta : l'historique des instantanés est conservé (time travel).
    for schema, table in PG_TABLES:
        df = jdbc_read(spark, f"{schema}.{table}")
        df = df.withColumn("_ingested_at", ingested).withColumn("_source", F.lit(f"postgres:{schema}.{table}"))
        n = write_delta(df, "raw", f"postgres/{schema}_{table}")
        print(f"   raw/postgres/{schema}_{table:<17} {n:>7} lignes")
    if exists(spark, "raw", "kafka_events"):
        n = read_delta(spark, "raw", "kafka_events").count()
        print(f"   raw/kafka_events (écrit en continu par le streaming) {n:>7} lignes")


# =============================================================================
#  Étape 2 : staging — nettoyer, contrôler, pseudonymiser
# =============================================================================
CLICK_SCHEMA = StructType([
    StructField("event_id", StringType()), StructField("occurred_at", TimestampType()),
    StructField("session_id", StringType()), StructField("action", StringType()),
    StructField("product_id", IntegerType()), StructField("category", StringType()),
])

QUALITY: list[dict] = []        # une ligne par table contrôlée : le rapport de qualité


def keep(spark: SparkSession, name: str, rows_in: int, ok: DataFrame, rejected: DataFrame) -> None:
    """Écrit les lignes valides en staging, les rejets en quarantaine, et note le bilan."""
    n_ok = write_delta(ok, "staging", name)
    reasons = {r["reject_reason"]: r["count"] for r in rejected.groupBy("reject_reason").count().collect()}
    n_rej = sum(reasons.values())
    if n_rej:
        write_delta(rejected.withColumn("_rejected_at", F.current_timestamp()), "quarantine", name, mode="append")
    QUALITY.append({"run_id": RUN_ID, "table": name, "rows_in": rows_in, "rows_ok": n_ok, "rows_rejected": n_rej,
                    "reasons": ", ".join(f"{k}={v}" for k, v in sorted(reasons.items())) or "-"})
    print(f"   staging/{name:<16} {n_ok:>7} valides, {n_rej:>5} en quarantaine  {QUALITY[-1]['reasons']}")


def step_staging(spark: SparkSession) -> None:
    if not SALT:
        sys.exit("LAKE_PSEUDO_SALT est vide dans infra/.env : impossible de pseudonymiser les emails.")
    raw = lambda name: read_delta(spark, "raw", name).drop("_ingested_at", "_source")   # noqa: E731

    details = raw("ikea/furniture_details")
    ok, rej = T.staging_products(details)
    keep(spark, "products", details.count(), ok, rej)

    customers = raw("postgres/orders_customers")
    pseudo = T.pseudonymize_customers(customers, SALT)
    keep(spark, "customers", customers.count(), pseudo, pseudo.limit(0).withColumn("reject_reason", F.lit(None)))

    orders = raw("postgres/orders_orders")
    ok, rej = T.staging_orders(orders, pseudo.select("customer_id"))
    keep(spark, "orders", orders.count(), ok, rej)

    items = raw("postgres/orders_order_items")
    ok_items, rej = T.staging_order_items(items, ok.select("order_id"))
    keep(spark, "order_items", items.count(), ok_items, rej)

    stock = raw("postgres/inventory_stock")
    ok_s, rej = T.with_reason(stock, (F.col("quantity") >= 0) & (F.col("reserved") <= F.col("quantity")),
                              "stock_incoherent")
    keep(spark, "stock", stock.count(), ok_s, rej)
    warehouses = raw("postgres/inventory_warehouses")
    no_reject = warehouses.limit(0).withColumn("reject_reason", F.lit(None))      # aucune règle : rien à rejeter
    keep(spark, "warehouses", warehouses.count(), warehouses, no_reject)

    # Événements de navigation arrivés par le streaming (si le job de streaming a tourné).
    if exists(spark, "raw", "kafka_events"):
        events = read_delta(spark, "raw", "kafka_events").filter(F.col("topic") == "livingdesign.clickstream")
        clicks = events.select(F.from_json("value", CLICK_SCHEMA).alias("e")).select("e.*").dropDuplicates(["event_id"])
        ok_c, rej = T.with_reason(clicks, F.col("occurred_at").isNotNull(), "evenement_illisible")
        keep(spark, "clickstream", events.count(), ok_c, rej)

    report = spark.createDataFrame(QUALITY).withColumn("checked_at", F.current_timestamp())
    report.write.format("delta").mode("append").option("mergeSchema", "true").save(path("quarantine", "quality_report"))


# =============================================================================
#  Étape 3 : curated — des tables fiables et reliées
# =============================================================================
def step_curated(spark: SparkSession) -> None:
    stg = lambda name: read_delta(spark, "staging", name)                                # noqa: E731
    products = stg("products").select("product_id", "source_uid", "name", "product_type", "category",
                                      "price_cents", "previous_price_cents")
    print(f"   curated/products        {write_delta(products, 'curated', 'products'):>7} lignes")

    sales = T.curated_sales(stg("orders"), stg("order_items"), products, stg("customers"))
    if exists(spark, "curated", "sales"):
        # MERGE (upsert) : met à jour les ventes déjà connues, ajoute les nouvelles.
        # Relancer le pipeline ne crée donc jamais de doublon, et chaque MERGE est
        # une nouvelle version de la table (visible dans l'historique).
        (DeltaTable.forPath(spark, path("curated", "sales")).alias("t")
            .merge(sales.withColumn("_run_id", F.lit(RUN_ID)).alias("s"),
                   "t.order_id = s.order_id AND t.product_id = s.product_id")
            .whenMatchedUpdateAll().whenNotMatchedInsertAll().execute())
        print(f"   curated/sales           {read_delta(spark, 'curated', 'sales').count():>7} lignes (MERGE)")
    else:
        print(f"   curated/sales           {write_delta(sales, 'curated', 'sales'):>7} lignes (création)")

    stock = T.curated_stock(stg("stock"), stg("warehouses"))
    print(f"   curated/stock           {write_delta(stock, 'curated', 'stock'):>7} lignes")


# =============================================================================
#  Étape 4 : consumption — les agrégats des tableaux de bord
# =============================================================================
def to_postgres(df: DataFrame, table: str) -> None:
    """Copie un agrégat dans le schéma analytics, que l'API du tableau de bord lit."""
    (df.write.format("jdbc").mode("overwrite")
       .option("truncate", "true")                       # vide la table au lieu de la supprimer
       .option("url", PG_URL).option("dbtable", f"analytics.{table}")
       .option("user", "analytics_svc").option("password", os.getenv("ANALYTICS_DB_PASSWORD", ""))
       .option("driver", "org.postgresql.Driver").save())


def step_consumption(spark: SparkSession) -> None:
    sales, products, stock = (read_delta(spark, "curated", n) for n in ("sales", "products", "stock"))
    outputs = {
        "revenue_daily_by_category": T.revenue_daily_by_category(sales),
        "top_products": T.top_products(sales, products),
        "warehouse_fill_rate": T.warehouse_fill_rate(stock),
    }
    if exists(spark, "staging", "clickstream"):
        clicks = read_delta(spark, "staging", "clickstream").filter(F.col("action") == "page_view")
        outputs["category_views_daily"] = (clicks.groupBy(F.to_date("occurred_at").alias("day"), "category")
                                           .agg(F.count("*").alias("views")))
    for name, df in outputs.items():
        n = write_delta(df, "consumption", name)
        to_postgres(df, f"lake_{name}")
        print(f"   consumption/{name:<26} {n:>6} lignes  → analytics.lake_{name}")


# =============================================================================
#  Étape 5 : catalogue de données
# =============================================================================
def step_catalog(spark: SparkSession) -> None:
    """Fusionne la description de catalog.yaml avec l'état réel de chaque table."""
    entries = yaml.safe_load(CATALOG_FILE.read_text(encoding="utf-8"))["datasets"]
    rows = []
    for e in entries:
        zone, name = e["table"].split("/", 1)
        if not exists(spark, zone, name):
            continue
        last = DeltaTable.forPath(spark, path(zone, name)).history(1).collect()[0]   # dernière opération
        rows.append({**e, "version": int(last["version"]),
                     "updated_at": last["timestamp"].isoformat(timespec="seconds"),
                     "rows": spark.read.format("delta").load(path(zone, name)).count()})
    lines = ["# Catalogue de données — LivingDesign", "",
             f"Généré par le pipeline du lakehouse le {datetime.now(UTC):%d/%m/%Y à %H:%M} UTC "
             "(description : `data-platform/lakehouse/catalog.yaml`, état : historique Delta).", "",
             "| Table | Zone | Description | Source | Responsable | Données personnelles | Fréquence "
             "| Lignes | Version | Mise à jour |",
             "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |"]
    for r in rows:
        lines.append(f"| `{r['table']}` | {r['table'].split('/')[0]} | {r['description']} | {r['source']} | "
                     f"{r['owner']} | {r['personal_data']} | {r.get('refresh', '-')} | "
                     f"{r['rows']} | {r['version']} | {r['updated_at']} |")
    if DOCS_DIR.is_dir():
        (DOCS_DIR / "data-catalog.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"   docs/data-catalog.md : {len(rows)} tables décrites")
    spark.createDataFrame([{k: str(v) for k, v in r.items()} for r in rows]).write.format("delta") \
        .mode("overwrite").option("overwriteSchema", "true").save(path("consumption", "data_catalog"))


# =============================================================================
#  Démonstration : time travel
# =============================================================================
def step_history(spark: SparkSession) -> None:
    """Montre l'historique d'une table Delta et la relit telle qu'elle était à la version 0."""
    p = path("curated", "sales")
    history = DeltaTable.forPath(spark, p).history().select("version", "timestamp", "operation", "operationMetrics")
    print("Historique de curated/sales (DESCRIBE HISTORY) :")
    for r in history.orderBy("version").collect():
        metrics = r["operationMetrics"] or {}
        detail = ", ".join(f"{k}={metrics[k]}" for k in ("numOutputRows", "numTargetRowsInserted",
                                                         "numTargetRowsUpdated") if k in metrics)
        print(f"   version {r['version']:>3}  {r['timestamp']}  {r['operation']:<8} {detail}")
    first, current = spark.read.format("delta").option("versionAsOf", 0).load(p), spark.read.format("delta").load(p)
    print(f"\nVersion 0 : {first.count()} lignes — version actuelle : {current.count()} lignes")
    print("Relire une ancienne version :  spark.read.format('delta').option('versionAsOf', 0).load(…)")
    print("Revenir en arrière :           DeltaTable.forPath(spark, …).restoreToVersion(0)")


STEPS = {"raw": step_raw, "staging": step_staging, "curated": step_curated,
         "consumption": step_consumption, "catalog": step_catalog, "history": step_history}


def main() -> None:
    wanted = sys.argv[1:] or ["raw", "staging", "curated", "consumption", "catalog"]
    unknown = [s for s in wanted if s not in STEPS]
    if unknown:
        sys.exit(f"Étape inconnue : {unknown}. Étapes possibles : {list(STEPS)}")
    spark = spark_session()
    print(f"Lancement {RUN_ID} — étapes : {' → '.join(wanted)}")
    for step in wanted:
        print(f"\n[{step}]")
        STEPS[step](spark)
    print("\n✔ Terminé")


if __name__ == "__main__":
    main()
