"""Exceptions metier et gestionnaires d'erreurs HTTP RFC 9457 pour Orders."""

import logging

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

logger = logging.getLogger(__name__)

PROBLEM_JSON_MEDIA_TYPE = "application/problem+json"


class OrderError(Exception):
    """Classe de base pour les erreurs applicatives du service de commandes."""

    def __init__(self, status_code: int, error_type: str, title: str, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.error_type = error_type
        self.title = title
        self.detail = detail


class OrderNotFoundError(OrderError):
    """Levee lorsqu'aucune commande ne correspond a l'identifiant demande."""

    def __init__(self, order_id: int) -> None:
        super().__init__(
            status_code=404,
            error_type="https://livingdesign.internal/errors/order-not-found",
            title="Commande introuvable",
            detail=f"Aucune commande trouvee avec l'identifiant {order_id}.",
        )


class ProductNotFoundError(OrderError):
    """Levee lorsqu'un produit commande n'existe pas ou est inactif dans le catalogue."""

    def __init__(self, product_id: int) -> None:
        super().__init__(
            status_code=404,
            error_type="https://livingdesign.internal/errors/product-not-found",
            title="Produit introuvable dans le catalogue",
            detail=f"Le produit {product_id} est introuvable ou inactif dans catalog-service.",
        )


class InsufficientStockError(OrderError):
    """Levee lorsque inventory-service refuse la reservation par manque de stock."""

    def __init__(self, product_id: int, warehouse_id: int) -> None:
        super().__init__(
            status_code=409,
            error_type="https://livingdesign.internal/errors/insufficient-stock",
            title="Stock insuffisant",
            detail=f"Stock insuffisant pour le produit {product_id} dans l'entrepot {warehouse_id}.",
        )


class DownstreamUnavailableError(OrderError):
    """Levee lorsqu'un service aval ne repond pas apres retries ou saturation bulkhead."""

    def __init__(self, service_name: str, reason: str) -> None:
        super().__init__(
            status_code=503,
            error_type="https://livingdesign.internal/errors/service-unavailable",
            title="Service aval indisponible",
            detail=f"Impossible de joindre {service_name} : {reason}",
        )


class CircuitBreakerOpenError(OrderError):
    """Levee immediatement (fail-fast) lorsque le circuit breaker d'un service est ouvert."""

    def __init__(self, service_name: str) -> None:
        super().__init__(
            status_code=503,
            error_type="https://livingdesign.internal/errors/circuit-breaker-open",
            title="Circuit breaker ouvert",
            detail=f"Le circuit breaker vers {service_name} est ouvert suite a des pannes repetees.",
        )


def register_exception_handlers(app: FastAPI) -> None:
    """Enregistre les gestionnaires d'erreurs globaux au format application/problem+json."""

    # Gere les exceptions metier et resilience Orders (404, 409, 503) au format RFC 9457.
    @app.exception_handler(OrderError)
    async def order_error_handler(request: Request, exc: OrderError) -> JSONResponse:
        logger.warning("OrderError (%s) on %s: %s", exc.status_code, request.url.path, exc.detail)
        return JSONResponse(
            status_code=exc.status_code,
            media_type=PROBLEM_JSON_MEDIA_TYPE,
            content={
                "type": exc.error_type,
                "title": exc.title,
                "status": exc.status_code,
                "detail": exc.detail,
                "instance": str(request.url.path),
            },
        )

    # Gere les HTTPException (ex. 401/403 leves par require_role) au format RFC 9457.
    @app.exception_handler(HTTPException)
    async def http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            media_type=PROBLEM_JSON_MEDIA_TYPE,
            content={
                "type": f"https://livingdesign.internal/errors/http-{exc.status_code}",
                "title": "Erreur de securite ou de requete",
                "status": exc.status_code,
                "detail": str(exc.detail),
                "instance": str(request.url.path),
            },
        )

    # Gere les erreurs de validation Pydantic/FastAPI (entrees invalides, header UUID manquant).
    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
        logger.warning("ValidationError on %s: %s", request.url.path, exc.errors())
        return JSONResponse(
            status_code=422,
            media_type=PROBLEM_JSON_MEDIA_TYPE,
            content={
                "type": "https://livingdesign.internal/errors/validation-error",
                "title": "Erreur de validation des donnees",
                "status": 422,
                "detail": str(exc.errors()),
                "instance": str(request.url.path),
            },
        )

    # Gere toute erreur serveur inattendue sans exposer la stacktrace au client.
    @app.exception_handler(Exception)
    async def unexpected_error_handler(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unexpected error on %s", request.url.path)
        return JSONResponse(
            status_code=500,
            media_type=PROBLEM_JSON_MEDIA_TYPE,
            content={
                "type": "https://livingdesign.internal/errors/internal-server-error",
                "title": "Erreur interne du service de commandes",
                "status": 500,
                "detail": "Une erreur interne est survenue lors du traitement de la commande.",
                "instance": str(request.url.path),
            },
        )
