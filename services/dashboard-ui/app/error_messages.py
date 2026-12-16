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


def _friendly_conflict_message(raw_detail: str) -> str:
    """Traduit un conflit metier courant en message francais comprehensible."""
    lowered = raw_detail.lower()
    if "stock" in lowered or "insufficient" in lowered or "quantit" in lowered:
        return "Le stock disponible est insuffisant pour effectuer cette opération."
    if "exist" in lowered or "already" in lowered or "duplicate" in lowered:
        return "Cet élément existe déjà. Vérifiez les informations saisies."
    return "Cette action ne peut pas être effectuée dans l'état actuel. Actualisez la page et réessayez."


def format_user_error(result: ApiResult, *, context: str = "cette section") -> UserErrorMessage:
    """Convertit un ApiResult en erreur lisible et actionnable par l'utilisateur."""
    code = result.status_code
    raw_title = result.error_title or f"HTTP {code}"
    raw_detail = result.error_detail or "Aucun détail supplémentaire."
    technical = f"HTTP {code} — {raw_title} : {raw_detail}" if code else f"{raw_title} : {raw_detail}"

    if code == 401:
        return UserErrorMessage(
            level="info",
            title="Connexion requise",
            message=(
                f"Connectez-vous dans le panneau latéral pour accéder à {context}. "
                "Si vous étiez déjà connecté, votre session a peut-être expiré."
            ),
            technical_detail=technical,
        )
    if code == 403:
        return UserErrorMessage(
            level="warning",
            title="Accès restreint",
            message=(
                f"Votre profil actuel ne permet pas d'accéder à {context}. "
                "Contactez un administrateur si vous avez besoin de droits supplémentaires."
            ),
            technical_detail=technical,
        )
    if code == 404:
        return UserErrorMessage(
            level="warning",
            title="Élément introuvable",
            message="L'élément demandé n'existe pas ou n'est plus disponible.",
            technical_detail=technical,
        )
    if code == 409:
        return UserErrorMessage(
            level="warning",
            title="Action impossible",
            message=_friendly_conflict_message(raw_detail),
            technical_detail=technical,
        )
    if code == 429:
        return UserErrorMessage(
            level="warning",
            title="Trop de demandes",
            message=(
                "Plusieurs actions ont été effectuées en peu de temps. "
                "Patientez quelques secondes avant de réessayer."
            ),
            technical_detail=technical,
        )
    if code in (0, 502, 503, 504):
        return UserErrorMessage(
            level="error",
            title="Service temporairement indisponible",
            message="Les données ne peuvent pas être chargées pour le moment. Réessayez dans quelques instants.",
            technical_detail=technical,
        )
    return UserErrorMessage(
        level="error",
        title="Impossible de charger les données",
        message="Une erreur temporaire s'est produite. Actualisez la page ou réessayez dans un instant.",
        technical_detail=technical,
    )
