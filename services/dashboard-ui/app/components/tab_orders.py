"""Onglet 2 : Suivi des commandes et demonstration interactive Saga / Idempotence."""

from uuid import uuid4

import pandas as pd
import streamlit as st

from ..api_client import GatewayClient
from ..formatters import format_eur, format_iso_datetime, format_order_status_label, safe_text
from ..lookups import fetch_product_names_by_ids, fetch_product_options, fetch_warehouse_options
from ..theme import status_pill
from .ui_kit import render_empty_state, render_error_banner, render_rbac_hint, render_section_header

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


def _render_order_list_cards(orders: list[dict], product_names: dict[int, str]) -> None:
    """Affiche les commandes sous forme de cartes (reference, client, date, articles, montant, statut)."""
    for order in orders[:25]:
        order_ref = safe_text(order.get("id"), fallback="-")
        customer_ref = safe_text(order.get("customer_id"), fallback="-")
        raw_status = str(order.get("status", "UNKNOWN"))
        badge = status_pill(raw_status, display_text=format_order_status_label(raw_status))
        total_label = format_eur(int(order.get("total_cents", 0) or 0))
        items = order.get("items") or []
        created_at = safe_text(format_iso_datetime(order.get("created_at")))
        article_label = "article" if len(items) <= 1 else "articles"

        st.markdown(
            f"""
            <div class="ld-card">
              <div class="ld-card-row">
                <div class="ld-card-title">Commande #{order_ref} — {total_label}</div>
                <div>{badge}</div>
              </div>
              <div class="ld-muted">Client #{customer_ref} · {created_at} · {len(items)} {article_label}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        if items:
            with st.expander(f"Voir les articles ({len(items)}) — Commande #{order_ref}"):
                item_rows = [
                    {
                        "Produit": product_names.get(int(item.get("product_id", 0) or 0), "Article du catalogue"),
                        "Quantite": int(item.get("quantity", 0) or 0),
                        "Prix unitaire": format_eur(item.get("unit_price_cents"))
                        if item.get("unit_price_cents") is not None
                        else "-",
                    }
                    for item in items
                ]
                st.dataframe(pd.DataFrame(item_rows), use_container_width=True, hide_index=True)

    if len(orders) > 25:
        st.caption(f"Affichage des 25 premieres commandes sur {len(orders)}. Passez en mode Tableau pour tout voir.")


def _build_orders_dataframe(orders: list[dict]) -> pd.DataFrame:
    """Construit un DataFrame des commandes conforme a la spec (reference, client, montant, date, statut)."""
    rows = [
        {
            "Reference": f"#{order.get('id')}" if order.get("id") is not None else "-",
            "Client": f"Client #{order.get('customer_id')}" if order.get("customer_id") is not None else "-",
            "Date": format_iso_datetime(order.get("created_at")),
            "Statut": format_order_status_label(str(order.get("status", ""))),
            "Articles": len(order.get("items") or []),
            "Montant": format_eur(int(order.get("total_cents", 0) or 0)),
        }
        for order in orders
    ]
    return pd.DataFrame(rows)


def _render_order_table(orders: list[dict]) -> None:
    """Affiche les commandes sous forme de tableau triable."""
    st.dataframe(_build_orders_dataframe(orders), use_container_width=True, hide_index=True)


def render_orders_tab(client: GatewayClient) -> None:
    """Affiche les KPIs commandes, la liste filtrable et le formulaire de creation par nom."""
    render_section_header(
        "Suivi des commandes",
        "Consultation filtree des commandes, orchestration Saga et garantie d'idempotence.",
    )

    col_status, col_limit, col_view, col_refresh = st.columns([2.6, 1.3, 1.5, 1.1])
    with col_status:
        selected_status = st.selectbox(
            "Statut",
            ORDER_STATUSES,
            index=0,
            format_func=format_order_status_label,
        )
    with col_limit:
        limit = st.selectbox("Limite", [25, 50, 100], index=1)
    with col_view:
        view_mode = st.selectbox("Affichage", ["Cartes", "Tableau"], index=0)
    with col_refresh:
        st.markdown("<div style='height:1.75rem;'></div>", unsafe_allow_html=True)
        if st.button("Actualiser", key="refresh_orders", use_container_width=True):
            st.rerun()

    with st.spinner("Chargement des commandes..."):
        res = client.list_orders(status=selected_status, limit=int(limit))

    orders: list[dict] = []
    lookup_cache: dict = st.session_state.setdefault("lookup_cache", {})
    product_options = fetch_product_options(client, limit=100, cache=lookup_cache) if res.ok else []
    product_names = {opt.product_id: opt.name for opt in product_options}

    if not res.ok:
        render_error_banner(res, context="la liste des commandes")
    else:
        orders = res.data if isinstance(res.data, list) else []
        # Resout en un seul appel GraphQL les noms des produits presents dans les 25 commandes affichees.
        missing_pids = [
            int(item.get("product_id", 0) or 0)
            for order in orders[:25]
            for item in (order.get("items") or [])
            if int(item.get("product_id", 0) or 0) not in product_names
        ]
        if missing_pids:
            product_names.update(fetch_product_names_by_ids(client, missing_pids))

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

        info_col, export_col = st.columns([4, 1.3])
        with info_col:
            st.caption(f"Latence API Orders : {res.latency_ms} ms")
        with export_col:
            if orders:
                csv_bytes = _build_orders_dataframe(orders).to_csv(index=False).encode("utf-8-sig")
                st.download_button(
                    "Exporter en CSV",
                    data=csv_bytes,
                    file_name="livingdesign_commandes.csv",
                    mime="text/csv",
                    use_container_width=True,
                )

        if not orders:
            render_empty_state(
                "Aucune commande trouvee",
                "Modifiez le filtre de statut pour afficher d'autres commandes.",
            )
        elif view_mode == "Tableau":
            _render_order_table(orders)
        else:
            _render_order_list_cards(orders, product_names)

    st.divider()
    with st.expander("Creer une commande (Saga & Idempotence)"):
        render_rbac_hint({"admin"}, action_label="la creation de commande")
        st.caption(
            "La cle d'idempotence est generee automatiquement pour chaque nouvelle commande. "
            "Plafond de paiement : 3 000,00 EUR (au-dela, la Saga refuse le paiement et libere le stock)."
        )

        if not product_options:
            product_options = fetch_product_options(client, limit=100, cache=lookup_cache)
        warehouse_options = fetch_warehouse_options(client, cache=lookup_cache)

        if not product_options or not warehouse_options:
            st.info(
                "Connectez-vous dans le panneau lateral pour charger automatiquement les produits "
                "et les entrepots disponibles."
            )
            return

        keep_key_demo = st.checkbox(
            "Mode demo : conserver la cle d'idempotence (tester le rejeu HTTP 200)",
            value=False,
            key="orders_demo_keep_idem_key",
        )
        if "draft_idempotency_key" not in st.session_state:
            st.session_state["draft_idempotency_key"] = str(uuid4())

        # Utilise un client existant en base (sans exposer d'ID technique dans le formulaire).
        default_customer_id = int(orders[0].get("customer_id", 1) or 1) if orders else 1

        with st.form("create_order_form"):
            c1, c2, c3 = st.columns([3, 2.2, 1.1])
            selected_product = c1.selectbox(
                "Produit",
                product_options,
                format_func=lambda opt: opt.label,
            )
            selected_warehouse = c2.selectbox(
                "Entrepot d'expedition",
                warehouse_options,
                format_func=lambda opt: opt.label,
            )
            quantity = c3.number_input("Quantite", min_value=1, value=1, step=1)

            if keep_key_demo:
                idem_key = st.text_input(
                    "Cle d'idempotence (Idempotency-Key)",
                    value=st.session_state["draft_idempotency_key"],
                )
            else:
                idem_key = ""

            submit_order = st.form_submit_button("Passer la commande", use_container_width=True, type="primary")

        if keep_key_demo and st.button("Generer une nouvelle cle d'idempotence", key="regen_idem_key"):
            st.session_state["draft_idempotency_key"] = str(uuid4())
            st.rerun()

        if submit_order:
            effective_key = idem_key.strip() if keep_key_demo else str(uuid4())
            if not effective_key:
                st.warning("La cle d'idempotence est requise en mode demo.")
            else:
                with st.spinner("Execution de la Saga de commande..."):
                    create_res = client.create_order(
                        customer_id=default_customer_id,
                        items=[
                            {
                                "product_id": selected_product.product_id,
                                "warehouse_id": selected_warehouse.warehouse_id,
                                "quantity": int(quantity),
                            }
                        ],
                        idempotency_key=effective_key,
                    )
                if create_res.ok and isinstance(create_res.data, dict):
                    data = create_res.data
                    replay_note = (
                        " (rejeu idempotent HTTP 200)"
                        if create_res.status_code == 200
                        else " (creee HTTP 201)"
                    )
                    st.success(
                        f"Commande traitee{replay_note} — {selected_product.name} x{int(quantity)} "
                        f"depuis {selected_warehouse.name} — "
                        f"Statut : {format_order_status_label(str(data.get('status', '')))} — "
                        f"Total : {format_eur(int(data.get('total_cents', 0) or 0))} "
                        f"({create_res.latency_ms} ms)"
                    )
                else:
                    render_error_banner(create_res, context="la creation d'une commande")
