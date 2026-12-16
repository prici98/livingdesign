"""Client BFF de la boutique client dialoguant avec l'API Gateway NGINX.

- Lecture catalogue GraphQL : publique (anonyme ou Bearer JWT si connecte), sans X-API-Key.
- Disponibilite stock produit : lecture technique BFF via X-API-Key (service_account).
- Authentification client : POST /api/v1/auth/login -> JWT.
- Commandes client (POST / GET /api/v1/orders) : strictement authentifiees par Bearer JWT client.
"""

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
    total_count: int | None = None


def _parse_total_count(resp: httpx.Response) -> int | None:
    """Extrait l'en-tete X-Total-Count s'il est present et valide."""
    raw = resp.headers.get("X-Total-Count")
    if raw is None:
        return None
    # Ignore une valeur non numerique sans bloquer l'affichage.
    try:
        parsed = int(raw.strip())
        return parsed if parsed >= 0 else None
    except ValueError:
        return None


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
    """Client HTTP/GraphQL de la boutique : catalogue public, stock BFF et commandes JWT client."""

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

    def _headers(
        self,
        *,
        access_token: str | None = None,
        use_service_api_key: bool = False,
        extra: dict[str, str] | None = None,
    ) -> dict[str, str]:
        headers = {"Accept": "application/json"}
        if access_token:
            headers["Authorization"] = f"Bearer {access_token}"
        elif use_service_api_key and self._api_key:
            headers["X-API-Key"] = self._api_key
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
        access_token: str | None = None,
        use_service_api_key: bool = False,
        extra_headers: dict[str, str] | None = None,
    ) -> StorefrontResponse:
        url = f"{self._base_url}{path}"
        headers = self._headers(
            access_token=access_token,
            use_service_api_key=use_service_api_key,
            extra=extra_headers,
        )
        # Intercepte les erreurs reseau pour afficher un message client propre sans planter.
        try:
            if self._client is not None:
                resp = self._client.request(
                    method,
                    url,
                    json=json_body,
                    params=params,
                    headers=headers,
                    timeout=self._timeout,
                )
            else:
                resp = httpx.request(
                    method,
                    url,
                    json=json_body,
                    params=params,
                    headers=headers,
                    timeout=self._timeout,
                )
        except httpx.RequestError as exc:
            logger.warning("Storefront gateway error on %s %s: %s", method, path, exc)
            return StorefrontResponse(
                ok=False,
                status_code=0,
                error_message="La boutique est momentanément indisponible. Réessayez dans un instant.",
            )

        if 200 <= resp.status_code < 300:
            # Gere proprement un corps JSON ou texte vide.
            try:
                data = resp.json()
            except ValueError:
                data = resp.text
            return StorefrontResponse(
                ok=True,
                status_code=resp.status_code,
                data=data,
                total_count=_parse_total_count(resp),
            )

        if resp.status_code == 401:
            return StorefrontResponse(
                ok=False,
                status_code=401,
                error_message="Adresse e-mail ou mot de passe incorrect, ou votre session a expiré.",
            )

        if resp.status_code == 403:
            return StorefrontResponse(
                ok=False,
                status_code=403,
                error_message="Cette action n'est pas autorisée avec votre compte actuel.",
            )

        if resp.status_code == 404:
            return StorefrontResponse(
                ok=False,
                status_code=404,
                error_message="L'élément demandé n'est plus disponible.",
            )

        if resp.status_code == 409:
            return StorefrontResponse(
                ok=False,
                status_code=409,
                error_message=(
                    "Un article de votre panier n'est plus disponible dans la quantité demandée. "
                    "Vérifiez votre panier puis réessayez."
                ),
            )

        if resp.status_code == 429:
            return StorefrontResponse(
                ok=False,
                status_code=429,
                error_message="Trop d'actions en peu de temps. Patientez quelques secondes puis réessayez.",
            )

        # Journalise le detail technique cote serveur sans l'exposer brut au client.
        logger.warning("Storefront HTTP %s on %s %s: %s", resp.status_code, method, path, resp.text[:300])
        return StorefrontResponse(
            ok=False,
            status_code=resp.status_code,
            error_message="Une erreur temporaire est survenue. Réessayez dans quelques instants.",
        )

    def login(self, *, email: str, password: str) -> StorefrontResponse:
        """Authentifie un client aupres de POST /api/v1/auth/login et recupere ses jetons JWT."""
        return self._request(
            "POST",
            "/api/v1/auth/login",
            json_body={"email": email.strip(), "password": password},
        )

    def refresh_session(self, *, refresh_token: str) -> StorefrontResponse:
        """Renouvelle le jeton JWT d'acces via POST /api/v1/auth/refresh."""
        return self._request(
            "POST",
            "/api/v1/auth/refresh",
            json_body={"refresh_token": refresh_token},
        )

    def list_active_products(
        self,
        *,
        category: str | None = None,
        search: str | None = None,
        max_price_cents: int | None = None,
        limit: int = 9,
        offset: int = 0,
        access_token: str | None = None,
    ) -> StorefrontResponse:
        """Recupere une page de produits actifs depuis GraphQL (public sans connexion requise)."""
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
            access_token=access_token,
            use_service_api_key=False,
        )
        if res.ok and isinstance(res.data, dict) and res.data.get("errors"):
            logger.warning("Storefront GraphQL errors: %s", res.data["errors"])
            return StorefrontResponse(
                ok=False,
                status_code=400,
                error_message="Impossible de charger la boutique pour le moment. Réessayez dans un instant.",
            )
        return res

    def get_availability_batch(self, product_ids: list[int], *, max_workers: int = 6) -> dict[int, ProductAvailability]:
        """Interroge le stock temps reel en parallele via le compte technique BFF."""
        unique_ids = sorted({int(pid) for pid in product_ids if isinstance(pid, int) and pid > 0})
        if not unique_ids:
            return {}

        def _fetch_one(pid: int) -> tuple[int, ProductAvailability]:
            res = self._request("GET", f"/api/v1/stock/{pid}", use_service_api_key=True)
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
        access_token: str,
        idempotency_key: str | None = None,
    ) -> StorefrontResponse:
        """Soumet une commande reelle via POST /api/v1/orders avec le JWT du client."""
        key = idempotency_key or str(uuid4())
        return self._request(
            "POST",
            "/api/v1/orders",
            json_body={"customer_id": int(customer_id), "items": items},
            access_token=access_token,
            use_service_api_key=False,
            extra_headers={"Idempotency-Key": key},
        )

    def list_customer_orders(
        self,
        *,
        access_token: str,
        limit: int = 10,
        offset: int = 0,
    ) -> StorefrontResponse:
        """Recupere une page des commandes du client authentifie par son JWT."""
        return self._request(
            "GET",
            "/api/v1/orders",
            params={"limit": limit, "offset": max(0, int(offset))},
            access_token=access_token,
            use_service_api_key=False,
        )

    def resolve_product_names(
        self,
        product_ids: list[int],
        *,
        access_token: str | None = None,
    ) -> dict[int, str]:
        """Resout les noms des produits d'une liste de commandes via GraphQL (public ou JWT)."""
        unique_ids = sorted({int(pid) for pid in product_ids if isinstance(pid, int) and pid > 0})[:50]
        if not unique_ids:
            return {}
        selections = "\n".join(
            f"  p{idx}: product(id: {pid}) {{ productId name }}"
            for idx, pid in enumerate(unique_ids)
        )
        res = self._request(
            "POST",
            "/api/graphql",
            json_body={"query": f"query {{\n{selections}\n}}"},
            access_token=access_token,
            use_service_api_key=False,
        )
        if not res.ok or not isinstance(res.data, dict):
            return {}
        resolved: dict[int, str] = {}
        data_block = res.data.get("data")
        if isinstance(data_block, dict):
            for entry in data_block.values():
                if isinstance(entry, dict) and entry.get("productId") is not None and entry.get("name"):
                    resolved[int(entry["productId"])] = str(entry["name"])
        return resolved
