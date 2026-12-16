"""Client leger Prometheus pour enrichir l'onglet Observabilite (debit, erreurs 5xx, p95, Kafka/Spark)."""

import logging
from dataclasses import dataclass

import httpx

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ServicePromMetrics:
    """Metriques RED Prometheus agregees sur 5 minutes pour un microservice."""

    req_per_sec: float
    error_rate_pct: float
    p95_ms: float | None = None


@dataclass(frozen=True)
class StreamingPipelineHealth:
    """Sante du pipeline Kafka + Spark Structured Streaming remontee par Prometheus."""

    reachable: bool
    status: str
    label: str
    active_queries: int
    kafka_lag: int
    rows_per_sec: float


@dataclass(frozen=True)
class PlatformPromSnapshot:
    """Instantane des metriques Prometheus par service et pour le pipeline temps reel."""

    reachable: bool
    services: dict[str, ServicePromMetrics]
    streaming: StreamingPipelineHealth


def _query_instant(
    base_url: str,
    promql: str,
    *,
    timeout: float,
    http_client: httpx.Client | None = None,
) -> list[dict] | None:
    """Execute une requete PromQL instantanee (/api/v1/query) et retourne la liste result ou None."""
    url = f"{base_url.rstrip('/')}/api/v1/query"
    # Intercepte toute erreur reseau ou timeout pour conserver l'onglet fonctionnel meme sans Prometheus.
    try:
        if http_client is not None:
            resp = http_client.get(url, params={"query": promql}, timeout=timeout)
        else:
            resp = httpx.get(url, params={"query": promql}, timeout=timeout)
        if resp.status_code != 200:
            return None
        payload = resp.json()
        if payload.get("status") != "success":
            return None
        return list((payload.get("data") or {}).get("result") or [])
    except (httpx.RequestError, ValueError) as exc:
        logger.debug("Prometheus instant query failed (%s): %s", promql, exc)
        return None


def _extract_by_service(results: list[dict] | None) -> dict[str, float]:
    values: dict[str, float] = {}
    if not results:
        return values
    for entry in results:
        metric = entry.get("metric") or {}
        service = str(metric.get("service", "")).strip()
        raw_val = entry.get("value")
        if not service or not isinstance(raw_val, list) or len(raw_val) < 2:
            continue
        try:
            num = float(raw_val[1])
            if num == num:  # filtre NaN
                values[service] = num
        except (TypeError, ValueError):
            continue
    return values


def _extract_scalar(results: list[dict] | None) -> float | None:
    if not results:
        return None
    raw_val = results[0].get("value")
    if not isinstance(raw_val, list) or len(raw_val) < 2:
        return None
    try:
        num = float(raw_val[1])
        return num if num == num else None
    except (TypeError, ValueError):
        return None


def fetch_prometheus_observability(
    prometheus_url: str,
    *,
    timeout_seconds: float = 2.5,
    http_client: httpx.Client | None = None,
) -> PlatformPromSnapshot:
    """Interroge Prometheus pour le debit, le taux d'erreur 5xx, la p95 et la sante Kafka/Spark."""
    rps_res = _query_instant(
        prometheus_url,
        "sum by (service) (rate(http_requests_total[5m]))",
        timeout=timeout_seconds,
        http_client=http_client,
    )
    if rps_res is None:
        return PlatformPromSnapshot(
            reachable=False,
            services={},
            streaming=StreamingPipelineHealth(
                reachable=False,
                status="DEGRADED",
                label="Prometheus injoignable",
                active_queries=0,
                kafka_lag=0,
                rows_per_sec=0.0,
            ),
        )

    err_res = _query_instant(
        prometheus_url,
        '100 * sum by (service) (rate(http_requests_total{status_code=~"5.."}[5m])) '
        "/ clamp_min(sum by (service) (rate(http_requests_total[5m])), 0.001)",
        timeout=timeout_seconds,
        http_client=http_client,
    )
    p95_res = _query_instant(
        prometheus_url,
        "1000 * histogram_quantile(0.95, sum by (le, service) (rate(http_request_duration_seconds_bucket[5m])))",
        timeout=timeout_seconds,
        http_client=http_client,
    )
    active_q_res = _query_instant(
        prometheus_url,
        "sum(livingdesign_streaming_query_active)",
        timeout=timeout_seconds,
        http_client=http_client,
    )
    lag_res = _query_instant(
        prometheus_url,
        "sum(livingdesign_streaming_kafka_lag)",
        timeout=timeout_seconds,
        http_client=http_client,
    )
    rows_res = _query_instant(
        prometheus_url,
        "sum(livingdesign_streaming_processed_rows_per_second)",
        timeout=timeout_seconds,
        http_client=http_client,
    )

    rps_map = _extract_by_service(rps_res)
    err_map = _extract_by_service(err_res)
    p95_map = _extract_by_service(p95_res)

    all_services = set(rps_map) | set(err_map) | set(p95_map)
    services_metrics = {
        svc: ServicePromMetrics(
            req_per_sec=round(rps_map.get(svc, 0.0), 2),
            error_rate_pct=round(err_map.get(svc, 0.0), 2),
            p95_ms=round(p95_map[svc], 1) if svc in p95_map else None,
        )
        for svc in all_services
    }

    active_val = _extract_scalar(active_q_res)
    lag_val = _extract_scalar(lag_res)
    rows_val = _extract_scalar(rows_res)

    active_queries = int(round(active_val)) if active_val is not None else 0
    kafka_lag = int(round(lag_val)) if lag_val is not None else 0
    rows_per_sec = round(rows_val, 2) if rows_val is not None else 0.0

    if active_val is None:
        streaming = StreamingPipelineHealth(
            reachable=False,
            status="DEGRADED",
            label="Spark Streaming inactif",
            active_queries=0,
            kafka_lag=kafka_lag,
            rows_per_sec=rows_per_sec,
        )
    elif active_queries >= 1 and kafka_lag < 1000:
        streaming = StreamingPipelineHealth(
            reachable=True,
            status="HEALTHY",
            label="Operationnel",
            active_queries=active_queries,
            kafka_lag=kafka_lag,
            rows_per_sec=rows_per_sec,
        )
    else:
        reason = "Lag Kafka eleve" if active_queries >= 1 else "Requete streaming arretee"
        streaming = StreamingPipelineHealth(
            reachable=False,
            status="DEGRADED",
            label=f"Degrade ({reason})",
            active_queries=active_queries,
            kafka_lag=kafka_lag,
            rows_per_sec=rows_per_sec,
        )

    return PlatformPromSnapshot(reachable=True, services=services_metrics, streaming=streaming)
