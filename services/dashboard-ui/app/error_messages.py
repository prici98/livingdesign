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
    """Convertit un ApiResult en erreur lisible par un utilisateur non technique."""
    code = result.status_code
    raw_title = result.error_title or f"HTTP {code}"
    raw_detail = result.error_detail or "Aucun detail supplementaire."
    technical = f"HTTP {code} — {raw_title} : {raw_detail}" if code else f"{raw_title} : {raw_detail}"

    if code == 401:
        return UserErrorMessage(
            level="info",
            title="Connexion requise",
            message=(
                f"Connectez-vous dans le panneau de gauche pour acceder a {context}. "
                "Si vous etiez deja connecte, votre session a peut-etre expire."
            ),
            technical_detail=technical,
        )
    if code == 403:
        return UserErrorMessage(
            level="warning",
            title="Acces restreint",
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
            title="Operation impossible",
            message=raw_detail,
            technical_detail=technical,
        )
    if code == 429:
        return UserErrorMessage(
            level="warning",
            title="Trop de requetes",
            message=(
                "Vous avez effectue trop d'actions en peu de temps. "
                "Patientez quelques secondes avant de reessayer."
            ),
            technical_detail=technical,
        )
    if code in (0, 502, 503, 504):
        return UserErrorMessage(
            level="error",
            title="Service temporairement indisponible",
            message="Le service ne repond pas pour le moment. Reessayez dans quelques instants.",
            technical_detail=technical,
        )
    return UserErrorMessage(
        level="error",
        title="Impossible de charger les donnees",
        message="Une erreur inattendue est survenue. Veuillez reessayer.",
        technical_detail=technical,
    )
