"""Synchronisation entre st.session_state, le store serveur et le cookie opaque navigateur."""

import logging

import streamlit as st
import streamlit.components.v1 as components

from .auth_session import CustomerSession, build_customer_session
from .cart import CartItem
from .client import StorefrontGatewayClient
from .session_store import (
    DEFAULT_STOREFRONT_TTL_SECONDS,
    STOREFRONT_COOKIE_NAME,
    StorefrontSessionStore,
)

logger = logging.getLogger(__name__)


@st.cache_resource
def get_storefront_store() -> StorefrontSessionStore:
    """Retourne le registre partage de sessions boutique cote serveur."""
    return StorefrontSessionStore()


def restore_storefront_state(client: StorefrontGatewayClient) -> None:
    """Restaure automatiquement la session JWT et le panier apres un F5 navigateur."""
    if st.session_state.get("_sf_hydrated") or st.session_state.get("_sf_logged_out"):
        return

    # Gere l'absence eventuelle de st.context.cookies en environnement de test unitaire.
    try:
        sid = st.context.cookies.get(STOREFRONT_COOKIE_NAME)
    except Exception:
        st.session_state["_sf_hydrated"] = True
        return

    store = get_storefront_store()
    stored = store.get(sid)
    st.session_state["_sf_hydrated"] = True
    if stored is None or not sid:
        return

    st.session_state["sf_sid"] = sid
    if stored.cart and not st.session_state.get("sf_cart"):
        st.session_state["sf_cart"] = dict(stored.cart)

    session = stored.session
    if session is not None and session.is_expired and session.refresh_token:
        ref_res = client.refresh_session(refresh_token=session.refresh_token)
        if ref_res.ok and isinstance(ref_res.data, dict) and ref_res.data.get("access_token"):
            session = build_customer_session(
                email=session.email,
                access_token=str(ref_res.data["access_token"]),
                refresh_token=str(ref_res.data.get("refresh_token", session.refresh_token)),
                expires_in=int(ref_res.data.get("expires_in", 900) or 900),
            )
            store.save(sid, session=session, cart=stored.cart)
        else:
            logger.info("Storefront refresh token expired for %s; clearing auth session.", session.email)
            session = None
            store.save(sid, session=None, cart=stored.cart)

    if session is not None and not session.is_expired:
        st.session_state["sf_auth_session"] = session


def persist_storefront_state() -> None:
    """Enregistre la session et le panier courants cote serveur et programme le cookie opaque."""
    store = get_storefront_store()
    current_sid = st.session_state.get("sf_sid")
    session: CustomerSession | None = st.session_state.get("sf_auth_session")
    cart: dict[int, CartItem] = st.session_state.get("sf_cart", {})

    if session is None and not cart:
        if current_sid:
            store.delete(current_sid)
            st.session_state.pop("sf_sid", None)
            st.session_state["_sf_pending_cookie"] = "clear"
        return

    new_sid = store.save(current_sid, session=session, cart=cart)
    st.session_state["sf_sid"] = new_sid
    st.session_state.pop("_sf_logged_out", None)
    st.session_state["_sf_pending_cookie"] = "set"


def logout_storefront_session() -> None:
    """Deconnecte le client, revoque la session cote serveur et nettoie le cookie si panier vide."""
    store = get_storefront_store()
    current_sid = st.session_state.get("sf_sid")
    cart: dict[int, CartItem] = st.session_state.get("sf_cart", {})
    st.session_state.pop("sf_auth_session", None)

    if cart:
        new_sid = store.save(current_sid, session=None, cart=cart)
        st.session_state["sf_sid"] = new_sid
        st.session_state["_sf_pending_cookie"] = "set"
    else:
        store.delete(current_sid)
        st.session_state.pop("sf_sid", None)
        st.session_state["_sf_logged_out"] = True
        st.session_state["_sf_pending_cookie"] = "clear"


def flush_pending_cookie_script() -> None:
    """Ecrit ou supprime le cookie opaque ld_sf_sid cote navigateur."""
    action = st.session_state.pop("_sf_pending_cookie", None)
    if not action:
        return
    if action == "set":
        sid = st.session_state.get("sf_sid", "")
        if sid:
            components.html(
                f"""
                <script>
                  window.parent.document.cookie =
                    "{STOREFRONT_COOKIE_NAME}={sid}; path=/; SameSite=Lax; max-age={DEFAULT_STOREFRONT_TTL_SECONDS}";
                </script>
                """,
                height=0,
            )
    elif action == "clear":
        components.html(
            f"""
            <script>
              window.parent.document.cookie =
                "{STOREFRONT_COOKIE_NAME}=; path=/; SameSite=Lax; max-age=0";
            </script>
            """,
            height=0,
        )
