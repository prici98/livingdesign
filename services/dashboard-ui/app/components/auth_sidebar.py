"""Barre laterale d'authentification JWT et selection de contexte RBAC."""

import base64
import json

import streamlit as st

from ..api_client import GatewayClient
from ..config import DashboardConfig
from ..theme import status_pill


def _decode_jwt_claims_unverified(token: str) -> dict:
    """Lit uniquement les claims (sub, roles) pour l'affichage UI sans valider la signature."""
    # Gere un jeton malforme sans lever d'exception dans l'interface utilisateur.
    try:
        parts = token.split(".")
        if len(parts) != 3:
            return {}
        padded = parts[1] + "=" * (-len(parts[1]) % 4)
        return json.loads(base64.urlsafe_b64decode(padded).decode("utf-8"))
    except Exception:
        return {}


def render_auth_sidebar(config: DashboardConfig) -> str | None:
    """Affiche le panneau de connexion JWT dans la barre laterale et retourne le jeton actif."""
    with st.sidebar:
        st.markdown("### LivingDesign")
        st.caption(f"Passerelle API : `{config.gateway_url}`")
        st.divider()

        token: str | None = st.session_state.get("access_token")
        if token:
            claims = _decode_jwt_claims_unverified(token)
            roles = claims.get("roles", [])
            email = st.session_state.get("user_email", f"sub={claims.get('sub', '?')}")
            st.markdown(f"**Connecte :** {email}")
            if roles:
                badges = " ".join(status_pill(str(role)) for role in roles)
                st.markdown(f"Roles : {badges}", unsafe_allow_html=True)
            if st.button("Se deconnecter", use_container_width=True):
                st.session_state.pop("access_token", None)
                st.session_state.pop("user_email", None)
                st.rerun()
        else:
            st.markdown("**Connexion (JWT)**")
            with st.form("login_form", clear_on_submit=False):
                email_input = st.text_input("Email", placeholder="admin@livingdesign.example")
                password_input = st.text_input("Mot de passe", type="password")
                submitted = st.form_submit_button("Se connecter", use_container_width=True)

            if submitted:
                client = GatewayClient(config.gateway_url, timeout_seconds=config.timeout_seconds)
                res = client.login(email_input.strip(), password_input)
                if res.ok and isinstance(res.data, dict) and res.data.get("access_token"):
                    st.session_state["access_token"] = res.data["access_token"]
                    st.session_state["user_email"] = email_input.strip()
                    st.success("Authentification reussie (jeton valable 15 min).")
                    st.rerun()
                else:
                    st.error(f"{res.error_title} : {res.error_detail}")

        with st.expander("Outil soutenance : jeton manuel"):
            custom_token = st.text_area("Coller un JWT (ex. expire ou autre role)", height=80)
            if st.button("Appliquer ce jeton", use_container_width=True) and custom_token.strip():
                st.session_state["access_token"] = custom_token.strip()
                st.session_state["user_email"] = "Jeton manuel"
                st.rerun()

    return st.session_state.get("access_token")
