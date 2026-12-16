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
    """Traduit un conflit metier courant en message francais compréhensible."""
    lowered = raw_detail.lower()
    if "stock" in lowered or "insufficient" in lowered or "quantit" in lowered:
        return "Le stock disponible est insuffisant pour effectuer cette operation."
    if "exist" in lowered or "already" in lowered or "duplicate" in lowered:
        return "Cet element existe deja. Verifiez les informations saisies."
    return "Cette action ne peut pas etre effectuee dans l'etat actuel. Actualisez la page et reessayez."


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
                "Si vous etiez deja connecte, votre session a peut-etre expire."
            ),
            technical_detail=technical,
        )
    if code == 403:
        return UserErrorMessage(
            level="warning",
            title="Acces restreint",
            message=(
                f"Votre profil actuel ne permet pas d'acceder a {context}. "
                "Contactez un administrateur si vous avez besoin de droits supplementaires."
            ),
            technical_detail=technical,
        )
    if code == 404:
        return UserErrorMessage(
            level="warning",
            title="Element introuvable",
            message="L'element demande n'existe pas ou n'est plus disponible.",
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
                "Plusieurs actions ont ete effectuees en peu de temps. "
                "Patientez quelques secondes avant de reessayer."
            ),
            technical_detail=technical,
        )
    if code in (0, 502, 503, 504):
        return UserErrorMessage(
            level="error",
            title="Service temporairement indisponible",
            message="Les donnees ne peuvent pas etre chargees pour le moment. Reessayez dans quelques instants.",
            technical_detail=technical,
        )
    return UserErrorMessage(
        level="error",
        title="Impossible de charger les donnees",
        message="Une erreur temporaire s'est produite. Actualisez la page ou reessayez dans un instant.",
        technical_detail=technical,
    )
