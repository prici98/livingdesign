"""Onglet 1 : Vue d'ensemble temps reel (branche sur GET /api/v1/dashboard/summary du Lot A)."""

import streamlit as st

from ..api_client import GatewayClient
from ..theme import format_eur, status_pill


def render_overview_tab(client: GatewayClient) -> None:
    """Affiche les indicateurs temps reel du jour et les alertes recentes (schema analytics)."""
    st.subheader("Vue d'ensemble temps reel")

    res = client.get_dashboard_summary()
    if not res.ok:
        st.info(
            "L'endpoint GET /api/v1/dashboard/summary (Lot A — Spark Streaming -> analytics) "
            "n'est pas encore joignable. Les indicateurs temps reel s'afficheront automatiquement des qu'il sera actif."
        )
        return

    summary = res.data if isinstance(res.data, dict) else {}
    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Commandes du jour", summary.get("orders_today", 0))
    k2.metric("Chiffre d'affaires", format_eur(int(summary.get("revenue_cents_today", 0))))
    k3.metric("Panier moyen", format_eur(int(summary.get("avg_basket_cents", 0))))
    k4.metric("Alertes actives", len(summary.get("alerts", [])))

    alerts = summary.get("alerts", [])
    if alerts:
        st.markdown("#### Alertes temps reel recentes")
        for alert in alerts[:10]:
            badge = status_pill(str(alert.get("severity", "WARNING")))
            st.markdown(
                f"""
                <div class="ld-card">
                  <div style="display:flex;justify-content:space-between;align-items:center;">
                    <div class="ld-card-title">{alert.get('alert_type')} — {alert.get('message')}</div>
                    <div>{badge}</div>
                  </div>
                  <div class="ld-muted">Detectee le : {alert.get('detected_at', '-')}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )
