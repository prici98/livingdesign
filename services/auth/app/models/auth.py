"""Entites du domaine Auth (schema PostgreSQL auth)."""

from dataclasses import dataclass


@dataclass(frozen=True)
class UserRecord:
    """Utilisateur authentifiable avec son mot de passe hache bcrypt et ses roles RBAC."""

    id: int
    email: str
    password_hash: str
    is_active: bool
    roles: list[str]
    customer_id: int | None = None
