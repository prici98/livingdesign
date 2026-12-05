"""Onglet 4 : Logistique et entrepots (taux de remplissage et ruptures de stock proches)."""

import pandas as pd
import streamlit as st

from ..api_client import GatewayClient
from ..formatters import safe_text
from ..lookups import fetch_product_names_by_ids
from ..theme import status_pill
from .ui_kit import (
    render_empty_state,
    render_error_banner,
    render_progress_bar_html,
    render_section_header,
)


def render_logistics_tab(client: GatewayClient) -> None:
    """Affiche l'occupation des entrepots (alerte >= 90%) et la liste des produits en stock critique."""
    top_left, top_right = st.columns([5, 1])
    with top_left:
        render_section_header(
            "Logistique et entrepots",
            "Taux de remplissage des sites, alertes de saturation (>= 90 %) et ruptures imminentes.",
        )
    with top_right:
        if st.button("Actualiser", key="refresh_logistics", use_container_width=True):
            st.rerun()

    with st.spinner("Chargement des donnees logistiques..."):
        fill_res = client.get_warehouses_fill_rate()
        low_res = client.get_low_stock()

    warehouses = fill_res.data if (fill_res.ok and isinstance(fill_res.data, list)) else []
    low_stock_alerts = low_res.data if (low_res.ok and isinstance(low_res.data, list)) else []

    if fill_res.ok and warehouses:
        total_stored = sum(int(w.get("units_stored", 0) or 0) for w in warehouses)
        total_capacity = sum(int(w.get("capacity_units", 0) or 0) for w in warehouses)
        global_pct = round((total_stored / total_capacity) * 100.0, 1) if total_capacity > 0 else 0.0
        saturated_count = sum(1 for w in warehouses if float(w.get("fill_pct", 0.0) or 0.0) >= 90.0)

        k1, k2, k3, k4 = st.columns(4)
        k1.metric("Entrepots actifs", len(warehouses))
        capacity_delta = f"{total_stored:,} / {total_capacity:,}".replace(",", " ")
        k2.metric("Occupation globale", f"{global_pct:.1f} %", delta=capacity_delta)
        k3.metric("Sites en alerte (>= 90 %)", saturated_count)
        k4.metric("Articles en stock critique", len(low_stock_alerts) if low_res.ok else "-")

        st.write("")
        st.markdown("#### Occupation par entrepot")
        cols = st.columns(2, gap="medium")
        for idx, wh in enumerate(warehouses):
            pct = float(wh.get("fill_pct", 0.0) or 0.0)
            raw_status = str(wh.get("status", "SATURATION_PROCHE" if pct >= 90.0 else "NORMAL"))
            badge = status_pill(raw_status)
            name = safe_text(wh.get("name"), "Entrepot")
            city = safe_text(wh.get("city"), "-")
            units_stored = int(wh.get("units_stored", 0) or 0)
            capacity = int(wh.get("capacity_units", 0) or 0)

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
                        ({units_stored:,} / {capacity:,} unites)
                      </div>
                      {render_progress_bar_html(pct, warn_at=75.0, danger_at=90.0)}
                    </div>
                    """.replace(",", " "),
                    unsafe_allow_html=True,
                )
    elif not fill_res.ok:
        render_error_banner(fill_res, context="le taux de remplissage des entrepots")
    else:
        render_empty_state(
            "Aucun entrepot enregistre",
            "Executez le script de seed PostgreSQL pour peupler les entrepots et les niveaux de stock.",
        )

    st.divider()
    st.markdown("#### Produits bientot en rupture de stock")
    if not low_res.ok:
        render_error_banner(low_res, context="les alertes de rupture de stock")
    elif not low_stock_alerts:
        render_empty_state(
            "Aucun stock critique",
            "Tous les produits disposent actuellement d'un niveau de stock superieur au seuil d'alerte.",
        )
    else:
        name_cache: dict[int, str] = st.session_state.setdefault("product_name_cache", {})
        missing_ids = [
            int(row.get("product_id", 0) or 0)
            for row in low_stock_alerts
            if int(row.get("product_id", 0) or 0) not in name_cache
        ]
        if missing_ids:
            with st.spinner("Resolution des noms de produits..."):
                name_cache.update(fetch_product_names_by_ids(client, missing_ids))

        formatted_rows = []
        for row in low_stock_alerts:
            pid = int(row.get("product_id", 0) or 0)
            available = int(row.get("available", 0) or 0)
            threshold = int(row.get("threshold", 0) or 0)
            formatted_rows.append(
                {
                    "Produit": name_cache.get(pid, "Article du catalogue"),
                    "Stock disponible": available,
                    "Seuil d'alerte": threshold,
                    "Etat": "Rupture totale" if available <= 0 else "Stock critique",
                }
            )

        df_low = pd.DataFrame(formatted_rows)
        search_low = st.text_input(
            "Rechercher un produit en alerte",
            placeholder="ex. BILLY, MALM, Rupture...",
            key="filter_low_stock",
        )
        if search_low.strip():
            needle = search_low.strip().lower()
            mask = df_low.astype(str).apply(lambda col: col.str.lower().str.contains(needle, regex=False)).any(axis=1)
            df_low = df_low[mask]

        if df_low.empty:
            render_empty_state(
                "Aucune alerte ne correspond au filtre",
                "Effacez le champ de recherche pour afficher toutes les alertes de stock critique.",
            )
        else:
            info_col, export_col = st.columns([4, 1.3])
            with info_col:
                st.caption(f"{len(df_low)} produit(s) en alerte de stock — latence API : {low_res.latency_ms} ms")
            with export_col:
                csv_bytes = df_low.to_csv(index=False).encode("utf-8-sig")
                st.download_button(
                    "Exporter en CSV",
                    data=csv_bytes,
                    file_name="livingdesign_ruptures_stock.csv",
                    mime="text/csv",
                    use_container_width=True,
                )
            st.dataframe(df_low, use_container_width=True, hide_index=True)
