"""Routes HTTP REST du microservice Auth, conformes a contracts/openapi/auth.yaml."""

from typing import Annotated

from fastapi import APIRouter, Depends, status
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
    user = service.create_user(email=payload.email, password=payload.password, roles=list(payload.roles))
    return UserResponse(id=user.id, email=user.email, is_active=user.is_active, roles=user.roles)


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
    return UserResponse(id=user.id, email=user.email, is_active=user.is_active, roles=user.roles)


@router.get("/health", response_model=HealthResponse, summary="Verification de disponibilite")
def health_check() -> HealthResponse:
    return HealthResponse(status="healthy")
