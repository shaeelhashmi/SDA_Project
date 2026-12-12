"""Factory & Observer/Pub-Sub infrastructure + Outbox Relay + SSE broadcaster."""
import asyncio
import json
import logging
import uuid
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional

import pika
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.models import OutboxEvent

logger = logging.getLogger("uems.events")
settings = get_settings()


class DomainEventFactory:
    """Factory Pattern: creates versioned domain event envelopes."""

    @staticmethod
    def create(
        event_type: str,
        payload: Dict[str, Any],
        correlation_id: Optional[str] = None,
        schema_version: str = "1.0",
    ) -> Dict[str, Any]:
        return {
            "eventId": str(uuid.uuid4()),
            "eventType": event_type,
            "schemaVersion": schema_version,
            "occurredAt": datetime.now(timezone.utc).isoformat(),
            "correlationId": correlation_id or str(uuid.uuid4()),
            "payload": payload,
        }


class SSEBroadcaster:
    """Singleton broadcaster for live dashboard & notification updates over SSE."""

    def __init__(self) -> None:
        self._queues: List[asyncio.Queue] = []

    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=100)
        self._queues.append(q)
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        if q in self._queues:
            self._queues.remove(q)

    def publish_sync(self, event_name: str, data: Dict[str, Any]) -> None:
        msg = {"event": event_name, "data": data}
        for q in list(self._queues):
            try:
                q.put_nowait(msg)
            except asyncio.QueueFull:
                pass


sse_broadcaster = SSEBroadcaster()

SubscriberFn = Callable[[Dict[str, Any], Session], None]


class TopicEventBus:
    """Observer / Pub-Sub bus supporting both RabbitMQ topic exchange and local in-process fallback."""

    EXCHANGE_NAME = "uems.domain.events"

    def __init__(self) -> None:
        self._subscribers: Dict[str, List[SubscriberFn]] = {}

    def subscribe(self, topic_pattern: str, handler: SubscriberFn) -> None:
        self._subscribers.setdefault(topic_pattern, []).append(handler)

    def _matches(self, pattern: str, event_type: str) -> bool:
        if pattern == "#" or pattern == event_type:
            return True
        if pattern.endswith(".*"):
            prefix = pattern[:-2]
            return event_type.startswith(prefix)
        return False

    def publish_envelope(self, envelope: Dict[str, Any], db: Session) -> None:
        """Publish to RabbitMQ if configured, otherwise dispatch to in-process subscribers."""
        if settings.rabbitmq_url:
            self._publish_rabbitmq(envelope)
        else:
            self._dispatch_local(envelope, db)

    def _publish_rabbitmq(self, envelope: Dict[str, Any]) -> None:
        params = pika.URLParameters(settings.rabbitmq_url)
        conn = pika.BlockingConnection(params)
        try:
            ch = conn.channel()
            ch.exchange_declare(exchange=self.EXCHANGE_NAME, exchange_type="topic", durable=True)
            ch.confirm_delivery()
            ch.basic_publish(
                exchange=self.EXCHANGE_NAME,
                routing_key=envelope["eventType"],
                body=json.dumps(envelope),
                properties=pika.BasicProperties(
                    delivery_mode=2,  # persistent
                    content_type="application/json",
                    correlation_id=envelope.get("correlationId"),
                ),
            )
        finally:
            conn.close()

    def _dispatch_local(self, envelope: Dict[str, Any], db: Session) -> None:
        event_type = envelope["eventType"]
        for pattern, handlers in self._subscribers.items():
            if self._matches(pattern, event_type):
                for handler in handlers:
                    try:
                        handler(envelope, db)
                    except Exception as exc:
                        # Fault isolation (NFR-09): one failing subscriber never blocks others
                        logger.exception("Subscriber %s failed for %s: %s", handler.__name__, event_type, exc)


event_bus = TopicEventBus()


def record_outbox_event(
    db: Session,
    event_type: str,
    payload: Dict[str, Any],
    correlation_id: Optional[str] = None,
) -> OutboxEvent:
    """Persist domain event into OutboxEvent inside the caller's ACID transaction."""
    envelope = DomainEventFactory.create(event_type, payload, correlation_id=correlation_id)
    row = OutboxEvent(
        event_id=envelope["eventId"],
        event_type=event_type,
        correlation_id=envelope["correlationId"],
        payload_json=json.dumps(envelope),
        status="Pending",
    )
    db.add(row)
    return row


def flush_outbox(db: Session) -> int:
    """Publish pending outbox events and mark them Published (or DeadLetter after 3 retries)."""
    pending = (
        db.query(OutboxEvent)
        .filter(OutboxEvent.status == "Pending")
        .order_by(OutboxEvent.id.asc())
        .all()
    )
    count = 0
    for row in pending:
        envelope = json.loads(row.payload_json)
        try:
            event_bus.publish_envelope(envelope, db)
            row.status = "Published"
            row.published_at = datetime.now(timezone.utc)
            count += 1
            sse_broadcaster.publish_sync("data_changed", {"event_type": row.event_type})
        except Exception as exc:
            row.retry_count += 1
            row.last_error = str(exc)
            if row.retry_count >= 3:
                row.status = "DeadLetter"
    db.commit()
    return count
