"""Publication des evenements Kafka order-created conformes a contracts/events/order-created.schema.json."""

import json
import logging
from datetime import UTC
from typing import Any, Protocol
from uuid import uuid4

from ..models.order import OrderRecord

logger = logging.getLogger(__name__)


class OrderEventPublisherProtocol(Protocol):
    """Interface abstraite de publication d'evenements commande."""

    def publish_order_created(self, order: OrderRecord) -> dict[str, Any]:
        ...


def build_order_created_event(order: OrderRecord) -> dict[str, Any]:
    """Construit le payload JSON exact attendu par contracts/events/order-created.schema.json."""
    occurred = order.created_at.astimezone(UTC) if order.created_at.tzinfo else order.created_at.replace(tzinfo=UTC)
    return {
        "event_id": str(uuid4()),
        "event_type": "order-created",
        "occurred_at": occurred.isoformat().replace("+00:00", "Z"),
        "order_id": order.id,
        "customer_id": order.customer_id,
        "status": order.status.value,
        "total_cents": order.total_cents,
        "items": [
            {
                "product_id": item.product_id,
                "quantity": item.quantity,
                "unit_price_cents": item.unit_price_cents,
            }
            for item in order.items
        ],
    }


class KafkaOrderEventPublisher:
    """Producteur Kafka idempotent publiant order-created sur le topic livingdesign.orders."""

    def __init__(self, bootstrap_servers: str, topic: str = "livingdesign.orders") -> None:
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

    def publish_order_created(self, order: OrderRecord) -> dict[str, Any]:
        """Publie l'evenement order-created avec la cle de partition order_id."""
        event = build_order_created_event(order)
        # Gere une indisponibilite Kafka sans faire echouer la commande deja validee en base.
        try:
            producer = self._get_producer()
            producer.produce(
                topic=self._topic,
                key=str(order.id).encode("utf-8"),
                value=json.dumps(event).encode("utf-8"),
            )
            producer.flush(timeout=2.0)
            logger.info("Published order-created event_id=%s order_id=%s", event["event_id"], order.id)
        except Exception:
            logger.exception("Failed to publish order-created event to Kafka for order_id=%s", order.id)
        return event
