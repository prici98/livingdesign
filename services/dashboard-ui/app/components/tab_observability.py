"""Onglet 5 : Observabilite plateforme (sante des services, latence, lien Grafana)."""

import streamlit as st
import streamlit.components.v1 as components

from ..api_client import GatewayClient
from ..config import DashboardConfig
from ..theme import status_pill

SERVICE_PROBES = [
    ("API Gateway (NGINX)", "/health"),
    ("Service Commandes (orders)", "/api/v1/orders?limit=1"),
    ("Service Stock (inventory)", "/api/v1/warehouses"),
    ("Service Catalogue (catalog)", "/api/graphql"),
    ("Service Tableau de bord (dashboard)", "/api/v1/dashboard/summary"),
]


def render_observability_tab(client: GatewayClient, config: DashboardConfig) -> None:
    """Affiche l'etat de sante en direct des composants et l'integration Grafana."""
    st.subheader("Observabilite plateforme")

    if st.button("Relancer les sondes de sante", key="probe_services"):
        st.rerun()

    results = []
    for label, path in SERVICE_PROBES:
        if path == "/api/graphql":
            res = client.query_catalog("query { categories }")
        else:
            res = client.probe_health(path)
        # Un 401/403 signifie que le service repond bien (simplement protege par RBAC)
        reachable = res.ok or res.status_code in (401, 403)
        results.append((label, path, reachable, res.status_code, res.latency_ms))

    healthy_count = sum(1 for _, _, ok, _, _ in results if ok)
    avg_latency = round(sum(lat for _, _, _, _, lat in results) / len(results), 1) if results else 0.0
    global_status = "OK" if healthy_count == len(results) else "DEGRADED"

    m1, m2, m3 = st.columns(3)
    m1.metric("Services joignables", f"{healthy_count} / {len(results)}")
    m2.metric("Latence moyenne", f"{avg_latency} ms")
    m3.markdown(f"**Statut global**<br>{status_pill(global_status)}", unsafe_allow_html=True)

    st.write("")
    for label, path, reachable, code, latency in results:
        badge = status_pill("HEALTHY" if reachable else "DEGRADED")
        code_text = f"HTTP {code}" if code else "Injoignable"
        st.markdown(
            f"""
            <div class="ld-card">
              <div style="display:flex;justify-content:space-between;align-items:center;">
                <div class="ld-card-title">{label}</div>
                <div>{badge}</div>
              </div>
              <div class="ld-muted">
                Route testee : <code>{path}</code> | Reponse : {code_text} | Latence : {latency} ms
              </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    st.divider()
    st.markdown(f"**Tableaux de bord Grafana** : [{config.grafana_url}]({config.grafana_url})")
    with st.expander("Afficher Grafana integre (iframe)"):
        components.iframe(config.grafana_url, height=520, scrolling=True)
