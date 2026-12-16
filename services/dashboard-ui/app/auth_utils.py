"""Utilitaires purs d'inspection JWT (affichage UI uniquement) et de synthese RBAC."""

import base64
import json
import time
from dataclasses import dataclass
from typing import Any

ROLE_DISPLAY_NAMES: dict[str, str] = {
    "admin": "Administrateur",
    "catalog_manager": "Gestionnaire catalogue",
    "logistics": "Logistique",
    "analyst": "Analyste",
    "service_account": "Compte technique",
    "customer": "Client",
}

ROLE_DESCRIPTIONS: dict[str, str] = {
    "admin": "Acces complet (commandes, catalogue, logistique, supervision)",
    "catalog_manager": "Gestion du catalogue produits, tarifs et consultation des stocks",
    "logistics": "Suivi des commandes, gestion des entrepots et alertes de stock",
    "analyst": "Consultation des indicateurs, commandes, catalogue et stocks",
    "service_account": "Acces automatise interne",
    "customer": "Compte client boutique",
}


def format_role_label(role: str) -> str:
    """Retourne un libelle francais clair pour un code role interne."""
    return ROLE_DISPLAY_NAMES.get(role.lower(), role)


@dataclass(frozen=True)
class SessionInfo:
    """Resume lisible de la session JWT active pour la barre laterale et l'en-tete."""

    subject: str
    roles: tuple[str, ...]
    expires_at: int | None
    remaining_seconds: int | None
    is_expired: bool


def decode_jwt_claims_unverified(token: str) -> dict[str, Any]:
    """Lit les claims (sub, roles, exp) pour l'affichage UI sans valider la signature."""
    # Gere un jeton malforme sans lever d'exception dans l'interface utilisateur.
    try:
        parts = token.split(".")
        if len(parts) != 3:
            return {}
        padded = parts[1] + "=" * (-len(parts[1]) % 4)
        decoded = json.loads(base64.urlsafe_b64decode(padded).decode("utf-8"))
        return decoded if isinstance(decoded, dict) else {}
    except Exception:
        return {}


def inspect_session(token: str | None, *, now_ts: int | None = None) -> SessionInfo | None:
    """Retourne les informations de session et la duree de validite restante du JWT."""
    if not token:
        return None
    claims = decode_jwt_claims_unverified(token)
    raw_roles = claims.get("roles", [])
    roles = tuple(str(role).lower() for role in raw_roles) if isinstance(raw_roles, list) else ()
    raw_exp = claims.get("exp")
    expires_at: int | None = None
    remaining: int | None = None
    is_expired = False

    if isinstance(raw_exp, (int, float)):
        expires_at = int(raw_exp)
        current = int(time.time()) if now_ts is None else now_ts
        remaining = expires_at - current
        is_expired = remaining <= 0

    return SessionInfo(
        subject=str(claims.get("sub", "?")),
        roles=roles,
        expires_at=expires_at,
        remaining_seconds=remaining,
        is_expired=is_expired,
    )


def format_remaining_ttl(remaining_seconds: int | None) -> str:
    """Formate la duree restante d'un jeton JWT en texte clair."""
    if remaining_seconds is None:
        return "Validite non renseignee"
    if remaining_seconds <= 0:
        return "Session expiree"
    minutes, seconds = divmod(remaining_seconds, 60)
    if minutes >= 60:
        hours, rem_min = divmod(minutes, 60)
        return f"Expire dans {hours} h {rem_min:02d} min"
    if minutes > 0:
        return f"Expire dans {minutes} min {seconds:02d} s"
    return f"Expire dans {seconds} s"


@dataclass(frozen=True)
class OverviewPermissions:
    """Droits d'affichage par bloc sur l'onglet Vue d'ensemble, alignes sur la matrice RBAC."""

    show_finance: bool
    show_orders_activity: bool
    show_warehouses: bool
    show_catalog_views: bool
    show_low_stock: bool
    show_order_alerts: bool


_TAB_ALLOWED_ROLES: dict[str, frozenset[str]] = {
    "1. Vue d'ensemble": frozenset({"admin", "analyst", "logistics", "catalog_manager"}),
    "2. Commandes": frozenset({"admin", "analyst", "logistics"}),
    "3. Catalogue": frozenset({"admin", "analyst", "logistics", "catalog_manager"}),
    "4. Logistique": frozenset({"admin", "analyst", "logistics"}),
    "5. Observabilite": frozenset({"admin"}),
    "6. Assistant IA": frozenset({"admin", "analyst", "logistics", "catalog_manager"}),
}


def get_overview_permissions(roles: tuple[str, ...]) -> OverviewPermissions:
    """Determine quels KPIs et graphiques de la Vue d'ensemble sont autorises pour ces roles."""
    normalized = {r.lower() for r in roles}
    show_finance = bool(normalized & {"admin", "analyst"})
    show_orders = bool(normalized & {"admin", "analyst", "logistics"})
    show_warehouses = bool(normalized & {"admin", "analyst", "logistics"})
    show_catalog = bool(normalized & {"admin", "analyst", "logistics", "catalog_manager"})
    show_low_stock = bool(normalized & {"admin", "analyst", "logistics", "catalog_manager"})
    return OverviewPermissions(
        show_finance=show_finance,
        show_orders_activity=show_orders,
        show_warehouses=show_warehouses,
        show_catalog_views=show_catalog,
        show_low_stock=show_low_stock,
        show_order_alerts=show_orders,
    )


def visible_nav_tabs(roles: tuple[str, ...], all_tabs: tuple[str, ...]) -> tuple[str, ...]:
    """Filtre les onglets de navigation selon les droits du profil connecte."""
    normalized = {r.lower() for r in roles}
    allowed = tuple(
        tab for tab in all_tabs if normalized & _TAB_ALLOWED_ROLES.get(tab, frozenset({"admin"}))
    )
    return allowed or all_tabs[:1]


def has_any_role(session: SessionInfo | None, allowed_roles: set[str]) -> bool:
    """Indique si la session possede au moins un des roles attendus."""
    if session is None:
        return False
    return any(role in allowed_roles for role in session.roles)
