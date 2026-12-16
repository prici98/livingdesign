# =============================================================================
#  data-platform/streaming/producer.py — simuler l'activité du site dans Kafka
# =============================================================================
#  Tant que les services orders et inventory ne publient pas encore leurs
#  événements, ce script joue leur rôle : il envoie dans Kafka des clics, des
#  commandes et des mises à jour de stock réalistes, au format des contrats de
#  contracts/events/.
#
#  Il part de VRAIES données :
#    • le catalogue nettoyé (products.jsonl) pour les produits, prix, catégories ;
#    • le stock actuel, lu via l'API du service Stock (GET /api/v1/stock/{product_id}
#      et GET /api/v1/stock/low-stock avec X-API-Key service_account — jamais en SQL direct).
#  Il ne modifie pas la base : le stock baisse seulement dans sa simulation.
#
#  Lancer (Kafka et la Gateway/Inventory doivent tourner) :
#    uv run python data-platform/streaming/producer.py                    # 60 s, 20 événements/s
#    uv run python data-platform/streaming/producer.py --seconds 300 --rate 50
#    uv run python data-platform/streaming/producer.py --spike            # pic de commandes → alerte ORDER_SPIKE
#    uv run python data-platform/streaming/producer.py --late 0.05        # 5 % d'événements en retard (watermark)
# =============================================================================

import argparse
import json
import logging
import os
import random
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
PRODUCTS_FILE = PROJECT_ROOT / "data-platform" / "data" / "clean" / "products.jsonl"

TOPICS = {
    "clickstream": "livingdesign.clickstream",
    "orders": "livingdesign.orders",
    "stock": "livingdesign.stock",
    "alerts": "livingdesign.alerts",
}
PAYMENT_LIMIT_CENTS = 300_000          # même règle que le service payments : refus au-dessus de 3 000 €
SEARCH_WORDS = ["canapé", "lampe", "table", "étagère", "tapis", "chaise", "lit", "miroir", "coussin", "vase"]


def now_iso(shift_seconds: float = 0) -> str:
    """L'heure actuelle en UTC au format ISO 8601, décalée si besoin (événements en retard)."""
    return (datetime.now(UTC) - timedelta(seconds=shift_seconds)).isoformat()


class Simulation:
    """Fabrique des événements cohérents entre eux (même catalogue, même stock)."""

    def __init__(self, products: list[dict], stock: dict[tuple[int, int], dict], late_ratio: float = 0.0):
        self.products = [p for p in products if p["status"] == "active"]
        self.by_id = {p["product_id"]: p for p in self.products}
        self.stock = stock                       # {(product_id, warehouse_id): {"quantity", "reserved", "threshold"}}
        self.late_ratio = late_ratio
        self.next_order_id = 10_000_000          # loin des commandes de la base : aucune confusion possible
        # Comme pour les vraies ventes : les petits prix se vendent plus souvent.
        self.weights = [(5_000 / p["price_cents"]) ** 0.45 for p in self.products]

    def _occurred_at(self) -> str:
        # Une petite part des événements "arrive en retard" de 1 à 4 minutes :
        # ceux de plus de 2 minutes seront ignorés par le watermark de Spark.
        if random.random() < self.late_ratio:
            return now_iso(shift_seconds=random.uniform(60, 240))
        return now_iso()

    def click(self) -> dict:
        product = random.choices(self.products, weights=self.weights)[0]
        action = random.choices(["page_view", "search", "add_to_cart"], weights=[75, 15, 10])[0]
        return {
            "event_id": str(uuid.uuid4()),
            "event_type": "clickstream",
            "occurred_at": self._occurred_at(),
            "session_id": f"s-{random.randint(1, 500)}",
            "customer_id": random.choice([None, random.randint(1, 3000)]),
            "action": action,
            "product_id": None if action == "search" else product["product_id"],
            "category": None if action == "search" else product["category"],
            "query": random.choice(SEARCH_WORDS) if action == "search" else None,
        }

    def order(self) -> tuple[dict, list[dict]]:
        """Une commande, et les mises à jour de stock qu'elle provoque."""
        chosen = random.choices(self.products, weights=self.weights, k=random.choices([1, 2, 3], [60, 30, 10])[0])
        items, stock_events = {}, []
        for p in chosen:
            items[p["product_id"]] = {"product_id": p["product_id"], "quantity": random.choices([1, 2], [85, 15])[0],
                                      "unit_price_cents": p["price_cents"]}
        total = sum(i["quantity"] * i["unit_price_cents"] for i in items.values())
        paid = total <= PAYMENT_LIMIT_CENTS and random.random() > 0.02
        self.next_order_id += 1
        occurred_at = self._occurred_at()
        if paid:                                 # une commande payée fait baisser le stock
            for item in items.values():
                event = self._take_stock(item["product_id"], item["quantity"])
                if event:
                    stock_events.append(event)
        order = {
            "event_id": str(uuid.uuid4()),
            "event_type": "order-created",
            "occurred_at": occurred_at,
            "order_id": self.next_order_id,
            "customer_id": random.randint(1, 3000),
            "status": "PAID" if paid else "PAYMENT_FAILED",
            "total_cents": total,
            "items": list(items.values()),
        }
        return order, stock_events

    def _take_stock(self, product_id: int, quantity: int) -> dict | None:
        # On prend dans l'entrepôt qui a le plus de stock disponible pour ce produit.
        places = [(k, v) for k, v in self.stock.items() if k[0] == product_id]
        if not places:
            return None
        (pid, warehouse_id), line = max(places, key=lambda kv: kv[1]["quantity"] - kv[1]["reserved"])
        line["quantity"] = max(0, line["quantity"] - quantity)
        return self.stock_event(pid, warehouse_id)

    def stock_event(self, product_id: int, warehouse_id: int) -> dict:
        line = self.stock[(product_id, warehouse_id)]
        return {
            "event_id": str(uuid.uuid4()),
            "event_type": "stock-updated",
            "occurred_at": now_iso(),
            "product_id": product_id,
            "warehouse_id": warehouse_id,
            "quantity": line["quantity"],
            "reserved": min(line["reserved"], line["quantity"]),
            "low_stock_threshold": line["threshold"],
        }


# =============================================================================
#  Données de départ
# =============================================================================
def load_products() -> list[dict]:
    if not PRODUCTS_FILE.exists():
        raise SystemExit("products.jsonl introuvable : lance d'abord data-platform/jobs-spark/ingest_dataset.py")
    with open(PRODUCTS_FILE, encoding="utf-8") as f:
        return [json.loads(line) for line in f]


def _read_env_value(key: str, default: str) -> str:
    """Lit une variable dans l'environnement ou, a defaut, dans infra/.env."""
    if os.getenv(key):
        return os.environ[key].strip()
    env_file = PROJECT_ROOT / "infra" / ".env"
    if env_file.is_file():
        for raw in env_file.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            if k.strip() == key and v.strip():
                return v.strip()
    return default


def load_stock(
    products: list[dict],
    *,
    gateway_url: str | None = None,
    service_api_key: str | None = None,
    sample_products: int = 120,
    timeout_seconds: float = 5.0,
    http_client: httpx.Client | None = None,
) -> dict[tuple[int, int], dict]:
    """Charge le stock initial via l'API Stock (X-API-Key service_account), jamais en SQL direct."""
    base_url = (gateway_url or _read_env_value("GATEWAY_URL", "http://localhost:8080")).rstrip("/")
    api_key = service_api_key or _read_env_value("SERVICE_API_KEY", "dev-service-account-key")
    headers = {"Accept": "application/json", "X-API-Key": api_key}

    active_ids = [int(p["product_id"]) for p in products if p.get("status") == "active" and p.get("product_id")]
    if sample_products > 0 and len(active_ids) > sample_products:
        active_ids = random.sample(active_ids, sample_products)

    def _get_json(path: str) -> dict | list | None:
        url = f"{base_url}{path}"
        # Ignore un produit sans ligne de stock (404) ou une erreur reseau transitoire.
        try:
            if http_client is not None:
                resp = http_client.get(url, headers=headers, timeout=timeout_seconds)
            else:
                resp = httpx.get(url, headers=headers, timeout=timeout_seconds)
            if resp.status_code == 200:
                return resp.json()
        except (httpx.RequestError, ValueError) as exc:
            logger.debug("Inventory API call failed on %s: %s", path, exc)
        return None

    thresholds: dict[int, int] = {}
    low_stock_payload = _get_json("/api/v1/stock/low-stock")
    if isinstance(low_stock_payload, list):
        for entry in low_stock_payload:
            if isinstance(entry, dict) and entry.get("product_id") is not None:
                thresholds[int(entry["product_id"])] = int(entry.get("threshold", 5) or 5)

    def _fetch_product_stock(pid: int) -> list[tuple[tuple[int, int], dict]]:
        payload = _get_json(f"/api/v1/stock/{pid}")
        if not isinstance(payload, dict):
            return []
        threshold = thresholds.get(pid, 5)
        rows: list[tuple[tuple[int, int], dict]] = []
        for wh in payload.get("warehouses") or []:
            if not isinstance(wh, dict) or wh.get("warehouse_id") is None:
                continue
            rows.append(
                (
                    (pid, int(wh["warehouse_id"])),
                    {
                        "quantity": int(wh.get("quantity", 0) or 0),
                        "reserved": int(wh.get("reserved", 0) or 0),
                        "threshold": threshold,
                    },
                )
            )
        return rows

    stock_map: dict[tuple[int, int], dict] = {}
    if not active_ids:
        return stock_map

    workers = 1 if http_client is not None else min(8, len(active_ids))
    with ThreadPoolExecutor(max_workers=workers) as executor:
        for entries in executor.map(_fetch_product_stock, active_ids):
            for key, val in entries:
                stock_map[key] = val
    return stock_map


# =============================================================================
#  Envoi dans Kafka
# =============================================================================
def create_topics(bootstrap: str) -> None:
    from confluent_kafka.admin import AdminClient, NewTopic

    admin = AdminClient({"bootstrap.servers": bootstrap})
    existing = set(admin.list_topics(timeout=10).topics)
    # 3 partitions par topic : Kafka peut répartir le travail entre 3 consommateurs.
    missing = [NewTopic(t, num_partitions=3, replication_factor=1) for t in TOPICS.values() if t not in existing]
    for topic, future in admin.create_topics(missing).items() if missing else []:
        future.result()                              # attend la création (ou lève une erreur)
        logger.info("Topic cree : %s", topic)


def main() -> None:
    from confluent_kafka import Producer

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    parser = argparse.ArgumentParser(description="Simule l'activité de LivingDesign dans Kafka")
    parser.add_argument("--bootstrap", default="localhost:9094", help="adresse de Kafka vue depuis ton PC")
    parser.add_argument(
        "--gateway-url",
        default=os.getenv("GATEWAY_URL", "http://localhost:8080"),
        help="URL de l'API Gateway pour lire le stock via l'API Stock",
    )
    parser.add_argument(
        "--sample-products",
        type=int,
        default=120,
        help="nombre de produits actifs echantillonnes via l'API Stock (0 = tous)",
    )
    parser.add_argument("--seconds", type=int, default=60, help="durée de la simulation")
    parser.add_argument("--rate", type=int, default=20, help="événements par seconde (clics + commandes)")
    parser.add_argument("--late", type=float, default=0.0, help="part d'événements en retard, ex. 0.05")
    parser.add_argument("--spike", action="store_true", help="envoie un pic de commandes (alerte ORDER_SPIKE)")
    args = parser.parse_args()

    random.seed()                                    # pas de graine fixe : chaque simulation est différente
    logger.info("Chargement du catalogue et du stock via l'API Stock (%s)...", args.gateway_url)
    products = load_products()
    stock = load_stock(products, gateway_url=args.gateway_url, sample_products=args.sample_products)
    stocked_ids = {pid for pid, _ in stock}
    sim_products = [p for p in products if int(p.get("product_id", 0) or 0) in stocked_ids] if stocked_ids else products
    sim = Simulation(sim_products, stock, late_ratio=args.late)
    create_topics(args.bootstrap)

    # acks=all + idempotence : Kafka n'enregistre pas deux fois un message renvoyé
    # après une coupure réseau (côté producteur, chaque message est écrit une seule fois).
    producer = Producer({"bootstrap.servers": args.bootstrap, "acks": "all", "enable.idempotence": True})
    counts = {"clickstream": 0, "orders": 0, "stock": 0}

    def send(kind: str, key, event: dict) -> None:
        # La clé décide de la partition : tous les messages d'une même clé restent dans l'ordre.
        producer.produce(TOPICS[kind], key=str(key), value=json.dumps(event, ensure_ascii=False))
        counts[kind] += 1

    end = time.time() + args.seconds
    logger.info("Envoi pendant %s s, %s evenements/s (Ctrl+C pour arreter)...", args.seconds, args.rate)
    try:
        while time.time() < end:
            started = time.time()
            for _ in range(args.rate):
                if random.random() < 0.9:            # 90 % de clics, 10 % de commandes
                    click = sim.click()
                    send("clickstream", click["session_id"], click)
                else:
                    order, stock_events = sim.order()
                    send("orders", order["order_id"], order)
                    for event in stock_events:
                        send("stock", event["warehouse_id"], event)
            if args.spike:                           # pic : 60 commandes d'un coup, puis rythme normal
                for _ in range(60):
                    order, stock_events = sim.order()
                    send("orders", order["order_id"], order)
                    for event in stock_events:
                        send("stock", event["warehouse_id"], event)
                args.spike = False
                logger.info("Pic de 60 commandes envoye")
            producer.poll(0)                         # traite les accusés de réception de Kafka
            time.sleep(max(0.0, 1 - (time.time() - started)))   # garde un rythme d'environ 1 seconde par tour
    except KeyboardInterrupt:
        logger.info("Arret demande.")
    finally:
        producer.flush(10)                           # envoie ce qui reste en mémoire avant de quitter
    logger.info(
        "Envoyes : %s clics, %s commandes, %s mises a jour de stock",
        counts["clickstream"],
        counts["orders"],
        counts["stock"],
    )


if __name__ == "__main__":
    main()
