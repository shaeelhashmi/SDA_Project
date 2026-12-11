"""Standalone RabbitMQ Subscriber Worker (for Docker / production multi-worker deployment)."""
import json
import logging
import time

import pika

from app.core.config import get_settings
from app.core.database import SessionLocal
from app.core.events import TopicEventBus
from app.subscribers.handlers import (
    audit_subscriber,
    certificate_demo_subscriber,
    notification_subscriber,
    passport_subscriber,
    reporting_subscriber,
)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("uems.worker")
settings = get_settings()

SUBSCRIBER_QUEUES = {
    "uems.notifications.q": (["EventPublished", "EventApproved", "EventRejected", "EventCancelled", "StudentRegistered", "SeatOffered"], notification_subscriber),
    "uems.reporting.q": (["#"], reporting_subscriber),
    "uems.passport.q": (["AttendanceMarked", "AttendanceRevoked", "OrganizerContributionVerified", "OrganizerContributionRevoked"], passport_subscriber),
    "uems.audit.q": (["#"], audit_subscriber),
    "uems.certificate.q": (["AttendanceMarked"], certificate_demo_subscriber),
}


def run_worker() -> None:
    if not settings.rabbitmq_url:
        logger.error("RABBITMQ_URL is not set. Exiting standalone worker.")
        return

    while True:
        try:
            params = pika.URLParameters(settings.rabbitmq_url)
            conn = pika.BlockingConnection(params)
            ch = conn.channel()
            ch.exchange_declare(exchange=TopicEventBus.EXCHANGE_NAME, exchange_type="topic", durable=True)

            for queue_name, (topics, handler) in SUBSCRIBER_QUEUES.items():
                ch.queue_declare(queue=queue_name, durable=True)
                for topic in topics:
                    ch.queue_bind(exchange=TopicEventBus.EXCHANGE_NAME, queue=queue_name, routing_key=topic)

                def _make_cb(fn):
                    def _cb(channel, method, _properties, body):
                        db = SessionLocal()
                        try:
                            envelope = json.loads(body.decode("utf-8"))
                            fn(envelope, db)
                            channel.basic_ack(delivery_tag=method.delivery_tag)
                        except Exception as exc:
                            logger.exception("Worker error: %s", exc)
                            channel.basic_nack(delivery_tag=method.delivery_tag, requeue=False)
                        finally:
                            db.close()

                    return _cb

                ch.basic_consume(queue=queue_name, on_message_callback=_make_cb(handler))

            logger.info("UEMS RabbitMQ Worker listening on all durable queues...")
            ch.start_consuming()
        except Exception as exc:
            logger.warning("RabbitMQ connection error (%s), retrying in 5s...", exc)
            time.sleep(5)


if __name__ == "__main__":
    run_worker()
