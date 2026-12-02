"""Onglet 4 : Logistique et entrepots (taux de remplissage et ruptures de stock proches)."""

import streamlit as st

from ..api_client import GatewayClient
from ..theme import status_pill


def render_logistics_tab(client: GatewayClient) -> None:
    """Affiche l'occupation des entrepots (alerte >= 90%) et la liste des produits en stock critique."""
    st.subheader("Logistique et entrepots")

    fill_res = client.get_warehouses_fill_rate()
    if not fill_res.ok:
        st.error(f"{fill_res.error_title} (HTTP {fill_res.status_code}) : {fill_res.error_detail}")
    else:
        warehouses = fill_res.data if isinstance(fill_res.data, list) else []
        if not warehouses:
            st.info("Aucun entrepot enregistre.")
        else:
            for wh in warehouses:
                pct = float(wh.get("fill_pct", 0.0))
                badge = status_pill(str(wh.get("status", "NORMAL")))
                st.markdown(
                    f"""
                    <div class="ld-card">
                      <div style="display:flex;justify-content:space-between;align-items:center;">
                        <div class="ld-card-title">{wh.get('name')} ({wh.get('city') or '-'})</div>
                        <div>{badge}</div>
                      </div>
                      <div class="ld-muted">
                        Occupation : <strong>{pct:.1f} %</strong>
                        ({wh.get('units_stored', 0)} / {wh.get('capacity_units', 0)} unites)
                      </div>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
                st.progress(min(max(pct / 100.0, 0.0), 1.0))

    st.divider()
    st.markdown("#### Produits bientot en rupture de stock")
    low_res = client.get_low_stock()
    if not low_res.ok:
        st.warning(f"Impossible de lire les alertes de stock : {low_res.error_detail}")
    else:
        alerts = low_res.data if isinstance(low_res.data, list) else []
        if not alerts:
            st.success("Aucun produit en situation de stock critique.")
        else:
            st.dataframe(alerts, use_container_width=True, hide_index=True)
