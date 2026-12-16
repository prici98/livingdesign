"""Composants UI reutilisables et securises contre le XSS pour tous les onglets."""

import streamlit as st

from ..api_client import ApiResult
from ..auth_utils import format_role_label, has_any_role, inspect_session
from ..error_messages import format_user_error
from ..formatters import safe_text


def render_section_header(title: str, subtitle: str, *, right_badge_html: str = "") -> None:
    """Affiche un en-tete de section coherent avec sous-titre et badge optionnel."""
    safe_title = safe_text(title)
    safe_subtitle = safe_text(subtitle)
    right_block = f"<div>{right_badge_html}</div>" if right_badge_html else ""
    st.markdown(
        f"""
        <div class="ld-section-header">
          <div>
            <h2 class="ld-section-title">{safe_title}</h2>
            <p class="ld-section-subtitle">{safe_subtitle}</p>
          </div>
          {right_block}
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_empty_state(title: str, description: str) -> None:
    """Affiche un etat vide soigne et informatif."""
    st.markdown(
        f"""
        <div class="ld-empty-state" role="status">
          <div class="ld-empty-title">{safe_text(title)}</div>
          <div class="ld-empty-desc">{safe_text(description)}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_error_banner(result: ApiResult, *, context: str = "cette section") -> None:
    """Affiche une banniere d'erreur claire et lisible sans jargon technique."""
    err = format_user_error(result, context=context)
    body = f"**{err.title}** — {err.message}"
    if err.level == "info":
        st.info(body)
    elif err.level == "warning":
        st.warning(body)
    else:
        st.error(body)


def render_progress_bar_html(percent: float, *, warn_at: float = 75.0, danger_at: float = 90.0) -> str:
    """Retourne une barre de progression HTML coloree selon les seuils metier."""
    clamped = min(max(float(percent), 0.0), 100.0)
    if clamped >= danger_at:
        variant = "ld-progress-danger"
    elif clamped >= warn_at:
        variant = "ld-progress-warn"
    else:
        variant = "ld-progress-success"
    return (
        f'<div class="ld-progress-track" role="progressbar" '
        f'aria-valuenow="{clamped:.0f}" aria-valuemin="0" aria-valuemax="100">'
        f'<div class="ld-progress-fill {variant}" style="width:{clamped:.1f}%;"></div>'
        f"</div>"
    )


def render_chips_html(items: list[str]) -> str:
    """Retourne un groupe de puces HTML echappees (ex. attributs produits)."""
    if not items:
        return ""
    chips = "".join(f'<span class="ld-chip">{safe_text(item)}</span>' for item in items)
    return f'<div class="ld-chip-group">{chips}</div>'


def can_current_user(allowed_roles: set[str]) -> bool:
    """Retourne True si l'utilisateur connecte possede au moins un des roles requis."""
    session = inspect_session(st.session_state.get("access_token"))
    return has_any_role(session, allowed_roles)


def render_rbac_hint(allowed_roles: set[str], *, action_label: str) -> None:
    """Affiche un avis discret si le profil connecte est en lecture seule pour cette action."""
    token = st.session_state.get("access_token")
    session = inspect_session(token)
    if session is None or has_any_role(session, allowed_roles):
        return
    roles_text = ", ".join(format_role_label(r) for r in sorted(allowed_roles))
    st.info(
        f"Acces en lecture seule : votre profil ne permet pas {action_label} "
        f"(reserve aux profils : {roles_text})."
    )
