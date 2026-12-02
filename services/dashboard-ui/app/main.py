"""Point d'entree principal de l'application Streamlit LivingDesign (5 onglets)."""

import logging

import streamlit as st

from .api_client import GatewayClient
from .components.auth_sidebar import render_auth_sidebar
from .components.tab_catalog import render_catalog_tab
from .components.tab_logistics import render_logistics_tab
from .components.tab_observability import render_observability_tab
from .components.tab_orders import render_orders_tab
from .components.tab_overview import render_overview_tab
from .config import load_config
from .theme import inject_theme

logging.basicConfig(level=logging.INFO)


def run_app() -> None:
    """Configure la mise en page, l'authentification JWT et les 5 onglets metier."""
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

    st.markdown(
        """
        <div class="ld-header">
          <h1>LivingDesign — Tableau de bord operationnel</h1>
          <p>Plateforme data & microservices e-commerce (tous les appels transitent par l'API Gateway NGINX)</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    tab1, tab2, tab3, tab4, tab5 = st.tabs(
        [
            "1. Vue d'ensemble",
            "2. Commandes",
            "3. Catalogue",
            "4. Logistique",
            "5. Observabilite plateforme",
        ]
    )

    with tab1:
        render_overview_tab(client)
    with tab2:
        render_orders_tab(client)
    with tab3:
        render_catalog_tab(client)
    with tab4:
        render_logistics_tab(client)
    with tab5:
        render_observability_tab(client, config)


if __name__ == "__main__":
    run_app()
