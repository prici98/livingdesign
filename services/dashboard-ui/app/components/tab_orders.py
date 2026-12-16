"""Onglet 2 : Suivi pagine des commandes clients, recherche et saisie manuelle."""

import math
from uuid import uuid4

import pandas as pd
import streamlit as st

from ..api_client import GatewayClient
from ..formatters import format_eur, format_iso_datetime, format_order_status_label, safe_text
from ..lookups import fetch_product_names_by_ids, fetch_product_options, fetch_warehouse_options
from ..theme import status_pill
from .ui_kit import can_current_user, render_empty_state, render_error_banner, render_section_header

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
PAGE_SIZE_OPTIONS = [20, 50, 100]


def _parse_positive_int(raw: str) -> tuple[int | None, bool]:
    """Parse une saisie numerique optionnelle (ex. '#1042' -> (1042, True), '' -> (None, True))."""
    cleaned = raw.strip().lstrip("#").strip()
    if not cleaned:
        return None, True
    if cleaned.isdigit() and int(cleaned) >= 1:
        return int(cleaned), True
    return None, False


def _render_order_list_cards(orders: list[dict], product_names: dict[int, str]) -> None:
    """Affiche les commandes de la page sous forme de cartes (reference, client, date, articles, montant, statut)."""
    for order in orders:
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
                        "Quantité": int(item.get("quantity", 0) or 0),
                        "Prix unitaire": format_eur(item.get("unit_price_cents"))
                        if item.get("unit_price_cents") is not None
                        else "-",
                    }
                    for item in items
                ]
                st.dataframe(pd.DataFrame(item_rows), use_container_width=True, hide_index=True)


def _render_pagination_bar(*, current_page: int, total_pages: int, has_next: bool, key_prefix: str) -> None:
    """Affiche les controles de navigation entre pages (Precedente / Page X sur Y / Suivante)."""
    if total_pages <= 1 and not has_next and current_page == 0:
        return
    st.write("")
    p_prev, p_info, p_next = st.columns([1.3, 3.0, 1.3])
    with p_prev:
        if st.button(
            "Page précédente",
            key=f"{key_prefix}_prev",
            disabled=current_page <= 0,
            use_container_width=True,
        ):
            st.session_state["orders_page"] = max(0, current_page - 1)
            st.rerun()
    with p_info:
        st.markdown(
            f"<div style='text-align:center;padding-top:0.45rem;' class='ld-muted'>"
            f"Page <strong>{current_page + 1}</strong> sur <strong>{total_pages}</strong>"
            f"</div>",
            unsafe_allow_html=True,
        )
    with p_next:
        if st.button(
            "Page suivante",
            key=f"{key_prefix}_next",
            disabled=not has_next,
            use_container_width=True,
        ):
            st.session_state["orders_page"] = current_page + 1
            st.rerun()


def _build_orders_dataframe(orders: list[dict]) -> pd.DataFrame:
    """Construit un DataFrame des commandes conforme a la spec (reference, client, montant, date, statut)."""
    rows = [
        {
            "Référence": f"#{order.get('id')}" if order.get("id") is not None else "-",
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
    """Affiche les KPIs commandes, la liste paginee filtrable et le formulaire de creation par nom."""
    render_section_header(
        "Suivi des commandes",
        "Consultation paginée des commandes clients, recherche par référence et saisie manuelle.",
    )

    c_ref, c_cust, c_status, c_size, c_view, c_refresh = st.columns([1.4, 1.2, 2.0, 1.1, 1.3, 1.1])
    with c_ref:
        raw_order_ref = st.text_input("N° commande", placeholder="ex. 1042", key="orders_search_ref")
    with c_cust:
        raw_customer = st.text_input("N° client", placeholder="ex. 1", key="orders_filter_customer")
    with c_status:
        selected_status = st.selectbox(
            "Statut",
            ORDER_STATUSES,
            index=0,
            format_func=format_order_status_label,
        )
    with c_size:
        page_size = int(st.selectbox("Par page", PAGE_SIZE_OPTIONS, index=0, key="orders_page_size"))
    with c_view:
        view_mode = st.selectbox("Affichage", ["Cartes", "Tableau"], index=0)
    with c_refresh:
        st.markdown("<div style='height:1.75rem;'></div>", unsafe_allow_html=True)
        if st.button("Actualiser", key="refresh_orders", use_container_width=True):
            st.rerun()

    order_ref_id, ref_valid = _parse_positive_int(raw_order_ref)
    customer_filter_id, cust_valid = _parse_positive_int(raw_customer)
    if not ref_valid:
        st.warning("Saisissez un numéro de commande valide (chiffres uniquement, ex. 1042).")
        return
    if not cust_valid:
        st.warning("Saisissez un numéro de client valide (chiffres uniquement, ex. 1).")
        return

    filter_sig = (order_ref_id, customer_filter_id, selected_status, page_size)
    if st.session_state.get("orders_filter_sig") != filter_sig:
        st.session_state["orders_filter_sig"] = filter_sig
        st.session_state["orders_page"] = 0

    current_page = int(st.session_state.get("orders_page", 0))
    offset = current_page * page_size

    with st.spinner("Chargement des commandes..."):
        if order_ref_id is not None:
            res = client.get_order(order_ref_id)
        else:
            res = client.list_orders(
                status=selected_status,
                customer_id=customer_filter_id,
                limit=page_size,
                offset=offset,
            )

    orders: list[dict] = []
    lookup_cache: dict = st.session_state.setdefault("lookup_cache", {})
    product_options = fetch_product_options(client, limit=100, cache=lookup_cache) if res.ok else []
    product_names = {opt.product_id: opt.name for opt in product_options}

    if not res.ok:
        if order_ref_id is not None and res.status_code == 404:
            render_empty_state(
                f"Commande #{order_ref_id} introuvable",
                "Vérifiez le numéro saisi ou effacez le champ pour parcourir toutes les commandes.",
            )
        else:
            render_error_banner(res, context="la liste des commandes")
    else:
        if order_ref_id is not None:
            orders = [res.data] if isinstance(res.data, dict) else []
            total_orders = len(orders)
        else:
            orders = res.data if isinstance(res.data, list) else []
            total_orders = res.total_count if res.total_count is not None else (offset + len(orders))

        total_pages = max(1, math.ceil(total_orders / page_size)) if total_orders > 0 else 1
        has_next = (
            (current_page + 1) < total_pages
            if res.total_count is not None
            else (order_ref_id is None and len(orders) == page_size)
        )

        # Resout en un seul appel les noms des produits presents sur la page courante.
        missing_pids = [
            int(item.get("product_id", 0) or 0)
            for order in orders
            for item in (order.get("items") or [])
            if int(item.get("product_id", 0) or 0) not in product_names
        ]
        if missing_pids:
            product_names.update(fetch_product_names_by_ids(client, missing_pids))

        paid_statuses = {"PAID", "PREPARING", "SHIPPED", "DELIVERED"}
        page_paid = sum(1 for o in orders if o.get("status") in paid_statuses)
        page_failed = sum(1 for o in orders if o.get("status") == "PAYMENT_FAILED")
        page_revenue_cents = sum(
            int(o.get("total_cents", 0) or 0) for o in orders if o.get("status") in paid_statuses
        )
        page_rate = round((page_paid / len(orders)) * 100.0, 1) if orders else 0.0

        has_global_kpis = order_ref_id is None and res.paid_count is not None
        global_paid = res.paid_count if has_global_kpis and res.paid_count is not None else page_paid
        global_failed = res.failed_count if has_global_kpis and res.failed_count is not None else page_failed
        global_revenue_cents = (
            res.paid_revenue_cents
            if has_global_kpis and res.paid_revenue_cents is not None
            else page_revenue_cents
        )
        global_rate = round((global_paid / total_orders) * 100.0, 1) if total_orders > 0 else 0.0

        k1, k2, k3, k4, k5 = st.columns(5)
        k1.metric("Commandes (total)", total_orders, delta=f"{len(orders)} sur cette page")
        k2.metric(
            "Payées (total)" if has_global_kpis else "Payées (page)",
            global_paid,
            delta=f"{page_paid} sur cette page" if has_global_kpis else None,
        )
        k3.metric(
            "Refusées (total)" if has_global_kpis else "Refusées (page)",
            global_failed,
            delta=f"{page_failed} sur cette page" if has_global_kpis else None,
        )
        k4.metric(
            "Montant encaissé (total)" if has_global_kpis else "Montant (page)",
            format_eur(global_revenue_cents),
            delta=f"{format_eur(page_revenue_cents)} sur cette page" if has_global_kpis else None,
        )
        k5.metric(
            "Taux de paiement",
            f"{global_rate:.1f} %",
            delta=f"{page_rate:.1f} % sur cette page" if has_global_kpis else None,
        )

        info_col, export_col = st.columns([4, 1.3])
        with info_col:
            if order_ref_id is not None:
                st.caption(f"Résultat pour la commande #{order_ref_id}")
            else:
                start_idx = offset + 1 if orders else 0
                end_idx = offset + len(orders)
                st.caption(
                    f"Commandes {start_idx} à {end_idx} sur {total_orders} — "
                    f"page {current_page + 1} / {total_pages}"
                )
        with export_col:
            if orders:
                csv_bytes = _build_orders_dataframe(orders).to_csv(index=False).encode("utf-8-sig")
                st.download_button(
                    "Exporter la page (CSV)",
                    data=csv_bytes,
                    file_name=f"livingdesign_commandes_p{current_page + 1}.csv",
                    mime="text/csv",
                    use_container_width=True,
                )

        if not orders:
            render_empty_state(
                "Aucune commande trouvée",
                "Modifiez les filtres pour afficher d'autres commandes.",
            )
        elif view_mode == "Tableau":
            _render_order_table(orders)
        else:
            _render_order_list_cards(orders, product_names)

        if order_ref_id is None:
            _render_pagination_bar(
                current_page=current_page,
                total_pages=total_pages,
                has_next=has_next,
                key_prefix="orders_pg",
            )

    if not can_current_user({"admin"}):
        return

    st.divider()
    with st.expander("Enregistrer une nouvelle commande"):
        st.caption(
            "Plafond de paiement par carte : 3 000,00 EUR. "
            "Au-delà, le paiement est refusé et les articles restent disponibles en stock."
        )

        if not product_options:
            product_options = fetch_product_options(client, limit=100, cache=lookup_cache)
        warehouse_options = fetch_warehouse_options(client, cache=lookup_cache)

        if not product_options or not warehouse_options:
            st.info(
                "Votre profil ne permet pas de charger la liste des produits et des entrepôts "
                "pour enregistrer une commande."
            )
            return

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
                "Entrepôt d'expédition",
                warehouse_options,
                format_func=lambda opt: opt.label,
            )
            quantity = c3.number_input("Quantité", min_value=1, value=1, step=1)
            submit_order = st.form_submit_button("Passer la commande", use_container_width=True, type="primary")

        if submit_order:
            with st.spinner("Enregistrement de la commande en cours..."):
                create_res = client.create_order(
                    customer_id=default_customer_id,
                    items=[
                        {
                            "product_id": selected_product.product_id,
                            "warehouse_id": selected_warehouse.warehouse_id,
                            "quantity": int(quantity),
                        }
                    ],
                    idempotency_key=str(uuid4()),
                )
            if create_res.ok and isinstance(create_res.data, dict):
                data = create_res.data
                st.success(
                    f"Commande enregistrée — {selected_product.name} x{int(quantity)} "
                    f"depuis {selected_warehouse.name} — "
                    f"Statut : {format_order_status_label(str(data.get('status', '')))} — "
                    f"Total : {format_eur(int(data.get('total_cents', 0) or 0))}."
                )
            else:
                render_error_banner(create_res, context="la création d'une commande")
