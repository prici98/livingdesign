"""Traduction des erreurs HTTP/RFC 9457 en messages clairs pour l'utilisateur final."""

from dataclasses import dataclass
from typing import Literal

from .api_client import ApiResult

BannerLevel = Literal["info", "warning", "error"]


@dataclass(frozen=True)
class UserErrorMessage:
    """Message convivial affiche a l'ecran, avec detail technique optionnel pour le diagnostic."""

    level: BannerLevel
    title: str
    message: str
    technical_detail: str


def format_user_error(result: ApiResult, *, context: str = "cette section") -> UserErrorMessage:
    """Convertit un ApiResult en erreur lisible et actionnable par l'utilisateur."""
    code = result.status_code
    raw_title = result.error_title or f"HTTP {code}"
    raw_detail = result.error_detail or "Aucun detail supplementaire."
    technical = f"HTTP {code} — {raw_title} : {raw_detail}" if code else f"{raw_title} : {raw_detail}"

    if code == 401:
        return UserErrorMessage(
            level="info",
            title="Connexion requise",
            message=(
                f"Connectez-vous dans le panneau lateral pour acceder a {context}. "
                "Si vous etiez deja connecte, votre jeton JWT (15 min) a peut-etre expire."
            ),
            technical_detail=technical,
        )
    if code == 403:
        return UserErrorMessage(
            level="warning",
            title="Acces restreint (RBAC)",
            message=f"Votre profil actuel ne dispose pas des droits necessaires pour {context}.",
            technical_detail=technical,
        )
    if code == 404:
        return UserErrorMessage(
            level="warning",
            title="Element introuvable",
            message="La donnee demandee n'existe pas ou n'est plus disponible.",
            technical_detail=technical,
        )
    if code == 409:
        return UserErrorMessage(
            level="warning",
            title="Conflit metier",
            message=raw_detail,
            technical_detail=technical,
        )
    if code == 429:
        return UserErrorMessage(
            level="warning",
            title="Trop de requetes",
            message=(
                "La limite de debit de la passerelle API a ete atteinte. "
                "Patientez quelques secondes avant de reessayer."
            ),
            technical_detail=technical,
        )
    if code in (0, 502, 503, 504):
        return UserErrorMessage(
            level="error",
            title="Service temporairement indisponible",
            message="Le service ne repond pas pour le moment. Verifiez l'onglet Observabilite ou reessayez.",
            technical_detail=technical,
        )
    return UserErrorMessage(
        level="error",
        title="Impossible de charger les donnees",
        message="Une erreur inattendue est survenue lors de la communication avec la passerelle.",
        technical_detail=technical,
    )
