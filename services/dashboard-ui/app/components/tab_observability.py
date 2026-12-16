"""Onglet 5 : Observabilite plateforme (sante services + Kafka/Spark, debit/erreurs Prometheus, Grafana/Jaeger)."""

from concurrent.futures import ThreadPoolExecutor

import streamlit as st
import streamlit.components.v1 as components

from ..api_client import GatewayClient
from ..config import DashboardConfig
from ..formatters import safe_text
from ..prometheus_client import fetch_prometheus_observability
from ..theme import status_pill
from .ui_kit import render_progress_bar_html, render_section_header

SERVICE_PROBES = [
    ("API Gateway (NGINX)", "/health", None),
    ("Service Authentification (auth)", "/api/v1/auth/login", "auth"),
    ("Service Commandes (orders)", "/api/v1/orders?limit=1", "orders"),
    ("Service Stock (inventory)", "/api/v1/warehouses", "inventory"),
    ("Service Paiement (payments)", "/api/v1/payments/1", "payments"),
    ("Service Catalogue (catalog)", "/api/graphql", "catalog"),
    ("Service Tableau de bord (dashboard)", "/api/v1/dashboard/summary", "dashboard"),
]


def _classify_probe(ok: bool, status_code: int) -> tuple[bool, str, str]:
    """Retourne (joignable, statut_badge, libelle_badge) pour une sonde de service."""
    if ok or status_code in (404, 405):
        return True, "HEALTHY", "Operationnel"
    if status_code in (401, 403):
        return True, "RBAC_ACTIF", "Joignable (acces protege)"
    return False, "DEGRADED", "Injoignable"


def render_observability_tab(client: GatewayClient, config: DashboardConfig) -> None:
    """Affiche la sante temps reel des microservices, du pipeline Kafka/Spark et des metriques Prometheus."""
    top_left, top_right = st.columns([4.5, 1.5])
    with top_left:
        render_section_header(
            "Observabilite plateforme",
            "Sondes en direct via la Gateway NGINX, metriques Prometheus (debit, erreurs 5xx) et pipeline Kafka/Spark.",
        )
    with top_right:
        if st.button("Relancer les sondes", key="probe_services", use_container_width=True, type="primary"):
            st.rerun()

    def _run_probe(probe: tuple[str, str, str | None]) -> tuple[str, str, str | None, bool, str, str, int, float]:
        label, path, prom_name = probe
        res = client.query_catalog("query { categories }") if path == "/api/graphql" else client.probe_health(path)
        reachable, badge_key, badge_text = _classify_probe(res.ok, res.status_code)
        return (label, path, prom_name, reachable, badge_key, badge_text, res.status_code, res.latency_ms)

    with st.spinner("Execution en parallele des sondes de sante et lecture Prometheus..."):
        with ThreadPoolExecutor(max_workers=len(SERVICE_PROBES) + 1) as executor:
            prom_future = executor.submit(
                fetch_prometheus_observability,
                config.prometheus_internal_url,
                timeout_seconds=min(config.timeout_seconds, 2.5),
            )
            results = list(executor.map(_run_probe, SERVICE_PROBES))
            prom_snapshot = prom_future.result()

    streaming = prom_snapshot.streaming
    total_components = len(results) + 1
    healthy_count = sum(1 for item in results if item[3]) + (1 if streaming.reachable else 0)
    latencies = [item[7] for item in results]
    avg_latency = round(sum(latencies) / len(latencies), 1) if latencies else 0.0
    max_latency = round(max(latencies), 1) if latencies else 0.0
    global_status = "OK" if healthy_count == total_components else "DEGRADED"
    global_label = "Plateforme operationnelle" if global_status == "OK" else "Composant(s) degrade(s)"

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Composants sains", f"{healthy_count} / {total_components}")
    m2.metric("Latence moyenne", f"{avg_latency} ms")
    m3.metric("Lag Kafka (streaming)", f"{streaming.kafka_lag}")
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
    st.markdown("#### Etat detaille des services et du pipeline Kafka / Spark")
    for label, path, prom_name, _reachable, badge_key, badge_text, code, latency in results:
        badge = status_pill(badge_key, display_text=badge_text)
        code_text = f"HTTP {code}" if code else "Aucune reponse"
        metrics = prom_snapshot.services.get(prom_name) if prom_name else None
        prom_extra = ""
        if metrics is not None:
            p95_txt = f" | p95 : <strong>{metrics.p95_ms:.1f} ms</strong>" if metrics.p95_ms is not None else ""
            prom_extra = (
                f" | Debit : <strong>{metrics.req_per_sec:.2f} req/s</strong>"
                f" | Erreurs 5xx : <strong>{metrics.error_rate_pct:.1f} %</strong>{p95_txt}"
            )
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
                | Latence : <strong>{latency:.1f} ms</strong>{prom_extra}
              </div>
              {render_progress_bar_html(latency_pct, warn_at=30.0, danger_at=70.0)}
            </div>
            """,
            unsafe_allow_html=True,
        )

    # Carte dediee au pipeline Kafka + Spark Structured Streaming (spec onglet 5)
    stream_badge = status_pill(streaming.status, display_text=streaming.label)
    lag_pct = min((streaming.kafka_lag / 1000.0) * 100.0, 100.0)
    st.markdown(
        f"""
        <div class="ld-card">
          <div class="ld-card-row">
            <div class="ld-card-title">Pipeline temps reel (Kafka & Spark Streaming)</div>
            <div>{stream_badge}</div>
          </div>
          <div class="ld-muted">
            Requetes actives : <strong>{streaming.active_queries}</strong>
            | Debit traite : <strong>{streaming.rows_per_sec:.2f} msg/s</strong>
            | Lag Kafka : <strong>{streaming.kafka_lag}</strong>
            | Latence max sonde : <strong>{max_latency} ms</strong>
          </div>
          {render_progress_bar_html(lag_pct, warn_at=50.0, danger_at=90.0)}
        </div>
        """,
        unsafe_allow_html=True,
    )

    st.divider()
    st.markdown("#### Outils de supervision externes")
    l1, l2, l3, l4 = st.columns(4)
    with l1:
        st.link_button("Ouvrir Grafana", config.grafana_url, use_container_width=True)
    with l2:
        st.link_button("Ouvrir Prometheus", config.prometheus_url, use_container_width=True)
    with l3:
        st.link_button("Ouvrir Jaeger (traces)", config.jaeger_url, use_container_width=True)
    with l4:
        st.link_button("Gateway /health", f"{config.gateway_public_url}/health", use_container_width=True)

    with st.expander("Afficher Grafana integre (iframe)"):
        components.iframe(config.grafana_url, height=560, scrolling=True)
