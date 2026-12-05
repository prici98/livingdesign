"""Onglet 2 : Suivi des commandes et demonstration interactive Saga / Idempotence."""

from uuid import uuid4

import streamlit as st

from ..api_client import GatewayClient
from ..theme import format_eur, status_pill
from .error_banner import render_api_error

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


def render_orders_tab(client: GatewayClient) -> None:
    """Affiche les KPIs commandes, le tableau filtrable et le formulaire de creation Saga."""
    st.subheader("Suivi des commandes")

    col_status, col_customer, col_refresh = st.columns([2, 2, 1])
    with col_status:
        selected_status = st.selectbox("Filtrer par statut", ORDER_STATUSES, index=0)
    with col_customer:
        customer_filter = st.number_input("ID client (0 = tous)", min_value=0, value=0, step=1)
    with col_refresh:
        st.write("")
        st.write("")
        st.button("Actualiser", key="refresh_orders", use_container_width=True)

    res = client.list_orders(
        status=selected_status,
        customer_id=int(customer_filter) if customer_filter > 0 else None,
        limit=50,
    )

    if not res.ok:
        render_api_error(res, context="le suivi des commandes")
    else:
        orders = res.data if isinstance(res.data, list) else []
        paid_count = sum(1 for o in orders if o.get("status") == "PAID")
        failed_count = sum(1 for o in orders if o.get("status") == "PAYMENT_FAILED")
        revenue_cents = sum(o.get("total_cents", 0) for o in orders if o.get("status") == "PAID")

        k1, k2, k3, k4 = st.columns(4)
        k1.metric("Commandes affichees", len(orders))
        k2.metric("Payees (PAID)", paid_count)
        k3.metric("Paiements refuses", failed_count)
        k4.metric("Montant encaisse", format_eur(revenue_cents))

        if not orders:
            st.info("Aucune commande ne correspond aux filtres actuels.")
        else:
            for order in orders[:25]:
                badge = status_pill(str(order.get("status", "UNKNOWN")))
                total_label = format_eur(int(order.get("total_cents", 0)))
                items = order.get("items", [])
                order_id = order.get("id")
                cust_id = order.get("customer_id")
                created_at = order.get("created_at", "-")
                st.markdown(
                    f"""
                    <div class="ld-card">
                      <div style="display:flex;justify-content:space-between;align-items:center;">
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

    st.divider()
    with st.expander("Creer une commande (Demo Saga, Idempotence & Circuit Breaker)"):
        if "draft_idempotency_key" not in st.session_state:
            st.session_state["draft_idempotency_key"] = str(uuid4())

        with st.form("create_order_form"):
            c1, c2, c3, c4 = st.columns(4)
            customer_id = c1.number_input("ID Client", min_value=1, value=1, step=1)
            product_id = c2.number_input("ID Produit", min_value=1, value=1, step=1)
            warehouse_id = c3.number_input("ID Entrepot", min_value=1, value=1, step=1)
            quantity = c4.number_input("Quantite", min_value=1, value=1, step=1)

            idem_key = st.text_input(
                "Idempotency-Key (conserver la meme cle pour tester le rejeu HTTP 200)",
                value=st.session_state["draft_idempotency_key"],
            )
            submit_order = st.form_submit_button("Passer la commande", use_container_width=True)

        if st.button("Generer une nouvelle Idempotency-Key"):
            st.session_state["draft_idempotency_key"] = str(uuid4())
            st.rerun()

        if submit_order:
            create_res = client.create_order(
                customer_id=int(customer_id),
                items=[
                    {
                        "product_id": int(product_id),
                        "warehouse_id": int(warehouse_id),
                        "quantity": int(quantity),
                    }
                ],
                idempotency_key=idem_key.strip(),
            )
            if create_res.ok:
                data = create_res.data
                replay_note = " (rejeu idempotent HTTP 200)" if create_res.status_code == 200 else " (HTTP 201)"
                st.success(
                    f"Commande #{data.get('id')} traitee{replay_note} — "
                    f"Statut : {data.get('status')} — Total : {format_eur(int(data.get('total_cents', 0)))} "
                    f"({create_res.latency_ms} ms)"
                )
            else:
                st.error(
                    f"{create_res.error_title} (HTTP {create_res.status_code}) : {create_res.error_detail}"
                )
