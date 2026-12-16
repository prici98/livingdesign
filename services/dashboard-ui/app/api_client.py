"""Client HTTP/GraphQL unique dialoguant exclusivement avec l'API Gateway NGINX."""

import logging
import time
from dataclasses import dataclass
from typing import Any
from uuid import uuid4

import httpx

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ApiResult:
    """Resultat normalise d'un appel reseau vers la Gateway (succes ou erreur RFC 9457)."""

    ok: bool
    status_code: int
    data: Any = None
    error_title: str | None = None
    error_detail: str | None = None
    latency_ms: float = 0.0
    total_count: int | None = None
    paid_count: int | None = None
    failed_count: int | None = None
    paid_revenue_cents: int | None = None


def _parse_int_header(response: httpx.Response, header_name: str) -> int | None:
    """Lit un en-tete HTTP entier positif s'il est present et valide."""
    raw = response.headers.get(header_name)
    if raw is None:
        return None
    # Ignore un en-tete non numerique sans perturber le chargement.
    try:
        parsed = int(raw.strip())
        return parsed if parsed >= 0 else None
    except ValueError:
        return None


def _extract_error(response: httpx.Response) -> tuple[str, str]:
    """Extrait proprement title et detail d'une reponse Problem Details (RFC 9457)."""
    # Gere les reponses non-JSON (ex. 502 Bad Gateway NGINX) sans lever d'exception.
    try:
        payload = response.json()
        if isinstance(payload, dict):
            title = str(payload.get("title") or f"HTTP {response.status_code}")
            detail = str(payload.get("detail") or payload.get("message") or response.text)
            return title, detail
    except ValueError:
        pass
    raw_text = (response.text or "").strip()
    if len(raw_text) > 300:
        raw_text = f"{raw_text[:297]}..."
    return f"HTTP {response.status_code}", raw_text or "Erreur inattendue de la passerelle."


class GatewayClient:
    """Client centralise pour tous les onglets de l'ecran LivingDesign."""

    def __init__(
        self,
        gateway_url: str,
        *,
        access_token: str | None = None,
        timeout_seconds: float = 5.0,
        http_client: httpx.Client | None = None,
    ) -> None:
        self._base_url = gateway_url.rstrip("/")
        self._access_token = access_token
        self._timeout = timeout_seconds
        self._client = http_client

    def _headers(self, extra: dict[str, str] | None = None) -> dict[str, str]:
        headers: dict[str, str] = {"Accept": "application/json"}
        if self._access_token:
            headers["Authorization"] = f"Bearer {self._access_token}"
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
    ) -> ApiResult:
        url = f"{self._base_url}{path}"
        start = time.perf_counter()
        # Intercepte les pannes reseau ou timeouts pour garder l'interface reactive et informative.
        try:
            if self._client is not None:
                response = self._client.request(
                    method,
                    url,
                    json=json_body,
                    params=params,
                    headers=self._headers(extra_headers),
                    timeout=self._timeout,
                )
            else:
                response = httpx.request(
                    method,
                    url,
                    json=json_body,
                    params=params,
                    headers=self._headers(extra_headers),
                    timeout=self._timeout,
                )
        except httpx.RequestError as exc:
            elapsed = round((time.perf_counter() - start) * 1000, 1)
            logger.warning("Gateway unreachable on %s %s: %s", method, path, exc)
            return ApiResult(
                ok=False,
                status_code=0,
                error_title="Passerelle indisponible",
                error_detail=f"Impossible de joindre {url} ({exc}).",
                latency_ms=elapsed,
            )

        elapsed = round((time.perf_counter() - start) * 1000, 1)
        if 200 <= response.status_code < 300:
            # Gere une reponse 200 vide ou JSON sans planter l'interface.
            try:
                data = response.json()
            except ValueError:
                data = response.text
            return ApiResult(
                ok=True,
                status_code=response.status_code,
                data=data,
                latency_ms=elapsed,
                total_count=_parse_int_header(response, "X-Total-Count"),
                paid_count=_parse_int_header(response, "X-Paid-Count"),
                failed_count=_parse_int_header(response, "X-Failed-Count"),
                paid_revenue_cents=_parse_int_header(response, "X-Paid-Revenue-Cents"),
            )

        title, detail = _extract_error(response)
        return ApiResult(
            ok=False,
            status_code=response.status_code,
            error_title=title,
            error_detail=detail,
            latency_ms=elapsed,
        )

    # --- Authentification & Administration RBAC ---
    def login(self, email: str, password: str) -> ApiResult:
        return self._request("POST", "/api/v1/auth/login", json_body={"email": email, "password": password})

    def refresh_session(self, refresh_token: str) -> ApiResult:
        return self._request("POST", "/api/v1/auth/refresh", json_body={"refresh_token": refresh_token})

    def create_user(self, *, email: str, password: str, roles: list[str]) -> ApiResult:
        return self._request(
            "POST",
            "/api/v1/admin/users",
            json_body={"email": email, "password": password, "roles": roles},
        )

    def assign_role(self, *, user_id: int, role: str) -> ApiResult:
        return self._request(
            "POST",
            "/api/v1/admin/roles",
            json_body={"user_id": int(user_id), "role": role},
        )

    # --- Onglet 1 : Vue d'ensemble (endpoint temps reel) ---
    def get_dashboard_summary(self) -> ApiResult:
        return self._request("GET", "/api/v1/dashboard/summary")

    # --- Onglet 2 : Commandes (REST + pagination + recherche par reference) ---
    def list_orders(
        self,
        *,
        status: str | None = None,
        customer_id: int | None = None,
        limit: int = 20,
        offset: int = 0,
    ) -> ApiResult:
        params: dict[str, Any] = {"limit": limit, "offset": max(0, int(offset))}
        if status and status != "ALL":
            params["status"] = status
        if customer_id:
            params["customer_id"] = customer_id
        return self._request("GET", "/api/v1/orders", params=params)

    def get_order(self, order_id: int) -> ApiResult:
        """Recupere une commande precise par son numero de reference."""
        return self._request("GET", f"/api/v1/orders/{int(order_id)}")

    def create_order(
        self,
        *,
        customer_id: int,
        items: list[dict[str, int]],
        idempotency_key: str | None = None,
    ) -> ApiResult:
        key = idempotency_key or str(uuid4())
        return self._request(
            "POST",
            "/api/v1/orders",
            json_body={"customer_id": customer_id, "items": items},
            extra_headers={"Idempotency-Key": key},
        )

    # --- Onglet 3 : Catalogue (GraphQL) ---
    def query_catalog(self, query: str, variables: dict[str, Any] | None = None) -> ApiResult:
        res = self._request("POST", "/api/graphql", json_body={"query": query, "variables": variables or {}})
        if res.ok and isinstance(res.data, dict) and res.data.get("errors"):
            first_err = res.data["errors"][0]
            extensions = first_err.get("extensions") if isinstance(first_err, dict) else {}
            ext_code = str((extensions or {}).get("code", "")).upper()
            mapped_status = 401 if ext_code == "UNAUTHENTICATED" else (403 if ext_code == "FORBIDDEN" else 400)
            return ApiResult(
                ok=False,
                status_code=mapped_status,
                error_title="Erreur GraphQL",
                error_detail=str(first_err.get("message", "Erreur inconnue")),
                latency_ms=res.latency_ms,
            )
        return res

    # --- Onglet 4 : Logistique ---
    def get_warehouses(self) -> ApiResult:
        return self._request("GET", "/api/v1/warehouses")

    def get_warehouses_fill_rate(self) -> ApiResult:
        return self._request("GET", "/api/v1/warehouses/fill-rate")

    def get_low_stock(self) -> ApiResult:
        return self._request("GET", "/api/v1/stock/low-stock")

    def get_product_stock(self, product_id: int) -> ApiResult:
        return self._request("GET", f"/api/v1/stock/{int(product_id)}")

    def create_stock(
        self,
        *,
        product_id: int,
        warehouse_id: int,
        quantity: int,
        low_stock_threshold: int = 5,
    ) -> ApiResult:
        """Initialise le stock d'un produit dans un entrepot (POST, 201 ou 409 si deja present)."""
        return self._request(
            "POST",
            "/api/v1/stock",
            json_body={
                "product_id": int(product_id),
                "warehouse_id": int(warehouse_id),
                "quantity": int(quantity),
                "low_stock_threshold": int(low_stock_threshold),
            },
        )

    def update_stock(
        self,
        *,
        product_id: int,
        warehouse_id: int,
        quantity: int,
        low_stock_threshold: int | None = None,
    ) -> ApiResult:
        """Fixe la quantite physique (valeur absolue) d'un produit dans un entrepot (PUT, 404 si absent)."""
        body: dict[str, Any] = {"warehouse_id": int(warehouse_id), "quantity": int(quantity)}
        if low_stock_threshold is not None:
            body["low_stock_threshold"] = int(low_stock_threshold)
        return self._request("PUT", f"/api/v1/inventory/{int(product_id)}", json_body=body)

    # --- Onglet 5 : Observabilite ---
    def probe_health(self, path: str = "/health") -> ApiResult:
        return self._request("GET", path)
