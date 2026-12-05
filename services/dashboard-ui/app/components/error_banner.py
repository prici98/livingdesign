"""Composant Streamlit partage pour afficher des messages d'erreur clairs a l'utilisateur."""

import streamlit as st

from ..api_client import ApiResult
from ..error_messages import format_user_error


def render_api_error(result: ApiResult, *, context: str = "cette section") -> None:
    """Affiche un bandeau convivial (info/warning/error) et replie le detail technique HTTP."""
    msg = format_user_error(result, context=context)
    body = f"**{msg.title}** — {msg.message}"

    if msg.level == "info":
        st.info(body)
    elif msg.level == "warning":
        st.warning(body)
    else:
        st.error(body)

    with st.expander("Details techniques"):
        st.code(msg.technical_detail, language="text")
