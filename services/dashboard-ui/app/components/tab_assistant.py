"""Onglet 6 : Assistant Analytique IA (interface Copilot + Gemini 3.1 Flash-Lite ancre RBAC)."""

import streamlit as st

from ..ai_assistant import answer_question
from ..api_client import GatewayClient
from ..config import DashboardConfig
from ..formatters import safe_text
from ..theme import status_pill
from .ui_kit import render_chips_html, render_section_header

PROMPT_CARDS: tuple[tuple[str, str], ...] = (
    ("Briefing direction", "Resume les urgences et les KPIs du jour"),
    ("Recherche catalogue", "Quels canapes a moins de 500 EUR sont en stock ?"),
    ("Sante logistique", "Quels entrepots approchent de la saturation et quels produits sont en rupture ?"),
    ("Analyse paiements", "Analyse les commandes recentes et les paiements refuses"),
)


def _engine_badge(config: DashboardConfig) -> str:
    if config.gemini_api_key:
        return status_pill("FRAIS", display_text=f"Gemini actif ({config.gemini_model})")
    return status_pill("INFO", display_text="Mode local deterministe")


def _render_product_mini_grid(products: list[dict]) -> None:
    """Affiche les produits remontes par l'assistant sous forme de mini-cartes soignees."""
    if not products:
        return
    cols = st.columns(2, gap="small")
    for idx, prod in enumerate(products[:6]):
        stock = prod.get("stock_disponible")
        if stock is None:
            stock_badge = status_pill("INFO", display_text="Stock N/A")
        elif int(stock) <= 0:
            stock_badge = status_pill("CRITICAL", display_text="Rupture")
        elif int(stock) <= 5:
            stock_badge = status_pill("WARNING", display_text=f"{stock} en stock")
        else:
            stock_badge = status_pill("OK", display_text=f"{stock} en stock")

        with cols[idx % 2]:
            st.markdown(
                f"""
                <div class="ld-ai-mini-card">
                  <div class="ld-card-row">
                    <div style="font-weight:700;font-size:0.9rem;color:var(--ld-ink);">
                      {safe_text(prod.get('nom'))}
                    </div>
                    <div>{stock_badge}</div>
                  </div>
                  <div class="ld-muted" style="font-size:0.78rem;">
                    {safe_text(prod.get('categorie'))} — {safe_text(prod.get('type'))}
                  </div>
                  <div style="font-weight:700;color:var(--ld-accent);margin-top:0.25rem;font-size:0.92rem;">
                    {safe_text(prod.get('prix'))}
                  </div>
                </div>
                """,
                unsafe_allow_html=True,
            )


def _render_assistant_bubble(
    *,
    content: str,
    sources: list[str],
    products: list[dict],
    meta: str,
) -> None:
    """Rend une reponse de l'assistant avec cartes produits et barre de sources/latence."""
    st.markdown(content)
    if products:
        _render_product_mini_grid(products)
    chips_html = render_chips_html(sources) if sources else ""
    st.markdown(
        f"""
        <div class="ld-ai-footer">
          <div>{chips_html}</div>
          <div>{safe_text(meta)}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_assistant_tab(client: GatewayClient, config: DashboardConfig) -> None:
    """Affiche l'interface Copilot conversationnelle ancree sur les microservices RBAC."""
    history: list[dict] = st.session_state.setdefault("ai_messages", [])

    top_l, top_r = st.columns([4.6, 1.4])
    with top_l:
        render_section_header(
            "Assistant Analytique IA",
            "Copilot metier connecte en direct a vos microservices dans le strict respect de votre role RBAC.",
            right_badge_html=_engine_badge(config),
        )
    with top_r:
        if history and st.button("Nouvelle discussion", key="ai_clear_history", use_container_width=True):
            st.session_state["ai_messages"] = []
            st.rerun()

    if not config.gemini_api_key:
        st.info(
            "Aucune cle `GEMINI_API_KEY` detectee : l'assistant fonctionne en **mode local deterministe**. "
            "Ajoutez `GEMINI_API_KEY` dans `infra/.env` pour activer **gemini-3.1-flash-lite**."
        )

    queued_prompt: str | None = None

    if not history:
        st.markdown(
            """
            <div class="ld-ai-welcome">
              <div style="font-size:1.12rem;font-weight:700;color:var(--ld-ink);margin-bottom:0.3rem;">
                Que souhaitez-vous analyser aujourd'hui ?
              </div>
              <div class="ld-muted" style="font-size:0.9rem;">
                Chaque reponse s'appuie uniquement sur vos donnees temps reel (PostgreSQL, MongoDB, Spark Streaming)
                et ne contourne jamais vos permissions RBAC. Choisissez une question rapide ou ecrivez ci-dessous.
              </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        grid = st.columns(2, gap="medium")
        for idx, (category_tag, prompt_text) in enumerate(PROMPT_CARDS):
            with grid[idx % 2]:
                if st.button(f"{category_tag} — {prompt_text}", key=f"ai_sug_{idx}", use_container_width=True):
                    queued_prompt = prompt_text
    else:
        with st.expander("Questions rapides"):
            grid = st.columns(2, gap="small")
            for idx, (category_tag, prompt_text) in enumerate(PROMPT_CARDS):
                if grid[idx % 2].button(
                    f"{category_tag} — {prompt_text}",
                    key=f"ai_quick_{idx}",
                    use_container_width=True,
                ):
                    queued_prompt = prompt_text

    for msg in history:
        with st.chat_message(msg["role"]):
            if msg["role"] == "user":
                st.markdown(msg["content"])
            else:
                _render_assistant_bubble(
                    content=msg["content"],
                    sources=msg.get("sources") or [],
                    products=msg.get("products") or [],
                    meta=msg.get("meta") or "",
                )

    user_input = st.chat_input("Posez votre question (ex. Quels luminaires a moins de 80 EUR sont disponibles ?)")
    prompt = queued_prompt or user_input
    if not prompt:
        return

    prior_turns = [{"role": m["role"], "content": m["content"]} for m in history[-4:]]
    history.append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.markdown(prompt)

    with st.chat_message("assistant"):
        with st.spinner("Analyse des donnees temps reel en cours..."):
            reply = answer_question(
                client,
                prompt,
                gemini_api_key=config.gemini_api_key,
                gemini_model=config.gemini_model,
                history=prior_turns,
            )

        source_chips = [f"Source : {src}" for src in reply.sources_used]
        if reply.restricted_sources:
            source_chips.extend(f"RBAC restreint : {src}" for src in reply.restricted_sources)

        if reply.mode == "gemini":
            meta = f"{reply.model_used} · {reply.latency_seconds:.1f} s"
        elif reply.fallback_reason:
            meta = f"Mode local ({reply.latency_seconds:.1f} s) — {reply.fallback_reason}"
        else:
            meta = f"Mode analytique local · {reply.latency_seconds:.1f} s"

        _render_assistant_bubble(
            content=reply.answer,
            sources=source_chips,
            products=reply.matched_products,
            meta=meta,
        )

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
    if queued_prompt:
        st.rerun()
