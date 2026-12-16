"""Vue Mes commandes : suivi personnel pagine des commandes du client authentifie."""

import math

import pandas as pd
import streamlit as st

from ..auth_session import CustomerSession
from ..client import StorefrontGatewayClient
from ..formatters import format_eur, format_iso_date, format_order_status, safe_text
from ..theme import badge_html

ORDERS_PAGE_SIZE = 10


def _status_variant(raw_status: str) -> str:
    upper = raw_status.upper()
    if upper in {"PAID", "DELIVERED"}:
        return "ok"
    if upper in {"PENDING", "PREPARING", "SHIPPED"}:
        return "warn"
    return "danger"


def render_orders_view(client: StorefrontGatewayClient, *, session: CustomerSession | None) -> None:
    """Affiche uniquement les commandes du client authentifie (JWT role customer)."""
    if session is None:
        st.subheader("Mes commandes")
        st.info(
            "Connectez-vous depuis le menu de gauche avec votre compte client "
            "pour consulter l'historique et le suivi de vos commandes."
        )
        return

    top_l, top_r = st.columns([4.5, 1.2])
    with top_l:
        st.subheader("Mes commandes")
        st.caption("Suivi en direct de vos commandes LivingDesign.")
    with top_r:
        if st.button("Actualiser", key="sf_refresh_orders", use_container_width=True):
            st.rerun()

    if st.session_state.get("sf_orders_owner") != session.email:
        st.session_state["sf_orders_owner"] = session.email
        st.session_state["sf_orders_page"] = 0

    current_page = int(st.session_state.get("sf_orders_page", 0))
    offset = current_page * ORDERS_PAGE_SIZE

    with st.spinner("Chargement de vos commandes..."):
        res = client.list_customer_orders(
            access_token=session.access_token,
            limit=ORDERS_PAGE_SIZE,
            offset=offset,
        )

    if not res.ok:
        st.error(
            res.error_message
            or "Impossible de charger vos commandes pour le moment. Reessayez dans un instant."
        )
        return

    orders = res.data if isinstance(res.data, list) else []
    total_orders = res.total_count if res.total_count is not None else (offset + len(orders))
    if not orders and current_page == 0:
        st.info("Vous n'avez pas encore passe de commande. Parcourez la boutique pour decouvrir notre collection.")
        return

    total_pages = max(1, math.ceil(total_orders / ORDERS_PAGE_SIZE)) if total_orders > 0 else 1
    has_next = (
        (current_page + 1) < total_pages
        if res.total_count is not None
        else len(orders) == ORDERS_PAGE_SIZE
    )
    if total_orders > 0:
        st.caption(f"{total_orders} commande(s) — page {current_page + 1} sur {total_pages}")

    pids = [
        int(it.get("product_id", 0) or 0)
        for order in orders
        for it in (order.get("items") or [])
    ]
    names = client.resolve_product_names(pids, access_token=session.access_token)

    for order in orders:
        order_ref = order.get("id", "-")
        raw_status = str(order.get("status", "UNKNOWN"))
        status_badge = badge_html(format_order_status(raw_status), _status_variant(raw_status))
        total_label = format_eur(int(order.get("total_cents", 0) or 0))
        date_label = safe_text(format_iso_date(order.get("created_at")))
        items = order.get("items") or []
        article_txt = "article" if len(items) <= 1 else "articles"

        card_title = f"Commande #{safe_text(order_ref)} du {date_label} — {total_label}"
        st.markdown(
            f"""
            <div class="sf-order-card">
              <div style="display:flex;justify-content:space-between;align-items:center;gap:0.75rem;flex-wrap:wrap;">
                <div style="font-weight:700;font-size:1rem;">{card_title}</div>
                <div>{status_badge}</div>
              </div>
              <div style="color:var(--sf-muted);font-size:0.84rem;margin-top:0.25rem;">
                {len(items)} {article_txt}
              </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        if items:
            with st.expander(f"Voir les articles ({len(items)}) — {date_label}"):
                rows = [
                    {
                        "Produit": names.get(int(it.get("product_id", 0) or 0), "Article LivingDesign"),
                        "Quantite": int(it.get("quantity", 0) or 0),
                        "Prix unitaire": format_eur(it.get("unit_price_cents")),
                    }
                    for it in items
                ]
                st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

    if total_pages > 1 or current_page > 0 or has_next:
        st.write("")
        p_prev, p_info, p_next = st.columns([1.3, 3.0, 1.3])
        with p_prev:
            if st.button(
                "Page precedente",
                key="sf_orders_prev",
                disabled=current_page <= 0,
                use_container_width=True,
            ):
                st.session_state["sf_orders_page"] = max(0, current_page - 1)
                st.rerun()
        with p_info:
            st.markdown(
                f"<div style='text-align:center;padding-top:0.45rem;color:var(--sf-muted);'>"
                f"Page <strong>{current_page + 1}</strong> sur <strong>{total_pages}</strong>"
                f"</div>",
                unsafe_allow_html=True,
            )
        with p_next:
            if st.button(
                "Page suivante",
                key="sf_orders_next",
                disabled=not has_next,
                use_container_width=True,
            ):
                st.session_state["sf_orders_page"] = current_page + 1
                st.rerun()
