"""Couche applicative du microservice Auth (login bcrypt, refresh JWT, gestion RBAC)."""

import logging

from livingdesign_commons.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    verify_password,
)

from ..core.exceptions import AuthServiceError
from ..models.auth import UserRecord
from ..repositories.auth_repository import AuthRepositoryProtocol

logger = logging.getLogger(__name__)


class AuthService:
    """Orchestre l'authentification JWT et l'administration des comptes RBAC."""

    def __init__(
        self,
        *,
        repository: AuthRepositoryProtocol,
        jwt_secret: str,
        access_token_minutes: int = 15,
    ) -> None:
        self._repository = repository
        self._jwt_secret = jwt_secret
        self._access_token_minutes = access_token_minutes

    def login(self, *, email: str, password: str) -> tuple[str, str, int]:
        """Verifie les identifiants (bcrypt) et retourne (access_token, refresh_token, expires_in)."""
        user = self._repository.get_user_by_email(email)
        if user is None or not user.is_active or not verify_password(password, user.password_hash):
            logger.warning("LOGIN_FAILED email=%s", email)
            raise AuthServiceError(
                401,
                "https://livingdesign.internal/errors/invalid-credentials",
                "Identifiants invalides",
                "Email ou mot de passe incorrect, ou compte desactive.",
            )

        access = create_access_token(
            subject=str(user.id),
            roles=user.roles,
            secret=self._jwt_secret,
            expires_minutes=self._access_token_minutes,
        )
        refresh = create_refresh_token(
            subject=str(user.id),
            roles=user.roles,
            secret=self._jwt_secret,
        )
        logger.info("LOGIN_SUCCESS user_id=%s roles=%s", user.id, user.roles)
        return access, refresh, self._access_token_minutes * 60

    def refresh(self, *, refresh_token: str) -> tuple[str, str, int]:
        """Valide un refresh_token et emet une nouvelle paire de jetons JWT."""
        principal = decode_token(refresh_token, secret=self._jwt_secret, expected_type="refresh")
        user = self._repository.get_user_by_id(int(principal.sub))
        if user is None or not user.is_active:
            raise AuthServiceError(
                401,
                "https://livingdesign.internal/errors/invalid-refresh-token",
                "Jeton de renouvellement invalide",
                "Compte introuvable ou desactive.",
            )

        access = create_access_token(
            subject=str(user.id),
            roles=user.roles,
            secret=self._jwt_secret,
            expires_minutes=self._access_token_minutes,
        )
        new_refresh = create_refresh_token(
            subject=str(user.id),
            roles=user.roles,
            secret=self._jwt_secret,
        )
        return access, new_refresh, self._access_token_minutes * 60

    def create_user(self, *, email: str, password: str, roles: list[str]) -> UserRecord:
        """Cree un utilisateur avec mot de passe hache bcrypt et roles RBAC."""
        password_hash = hash_password(password)
        user = self._repository.create_user(email=email, password_hash=password_hash, roles=roles)
        logger.info("USER_CREATED user_id=%s roles=%s", user.id, user.roles)
        return user

    def assign_role(self, *, user_id: int, role_name: str) -> UserRecord:
        """Attribue un role RBAC supplementaire a un utilisateur."""
        user = self._repository.assign_role(user_id=user_id, role_name=role_name)
        logger.info("ROLE_ASSIGNED user_id=%s role=%s", user_id, role_name)
        return user
