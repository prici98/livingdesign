"""Tests unitaires de l'exportateur Prometheus du job Spark Structured Streaming."""

import importlib.util
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from prometheus_client import CollectorRegistry, generate_latest

METRICS_PATH = Path(__file__).resolve().parents[1] / "streaming" / "metrics.py"
_spec = importlib.util.spec_from_file_location("streaming_metrics", METRICS_PATH)
assert _spec is not None and _spec.loader is not None
_module = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_module)

StreamingMetricsExporter = _module.StreamingMetricsExporter
compute_kafka_lag = _module.compute_kafka_lag


@dataclass
class FakeStreamingQuery:
    name: str
    isActive: bool
    recentProgress: list[dict[str, Any]]
    lastProgress: dict[str, Any] | None


def test_compute_kafka_lag_sums_positive_partition_deltas() -> None:
    end_offsets = {
        "livingdesign.orders": {"0": 100, "1": 50},
        "livingdesign.stock": {"0": 25},
    }
    watermarks = {
        ("livingdesign.orders", 0): 120,
        ("livingdesign.orders", 1): 50,
        ("livingdesign.stock", 0): 40,
    }
    lag = compute_kafka_lag(end_offsets, lambda topic, part: watermarks[(topic, part)])
    assert lag == 35


def test_exporter_updates_all_six_grafana_metrics_without_double_counting() -> None:
    registry = CollectorRegistry()
    exporter = StreamingMetricsExporter(
        registry=registry,
        watermark_resolver=lambda topic, part: 150 if topic == "livingdesign.orders" else 10,
    )

    progress_0 = {
        "batchId": 0,
        "inputRowsPerSecond": 42.5,
        "processedRowsPerSecond": 60.0,
        "batchDuration": 750,
        "stateOperators": [{"numRowsDroppedByWatermark": 3}],
        "sources": [{"endOffset": {"livingdesign.orders": {"0": 100}}}],
    }
    query = FakeStreamingQuery(
        name="orders_per_minute",
        isActive=True,
        recentProgress=[progress_0],
        lastProgress=progress_0,
    )

    # Deux appels consecutifs sur le meme batchId ne doivent pas recompter les lignes ignorees
    exporter.update([query])
    exporter.update([query])

    body = generate_latest(registry).decode("utf-8")
    assert 'livingdesign_streaming_query_active{query="orders_per_minute"} 1.0' in body
    assert 'livingdesign_streaming_kafka_lag{query="orders_per_minute"} 50.0' in body
    assert 'livingdesign_streaming_input_rows_per_second{query="orders_per_minute"} 42.5' in body
    assert 'livingdesign_streaming_processed_rows_per_second{query="orders_per_minute"} 60.0' in body
    assert 'livingdesign_streaming_batch_duration_seconds{query="orders_per_minute"} 0.75' in body
    assert 'livingdesign_streaming_rows_dropped_total{query="orders_per_minute"} 3.0' in body
