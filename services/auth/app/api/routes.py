"""Routes HTTP REST du microservice Auth, conformes a contracts/openapi/auth.yaml."""

from typing import Annotated

from fastapi import APIRouter, Depends, Header, Response, status
from livingdesign_commons.security import AuthPrincipal, require_role

from ..core.config import get_auth_settings
from ..schemas.auth import (
    HealthResponse,
    LoginRequest,
    RefreshRequest,
    RoleAssignRequest,
    TokenResponse,
    UserCreateRequest,
    UserResponse,
)
from ..services.auth_service import AuthService
from .dependencies import get_auth_service

router = APIRouter()

require_admin = require_role(
    "admin",
    jwt_secret_provider=lambda: get_auth_settings().jwt_secret.get_secret_value(),
    service_api_key_provider=lambda: get_auth_settings().service_api_key.get_secret_value(),
)


@router.post("/v1/auth/login", response_model=TokenResponse, summary="Authentifier un utilisateur")
def login(
    payload: LoginRequest,
    service: Annotated[AuthService, Depends(get_auth_service)],
) -> TokenResponse:
    access, refresh, expires_in = service.login(email=payload.email, password=payload.password)
    return TokenResponse(access_token=access, refresh_token=refresh, expires_in=expires_in)


@router.post("/v1/auth/refresh", response_model=TokenResponse, summary="Renouveler un jeton JWT")
def refresh_token(
    payload: RefreshRequest,
    service: Annotated[AuthService, Depends(get_auth_service)],
) -> TokenResponse:
    access, refresh, expires_in = service.refresh(refresh_token=payload.refresh_token)
    return TokenResponse(access_token=access, refresh_token=refresh, expires_in=expires_in)


@router.get(
    "/v1/auth/verify",
    status_code=status.HTTP_200_OK,
    summary="Verifier un jeton JWT ou une cle API (sous-requete API Gateway)",
)
def verify_token(
    response: Response,
    service: Annotated[AuthService, Depends(get_auth_service)],
    authorization: Annotated[str | None, Header(alias="Authorization")] = None,
    x_api_key: Annotated[str | None, Header(alias="X-API-Key")] = None,
    x_original_method: Annotated[str | None, Header(alias="X-Original-Method")] = None,
    x_original_uri: Annotated[str | None, Header(alias="X-Original-URI")] = None,
) -> dict[str, object]:
    """Point de controle interne appele par NGINX auth_request pour valider les jetons a la Gateway."""
    action = f"{x_original_method or 'GATEWAY'} {x_original_uri or '/v1/auth/verify'}".strip()
    principal = service.verify_credentials(
        authorization=authorization,
        api_key=x_api_key,
        service_api_key=get_auth_settings().service_api_key.get_secret_value(),
        action=action,
    )
    response.headers["X-Auth-Sub"] = principal.sub
    response.headers["X-Auth-Roles"] = ",".join(principal.roles)
    if principal.customer_id is not None:
        response.headers["X-Auth-Customer-Id"] = str(principal.customer_id)
    return {
        "sub": principal.sub,
        "roles": list(principal.roles),
        "customer_id": principal.customer_id,
    }


@router.post(
    "/v1/admin/users",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Creer un utilisateur (admin uniquement)",
)
def create_user(
    payload: UserCreateRequest,
    service: Annotated[AuthService, Depends(get_auth_service)],
    _principal: Annotated[AuthPrincipal, Depends(require_admin)],
) -> UserResponse:
    user = service.create_user(
        email=payload.email,
        password=payload.password,
        roles=list(payload.roles),
        customer_id=payload.customer_id,
    )
    return UserResponse(
        id=user.id,
        email=user.email,
        is_active=user.is_active,
        roles=user.roles,
        customer_id=user.customer_id,
    )


@router.post(
    "/v1/admin/roles",
    response_model=UserResponse,
    summary="Attribuer un role a un utilisateur (admin uniquement)",
)
def assign_role(
    payload: RoleAssignRequest,
    service: Annotated[AuthService, Depends(get_auth_service)],
    _principal: Annotated[AuthPrincipal, Depends(require_admin)],
) -> UserResponse:
    user = service.assign_role(user_id=payload.user_id, role_name=payload.role)
    return UserResponse(
        id=user.id,
        email=user.email,
        is_active=user.is_active,
        roles=user.roles,
        customer_id=user.customer_id,
    )


@router.get("/health", response_model=HealthResponse, summary="Verification de disponibilite")
def health_check() -> HealthResponse:
    return HealthResponse(status="healthy")
