"""Securite partagee LivingDesign : hachage bcrypt, JWT (15 min) et controle RBAC require_role."""

import hmac
import logging
import os
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import bcrypt
import jwt

logger = logging.getLogger(__name__)

JWT_ALGORITHM = "HS256"
DEFAULT_ACCESS_TOKEN_MINUTES = 15
DEFAULT_REFRESH_TOKEN_DAYS = 7


@dataclass(frozen=True)
class AuthPrincipal:
    """Identite authentifiee extraite du jeton JWT ou de la cle API de service."""

    sub: str
    roles: tuple[str, ...]
    customer_id: int | None = None


class AuthError(Exception):
    """Erreur d'authentification (401) ou d'autorisation RBAC (403)."""

    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def hash_password(plain_password: str) -> str:
    """Hache un mot de passe en clair avec bcrypt (sel aleatoire genere automatiquement)."""
    hashed = bcrypt.hashpw(plain_password.encode("utf-8"), bcrypt.gensalt())
    return hashed.decode("utf-8")


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Verifie un mot de passe en clair contre son empreinte bcrypt en temps constant."""
    return bcrypt.checkpw(plain_password.encode("utf-8"), password_hash.encode("utf-8"))


def create_access_token(
    *,
    subject: str,
    roles: list[str],
    secret: str,
    expires_minutes: int = DEFAULT_ACCESS_TOKEN_MINUTES,
    customer_id: int | None = None,
) -> str:
    """Emet un jeton JWT signe (HS256) contenant uniquement sub, roles, type, exp et customer_id optionnel."""
    now = datetime.now(UTC)
    payload: dict[str, Any] = {
        "sub": subject,
        "roles": list(roles),
        "type": "access",
        "iat": now,
        "exp": now + timedelta(minutes=expires_minutes),
    }
    if customer_id is not None:
        payload["customer_id"] = int(customer_id)
    return jwt.encode(payload, secret, algorithm=JWT_ALGORITHM)


def create_refresh_token(
    *,
    subject: str,
    roles: list[str],
    secret: str,
    expires_days: int = DEFAULT_REFRESH_TOKEN_DAYS,
    customer_id: int | None = None,
) -> str:
    """Emet un jeton de renouvellement JWT signe."""
    now = datetime.now(UTC)
    payload: dict[str, Any] = {
        "sub": subject,
        "roles": list(roles),
        "type": "refresh",
        "iat": now,
        "exp": now + timedelta(days=expires_days),
    }
    if customer_id is not None:
        payload["customer_id"] = int(customer_id)
    return jwt.encode(payload, secret, algorithm=JWT_ALGORITHM)


def decode_token(token: str, *, secret: str, expected_type: str = "access") -> AuthPrincipal:
    """Valide la signature, l'expiration et le type d'un jeton JWT."""
    # Intercepte les jetons expires ou falsifies pour renvoyer systematiquement un HTTP 401.
    try:
        payload = jwt.decode(token, secret, algorithms=[JWT_ALGORITHM])
    except jwt.ExpiredSignatureError as exc:
        raise AuthError(401, "Jeton JWT expire.") from exc
    except jwt.InvalidTokenError as exc:
        raise AuthError(401, "Jeton JWT invalide.") from exc

    if payload.get("type") != expected_type:
        raise AuthError(401, f"Type de jeton invalide (attendu : {expected_type}).")

    sub = payload.get("sub")
    roles = payload.get("roles")
    if not isinstance(sub, str) or not isinstance(roles, list):
        raise AuthError(401, "Charge utile JWT incomplete.")

    raw_customer_id = payload.get("customer_id")
    customer_id: int | None = None
    if raw_customer_id is not None:
        if isinstance(raw_customer_id, bool) or not isinstance(raw_customer_id, int) or raw_customer_id < 1:
            raise AuthError(401, "Identifiant client JWT invalide.")
        customer_id = raw_customer_id

    return AuthPrincipal(sub=sub, roles=tuple(str(r) for r in roles), customer_id=customer_id)


def authenticate_request(
    *,
    authorization: str | None,
    api_key: str | None,
    jwt_secret: str,
    service_api_key: str | None = None,
    action: str = "",
) -> AuthPrincipal:
    """Authentifie un appel HTTP via Bearer JWT ou X-API-Key (compte technique service_account)."""
    if api_key and service_api_key and hmac.compare_digest(api_key, service_api_key):
        return AuthPrincipal(sub="service_account", roles=("service_account",))

    if not authorization or not authorization.startswith("Bearer "):
        reason = "invalid_api_key" if api_key else "missing_or_malformed_token"
        logger.warning(
            "AUTH_REFUSED status=401 user=anonymous action=%s reason=%s",
            action,
            reason,
        )
        raise AuthError(401, "En-tete Authorization Bearer manquant ou invalide.")

    token = authorization.removeprefix("Bearer ").strip()
    # Journalise tout echec de validation JWT avec la date, l'action et la raison pour l'audit.
    try:
        return decode_token(token, secret=jwt_secret, expected_type="access")
    except AuthError as exc:
        logger.warning(
            "AUTH_REFUSED status=401 user=unknown action=%s reason=%s",
            action,
            exc.detail,
        )
        raise


def authorize_roles(
    principal: AuthPrincipal,
    allowed_roles: tuple[str, ...],
    *,
    action: str = "",
) -> AuthPrincipal:
    """Verifie que l'utilisateur possede au moins un des roles autorises (moindre privilege)."""
    if not (set(principal.roles) & set(allowed_roles)):
        logger.warning(
            "AUTH_REFUSED status=403 user=%s roles=%s action=%s required=%s",
            principal.sub,
            list(principal.roles),
            action,
            list(allowed_roles),
        )
        raise AuthError(
            403,
            f"Droits insuffisants pour l'utilisateur '{principal.sub}'. Roles requis : {', '.join(allowed_roles)}.",
        )
    return principal


def require_role(
    *allowed_roles: str,
    jwt_secret_provider: Callable[[], str] | None = None,
    service_api_key_provider: Callable[[], str | None] | None = None,
) -> Callable[..., Any]:
    """Fabrique une dependance FastAPI reutilisable pour proteger n'importe quelle route par RBAC.

    Exemple d'utilisation dans un service FastAPI :
        @router.post("/v1/orders")
        def create_order(principal: AuthPrincipal = Depends(require_role("admin", "service_account"))):
            ...
    """
    from fastapi import Header, HTTPException, Request

    def _dependency(
        request: Request,
        authorization: str | None = Header(default=None, alias="Authorization"),
        x_api_key: str | None = Header(default=None, alias="X-API-Key"),
    ) -> AuthPrincipal:
        secret = jwt_secret_provider() if jwt_secret_provider else os.getenv("JWT_SECRET", "dev-jwt-secret-change-me")
        svc_key = (
            service_api_key_provider()
            if service_api_key_provider
            else os.getenv("SERVICE_API_KEY", "dev-service-account-key")
        )
        action = f"{request.method} {request.url.path}"
        # Traduit AuthError (401/403) en HTTPException FastAPI pour une integration transparente.
        try:
            principal = authenticate_request(
                authorization=authorization,
                api_key=x_api_key,
                jwt_secret=secret,
                service_api_key=svc_key,
                action=action,
            )
            return authorize_roles(principal, allowed_roles, action=action)
        except AuthError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc

    return _dependency
