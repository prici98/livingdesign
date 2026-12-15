"""Vue Mes commandes : suivi personnel des commandes du client selectionne."""

import pandas as pd
import streamlit as st

from ..client import StorefrontGatewayClient
from ..formatters import format_eur, format_iso_date, format_order_status, safe_text
from ..theme import badge_html


def _status_variant(raw_status: str) -> str:
    upper = raw_status.upper()
    if upper in {"PAID", "DELIVERED"}:
        return "ok"
    if upper in {"PENDING", "PREPARING", "SHIPPED"}:
        return "warn"
    return "danger"


def render_orders_view(client: StorefrontGatewayClient, *, shopper_name: str, customer_id: int) -> None:
    """Affiche uniquement les commandes du client actif avec les vrais noms de produits."""
    top_l, top_r = st.columns([4.5, 1.2])
    with top_l:
        st.subheader(f"Commandes de {shopper_name}")
        st.caption("Suivi en direct de vos achats LivingDesign.")
    with top_r:
        if st.button("Actualiser", key="sf_refresh_orders", use_container_width=True):
            st.rerun()

    with st.spinner("Chargement de vos commandes..."):
        res = client.list_customer_orders(customer_id=customer_id, limit=20)

    if not res.ok:
        st.error(res.error_message or "Impossible de charger vos commandes.")
        return

    orders = res.data if isinstance(res.data, list) else []
    if not orders:
        st.info("Vous n'avez pas encore passe de commande. Parcourez la boutique pour decouvrir notre collection.")
        return

    pids = [
        int(it.get("product_id", 0) or 0)
        for order in orders
        for it in (order.get("items") or [])
    ]
    names = client.resolve_product_names(pids)

    for order in orders:
        raw_status = str(order.get("status", "UNKNOWN"))
        status_badge = badge_html(format_order_status(raw_status), _status_variant(raw_status))
        total_label = format_eur(int(order.get("total_cents", 0) or 0))
        date_label = safe_text(format_iso_date(order.get("created_at")))
        items = order.get("items") or []
        article_txt = "article" if len(items) <= 1 else "articles"

        st.markdown(
            f"""
            <div class="sf-order-card">
              <div style="display:flex;justify-content:space-between;align-items:center;gap:0.75rem;flex-wrap:wrap;">
                <div style="font-weight:700;font-size:1rem;">Commande du {date_label} — {total_label}</div>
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
