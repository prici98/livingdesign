"""Gestionnaires d'erreurs HTTP RFC 9457 (application/problem+json) pour Dashboard."""

import logging

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse

logger = logging.getLogger(__name__)

PROBLEM_JSON_MEDIA_TYPE = "application/problem+json"


def register_exception_handlers(app: FastAPI) -> None:
    """Normalise les erreurs HTTP (401/403) et inattendues au format RFC 9457."""

    # Gere les refus d'authentification (401) et d'autorisation RBAC (403) en ProblemDetails.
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

    # Gere toute erreur serveur imprévue sans exposer de trace technique au client.
    @app.exception_handler(Exception)
    async def unexpected_error_handler(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unexpected error on %s", request.url.path)
        return JSONResponse(
            status_code=500,
            media_type=PROBLEM_JSON_MEDIA_TYPE,
            content={
                "type": "https://livingdesign.internal/errors/internal-server-error",
                "title": "Erreur interne du service dashboard",
                "status": 500,
                "detail": "Une erreur interne est survenue lors du chargement des indicateurs.",
                "instance": str(request.url.path),
            },
        )
