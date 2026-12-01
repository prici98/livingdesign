"""Tests des transformations du lakehouse (data-platform/lakehouse/transforms.py).

Ils ont besoin de PySpark et de Java : ils sont ignorés automatiquement s'ils ne
sont pas installés (c'est le cas dans la CI). Pour les lancer chez soi :
    uv run --with pyspark==3.5.3 pytest data-platform/tests/test_lakehouse_transforms.py
"""

import sys
from datetime import datetime
from pathlib import Path

import pytest

pytest.importorskip("pyspark")                       # pas de PySpark : tous les tests de ce fichier sont ignorés
from pyspark.sql import SparkSession  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lakehouse"))
import transforms as T  # noqa: E402


@pytest.fixture(scope="module")
def spark():
    session = (SparkSession.builder.master("local[1]").config("spark.sql.shuffle.partitions", "1")
               .config("spark.ui.enabled", "false").getOrCreate())
    yield session
    session.stop()


def detail(uid, name, description, price):
    import json
    return (uid, json.dumps({"name": name, "description": description, "price": price}))


def test_produits_prix_categorie_et_rejets(spark):
    rows = [
        detail("a1", "KALLAX", "Shelving unit, white", "$149Price $ 149"),
        detail("a1", "KALLAX", "Shelving unit, white", "$149Price $ 149"),                 # doublon exact
        detail("b2", "STRÅLA", "LED table lamp, battery", "$297Previous price $ 297$237.60Price $ 237.60"),
        detail("c3", "", "Sofa, grey", "$500Price $ 500"),                                  # nom vide
        detail("d4", "X", "Rug", "gratuit"),                                                # prix illisible
    ]
    ok, rejected = T.staging_products(spark.createDataFrame(rows, ["uid", "data"]))
    products = {r.source_uid: r for r in ok.collect()}
    assert set(products) == {"a1", "b2"}
    assert products["a1"].price_cents == 14900 and products["a1"].category == "Rangement"
    assert products["b2"].price_cents == 23760 and products["b2"].previous_price_cents == 29700
    assert products["b2"].category == "Luminaires"                  # "lamp" gagne avant "table"
    assert [products["a1"].product_id, products["b2"].product_id] == [1, 2]   # numérotés par source_uid
    assert {r.reject_reason for r in rejected.collect()} == {"nom_vide", "prix_illisible"}


def test_pseudonymisation(spark):
    customers = spark.createDataFrame([(1, "Ana Lima", "Ana@Example.com"), (2, "Bo", "ana@example.com ")],
                                      ["id", "name", "email"])
    out = T.pseudonymize_customers(customers, "sel").collect()
    assert [c for c in out[0].asDict()] == ["customer_id", "customer_key"]     # plus de nom ni d'email
    assert out[0].customer_key == out[1].customer_key                          # même email (casse, espaces) = même code
    assert out[0].customer_key != T.pseudonymize_customers(customers, "autre-sel").first().customer_key


def test_commandes_controlees(spark):
    when = datetime(2026, 11, 1)
    orders = spark.createDataFrame([(1, 10, "PAID", 500, when), (2, 99, "PAID", 300, when),
                                    (3, 10, "VOLÉE", 100, when), (4, 10, "PAID", -5, when)],
                                   ["id", "customer_id", "status", "total_cents", "created_at"])
    customers = spark.createDataFrame([(10,)], ["customer_id"])
    ok, rejected = T.staging_orders(orders, customers)
    assert [r.order_id for r in ok.collect()] == [1]
    assert sorted(r.reject_reason for r in rejected.collect()) == ["client_inconnu", "statut_inconnu", "total_negatif"]


def test_ventes_et_agregats(spark):
    when = datetime(2026, 11, 1, 10)
    orders = spark.createDataFrame([(1, 10, "PAID", 0, when), (2, 10, "PAYMENT_FAILED", 0, when)],
                                   ["order_id", "customer_id", "status", "total_cents", "created_at"])
    items = spark.createDataFrame([(1, 7, 2, 1000), (2, 7, 1, 1000)],
                                  ["order_id", "product_id", "quantity", "unit_price_cents"])
    products = spark.createDataFrame([(7, "Luminaires", "LAMPE", "lamp")],
                                     ["product_id", "category", "name", "product_type"])
    customers = spark.createDataFrame([(10, "abc")], ["customer_id", "customer_key"])
    sales = T.curated_sales(orders, items, products, customers)
    assert sales.count() == 1                                      # la commande non payée ne compte pas
    day = T.revenue_daily_by_category(sales).first()
    assert (day.category, day.units, day.revenue_cents) == ("Luminaires", 2, 2000)
