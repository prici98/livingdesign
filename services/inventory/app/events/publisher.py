"""Publication des evenements Kafka stock-updated conformes a contracts/events/stock-updated.schema.json."""

import json
import logging
from datetime import UTC, datetime
from typing import Any, Protocol
from uuid import uuid4

logger = logging.getLogger(__name__)


class StockEventPublisherProtocol(Protocol):
    """Interface abstraite de publication d'evenements de variation de stock."""

    def publish_stock_updated(
        self,
        *,
        product_id: int,
        warehouse_id: int,
        quantity: int,
        reserved: int,
        low_stock_threshold: int = 5,
    ) -> dict[str, Any]:
        ...


def build_stock_updated_event(
    *,
    product_id: int,
    warehouse_id: int,
    quantity: int,
    reserved: int,
    low_stock_threshold: int = 5,
    occurred_at: datetime | None = None,
) -> dict[str, Any]:
    """Construit le payload JSON exact attendu par contracts/events/stock-updated.schema.json."""
    ts = occurred_at or datetime.now(UTC)
    utc_ts = ts.astimezone(UTC) if ts.tzinfo else ts.replace(tzinfo=UTC)
    return {
        "event_id": str(uuid4()),
        "event_type": "stock-updated",
        "occurred_at": utc_ts.isoformat().replace("+00:00", "Z"),
        "product_id": product_id,
        "warehouse_id": warehouse_id,
        "quantity": quantity,
        "reserved": reserved,
        "low_stock_threshold": low_stock_threshold,
    }


class KafkaStockEventPublisher:
    """Producteur Kafka idempotent publiant stock-updated sur le topic livingdesign.stock."""

    def __init__(self, bootstrap_servers: str, topic: str = "livingdesign.stock") -> None:
        self._bootstrap_servers = bootstrap_servers
        self._topic = topic
        self._producer = None

    def _get_producer(self):
        if self._producer is None:
            from confluent_kafka import Producer

            self._producer = Producer(
                {
                    "bootstrap.servers": self._bootstrap_servers,
                    "enable.idempotence": True,
                }
            )
        return self._producer

    def publish_stock_updated(
        self,
        *,
        product_id: int,
        warehouse_id: int,
        quantity: int,
        reserved: int,
        low_stock_threshold: int = 5,
    ) -> dict[str, Any]:
        """Publie l'evenement stock-updated avec la cle de partition warehouse_id."""
        event = build_stock_updated_event(
            product_id=product_id,
            warehouse_id=warehouse_id,
            quantity=quantity,
            reserved=reserved,
            low_stock_threshold=low_stock_threshold,
        )
        # Gere une indisponibilite Kafka sans bloquer la transaction de stock PostgreSQL.
        try:
            producer = self._get_producer()
            producer.produce(
                topic=self._topic,
                key=str(warehouse_id).encode("utf-8"),
                value=json.dumps(event).encode("utf-8"),
            )
            producer.flush(timeout=2.0)
            logger.info(
                "Published stock-updated event_id=%s product_id=%s warehouse_id=%s",
                event["event_id"],
                product_id,
                warehouse_id,
            )
        except Exception:
            logger.exception(
                "Failed to publish stock-updated event for product_id=%s warehouse_id=%s",
                product_id,
                warehouse_id,
            )
        return event
