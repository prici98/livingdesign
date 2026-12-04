"""Exportateur Prometheus pour le job Spark Structured Streaming (port 9108).

Expose les 6 metriques consommees par Grafana (flux-temps-reel.json) et Prometheus (alerts.yml) :
  - livingdesign_streaming_query_active{query}
  - livingdesign_streaming_kafka_lag{query}
  - livingdesign_streaming_input_rows_per_second{query}
  - livingdesign_streaming_processed_rows_per_second{query}
  - livingdesign_streaming_rows_dropped_total{query}
  - livingdesign_streaming_batch_duration_seconds{query}
"""

import logging
from collections.abc import Callable
from typing import Any

from prometheus_client import CollectorRegistry, Counter, Gauge, start_http_server

logger = logging.getLogger(__name__)


def compute_kafka_lag(
    end_offsets: dict[str, dict[str, int]] | None,
    watermark_resolver: Callable[[str, int], int] | None,
) -> int:
    """Calcule le retard total (messages en attente) a partir des derniers offsets traites par Spark."""
    if not end_offsets or watermark_resolver is None:
        return 0

    total_lag = 0
    for topic, partitions in end_offsets.items():
        if not isinstance(partitions, dict):
            continue
        for partition_str, processed_offset in partitions.items():
            # Protege le calcul de lag contre une partition invalide ou un broker Kafka temporairement indisponible.
            try:
                partition_id = int(partition_str)
                high_watermark = watermark_resolver(topic, partition_id)
                total_lag += max(0, int(high_watermark) - int(processed_offset))
            except Exception as exc:
                logger.warning("Cannot compute Kafka lag for %s[%s]: %s", topic, partition_str, exc)
    return total_lag


def build_kafka_watermark_resolver(bootstrap_servers: str) -> Callable[[str, int], int] | None:
    """Cree un lecteur d'offsets de fin (high watermark) sur Kafka via confluent-kafka."""
    # En mode test sans Kafka ou sans confluent_kafka installe, renvoie None sans interrompre le job.
    try:
        from confluent_kafka import Consumer, TopicPartition
    except ImportError:
        logger.warning("confluent-kafka indisponible : la metrique de lag Kafka restera a 0.")
        return None

    consumer = Consumer(
        {
            "bootstrap.servers": bootstrap_servers,
            "group.id": "livingdesign-streaming-lag-probe",
            "enable.auto.commit": False,
        }
    )

    def resolve(topic: str, partition: int) -> int:
        _, high = consumer.get_watermark_offsets(TopicPartition(topic, partition), timeout=2.0)
        return int(high)

    return resolve


class StreamingMetricsExporter:
    """Collecte et publie les metriques Prometheus des requetes Spark Structured Streaming."""

    def __init__(
        self,
        *,
        registry: CollectorRegistry | None = None,
        watermark_resolver: Callable[[str, int], int] | None = None,
    ) -> None:
        self.registry = registry or CollectorRegistry()
        self._watermark_resolver = watermark_resolver
        self._last_batch_by_query: dict[str, int] = {}

        self.query_active = Gauge(
            "livingdesign_streaming_query_active",
            "1 si la requete Spark Structured Streaming est active, 0 sinon",
            ["query"],
            registry=self.registry,
        )
        self.kafka_lag = Gauge(
            "livingdesign_streaming_kafka_lag",
            "Nombre de messages Kafka en attente de traitement par requete",
            ["query"],
            registry=self.registry,
        )
        self.input_rows_per_second = Gauge(
            "livingdesign_streaming_input_rows_per_second",
            "Debit d'entree (evenements recus par seconde)",
            ["query"],
            registry=self.registry,
        )
        self.processed_rows_per_second = Gauge(
            "livingdesign_streaming_processed_rows_per_second",
            "Debit de traitement (evenements traites par seconde)",
            ["query"],
            registry=self.registry,
        )
        self.rows_dropped_total = Counter(
            "livingdesign_streaming_rows_dropped_total",
            "Nombre cumule d'evenements ignores car trop en retard (watermark)",
            ["query"],
            registry=self.registry,
        )
        self.batch_duration_seconds = Gauge(
            "livingdesign_streaming_batch_duration_seconds",
            "Duree du dernier micro-lot Spark en secondes",
            ["query"],
            registry=self.registry,
        )

    def start(self, port: int = 9108) -> None:
        """Demarre le serveur HTTP /metrics scrape par Prometheus."""
        start_http_server(port, registry=self.registry)
        logger.info("Serveur de metriques Prometheus streaming demarre sur le port %s", port)

    def update(self, queries: list[Any]) -> None:
        """Met a jour les metriques Prometheus a partir de l'etat courant des requetes Spark."""
        for query in queries:
            name = query.name
            self.query_active.labels(query=name).set(1 if query.isActive else 0)

            recent = list(query.recentProgress or [])
            last_seen = self._last_batch_by_query.get(name, -1)
            new_batches = [p for p in recent if p.get("batchId", -1) > last_seen]
            if new_batches:
                self._last_batch_by_query[name] = max(p["batchId"] for p in new_batches)
                dropped = sum(
                    int(op.get("numRowsDroppedByWatermark", 0) or 0)
                    for p in new_batches
                    for op in (p.get("stateOperators") or [])
                )
                if dropped > 0:
                    self.rows_dropped_total.labels(query=name).inc(dropped)

            progress = query.lastProgress or (recent[-1] if recent else None)
            if not progress:
                continue

            self.input_rows_per_second.labels(query=name).set(float(progress.get("inputRowsPerSecond") or 0.0))
            self.processed_rows_per_second.labels(query=name).set(
                float(progress.get("processedRowsPerSecond") or 0.0)
            )
            batch_ms = float(progress.get("batchDuration") or 0.0)
            self.batch_duration_seconds.labels(query=name).set(batch_ms / 1000.0)

            sources = progress.get("sources") or []
            end_offsets = sources[0].get("endOffset") if sources else None
            lag = compute_kafka_lag(end_offsets, self._watermark_resolver)
            self.kafka_lag.labels(query=name).set(lag)
