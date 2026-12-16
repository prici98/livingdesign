"""Point d'entree principal de la boutique client LivingDesign (Storefront, port 8502)."""

import logging

import streamlit as st

from .cart import cart_item_count
from .client import StorefrontGatewayClient
from .components.cart_sidebar import render_cart_sidebar
from .components.view_orders import render_orders_view
from .components.view_shop import render_shop_view
from .config import load_config
from .formatters import safe_text
from .session_sync import flush_pending_cookie_script, restore_storefront_state
from .theme import inject_storefront_theme

logging.basicConfig(level=logging.INFO)

VIEWS = ("Boutique", "Mes commandes")


def run_storefront() -> None:
    """Configure la mise en page, le panier lateral et les deux vues client."""
    st.set_page_config(
        page_title="LivingDesign — Boutique en ligne",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    inject_storefront_theme()

    config = load_config()
    client = StorefrontGatewayClient(
        config.gateway_url,
        service_api_key=config.service_api_key,
        timeout_seconds=config.timeout_seconds,
    )

    restore_storefront_state(client)
    flush_pending_cookie_script()

    session = render_cart_sidebar(client, config)
    count = cart_item_count(st.session_state.get("sf_cart", {}))
    panier_label = f"Panier : {count} article" if count <= 1 else f"Panier : {count} articles"
    identity_pill = f"Client : {session.email}" if session is not None else "Visiteur (catalogue public)"

    st.markdown(
        f"""
        <header class="sf-hero">
          <div>
            <div class="sf-hero-kicker">Collection Scandinave</div>
            <h1>LivingDesign — Boutique en ligne</h1>
            <p>Mobilier durable, stock verifie en direct et commande instantanee.</p>
          </div>
          <div style="display:flex;gap:0.5rem;flex-wrap:wrap;">
            <span class="sf-hero-pill">{safe_text(identity_pill)}</span>
            <span class="sf-hero-pill">{safe_text(panier_label)}</span>
          </div>
        </header>
        """,
        unsafe_allow_html=True,
    )

    selected = st.segmented_control(
        "Navigation boutique",
        options=VIEWS,
        default=VIEWS[0],
        selection_mode="single",
        label_visibility="collapsed",
        key="sf_active_view",
    )
    active_view = selected or st.session_state.get("sf_last_view", VIEWS[0])
    st.session_state["sf_last_view"] = active_view

    if active_view == VIEWS[0]:
        render_shop_view(client)
    else:
        render_orders_view(client, session=session)


if __name__ == "__main__":
    run_storefront()
