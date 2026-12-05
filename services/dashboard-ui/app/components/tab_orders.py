"""Onglet 2 : Suivi des commandes et demonstration interactive Saga / Idempotence."""

from uuid import uuid4

import pandas as pd
import streamlit as st

from ..api_client import GatewayClient
from ..formatters import format_eur, format_iso_datetime, format_order_status_label, safe_text
from ..theme import status_pill
from .ui_kit import render_empty_state, render_error_banner, render_section_header

ORDER_STATUSES = [
    "ALL",
    "PAID",
    "PENDING",
    "PREPARING",
    "SHIPPED",
    "DELIVERED",
    "PAYMENT_FAILED",
    "CANCELLED",
]


def _render_order_list_cards(orders: list[dict]) -> None:
    """Affiche les commandes sous forme de cartes detaillees et securisees."""
    for order in orders[:25]:
        raw_status = str(order.get("status", "UNKNOWN"))
        badge = status_pill(raw_status, display_text=format_order_status_label(raw_status))
        total_label = format_eur(int(order.get("total_cents", 0) or 0))
        items = order.get("items") or []
        order_id = safe_text(order.get("id"))
        cust_id = safe_text(order.get("customer_id"))
        created_at = safe_text(format_iso_datetime(order.get("created_at")))

        st.markdown(
            f"""
            <div class="ld-card">
              <div class="ld-card-row">
                <div class="ld-card-title">Commande #{order_id} — Client #{cust_id}</div>
                <div>{badge}</div>
              </div>
              <div class="ld-muted">
                Montant : <strong>{total_label}</strong> | Articles : {len(items)}
                | Creee le : {created_at}
              </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        if items:
            with st.expander(f"Detail des articles — Commande #{order_id}"):
                item_rows = [
                    {
                        "Produit ID": item.get("product_id", "-"),
                        "Entrepot ID": item.get("warehouse_id", "-"),
                        "Quantite": item.get("quantity", 0),
                        "Prix unitaire": format_eur(item.get("unit_price_cents"))
                        if item.get("unit_price_cents") is not None
                        else "-",
                    }
                    for item in items
                ]
                st.dataframe(pd.DataFrame(item_rows), use_container_width=True, hide_index=True)

    if len(orders) > 25:
        st.caption(f"Affichage des 25 premieres commandes sur {len(orders)}. Passez en mode Tableau pour tout voir.")


def _render_order_table(orders: list[dict]) -> None:
    """Affiche les commandes sous forme de tableau triable."""
    rows = [
        {
            "Commande #": order.get("id"),
            "Client #": order.get("customer_id"),
            "Statut": format_order_status_label(str(order.get("status", ""))),
            "Articles": len(order.get("items") or []),
            "Total": format_eur(int(order.get("total_cents", 0) or 0)),
            "Creee le": format_iso_datetime(order.get("created_at")),
        }
        for order in orders
    ]
    st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)


def render_orders_tab(client: GatewayClient) -> None:
    """Affiche les KPIs commandes, la liste filtrable et le formulaire de creation Saga."""
    render_section_header(
        "Suivi des commandes",
        "Consultation filtree des commandes, orchestration Saga et garantie d'idempotence.",
    )

    col_status, col_customer, col_limit, col_view, col_refresh = st.columns([2.2, 1.8, 1.2, 1.4, 1.1])
    with col_status:
        selected_status = st.selectbox(
            "Statut",
            ORDER_STATUSES,
            index=0,
            format_func=format_order_status_label,
        )
    with col_customer:
        customer_filter = st.number_input("ID client (0 = tous)", min_value=0, value=0, step=1)
    with col_limit:
        limit = st.selectbox("Limite", [25, 50, 100], index=1)
    with col_view:
        view_mode = st.selectbox("Affichage", ["Cartes", "Tableau"], index=0)
    with col_refresh:
        st.markdown("<div style='height:1.75rem;'></div>", unsafe_allow_html=True)
        if st.button("Actualiser", key="refresh_orders", use_container_width=True):
            st.rerun()

    with st.spinner("Chargement des commandes..."):
        res = client.list_orders(
            status=selected_status,
            customer_id=int(customer_filter) if customer_filter > 0 else None,
            limit=int(limit),
        )

    if not res.ok:
        render_error_banner(res, context="la liste des commandes")
    else:
        orders = res.data if isinstance(res.data, list) else []
        paid_count = sum(1 for o in orders if o.get("status") == "PAID")
        failed_count = sum(1 for o in orders if o.get("status") == "PAYMENT_FAILED")
        revenue_cents = sum(int(o.get("total_cents", 0) or 0) for o in orders if o.get("status") == "PAID")
        success_rate = round((paid_count / len(orders)) * 100.0, 1) if orders else 0.0

        k1, k2, k3, k4, k5 = st.columns(5)
        k1.metric("Commandes affichees", len(orders))
        k2.metric("Payees", paid_count)
        k3.metric("Paiements refuses", failed_count)
        k4.metric("Montant encaisse", format_eur(revenue_cents))
        k5.metric("Taux de paiement", f"{success_rate:.1f} %")

        st.caption(f"Latence API Orders : {res.latency_ms} ms")

        if not orders:
            render_empty_state(
                "Aucune commande trouvee",
                "Modifiez les filtres de statut ou d'identifiant client pour elargir votre recherche.",
            )
        elif view_mode == "Tableau":
            _render_order_table(orders)
        else:
            _render_order_list_cards(orders)

    st.divider()
    with st.expander("Creer une commande (Demo Saga, Idempotence & Circuit Breaker)"):
        st.caption(
            "Conservez la meme Idempotency-Key sur deux soumissions consecutives pour verifier le rejeu "
            "idempotent (HTTP 200 au lieu de HTTP 201). Action reservee au role admin."
        )
        if "draft_idempotency_key" not in st.session_state:
            st.session_state["draft_idempotency_key"] = str(uuid4())

        with st.form("create_order_form"):
            c1, c2, c3, c4 = st.columns(4)
            customer_id = c1.number_input("ID Client", min_value=1, value=1, step=1)
            product_id = c2.number_input("ID Produit", min_value=1, value=1, step=1)
            warehouse_id = c3.number_input("ID Entrepot", min_value=1, value=1, step=1)
            quantity = c4.number_input("Quantite", min_value=1, value=1, step=1)

            idem_key = st.text_input(
                "Idempotency-Key",
                value=st.session_state["draft_idempotency_key"],
            )
            submit_order = st.form_submit_button("Passer la commande", use_container_width=True, type="primary")

        if st.button("Generer une nouvelle Idempotency-Key", key="regen_idem_key"):
            st.session_state["draft_idempotency_key"] = str(uuid4())
            st.rerun()

        if submit_order:
            cleaned_key = idem_key.strip()
            if not cleaned_key:
                st.warning("L'en-tete Idempotency-Key est requis pour creer une commande.")
            else:
                with st.spinner("Execution de la Saga de commande..."):
                    create_res = client.create_order(
                        customer_id=int(customer_id),
                        items=[
                            {
                                "product_id": int(product_id),
                                "warehouse_id": int(warehouse_id),
                                "quantity": int(quantity),
                            }
                        ],
                        idempotency_key=cleaned_key,
                    )
                if create_res.ok and isinstance(create_res.data, dict):
                    data = create_res.data
                    replay_note = (
                        " (rejeu idempotent HTTP 200)"
                        if create_res.status_code == 200
                        else " (creee HTTP 201)"
                    )
                    st.success(
                        f"Commande #{data.get('id')} traitee{replay_note} — "
                        f"Statut : {format_order_status_label(str(data.get('status', '')))} — "
                        f"Total : {format_eur(int(data.get('total_cents', 0) or 0))} "
                        f"({create_res.latency_ms} ms)"
                    )
                else:
                    render_error_banner(create_res, context="la creation d'une commande")
