"""Onglet 1 : Vue d'ensemble temps reel (branche sur GET /api/v1/dashboard/summary du Lot A)."""

import streamlit as st

from ..api_client import GatewayClient
from ..summary_mapper import parse_dashboard_summary
from ..theme import format_eur, status_pill


def render_overview_tab(client: GatewayClient) -> None:
    """Affiche les indicateurs temps reel du jour, la tendance 1h et les alertes recentes."""
    st.subheader("Vue d'ensemble temps reel")

    res = client.get_dashboard_summary()
    if not res.ok:
        if res.status_code in (401, 403):
            st.warning(f"{res.error_title} (HTTP {res.status_code}) : {res.error_detail}")
        else:
            st.info(
                "L'endpoint GET /api/v1/dashboard/summary (Lot A — Spark Streaming -> analytics) "
                "n'est pas encore joignable. Les indicateurs temps reel s'afficheront des qu'il sera actif."
            )
        return

    metrics = parse_dashboard_summary(res.data)
    if metrics.data_freshness_seconds is not None:
        st.caption(f"Fraicheur des donnees temps reel : il y a {metrics.data_freshness_seconds:.1f} s")

    k1, k2, k3, k4, k5 = st.columns(5)
    k1.metric("Commandes du jour", metrics.orders_today)
    k2.metric("Chiffre d'affaires", format_eur(metrics.revenue_cents_today))
    k3.metric("Panier moyen", format_eur(metrics.avg_basket_cents))
    k4.metric("Taux d'echec paiement", f"{metrics.payment_failure_rate_pct:.1f} %")
    k5.metric("Alertes actives", len(metrics.alerts))

    col_left, col_right = st.columns(2)
    with col_left:
        st.markdown("#### Commandes sur la derniere heure")
        if metrics.last_hour:
            st.dataframe(metrics.last_hour, use_container_width=True, hide_index=True)
        else:
            st.info("Aucune commande enregistree sur la derniere heure.")

    with col_right:
        st.markdown("#### Categories les plus vues (1 h)")
        if metrics.top_categories_last_hour:
            st.dataframe(metrics.top_categories_last_hour, use_container_width=True, hide_index=True)
        else:
            st.info("Aucune vue de categorie enregistree sur la derniere heure.")

    if metrics.alert_latency:
        st.markdown("#### Delai de detection des alertes (secondes)")
        st.dataframe(metrics.alert_latency, use_container_width=True, hide_index=True)

    if metrics.alerts:
        st.markdown("#### Alertes temps reel recentes")
        for alert in metrics.alerts[:10]:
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
