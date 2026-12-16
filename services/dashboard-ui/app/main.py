"""Point d'entree principal de l'application Streamlit LivingDesign (5 vues metier)."""

import logging

import streamlit as st

from .api_client import GatewayClient
from .auth_utils import format_role_label, inspect_session, visible_nav_tabs
from .components.auth_sidebar import render_auth_sidebar
from .components.tab_assistant import render_assistant_tab
from .components.tab_catalog import render_catalog_tab
from .components.tab_logistics import render_logistics_tab
from .components.tab_observability import render_observability_tab
from .components.tab_orders import render_orders_tab
from .components.tab_overview import render_overview_tab
from .config import load_config
from .formatters import safe_text
from .theme import inject_theme

logging.basicConfig(level=logging.INFO)

NAV_TABS = (
    "1. Vue d'ensemble",
    "2. Commandes",
    "3. Catalogue",
    "4. Logistique",
    "5. Observabilite",
    "6. Assistant IA",
)


def _render_hero_header(access_token: str | None) -> None:
    """Affiche l'en-tete principal LivingDesign avec etat de session."""
    session = inspect_session(access_token)
    if session is None:
        session_badge = "Non connecte"
    elif session.is_expired:
        session_badge = "Session expiree"
    elif session.roles:
        session_badge = f"Profil : {', '.join(format_role_label(r) for r in session.roles)}"
    else:
        session_badge = "Session active"

    st.markdown(
        f"""
        <header class="ld-hero">
          <div class="ld-hero-brand">
            <div class="ld-monogram" aria-hidden="true">LD</div>
            <div>
              <h1>LivingDesign — Pilotage operationnel</h1>
              <p>Tableau de bord de gestion e-commerce, catalogue et logistique</p>
            </div>
          </div>
          <div class="ld-hero-meta">
            <span class="ld-hero-badge">{safe_text(session_badge)}</span>
            <span class="ld-hero-badge">Espace securise</span>
          </div>
        </header>
        """,
        unsafe_allow_html=True,
    )


def _render_unauthenticated_gate() -> None:
    """Affiche un ecran d'accueil securise tant que l'utilisateur n'est pas authentifie."""
    st.markdown(
        """
        <div class="ld-card" style="padding:2rem 2.25rem;text-align:center;margin-top:0.5rem;">
          <div style="font-size:1.25rem;font-weight:700;color:var(--ld-ink);margin-bottom:0.45rem;">
            Acces reserve aux equipes internes LivingDesign
          </div>
          <p class="ld-muted" style="max-width:600px;margin:0 auto 1.25rem auto;font-size:0.94rem;">
            Connectez-vous dans le panneau lateral gauche avec votre compte professionnel
            pour acceder aux vues de pilotage autorisees pour votre profil.
          </p>
          <div class="ld-chip-group" style="justify-content:center;">
            <span class="ld-chip">Administrateur — Pilotage complet &amp; supervision</span>
            <span class="ld-chip">Gestionnaire catalogue — Produits &amp; tarifs</span>
            <span class="ld-chip">Logistique — Entrepots &amp; stocks</span>
            <span class="ld-chip">Analyste — Indicateurs &amp; suivi d'activite</span>
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def run_app() -> None:
    """Configure la mise en page, l'authentification JWT et la navigation paresseuse (5 vues)."""
    st.set_page_config(
        page_title="LivingDesign — Plateforme de pilotage",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    inject_theme()

    config = load_config()
    access_token = render_auth_sidebar(config)
    client = GatewayClient(
        config.gateway_url,
        access_token=access_token,
        timeout_seconds=config.timeout_seconds,
    )

    _render_hero_header(access_token)

    # Verrou d'authentification : aucune donnee interne ni topologie n'est exposee hors session valide.
    session = inspect_session(access_token) if access_token else None
    if not access_token or (session is not None and session.is_expired):
        if session is not None and session.is_expired:
            st.warning("Votre session a expire. Renouvelez-la dans le panneau lateral ou reconnectez-vous.")
        _render_unauthenticated_gate()
        return

    # Navigation segmentee a chargement paresseux, filtree selon les droits du profil connecte.
    user_roles = session.roles if session is not None else ()
    allowed_tabs = visible_nav_tabs(user_roles, NAV_TABS)
    if st.session_state.get("ld_active_tab") not in allowed_tabs:
        st.session_state["ld_active_tab"] = allowed_tabs[0]
    if st.session_state.get("ld_last_tab") not in allowed_tabs:
        st.session_state["ld_last_tab"] = allowed_tabs[0]

    selected = st.segmented_control(
        "Navigation principale",
        options=allowed_tabs,
        default=allowed_tabs[0],
        selection_mode="single",
        label_visibility="collapsed",
        key="ld_active_tab",
    )
    active_tab = selected if selected in allowed_tabs else st.session_state.get("ld_last_tab", allowed_tabs[0])
    st.session_state["ld_last_tab"] = active_tab

    if active_tab == NAV_TABS[0]:
        render_overview_tab(client, roles=user_roles)
    elif active_tab == NAV_TABS[1]:
        render_orders_tab(client)
    elif active_tab == NAV_TABS[2]:
        render_catalog_tab(client)
    elif active_tab == NAV_TABS[3]:
        render_logistics_tab(client)
    elif active_tab == NAV_TABS[4]:
        render_observability_tab(client, config)
    else:
        render_assistant_tab(client, config, roles=user_roles)


if __name__ == "__main__":
    run_app()
