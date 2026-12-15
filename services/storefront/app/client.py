"""Client BFF de la boutique client dialoguant avec l'API Gateway NGINX via X-API-Key."""

import logging
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any
from uuid import uuid4

import httpx

logger = logging.getLogger(__name__)

PRODUCTS_QUERY = """
query StorefrontProducts($filter: ProductFilterInput, $limit: Int!, $offset: Int!) {
  products(filter: $filter, limit: $limit, offset: $offset) {
    totalCount
    hasNextPage
    items {
      productId
      name
      productType
      description
      category
      priceCents
      previousPriceCents
      status
      attributes {
        name
        value
      }
    }
  }
}
"""


@dataclass(frozen=True)
class StorefrontResponse:
    """Resultat normalise d'un appel vers l'API Gateway."""

    ok: bool
    status_code: int
    data: Any = None
    error_message: str | None = None


@dataclass(frozen=True)
class ProductAvailability:
    """Disponibilite temps reel d'un produit et entrepot optimal d'expedition."""

    product_id: int
    total_available: int
    best_warehouse_id: int | None
    best_warehouse_available: int


def select_best_warehouse(stock_payload: dict[str, Any]) -> ProductAvailability:
    """Choisit automatiquement l'entrepot disposant du plus grand stock disponible."""
    pid = int(stock_payload.get("product_id", 0) or 0)
    total = int(stock_payload.get("total_available", 0) or 0)
    warehouses = stock_payload.get("warehouses") or []
    best_id: int | None = None
    best_avail = 0
    for wh in warehouses:
        if not isinstance(wh, dict):
            continue
        avail = int(wh.get("available", 0) or 0)
        if avail > best_avail and wh.get("warehouse_id") is not None:
            best_avail = avail
            best_id = int(wh["warehouse_id"])
    return ProductAvailability(
        product_id=pid,
        total_available=total,
        best_warehouse_id=best_id,
        best_warehouse_available=best_avail,
    )


class StorefrontGatewayClient:
    """Client HTTP/GraphQL BFF authentifie par compte technique service_account (X-API-Key)."""

    def __init__(
        self,
        gateway_url: str,
        *,
        service_api_key: str,
        timeout_seconds: float = 5.0,
        http_client: httpx.Client | None = None,
    ) -> None:
        self._base_url = gateway_url.rstrip("/")
        self._api_key = service_api_key
        self._timeout = timeout_seconds
        self._client = http_client

    def _headers(self, extra: dict[str, str] | None = None) -> dict[str, str]:
        headers = {"Accept": "application/json", "X-API-Key": self._api_key}
        if extra:
            headers.update(extra)
        return headers

    def _request(
        self,
        method: str,
        path: str,
        *,
        json_body: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None,
        extra_headers: dict[str, str] | None = None,
    ) -> StorefrontResponse:
        url = f"{self._base_url}{path}"
        # Intercepte les erreurs reseau pour afficher un message client propre sans planter.
        try:
            if self._client is not None:
                resp = self._client.request(
                    method,
                    url,
                    json=json_body,
                    params=params,
                    headers=self._headers(extra_headers),
                    timeout=self._timeout,
                )
            else:
                resp = httpx.request(
                    method,
                    url,
                    json=json_body,
                    params=params,
                    headers=self._headers(extra_headers),
                    timeout=self._timeout,
                )
        except httpx.RequestError as exc:
            logger.warning("Storefront gateway error on %s %s: %s", method, path, exc)
            return StorefrontResponse(
                ok=False,
                status_code=0,
                error_message="La boutique est momentanement indisponible. Reessayez dans un instant.",
            )

        if 200 <= resp.status_code < 300:
            # Gere proprement un corps JSON ou texte vide.
            try:
                data = resp.json()
            except ValueError:
                data = resp.text
            return StorefrontResponse(ok=True, status_code=resp.status_code, data=data)

        if resp.status_code == 429:
            return StorefrontResponse(
                ok=False,
                status_code=429,
                error_message="Trop d'actions en peu de temps. Patientez 2 secondes puis reessayez.",
            )

        detail = "Une erreur est survenue lors du traitement de votre demande."
        # Extrait le message RFC 9457 lorsque la reponse est au format JSON.
        try:
            payload = resp.json()
            if isinstance(payload, dict) and payload.get("detail"):
                detail = str(payload["detail"])
        except ValueError:
            pass
        return StorefrontResponse(ok=False, status_code=resp.status_code, error_message=detail)

    def list_active_products(
        self,
        *,
        category: str | None = None,
        search: str | None = None,
        max_price_cents: int | None = None,
        limit: int = 9,
        offset: int = 0,
    ) -> StorefrontResponse:
        """Recupere une page de produits actifs depuis GraphQL."""
        gql_filter: dict[str, Any] = {"status": "ACTIVE"}
        if category and category != "ALL":
            gql_filter["category"] = category
        if search and search.strip():
            gql_filter["search"] = search.strip()
        if max_price_cents and max_price_cents > 0:
            gql_filter["maxPriceCents"] = int(max_price_cents)

        res = self._request(
            "POST",
            "/api/graphql",
            json_body={
                "query": PRODUCTS_QUERY,
                "variables": {"filter": gql_filter, "limit": limit, "offset": offset},
            },
        )
        if res.ok and isinstance(res.data, dict) and res.data.get("errors"):
            msg = str(res.data["errors"][0].get("message", "Impossible de charger le catalogue."))
            return StorefrontResponse(ok=False, status_code=400, error_message=msg)
        return res

    def get_availability_batch(self, product_ids: list[int], *, max_workers: int = 6) -> dict[int, ProductAvailability]:
        """Interroge le stock temps reel en parallele pour les produits affiches."""
        unique_ids = sorted({int(pid) for pid in product_ids if isinstance(pid, int) and pid > 0})
        if not unique_ids:
            return {}

        def _fetch_one(pid: int) -> tuple[int, ProductAvailability]:
            res = self._request("GET", f"/api/v1/stock/{pid}")
            if res.ok and isinstance(res.data, dict):
                return pid, select_best_warehouse(res.data)
            return pid, ProductAvailability(
                product_id=pid,
                total_available=0,
                best_warehouse_id=None,
                best_warehouse_available=0,
            )

        with ThreadPoolExecutor(max_workers=min(max_workers, len(unique_ids))) as executor:
            return dict(executor.map(_fetch_one, unique_ids))

    def place_order(
        self,
        *,
        customer_id: int,
        items: list[dict[str, int]],
        idempotency_key: str | None = None,
    ) -> StorefrontResponse:
        """Soumet une commande reelle via POST /api/v1/orders (Saga + Kafka)."""
        key = idempotency_key or str(uuid4())
        return self._request(
            "POST",
            "/api/v1/orders",
            json_body={"customer_id": int(customer_id), "items": items},
            extra_headers={"Idempotency-Key": key},
        )

    def list_customer_orders(self, *, customer_id: int, limit: int = 20) -> StorefrontResponse:
        """Recupere uniquement les commandes du client actif."""
        return self._request("GET", "/api/v1/orders", params={"customer_id": int(customer_id), "limit": limit})

    def resolve_product_names(self, product_ids: list[int]) -> dict[int, str]:
        """Resout les noms des produits d'une liste de commandes en une requete GraphQL."""
        unique_ids = sorted({int(pid) for pid in product_ids if isinstance(pid, int) and pid > 0})[:50]
        if not unique_ids:
            return {}
        selections = "\n".join(
            f"  p{idx}: product(id: {pid}) {{ productId name }}"
            for idx, pid in enumerate(unique_ids)
        )
        res = self._request("POST", "/api/graphql", json_body={"query": f"query {{\n{selections}\n}}"})
        if not res.ok or not isinstance(res.data, dict):
            return {}
        resolved: dict[int, str] = {}
        data_block = res.data.get("data")
        if isinstance(data_block, dict):
            for entry in data_block.values():
                if isinstance(entry, dict) and entry.get("productId") is not None and entry.get("name"):
                    resolved[int(entry["productId"])] = str(entry["name"])
        return resolved
