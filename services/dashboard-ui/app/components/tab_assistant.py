"""Onglet 6 : Assistant Analytique IA (Gemini 3.1 Flash-Lite + repli local ancre sur le RBAC)."""

import pandas as pd
import streamlit as st

from ..ai_assistant import answer_question
from ..api_client import GatewayClient
from ..config import DashboardConfig
from ..theme import status_pill
from .ui_kit import render_chips_html, render_section_header

SUGGESTED_PROMPTS: tuple[str, ...] = (
    "Resume les urgences et les KPIs du jour",
    "Quels canapes a moins de 500 EUR sont en stock ?",
    "Quels entrepots approchent de la saturation et quels produits sont en rupture ?",
    "Analyse les commandes recentes et les paiements refuses",
)


def _engine_badge(config: DashboardConfig) -> str:
    if config.gemini_api_key:
        return status_pill("FRAIS", display_text=f"Gemini actif ({config.gemini_model})")
    return status_pill("INFO", display_text="Mode local deterministe")


def render_assistant_tab(client: GatewayClient, config: DashboardConfig) -> None:
    """Affiche l'interface conversationnelle ancree sur les APIs autorisees par le JWT actif."""
    top_l, top_r = st.columns([4.6, 1.4])
    with top_l:
        render_section_header(
            "Assistant Analytique IA",
            "Posez vos questions en langage naturel sur le catalogue, les commandes, les stocks et les KPIs "
            "(strictement borne au role RBAC connecte).",
            right_badge_html=_engine_badge(config),
        )
    with top_r:
        if st.button("Effacer le fil", key="ai_clear_history", use_container_width=True):
            st.session_state["ai_messages"] = []
            st.rerun()

    if not config.gemini_api_key:
        st.info(
            "Aucune cle `GEMINI_API_KEY` detectee : l'assistant fonctionne en **mode local deterministe** "
            "(100 % hors-ligne sur vos vraies APIs). Ajoutez `GEMINI_API_KEY` dans `infra/.env` puis "
            "relancez `dashboard-ui` pour activer **gemini-3.1-flash-lite**."
        )

    st.caption("Suggestions rapides :")
    s_cols = st.columns(2)
    queued_prompt: str | None = None
    for idx, suggestion in enumerate(SUGGESTED_PROMPTS):
        if s_cols[idx % 2].button(suggestion, key=f"ai_sug_{idx}", use_container_width=True):
            queued_prompt = suggestion

    history: list[dict] = st.session_state.setdefault("ai_messages", [])
    for msg in history:
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"])
            if msg.get("sources"):
                st.markdown(render_chips_html(msg["sources"]), unsafe_allow_html=True)
            if msg.get("products"):
                st.dataframe(pd.DataFrame(msg["products"]), use_container_width=True, hide_index=True)
            if msg.get("meta"):
                st.caption(msg["meta"])

    user_input = st.chat_input("Posez une question (ex. Quels luminaires a moins de 80 EUR sont disponibles ?)")
    prompt = queued_prompt or user_input
    if not prompt:
        return

    history.append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.markdown(prompt)

    with st.chat_message("assistant"):
        with st.spinner("Interrogation des microservices et analyse en cours..."):
            reply = answer_question(
                client,
                prompt,
                gemini_api_key=config.gemini_api_key,
                gemini_model=config.gemini_model,
            )

        st.markdown(reply.answer)
        source_chips = [f"Source : {src}" for src in reply.sources_used]
        if reply.restricted_sources:
            source_chips.extend(f"RBAC restreint : {src}" for src in reply.restricted_sources)
        if source_chips:
            st.markdown(render_chips_html(source_chips), unsafe_allow_html=True)
        if reply.matched_products:
            st.dataframe(pd.DataFrame(reply.matched_products), use_container_width=True, hide_index=True)

        if reply.mode == "gemini":
            meta = f"Genere par {reply.model_used} (ancre sur donnees temps reel)"
        elif reply.fallback_reason:
            meta = f"Mode local — {reply.fallback_reason}"
        else:
            meta = "Mode analytique local (sans appel externe)"
        st.caption(meta)

    history.append(
        {
            "role": "assistant",
            "content": reply.answer,
            "sources": source_chips,
            "products": reply.matched_products,
            "meta": meta,
        }
    )
    st.session_state["ai_messages"] = history[-12:]
