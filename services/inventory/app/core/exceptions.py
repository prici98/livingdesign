"""Exceptions metier et gestionnaires d'erreurs HTTP conformes a la RFC 9457 (Problem Details)."""

import logging
from uuid import UUID

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

logger = logging.getLogger(__name__)

PROBLEM_JSON_MEDIA_TYPE = "application/problem+json"


class InventoryError(Exception):
    """Classe de base pour les erreurs applicatives du service de stock."""

    def __init__(self, status_code: int, error_type: str, title: str, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.error_type = error_type
        self.title = title
        self.detail = detail


class ProductStockNotFoundError(InventoryError):
    """Levee lorsqu'aucune ligne de stock n'existe pour le produit (ou couple produit/entrepot)."""

    def __init__(self, product_id: int, warehouse_id: int | None = None) -> None:
        if warehouse_id is not None:
            detail = f"Aucun stock trouve pour le produit {product_id} dans l'entrepot {warehouse_id}."
        else:
            detail = f"Aucun stock trouve pour le produit {product_id}."
        super().__init__(
            status_code=404,
            error_type="https://livingdesign.internal/errors/stock-not-found",
            title="Stock produit introuvable",
            detail=detail,
        )


class ReservationNotFoundError(InventoryError):
    """Levee lorsqu'aucune reservation ne correspond a l'UUID demande."""

    def __init__(self, reservation_id: UUID) -> None:
        super().__init__(
            status_code=404,
            error_type="https://livingdesign.internal/errors/reservation-not-found",
            title="Reservation introuvable",
            detail=f"Aucune reservation trouvee avec l'identifiant {reservation_id}.",
        )


class InsufficientStockError(InventoryError):
    """Levee lorsque la quantite disponible (quantity - reserved) ne suffit pas."""

    def __init__(self, product_id: int, warehouse_id: int, requested: int, available: int) -> None:
        super().__init__(
            status_code=409,
            error_type="https://livingdesign.internal/errors/insufficient-stock",
            title="Stock insuffisant",
            detail=(
                f"Stock disponible insuffisant pour le produit {product_id} "
                f"(entrepot {warehouse_id}) : demande={requested}, disponible={available}."
            ),
        )


class InvalidReservationTransitionError(InventoryError):
    """Levee lorsqu'une transition d'etat Saga est interdite (ex. COMMITTED -> RELEASED)."""

    def __init__(self, reservation_id: UUID, current_status: str, target_status: str) -> None:
        super().__init__(
            status_code=409,
            error_type="https://livingdesign.internal/errors/invalid-reservation-transition",
            title="Transition de reservation impossible",
            detail=(
                f"La reservation {reservation_id} est a l'etat {current_status} "
                f"et ne peut pas passer a l'etat {target_status}."
            ),
        )


class WarehouseNotFoundError(InventoryError):
    """Levee lorsqu'un entrepot demande n'existe pas."""

    def __init__(self, warehouse_id: int) -> None:
        super().__init__(
            status_code=404,
            error_type="https://livingdesign.internal/errors/warehouse-not-found",
            title="Entrepot introuvable",
            detail=f"Aucun entrepot trouve avec l'identifiant {warehouse_id}.",
        )


class StockAlreadyExistsError(InventoryError):
    """Levee lors d'une creation en doublon d'une ligne de stock produit/entrepot."""

    def __init__(self, product_id: int, warehouse_id: int) -> None:
        super().__init__(
            status_code=409,
            error_type="https://livingdesign.internal/errors/stock-already-exists",
            title="Stock deja initialise",
            detail=(
                f"Une entree de stock existe deja pour le produit {product_id} "
                f"dans l'entrepot {warehouse_id}."
            ),
        )


class InvalidStockQuantityError(InventoryError):
    """Levee lorsque la nouvelle quantite physique est inferieure au stock deja reserve."""

    def __init__(self, product_id: int, warehouse_id: int, quantity: int, reserved: int) -> None:
        super().__init__(
            status_code=409,
            error_type="https://livingdesign.internal/errors/invalid-stock-quantity",
            title="Quantite de stock incoherente",
            detail=(
                f"Impossible de fixer la quantite du produit {product_id} (entrepot {warehouse_id}) "
                f"a {quantity} : {reserved} unite(s) sont deja reservees."
            ),
        )


def register_exception_handlers(app: FastAPI) -> None:
    """Enregistre les gestionnaires d'erreurs globaux au format application/problem+json."""

    # Gere les exceptions applicatives Inventory (404 stock/reservation, 409 stock insuffisant ou etat Saga).
    @app.exception_handler(InventoryError)
    async def inventory_error_handler(request: Request, exc: InventoryError) -> JSONResponse:
        logger.warning("InventoryError (%s) on %s: %s", exc.status_code, request.url.path, exc.detail)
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

    # Gere les erreurs de validation Pydantic/FastAPI (entrees malformees, UUID invalide, quantite <= 0).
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

    # Gere toute erreur serveur inattendue (ex. coupure base de donnees) sans fuiter d'informations internes.
    @app.exception_handler(Exception)
    async def unexpected_error_handler(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unexpected error on %s", request.url.path)
        return JSONResponse(
            status_code=500,
            media_type=PROBLEM_JSON_MEDIA_TYPE,
            content={
                "type": "https://livingdesign.internal/errors/internal-server-error",
                "title": "Erreur interne du service de stock",
                "status": 500,
                "detail": "Une erreur interne est survenue lors du traitement de la requete.",
                "instance": str(request.url.path),
            },
        )
