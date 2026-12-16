"""Controle d'authentification JWT / X-API-Key et d'autorisation RBAC pour GraphQL Catalog."""

from graphql import GraphQLError
from livingdesign_commons.security import (
    AuthError,
    AuthPrincipal,
    authenticate_request,
    authorize_roles,
)
from strawberry.types import Info

CATALOG_READERS: tuple[str, ...] = (
    "admin",
    "catalog_manager",
    "analyst",
    "logistics",
    "service_account",
    "customer",
)

CATALOG_WRITERS: tuple[str, ...] = (
    "admin",
    "catalog_manager",
)


def allow_public_or_graphql_roles(
    info: Info,
    allowed_roles: tuple[str, ...],
    *,
    action: str,
) -> AuthPrincipal | None:
    """Autorise la lecture publique anonyme du catalogue, mais valide tout jeton/cle fourni."""
    request = info.context.get("request")
    authorization = request.headers.get("Authorization") if request is not None else None
    api_key = request.headers.get("X-API-Key") if request is not None else None
    if not authorization and not api_key:
        return None
    return require_graphql_roles(info, allowed_roles, action=action)


def require_graphql_roles(
    info: Info,
    allowed_roles: tuple[str, ...],
    *,
    action: str,
) -> AuthPrincipal:
    """Verifie le jeton Bearer JWT ou X-API-Key puis les roles RBAC sur chaque resolveur GraphQL."""
    request = info.context.get("request")
    authorization = request.headers.get("Authorization") if request is not None else None
    api_key = request.headers.get("X-API-Key") if request is not None else None
    jwt_secret = str(info.context.get("jwt_secret", "dev-jwt-secret-change-me"))
    service_api_key = info.context.get("service_api_key")

    # Traduit AuthError (401/403) en erreur GraphQL normalisee (UNAUTHENTICATED / FORBIDDEN).
    try:
        principal = authenticate_request(
            authorization=authorization,
            api_key=api_key,
            jwt_secret=jwt_secret,
            service_api_key=service_api_key,
            action=f"GRAPHQL {action}",
        )
        return authorize_roles(principal, allowed_roles, action=f"GRAPHQL {action}")
    except AuthError as exc:
        code = "UNAUTHENTICATED" if exc.status_code == 401 else "FORBIDDEN"
        raise GraphQLError(
            exc.detail,
            extensions={"code": code, "status": exc.status_code},
        ) from exc
