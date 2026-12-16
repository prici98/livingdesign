"""Onglet 6 : Assistant Analytique IA multi-conversations avec pagination et Gemini 3.1 Flash-Lite."""

import streamlit as st

from ..ai_assistant import answer_question
from ..api_client import GatewayClient
from ..chat_store import MESSAGES_PER_PAGE, ChatWorkspace, Conversation, paginate_messages
from ..config import DashboardConfig
from ..formatters import safe_text
from ..theme import status_pill
from .ui_kit import render_chips_html, render_section_header

PROMPT_CARDS: tuple[tuple[str, str, frozenset[str]], ...] = (
    ("Briefing direction", "Résume les urgences et les KPIs du jour", frozenset({"admin", "analyst"})),
    (
        "Recherche catalogue",
        "Quels canapés à moins de 500 EUR sont en stock ?",
        frozenset({"admin", "analyst", "logistics", "catalog_manager"}),
    ),
    (
        "Stocks catalogue",
        "Quels produits sont actuellement en rupture de stock ?",
        frozenset({"catalog_manager"}),
    ),
    (
        "Santé logistique",
        "Quels entrepôts approchent de la saturation et quels produits sont en rupture ?",
        frozenset({"admin", "analyst", "logistics"}),
    ),
    (
        "Analyse commandes",
        "Analyse les commandes récentes et les paiements refusés",
        frozenset({"admin", "analyst", "logistics"}),
    ),
)


def visible_prompt_cards(roles: tuple[str, ...]) -> tuple[tuple[str, str], ...]:
    """Retourne uniquement les suggestions de questions compatibles avec les droits du profil."""
    normalized = {r.lower() for r in roles}
    if not normalized:
        return tuple((tag, text) for tag, text, _ in PROMPT_CARDS[:4])
    filtered = tuple((tag, text) for tag, text, allowed in PROMPT_CARDS if normalized & allowed)
    return filtered or tuple((tag, text) for tag, text, _ in PROMPT_CARDS[:1])


def _get_workspace() -> ChatWorkspace:
    """Retourne le gestionnaire multi-conversations de la session Streamlit."""
    ws = st.session_state.get("ai_workspace")
    if not isinstance(ws, ChatWorkspace):
        ws = ChatWorkspace()
        st.session_state["ai_workspace"] = ws
    return ws


def _engine_badge(config: DashboardConfig) -> str:
    if config.gemini_api_key:
        return status_pill("FRAIS", display_text="Assistant IA")
    return status_pill("INFO", display_text="Assistant analytique")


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


def _render_conversations_panel(ws: ChatWorkspace) -> Conversation:
    """Affiche la liste des conversations avec actions Ouvrir, Fermer/Reouvrir et Supprimer."""
    st.markdown("#### Conversations")
    if st.button("+ Nouvelle conversation", key="ai_new_conv", type="primary", use_container_width=True):
        conv = ws.create_conversation()
        st.session_state.pop(f"ai_page_{conv.conv_id}", None)
        st.rerun()

    st.write("")
    active = ws.get_active()
    for conv in ws.list_conversations():
        is_current = conv.conv_id == active.conv_id
        msg_count = len(conv.messages) // 2
        count_label = f"{msg_count} éch." if msg_count > 0 else "vide"
        status_prefix = "[Fermée] " if conv.is_closed else ""
        btn_label = f"{status_prefix}{conv.title} ({count_label})"

        if st.button(
            btn_label,
            key=f"ai_select_{conv.conv_id}",
            type="primary" if is_current else "secondary",
            use_container_width=True,
        ):
            ws.set_active(conv.conv_id)
            st.rerun()

        if is_current:
            act_l, act_r = st.columns(2, gap="small")
            with act_l:
                if conv.is_closed:
                    if st.button("Réouvrir", key=f"ai_reopen_{conv.conv_id}", use_container_width=True):
                        ws.reopen_conversation(conv.conv_id)
                        st.rerun()
                else:
                    if st.button("Fermer", key=f"ai_close_{conv.conv_id}", use_container_width=True):
                        ws.close_conversation(conv.conv_id)
                        st.rerun()
            with act_r:
                if st.button("Supprimer", key=f"ai_del_{conv.conv_id}", use_container_width=True):
                    ws.delete_conversation(conv.conv_id)
                    st.session_state.pop(f"ai_page_{conv.conv_id}", None)
                    st.rerun()
            st.markdown("<div style='height:0.35rem;'></div>", unsafe_allow_html=True)

    return ws.get_active()


def render_assistant_tab(
    client: GatewayClient,
    config: DashboardConfig,
    *,
    roles: tuple[str, ...] = (),
) -> None:
    """Affiche l'interface Copilot multi-conversations avec pagination du fil de messages."""
    render_section_header(
        "Assistant Analytique IA",
        "Posez vos questions en langage naturel sur vos ventes, votre catalogue et vos stocks.",
        right_badge_html=_engine_badge(config),
    )

    prompt_cards = visible_prompt_cards(roles)
    ws = _get_workspace()
    col_list, col_chat = st.columns([1.45, 3.85], gap="large")

    with col_list:
        active = _render_conversations_panel(ws)

    with col_chat:
        conv_badge = (
            status_pill("INACTIVE", display_text="Fermée (lecture seule)")
            if active.is_closed
            else status_pill("ACTIVE", display_text="Conversation ouverte")
        )
        exchanges = len(active.messages) // 2
        exch_txt = f"{exchanges} échange" if exchanges <= 1 else f"{exchanges} échanges"
        st.markdown(
            f"""
            <div class="ld-card" style="padding:0.75rem 1rem;margin-bottom:0.85rem;">
              <div class="ld-card-row">
                <div>
                  <div class="ld-card-title" style="margin:0;">{safe_text(active.title)}</div>
                  <div class="ld-muted" style="font-size:0.78rem;">
                    Ouverte à {safe_text(active.created_at)} · {exch_txt}
                  </div>
                </div>
                <div>{conv_badge}</div>
              </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        queued_prompt: str | None = None
        if not active.messages and not active.is_closed:
            st.markdown(
                """
                <div class="ld-ai-welcome">
                  <div style="font-size:1.08rem;font-weight:700;color:var(--ld-ink);margin-bottom:0.3rem;">
                    Que souhaitez-vous analyser dans cette conversation ?
                  </div>
                  <div class="ld-muted" style="font-size:0.88rem;">
                    Chaque réponse s'appuie en direct sur vos données à jour selon vos droits d'accès.
                  </div>
                </div>
                """,
                unsafe_allow_html=True,
            )
            grid = st.columns(2, gap="medium")
            for idx, (category_tag, prompt_text) in enumerate(prompt_cards):
                if grid[idx % 2].button(
                    f"{category_tag} — {prompt_text}",
                    key=f"ai_sug_{active.conv_id}_{idx}",
                    use_container_width=True,
                ):
                    queued_prompt = prompt_text
        elif active.messages and not active.is_closed:
            with st.expander("Questions rapides"):
                grid = st.columns(2, gap="small")
                for idx, (category_tag, prompt_text) in enumerate(prompt_cards):
                    if grid[idx % 2].button(
                        f"{category_tag} — {prompt_text}",
                        key=f"ai_quick_{active.conv_id}_{idx}",
                        use_container_width=True,
                    ):
                        queued_prompt = prompt_text

        # Pagination automatique des messages (6 messages = 3 echanges Q/R par page).
        page_key = f"ai_page_{active.conv_id}"
        requested_page = st.session_state.get(page_key)
        page_msgs, current_page, total_pages = paginate_messages(
            active.messages,
            page=requested_page,
            page_size=MESSAGES_PER_PAGE,
        )

        if total_pages > 1:
            p_prev, p_mid, p_next = st.columns([1.3, 2.4, 1.3])
            with p_prev:
                if st.button(
                    "Messages précédents",
                    key=f"ai_prev_{active.conv_id}",
                    disabled=current_page <= 1,
                    use_container_width=True,
                ):
                    st.session_state[page_key] = current_page - 1
                    st.rerun()
            with p_mid:
                st.markdown(
                    f"<div style='text-align:center;padding-top:0.42rem;' class='ld-muted'>"
                    f"Page <strong>{current_page}</strong> / <strong>{total_pages}</strong> "
                    f"({len(active.messages) // 2} échanges)"
                    f"</div>",
                    unsafe_allow_html=True,
                )
            with p_next:
                if st.button(
                    "Messages suivants",
                    key=f"ai_next_{active.conv_id}",
                    disabled=current_page >= total_pages,
                    use_container_width=True,
                ):
                    st.session_state[page_key] = current_page + 1
                    st.rerun()

        for msg in page_msgs:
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

        if active.is_closed:
            st.info(
                "Cette conversation est fermée (lecture seule). Cliquez sur **Réouvrir** à gauche pour "
                "reprendre ou sur **+ Nouvelle conversation**."
            )
            return

        user_input = st.chat_input(
            "Posez votre question (ex. Quels luminaires à moins de 80 EUR sont disponibles ?)",
            key=f"ai_input_{active.conv_id}",
        )
        prompt = queued_prompt or user_input
        if not prompt:
            return

        prior_turns = [{"role": m["role"], "content": m["content"]} for m in active.messages[-4:]]
        with st.spinner("Analyse des données temps réel en cours..."):
            reply = answer_question(
                client,
                prompt,
                gemini_api_key=config.gemini_api_key,
                gemini_model=config.gemini_model,
                history=prior_turns,
            )

        source_chips = [f"Source : {src}" for src in reply.sources_used]
        if reply.restricted_sources:
            source_chips.extend(f"Accès restreint : {src}" for src in reply.restricted_sources)

        meta = f"Réponse générée en {reply.latency_seconds:.1f} s"

        ws.append_turn(
            active.conv_id,
            user_msg={"role": "user", "content": prompt},
            assistant_msg={
                "role": "assistant",
                "content": reply.answer,
                "sources": source_chips,
                "products": reply.matched_products,
                "meta": meta,
            },
        )
        # Positionne automatiquement sur la derniere page pour afficher immediatement la nouvelle reponse.
        st.session_state.pop(page_key, None)
        st.rerun()
