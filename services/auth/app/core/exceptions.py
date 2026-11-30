"""Exceptions metier et gestionnaires RFC 9457 pour le microservice Auth."""

import logging

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from livingdesign_commons.security import AuthError

logger = logging.getLogger(__name__)

PROBLEM_JSON_MEDIA_TYPE = "application/problem+json"


class AuthServiceError(Exception):
    """Erreur applicative du service d'authentification et d'administration RBAC."""

    def __init__(self, status_code: int, error_type: str, title: str, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.error_type = error_type
        self.title = title
        self.detail = detail


def register_exception_handlers(app: FastAPI) -> None:
    """Enregistre les gestionnaires d'erreurs au format RFC 9457 (application/problem+json)."""

    # Gere les erreurs metier auth (401 identifiants invalides, 404 utilisateur/role, 409 doublon).
    @app.exception_handler(AuthServiceError)
    async def auth_service_error_handler(request: Request, exc: AuthServiceError) -> JSONResponse:
        logger.warning("AuthServiceError (%s) on %s: %s", exc.status_code, request.url.path, exc.detail)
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

    # Gere les refus d'authentification (401) et d'autorisation RBAC (403) issus de livingdesign_commons.
    @app.exception_handler(AuthError)
    async def auth_error_handler(request: Request, exc: AuthError) -> JSONResponse:
        title = "Authentification requise" if exc.status_code == 401 else "Acces interdit (RBAC)"
        return JSONResponse(
            status_code=exc.status_code,
            media_type=PROBLEM_JSON_MEDIA_TYPE,
            content={
                "type": f"https://livingdesign.internal/errors/http-{exc.status_code}",
                "title": title,
                "status": exc.status_code,
                "detail": exc.detail,
                "instance": str(request.url.path),
            },
        )

    # Gere les HTTPException (ex. 401/403 leves par la dependance require_role).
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

    # Gere les erreurs de validation Pydantic/FastAPI.
    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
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
