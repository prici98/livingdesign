"""Exceptions metier et gestionnaires d'erreurs HTTP conformes a la RFC 9457 (Problem Details)."""

import logging

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

logger = logging.getLogger(__name__)

PROBLEM_JSON_MEDIA_TYPE = "application/problem+json"


class PaymentError(Exception):
    """Classe de base pour les erreurs applicatives du service de paiement."""

    def __init__(self, status_code: int, error_type: str, title: str, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.error_type = error_type
        self.title = title
        self.detail = detail


class PaymentNotFoundError(PaymentError):
    """Levee lorsqu'aucun paiement ne correspond a l'identifiant demande."""

    def __init__(self, payment_id: int) -> None:
        super().__init__(
            status_code=404,
            error_type="https://livingdesign.internal/errors/payment-not-found",
            title="Paiement introuvable",
            detail=f"Aucun paiement trouve avec l'identifiant {payment_id}.",
        )


class OrderPaymentsNotFoundError(PaymentError):
    """Levee lorsqu'aucun paiement n'est associe a la commande demandee."""

    def __init__(self, order_id: int) -> None:
        super().__init__(
            status_code=404,
            error_type="https://livingdesign.internal/errors/order-payments-not-found",
            title="Aucun paiement pour cette commande",
            detail=f"Aucun paiement trouve pour la commande {order_id}.",
        )


class IdempotencyConflictError(PaymentError):
    """Levee lorsque la cle d'idempotence du header differe de celle du corps de requete."""

    def __init__(self, detail: str) -> None:
        super().__init__(
            status_code=400,
            error_type="https://livingdesign.internal/errors/idempotency-key-mismatch",
            title="Conflit de cle d'idempotence",
            detail=detail,
        )


def register_exception_handlers(app: FastAPI) -> None:
    """Enregistre les gestionnaires d'erreurs globaux au format application/problem+json."""

    # Gere les exceptions applicatives connues (404, 400) en les traduisant au format RFC 9457.
    @app.exception_handler(PaymentError)
    async def payment_error_handler(request: Request, exc: PaymentError) -> JSONResponse:
        logger.warning("PaymentError (%s) on %s: %s", exc.status_code, request.url.path, exc.detail)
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

    # Gere les erreurs de validation Pydantic/FastAPI (entrees malformees, header UUID manquant).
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

    # Gere toute erreur serveur inattendue (ex. coupure base de donnees) sans exposer de stacktrace.
    @app.exception_handler(Exception)
    async def unexpected_error_handler(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unexpected error on %s", request.url.path)
        return JSONResponse(
            status_code=500,
            media_type=PROBLEM_JSON_MEDIA_TYPE,
            content={
                "type": "https://livingdesign.internal/errors/internal-server-error",
                "title": "Erreur interne du service de paiement",
                "status": 500,
                "detail": "Une erreur interne est survenue lors du traitement de la requete.",
                "instance": str(request.url.path),
            },
        )
