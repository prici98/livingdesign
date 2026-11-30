# =============================================================================
#  data-platform/lakehouse/transforms.py — les transformations entre zones
# =============================================================================
#  Ce fichier ne lit et n'écrit RIEN : chaque fonction reçoit des DataFrames et
#  en renvoie d'autres. On peut donc la tester sans MinIO, sans PostgreSQL, sans
#  Delta (voir data-platform/tests/test_lakehouse_transforms.py).
#  Les lectures et écritures sont dans pipeline.py.
#
#  Convention : une fonction de passage vers staging renvoie (lignes_ok, lignes_rejetées).
#  Les lignes rejetées portent une colonne "reject_reason" et partent en quarantaine.
# =============================================================================

from pyspark.sql import Column, DataFrame
from pyspark.sql import functions as F
from pyspark.sql.types import StringType, StructField, StructType
from pyspark.sql.window import Window

# -----------------------------------------------------------------------------
#  Catégories : les MÊMES règles que data-platform/jobs-spark/ingest_dataset.py
#  (ordre important : la première règle qui correspond gagne).
# -----------------------------------------------------------------------------
CATEGORY_RULES = [
    ("Luminaires", ["lamp", "light", "lighting", "led", "bulb", "shade", "chandelier", "spotlight"]),
    ("Canapés & fauteuils", ["sofa", "sofa-bed", "armchair", "chaise longue", "footstool", "pouffe", "recliner"]),
    ("Lits & literie", ["bed", "bed frame", "bedlinen", "mattress", "duvet", "duvet cover", "pillow", "pillowcase",
                        "sheet", "fitted sheet", "headboard", "bedside table", "cot", "bedspread", "quilt"]),
    ("Décoration", ["vase", "frame", "picture", "mirror", "plant", "candle", "flower", "bouquet", "ornament",
                    "clock", "poster", "decoration"]),
    ("Textiles", ["rug", "cushion", "cushion cover", "throw", "curtain", "blind", "towel", "mat", "door mat",
                  "place mat", "fabric"]),
    ("Rangement", ["storage", "shelf", "shelves", "shelving unit", "bookcase", "cabinet", "drawer", "chest", "box",
                   "organiser", "wardrobe", "tv bench", "tv storage", "door", "basket", "hook", "rail", "leg",
                   "handle", "knob", "plinth", "sideboard", "pegboard", "trolley", "bracket"]),
    ("Cuisine & arts de la table", ["plate", "bowl", "mug", "glass", "cup", "pan", "saucepan", "frying pan", "knife",
                                    "cutlery", "dish", "jug", "tray", "bottle", "chopping board", "napkin",
                                    "container", "jar", "lid", "serving"]),
    ("Tables & chaises", ["table", "chair", "stool", "bench", "desk"]),
]
ORDER_STATUSES = ["PENDING", "PAID", "PREPARING", "SHIPPED", "DELIVERED", "CANCELLED", "PAYMENT_FAILED"]
SOLD_STATUSES = ["PAID", "PREPARING", "SHIPPED", "DELIVERED"]      # commandes qui comptent dans le chiffre d'affaires


def category_column(product_type: Column) -> Column:
    """Construit un CASE WHEN … : la première règle qui correspond donne la catégorie."""
    result = F.lit("Autres")
    # On empile les règles de la dernière à la première : la première finit "au-dessus".
    for category, words in reversed(CATEGORY_RULES):
        pattern = r"\b(?:" + "|".join(w.replace("-", r"\-") for w in words) + r")(?:s|es)?\b"
        result = F.when(product_type.rlike(pattern), F.lit(category)).otherwise(result)
    return result


def with_reason(df: DataFrame, condition: Column, reason: str) -> tuple[DataFrame, DataFrame]:
    """Sépare les lignes qui respectent `condition` de celles qui ne la respectent pas."""
    # coalesce(condition, False) : une condition "inconnue" (valeur vide) compte comme un échec.
    ok = F.coalesce(condition, F.lit(False))
    return df.filter(ok), df.filter(~ok).withColumn("reject_reason", F.lit(reason))


def union_rejects(*frames: DataFrame) -> DataFrame:
    """Rassemble les rejets de plusieurs règles (colonnes alignées par nom)."""
    result = frames[0]
    for frame in frames[1:]:
        result = result.unionByName(frame, allowMissingColumns=True)
    return result


# =============================================================================
#  raw → staging : produits IKEA
# =============================================================================
DETAILS_JSON = StructType([
    StructField("name", StringType()), StructField("description", StringType()), StructField("price", StringType()),
])
CURRENT_PRICE = r"Price \$ ([\d,]+(?:\.\d+)?)(?:/([\d.]+)?\s?([a-zA-Z²]+))?$"
PREVIOUS_PRICE = r"Previous price \$ ([\d,]+(?:\.\d+)?)"


def to_cents(text: Column) -> Column:
    """'1,380' -> 138000 ; texte vide -> null."""
    return F.when(text == "", None).otherwise(F.round(F.regexp_replace(text, ",", "").cast("double") * 100)
                                              .cast("int"))


def staging_products(details: DataFrame) -> tuple[DataFrame, DataFrame]:
    """Produits IKEA : doublons retirés, JSON lu, prix et catégorie calculés, contrôles qualité."""
    df = (
        details.dropDuplicates(["uid", "data"])                       # doublons exacts
        .withColumn("j", F.from_json("data", DETAILS_JSON))
        .select(
            F.col("uid").alias("source_uid"),
            F.trim("j.name").alias("name"),
            F.trim("j.description").alias("description"),
            F.trim("j.price").alias("price_raw"),
        )
        .withColumn("price_cents", to_cents(F.regexp_extract("price_raw", CURRENT_PRICE, 1)))
        .withColumn("previous_price_cents", to_cents(F.regexp_extract("price_raw", PREVIOUS_PRICE, 1)))
        .withColumn("product_type", F.lower(F.trim(F.split("description", ",").getItem(0))))
        .withColumn("category", category_column(F.col("product_type")))
    )
    # Contrôles qualité, dans l'ordre : chaque ligne rejetée l'est pour la première règle échouée.
    df, r1 = with_reason(df, F.col("name") != "", "nom_vide")
    df, r2 = with_reason(df, F.col("description") != "", "description_vide")
    df, r3 = with_reason(df, F.col("price_cents").isNotNull(), "prix_illisible")
    df, r4 = with_reason(df, F.col("price_cents") > 0, "prix_nul_ou_negatif")
    previous_ok = F.col("previous_price_cents").isNull() | (F.col("previous_price_cents") > F.col("price_cents"))
    df, r5 = with_reason(df, previous_ok, "ancien_prix_incoherent")
    # Même uid avec des contenus différents : on garde le premier, les autres en quarantaine.
    ranked = df.withColumn("_n", F.row_number().over(Window.partitionBy("source_uid").orderBy("price_raw")))
    df, r6 = with_reason(ranked, F.col("_n") == 1, "uid_en_conflit")
    # product_id : numérotation par ordre de source_uid, exactement comme ingest_dataset.py,
    # pour que les identifiants du lake soient ceux du catalogue MongoDB et de PostgreSQL.
    df = df.drop("_n").withColumn("product_id", F.row_number().over(Window.orderBy("source_uid")))
    return df, union_rejects(r1, r2, r3, r4, r5, r6.drop("_n"))


# =============================================================================
#  raw → staging : données opérationnelles (copiées de PostgreSQL)
# =============================================================================
def pseudonymize_customers(customers: DataFrame, salt: str) -> DataFrame:
    """RGPD : l'email devient un code (hachage salé), le nom est retiré.

    Le même email donne toujours le même code : on peut encore compter les clients
    et relier leurs commandes, sans savoir qui ils sont. Le sel (secret, dans
    infra/.env) empêche de retrouver un email en hachant une liste d'emails connus.
    """
    return customers.select(
        F.col("id").alias("customer_id"),
        F.sha2(F.concat(F.lit(salt), F.lower(F.trim("email"))), 256).alias("customer_key"),
    )


def staging_orders(orders: DataFrame, customer_ids: DataFrame) -> tuple[DataFrame, DataFrame]:
    df = orders.dropDuplicates(["id"])
    df, r1 = with_reason(df, F.col("status").isin(ORDER_STATUSES), "statut_inconnu")
    df, r2 = with_reason(df, F.col("total_cents") >= 0, "total_negatif")
    # Intégrité : le client doit exister (left_semi = garder les lignes qui ont une correspondance).
    known = df.join(customer_ids, "customer_id", "left_semi")
    unknown = df.join(customer_ids, "customer_id", "left_anti").withColumn("reject_reason", F.lit("client_inconnu"))
    return known.withColumnRenamed("id", "order_id"), union_rejects(r1, r2, unknown)


def staging_order_items(items: DataFrame, order_ids: DataFrame) -> tuple[DataFrame, DataFrame]:
    df = items.dropDuplicates(["order_id", "product_id"])
    df, r1 = with_reason(df, F.col("quantity") > 0, "quantite_invalide")
    df, r2 = with_reason(df, F.col("unit_price_cents") >= 0, "prix_negatif")
    known = df.join(order_ids, "order_id", "left_semi")
    orphans = df.join(order_ids, "order_id", "left_anti").withColumn("reject_reason", F.lit("commande_inconnue"))
    return known, union_rejects(r1, r2, orphans)


# =============================================================================
#  staging → curated
# =============================================================================
def curated_sales(orders: DataFrame, items: DataFrame, products: DataFrame, customers: DataFrame) -> DataFrame:
    """Table de faits des ventes : une ligne par produit vendu, prête pour l'analyse."""
    return (
        items.join(orders.filter(F.col("status").isin(SOLD_STATUSES)), "order_id")
        .join(products.select("product_id", "category"), "product_id", "left")
        .join(customers, "customer_id", "left")
        .select(
            "order_id", "product_id", "customer_key",
            F.to_date("created_at").alias("order_date"),
            F.coalesce("category", F.lit("Inconnue")).alias("category"),
            "quantity",
            (F.col("quantity") * F.col("unit_price_cents")).cast("long").alias("revenue_cents"),
        )
    )


def curated_stock(stock: DataFrame, warehouses: DataFrame) -> DataFrame:
    return stock.join(warehouses.withColumnRenamed("id", "warehouse_id"), "warehouse_id").select(
        "product_id", "warehouse_id", F.col("name").alias("warehouse"), "city", "quantity", "reserved",
        (F.col("quantity") - F.col("reserved")).alias("available"), "low_stock_threshold", "capacity_units",
    )


# =============================================================================
#  curated → consumption (les agrégats lus par les tableaux de bord)
# =============================================================================
def revenue_daily_by_category(sales: DataFrame) -> DataFrame:
    return sales.groupBy("order_date", "category").agg(
        F.countDistinct("order_id").alias("orders"),
        F.sum("quantity").alias("units"),
        F.sum("revenue_cents").alias("revenue_cents"),
    )


def top_products(sales: DataFrame, products: DataFrame, limit: int = 20) -> DataFrame:
    return (
        sales.groupBy("product_id").agg(F.sum("quantity").alias("units"), F.sum("revenue_cents").alias("revenue_cents"))
        .join(products.select("product_id", "name", "product_type", "category"), "product_id", "left")
        .orderBy(F.desc("revenue_cents")).limit(limit)
    )


def warehouse_fill_rate(stock: DataFrame) -> DataFrame:
    return (
        stock.groupBy("warehouse_id", "warehouse", "city", "capacity_units")
        .agg(F.sum("quantity").alias("units_stored"))
        .withColumn("fill_pct", F.round(F.col("units_stored") * 100.0 / F.col("capacity_units"), 1))
        .withColumn("status", F.when(F.col("fill_pct") >= 90, "SATURATION_PROCHE").otherwise("NORMAL"))
    )
