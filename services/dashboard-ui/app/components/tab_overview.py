"""Onglet 1 : Vue d'ensemble temps reel (branche sur GET /api/v1/dashboard/summary)."""

import pandas as pd
import streamlit as st

from ..api_client import GatewayClient
from ..auth_utils import OverviewPermissions, get_overview_permissions
from ..formatters import (
    format_alert_type_label,
    format_category_label,
    format_eur,
    format_iso_datetime,
    format_severity_label,
    format_warehouse_status_label,
    safe_text,
)
from ..lookups import fetch_product_names_by_ids
from ..summary_mapper import parse_dashboard_summary
from ..theme import status_pill
from .ui_kit import (
    render_chips_html,
    render_empty_state,
    render_error_banner,
    render_progress_bar_html,
    render_section_header,
)


def _freshness_badge(freshness_seconds: float | None) -> str:
    """Construit un badge de fraicheur clair indiquant l'age de la derniere mise a jour."""
    if freshness_seconds is None:
        return status_pill("INFO", display_text="En attente d'activite")
    if freshness_seconds < 60:
        return status_pill("FRAIS", display_text=f"Mis a jour il y a {freshness_seconds:.0f} s")
    if freshness_seconds < 300:
        return status_pill("WARNING", display_text=f"Derniere activite : il y a {freshness_seconds / 60:.0f} min")
    return status_pill("INFO", display_text=f"Derniere activite : il y a {freshness_seconds / 60:.0f} min")


def _overview_subtitle(perms: OverviewPermissions) -> str:
    """Retourne un sous-titre adapte au perimetre metier du profil connecte."""
    if perms.show_finance:
        return "Synthese journaliere, tendances de la derniere heure et alertes d'activite."
    if perms.show_orders_activity:
        return "Suivi logistique en direct : flux de commandes, stocks critiques et occupation des entrepots."
    return "Vue catalogue en direct : categories les plus consultees et produits en rupture de stock."


def _render_categories_chart(top_categories: list[dict]) -> None:
    """Affiche le graphique des categories les plus consultees sur la derniere heure."""
    st.markdown("#### Categories les plus consultees (1 h)")
    if top_categories:
        cat_rows = [
            {
                "Categorie": format_category_label(str(item.get("category", ""))),
                "Vues": int(item.get("views", 0) or 0),
            }
            for item in top_categories
        ]
        df_cat = pd.DataFrame(cat_rows).sort_values("Vues", ascending=False)
        st.bar_chart(df_cat.set_index("Categorie")[["Vues"]], color="#A47551", height=240)
        with st.expander("Voir le classement detaille"):
            st.dataframe(df_cat, use_container_width=True, hide_index=True)
    else:
        render_empty_state(
            "Aucune vue de categorie recente",
            "Les categories consultees s'afficheront ici des reception des evenements de navigation.",
        )


def _render_last_hour_orders_chart(last_hour: list[dict], *, show_revenue: bool) -> None:
    """Affiche la courbe de commandes de la derniere heure (avec CA uniquement si autorise)."""
    st.markdown("#### Activite de la derniere heure")
    if last_hour:
        rows = []
        for point in last_hour:
            row: dict[str, object] = {
                "Heure": format_iso_datetime(str(point.get("window_start", "")), short=True),
                "Commandes": int(point.get("orders", 0) or 0),
            }
            if show_revenue:
                row["CA (EUR)"] = round(int(point.get("revenue_cents", 0) or 0) / 100.0, 2)
            rows.append(row)
        df_hour = pd.DataFrame(rows)
        st.area_chart(df_hour.set_index("Heure")[["Commandes"]], color="#1E3A5F", height=240)
        with st.expander("Voir le detail par minute"):
            st.dataframe(df_hour, use_container_width=True, hide_index=True)
    else:
        render_empty_state(
            "Aucune activite sur la derniere heure",
            "Les nouvelles commandes apparaitront ici en direct des qu'une activite sera enregistree.",
        )


def _render_overview_body(client: GatewayClient, *, roles: tuple[str, ...]) -> None:
    """Charge et affiche les indicateurs temps reel filtres selon les droits du profil."""
    perms = get_overview_permissions(roles)
    subtitle = _overview_subtitle(perms)

    with st.spinner("Chargement des indicateurs en direct..."):
        res = client.get_dashboard_summary()
        low_res = client.get_low_stock() if perms.show_low_stock else None

    if not res.ok:
        render_section_header("Vue d'ensemble", subtitle)
        render_error_banner(res, context="la vue d'ensemble")
        return

    metrics = parse_dashboard_summary(res.data)
    low_stock_ok = low_res is not None and low_res.ok and isinstance(low_res.data, list)
    low_stock_items = low_res.data if low_stock_ok else []
    visible_alerts = (
        metrics.alerts
        if perms.show_order_alerts
        else [a for a in metrics.alerts if str(a.get("alert_type", "")).upper() == "LOW_STOCK"]
    )

    render_section_header(
        "Vue d'ensemble",
        subtitle,
        right_badge_html=_freshness_badge(metrics.data_freshness_seconds),
    )

    if perms.show_finance:
        k1, k2, k3, k4, k5 = st.columns(5)
        k1.metric("Commandes du jour", f"{metrics.orders_today}", delta=f"{metrics.paid_orders_today} payees")
        k2.metric("Chiffre d'affaires", format_eur(metrics.revenue_cents_today))
        k3.metric("Panier moyen", format_eur(metrics.avg_basket_cents))
        k4.metric("Taux d'echec paiement", f"{metrics.payment_failure_rate_pct:.1f} %")
        k5.metric("Produits en rupture", len(low_stock_items) if low_stock_ok else len(visible_alerts))
    elif perms.show_orders_activity:
        saturated_wh = sum(1 for wh in metrics.warehouses if float(wh.get("fill_pct", 0.0) or 0.0) >= 90.0)
        k1, k2, k3, k4 = st.columns(4)
        k1.metric("Commandes du jour", f"{metrics.orders_today}")
        k2.metric("Produits en rupture", len(low_stock_items) if low_stock_ok else "-")
        k3.metric("Entrepots en alerte (>= 90 %)", saturated_wh)
        k4.metric("Alertes actives", len(visible_alerts))
    else:
        total_cat_views = sum(int(item.get("views", 0) or 0) for item in metrics.top_categories_last_hour)
        k1, k2, k3 = st.columns(3)
        k1.metric("Produits en rupture", len(low_stock_items) if low_stock_ok else "-")
        k2.metric("Vues categories (1 h)", total_cat_views)
        k3.metric("Alertes stock actives", len(visible_alerts))

    st.write("")
    if perms.show_orders_activity and perms.show_catalog_views:
        col_left, col_right = st.columns(2, gap="medium")
        with col_left:
            _render_last_hour_orders_chart(metrics.last_hour, show_revenue=perms.show_finance)
        with col_right:
            _render_categories_chart(metrics.top_categories_last_hour)
    elif perms.show_catalog_views:
        _render_categories_chart(metrics.top_categories_last_hour)

    if perms.show_finance and metrics.alert_latency:
        st.markdown("#### Delai de detection des alertes (secondes)")
        latency_rows = [
            {
                "Type d'alerte": format_alert_type_label(row.get("alert_type")),
                "Nombre": int(row.get("alerts", 0) or 0),
                "Delai moyen (s)": round(float(row.get("avg_seconds", 0.0) or 0.0), 2),
                "Delai max (s)": round(float(row.get("max_seconds", 0.0) or 0.0), 2),
            }
            for row in metrics.alert_latency
        ]
        st.dataframe(pd.DataFrame(latency_rows), use_container_width=True, hide_index=True)

    if perms.show_low_stock and low_stock_items:
        st.markdown("#### Produits bientot en rupture de stock (apercu)")
        name_cache_low: dict[int, str] = st.session_state.setdefault("product_name_cache", {})
        top_low = low_stock_items[:5]
        missing_low_pids = [
            int(row.get("product_id", 0) or 0)
            for row in top_low
            if int(row.get("product_id", 0) or 0) not in name_cache_low
        ]
        if missing_low_pids:
            name_cache_low.update(fetch_product_names_by_ids(client, missing_low_pids))

        low_preview_rows = [
            {
                "Produit": name_cache_low.get(int(row.get("product_id", 0) or 0), "Article du catalogue"),
                "Stock disponible": int(row.get("available", 0) or 0),
                "Seuil d'alerte": int(row.get("threshold", 0) or 0),
                "Etat": "Rupture totale" if int(row.get("available", 0) or 0) <= 0 else "Stock critique",
            }
            for row in top_low
        ]
        st.dataframe(pd.DataFrame(low_preview_rows), use_container_width=True, hide_index=True)
        if len(low_stock_items) > 5:
            extra_hint = (
                " Consultez l'onglet 4 (Logistique) pour la liste complete et l'export CSV."
                if perms.show_warehouses
                else ""
            )
            st.caption(f"Affichage des 5 produits prioritaires sur {len(low_stock_items)}.{extra_hint}")

    st.markdown("#### Alertes temps reel recentes")
    if not visible_alerts:
        render_empty_state(
            "Aucune alerte active",
            "Tous les indicateurs surveilles sont actuellement dans leurs seuils normaux.",
        )
    else:
        name_cache: dict[int, str] = st.session_state.setdefault("product_name_cache", {})
        alert_pids = [
            int(a["product_id"])
            for a in visible_alerts[:10]
            if a.get("product_id") is not None and int(a["product_id"]) not in name_cache
        ]
        if alert_pids:
            name_cache.update(fetch_product_names_by_ids(client, alert_pids))

        for alert in visible_alerts[:10]:
            severity = str(alert.get("severity", "WARNING"))
            badge = status_pill(severity, display_text=format_severity_label(severity))
            alert_type = safe_text(format_alert_type_label(alert.get("alert_type")), "Alerte")
            message = safe_text(alert.get("message"), "Alerte detectee")
            detected_at = safe_text(format_iso_datetime(alert.get("detected_at")))

            meta_chips: list[str] = []
            if alert.get("product_id") is not None:
                pid = int(alert["product_id"])
                meta_chips.append(f"Produit : {name_cache.get(pid, 'Article du catalogue')}")
            if alert.get("value") is not None and alert.get("threshold") is not None:
                meta_chips.append(f"Valeur : {alert['value']} / Seuil : {alert['threshold']}")

            st.markdown(
                f"""
                <div class="ld-card">
                  <div class="ld-card-row">
                    <div class="ld-card-title">{alert_type} — {message}</div>
                    <div>{badge}</div>
                  </div>
                  <div class="ld-muted">Detectee le {detected_at}</div>
                  {render_chips_html(meta_chips)}
                </div>
                """,
                unsafe_allow_html=True,
            )

    if perms.show_warehouses and metrics.warehouses:
        st.markdown("#### Synthese d'occupation des entrepots")
        cols = st.columns(2)
        for idx, wh in enumerate(metrics.warehouses):
            pct = float(wh.get("fill_pct", 0.0) or 0.0)
            name = safe_text(wh.get("warehouse") or wh.get("name"), "Entrepot")
            city = safe_text(wh.get("city"), "-")
            raw_wh_status = str(wh.get("status", "NORMAL"))
            badge = status_pill(raw_wh_status, display_text=format_warehouse_status_label(raw_wh_status))
            with cols[idx % 2]:
                st.markdown(
                    f"""
                    <div class="ld-card">
                      <div class="ld-card-row">
                        <div class="ld-card-title">{name} ({city})</div>
                        <div>{badge}</div>
                      </div>
                      <div class="ld-muted">
                        Occupation : <strong>{pct:.1f} %</strong>
                        ({int(wh.get('units_stored', 0) or 0)} / {int(wh.get('capacity_units', 0) or 0)} unites)
                      </div>
                      {render_progress_bar_html(pct)}
                    </div>
                    """,
                    unsafe_allow_html=True,
                )


def render_overview_tab(client: GatewayClient, *, roles: tuple[str, ...] = ()) -> None:
    """Affiche la barre de controle temps reel (auto-actualisation 15 s) et la synthese filtree par role."""
    ctrl_left, ctrl_mid, ctrl_right = st.columns([3.5, 1.6, 1.1])
    with ctrl_left:
        st.caption("Indicateurs mis a jour en temps reel.")
    with ctrl_mid:
        auto_refresh = st.toggle("Actualisation auto (15 s)", value=False, key="overview_auto_refresh")
    with ctrl_right:
        if st.button("Actualiser", key="refresh_overview", use_container_width=True):
            st.rerun()

    if auto_refresh:
        @st.fragment(run_every=15)
        def _live_overview_fragment() -> None:
            _render_overview_body(client, roles=roles)

        _live_overview_fragment()
    else:
        _render_overview_body(client, roles=roles)
