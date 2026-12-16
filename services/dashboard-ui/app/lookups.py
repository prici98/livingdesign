"""Resolveurs d'options metier par nom (produits, entrepots) et stock avec cache court."""

import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any

from .api_client import ApiResult, GatewayClient
from .formatters import format_category_label, format_eur

LOOKUP_CACHE_TTL_SECONDS = 30.0

PRODUCT_OPTIONS_QUERY = """
query ListProductOptions($limit: Int!) {
  products(limit: $limit, offset: 0) {
    items {
      productId
      name
      productType
      category
      priceCents
      status
    }
  }
}
"""


@dataclass(frozen=True)
class ProductOption:
    """Option produit lisible par nom pour les selecteurs UI."""

    product_id: int
    name: str
    price_cents: int
    status: str
    label: str


@dataclass(frozen=True)
class WarehouseOption:
    """Option entrepot lisible par nom et ville pour les selecteurs UI."""

    warehouse_id: int
    name: str
    city: str | None
    label: str


def build_product_options(items: list[dict[str, Any]]) -> list[ProductOption]:
    """Construit des libelles uniques sans exposer d'ID technique numerique."""
    counts: dict[tuple[str, int], int] = {}
    for item in items:
        key = (str(item.get("name", "Produit")), int(item.get("priceCents", 0) or 0))
        counts[key] = counts.get(key, 0) + 1

    options: list[ProductOption] = []
    for item in items:
        pid = item.get("productId")
        if pid is None:
            continue
        name = str(item.get("name", "Produit")).strip() or "Produit"
        price_cents = int(item.get("priceCents", 0) or 0)
        status = str(item.get("status", "ACTIVE"))
        base = f"{name} — {format_eur(price_cents)}"
        if counts.get((name, price_cents), 0) > 1:
            detail = str(item.get("productType") or format_category_label(item.get("category"))).strip()
            label = f"{base} ({detail})"
        else:
            label = base
        options.append(
            ProductOption(
                product_id=int(pid),
                name=name,
                price_cents=price_cents,
                status=status,
                label=label,
            )
        )
    return sorted(options, key=lambda opt: opt.name.lower())


def build_warehouse_options(warehouses: list[dict[str, Any]]) -> list[WarehouseOption]:
    """Construit des libelles d'entrepots par nom et ville sans ID technique."""
    options: list[WarehouseOption] = []
    for wh in warehouses:
        wid = wh.get("id")
        if wid is None:
            continue
        name = str(wh.get("name", "Entrepot")).strip() or "Entrepot"
        city = str(wh.get("city")).strip() if wh.get("city") else None
        label = f"{name} ({city})" if city else name
        options.append(WarehouseOption(warehouse_id=int(wid), name=name, city=city, label=label))
    return sorted(options, key=lambda opt: opt.name.lower())


def _cache_get(cache: dict[str, Any] | None, key: str, *, now: float | None = None) -> Any | None:
    """Lit une entree de cache si elle n'est pas expiree."""
    if cache is None:
        return None
    entry = cache.get(key)
    if not isinstance(entry, tuple) or len(entry) != 2:
        return None
    expires_at, value = entry
    current = time.monotonic() if now is None else now
    if current < expires_at:
        return value
    cache.pop(key, None)
    return None


def _cache_set(
    cache: dict[str, Any] | None,
    key: str,
    value: Any,
    *,
    ttl_seconds: float = LOOKUP_CACHE_TTL_SECONDS,
    now: float | None = None,
) -> None:
    """Enregistre une entree de cache avec duree de vie courte."""
    if cache is None:
        return
    current = time.monotonic() if now is None else now
    cache[key] = (current + ttl_seconds, value)


def invalidate_lookup_cache(cache: dict[str, Any] | None) -> None:
    """Invalide le cache des selecteurs apres une mutation (prix, statut, creation)."""
    if cache is not None:
        cache.clear()


def fetch_product_options(
    client: GatewayClient,
    *,
    limit: int = 100,
    cache: dict[str, Any] | None = None,
) -> list[ProductOption]:
    """Charge les produits depuis GraphQL avec cache court optionnel."""
    cache_key = f"products:{limit}"
    cached = _cache_get(cache, cache_key)
    if cached is not None:
        return cached
    res = client.query_catalog(PRODUCT_OPTIONS_QUERY, variables={"limit": limit})
    if not res.ok:
        return []
    items = ((res.data or {}).get("data") or {}).get("products", {}).get("items", [])
    options = build_product_options(items if isinstance(items, list) else [])
    if options:
        _cache_set(cache, cache_key, options)
    return options


def fetch_warehouse_options(
    client: GatewayClient,
    *,
    cache: dict[str, Any] | None = None,
) -> list[WarehouseOption]:
    """Charge les entrepots depuis Inventory avec cache court optionnel."""
    cache_key = "warehouses"
    cached = _cache_get(cache, cache_key)
    if cached is not None:
        return cached
    res = client.get_warehouses()
    if not res.ok or not isinstance(res.data, list):
        return []
    options = build_warehouse_options(res.data)
    if options:
        _cache_set(cache, cache_key, options)
    return options


def fetch_product_names_by_ids(
    client: GatewayClient,
    product_ids: list[int],
    *,
    batch_size: int = 50,
) -> dict[int, str]:
    """Resout les noms de produits par lots de requetes GraphQL aliasees."""
    unique_ids = sorted({int(pid) for pid in product_ids if isinstance(pid, int) and pid > 0})
    if not unique_ids:
        return {}

    resolved: dict[int, str] = {}
    for start in range(0, len(unique_ids), batch_size):
        chunk = unique_ids[start : start + batch_size]
        selections = "\n".join(
            f"  p{idx}: product(id: {pid}) {{ productId name }}"
            for idx, pid in enumerate(chunk)
        )
        query = f"query ResolveProductNames {{\n{selections}\n}}"
        res = client.query_catalog(query)
        if not res.ok or not isinstance(res.data, dict):
            continue

        data_block = res.data.get("data")
        if isinstance(data_block, dict):
            for entry in data_block.values():
                if isinstance(entry, dict) and entry.get("productId") is not None and entry.get("name"):
                    resolved[int(entry["productId"])] = str(entry["name"])
    return resolved


def upsert_product_stock(
    client: GatewayClient,
    *,
    product_id: int,
    warehouse_id: int,
    quantity: int,
    low_stock_threshold: int | None = None,
) -> ApiResult:
    """Fixe le stock d'un produit dans un entrepot : PUT si la ligne existe, sinon POST.

    Permet d'utiliser un seul formulaire pour un produit deja stocke dans cet entrepot
    (mise a jour) comme pour un produit qui n'y a encore aucune ligne (initialisation).
    """
    res = client.update_stock(
        product_id=product_id,
        warehouse_id=warehouse_id,
        quantity=quantity,
        low_stock_threshold=low_stock_threshold,
    )
    if res.status_code != 404:
        return res
    # 404 = aucune ligne (produit, entrepot) : on la cree avec le seuil demande (5 par defaut).
    return client.create_stock(
        product_id=product_id,
        warehouse_id=warehouse_id,
        quantity=quantity,
        low_stock_threshold=5 if low_stock_threshold is None else low_stock_threshold,
    )


def pick_free_product_id(client: GatewayClient, candidate: int, *, attempts: int = 5) -> int:
    """Choisit un identifiant produit sans ligne de stock existante.

    Evite qu'un nouveau produit herite d'une ancienne ligne de stock (souvent a 0)
    laissee par un produit precedent portant le meme identifiant.
    """
    pid = candidate
    for _ in range(attempts):
        # Seul un 200 prouve qu'une ligne existe ; 404 (ou erreur) => identifiant utilisable.
        if client.get_product_stock(pid).status_code != 200:
            return pid
        pid = pid % 800_000 + 100_001
    return pid


def fetch_stock_totals_by_ids(
    client: GatewayClient,
    product_ids: list[int],
    *,
    max_workers: int = 6,
) -> dict[int, int | None]:
    """Recupere en parallele le stock PostgreSQL disponible pour une page de produits."""
    unique_ids = sorted({int(pid) for pid in product_ids if isinstance(pid, int) and pid > 0})
    if not unique_ids:
        return {}

    def _one(pid: int) -> tuple[int, int | None]:
        res = client.get_product_stock(pid)
        if res.ok and isinstance(res.data, dict) and res.data.get("total_available") is not None:
            return pid, int(res.data["total_available"])
        return pid, None

    with ThreadPoolExecutor(max_workers=min(max_workers, len(unique_ids))) as executor:
        return dict(executor.map(_one, unique_ids))
