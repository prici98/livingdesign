"""Onglet 5 : Observabilite plateforme (sante des services en parallele, latence, Grafana/Prometheus)."""

from concurrent.futures import ThreadPoolExecutor

import streamlit as st
import streamlit.components.v1 as components

from ..api_client import GatewayClient
from ..config import DashboardConfig
from ..formatters import safe_text
from ..theme import status_pill
from .ui_kit import render_progress_bar_html, render_section_header

SERVICE_PROBES = [
    ("API Gateway (NGINX)", "/health"),
    ("Service Authentification (auth)", "/api/v1/auth/login"),
    ("Service Commandes (orders)", "/api/v1/orders?limit=1"),
    ("Service Stock (inventory)", "/api/v1/warehouses"),
    ("Service Paiement (payments)", "/api/v1/payments/1"),
    ("Service Catalogue (catalog)", "/api/graphql"),
    ("Service Tableau de bord (dashboard)", "/api/v1/dashboard/summary"),
]


def _classify_probe(ok: bool, status_code: int) -> tuple[bool, str, str]:
    """Retourne (joignable, statut_badge, libelle_badge) pour une sonde de service."""
    if ok or status_code in (404, 405):
        return True, "HEALTHY", "Operationnel"
    if status_code in (401, 403):
        return True, "RBAC_ACTIF", "Joignable (RBAC actif)"
    return False, "DEGRADED", "Injoignable"


def render_observability_tab(client: GatewayClient, config: DashboardConfig) -> None:
    """Affiche l'etat de sante en direct des composants et l'integration Grafana/Prometheus."""
    top_left, top_right = st.columns([4.5, 1.5])
    with top_left:
        render_section_header(
            "Observabilite plateforme",
            "Sondes de disponibilite en direct via la Gateway NGINX, latences et outils de supervision.",
        )
    with top_right:
        if st.button("Relancer les sondes", key="probe_services", use_container_width=True, type="primary"):
            st.rerun()

    def _run_probe(probe: tuple[str, str]) -> tuple[str, str, bool, str, str, int, float]:
        label, path = probe
        res = client.query_catalog("query { categories }") if path == "/api/graphql" else client.probe_health(path)
        reachable, badge_key, badge_text = _classify_probe(res.ok, res.status_code)
        return (label, path, reachable, badge_key, badge_text, res.status_code, res.latency_ms)

    with st.spinner("Execution en parallele des sondes de sante..."):
        with ThreadPoolExecutor(max_workers=len(SERVICE_PROBES)) as executor:
            results = list(executor.map(_run_probe, SERVICE_PROBES))

    healthy_count = sum(1 for item in results if item[2])
    latencies = [item[6] for item in results]
    avg_latency = round(sum(latencies) / len(latencies), 1) if latencies else 0.0
    max_latency = round(max(latencies), 1) if latencies else 0.0
    global_status = "OK" if healthy_count == len(results) else "DEGRADED"
    global_label = "Plateforme operationnelle" if global_status == "OK" else "Service(s) degrade(s)"

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Services joignables", f"{healthy_count} / {len(results)}")
    m2.metric("Latence moyenne", f"{avg_latency} ms")
    m3.metric("Latence maximale", f"{max_latency} ms")
    with m4:
        st.markdown(
            f"""
            <div class="ld-card" style="margin-bottom:0;padding:0.82rem 1rem;">
              <div class="ld-muted" style="font-size:0.78rem;text-transform:uppercase;font-weight:600;">
                Statut global
              </div>
              <div style="margin-top:0.45rem;">{status_pill(global_status, display_text=global_label)}</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

    st.write("")
    st.markdown("#### Etat detaille des endpoints")
    for label, path, _reachable, badge_key, badge_text, code, latency in results:
        badge = status_pill(badge_key, display_text=badge_text)
        code_text = f"HTTP {code}" if code else "Aucune reponse"
        # Barre de latence normalisee sur 500 ms (vert < 150 ms, orange < 350 ms, rouge >= 350 ms)
        latency_pct = min((latency / 500.0) * 100.0, 100.0)
        st.markdown(
            f"""
            <div class="ld-card">
              <div class="ld-card-row">
                <div class="ld-card-title">{safe_text(label)}</div>
                <div>{badge}</div>
              </div>
              <div class="ld-muted">
                Route : <code>{safe_text(path)}</code> | Reponse : <strong>{safe_text(code_text)}</strong>
                | Latence : <strong>{latency:.1f} ms</strong>
              </div>
              {render_progress_bar_html(latency_pct, warn_at=30.0, danger_at=70.0)}
            </div>
            """,
            unsafe_allow_html=True,
        )

    st.divider()
    st.markdown("#### Outils de supervision externes")
    l1, l2, l3 = st.columns(3)
    with l1:
        st.link_button("Ouvrir Grafana", config.grafana_url, use_container_width=True)
    with l2:
        st.link_button("Ouvrir Prometheus", config.prometheus_url, use_container_width=True)
    with l3:
        st.link_button("Gateway /health", f"{config.gateway_public_url}/health", use_container_width=True)

    with st.expander("Afficher Grafana integre (iframe)"):
        components.iframe(config.grafana_url, height=560, scrolling=True)
