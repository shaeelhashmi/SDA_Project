"""Independent Pub/Sub Subscribers with Idempotency (ProcessedEvent) & Strategy Channels."""
import logging
import secrets
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from typing import Any, Dict, List

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.events import event_bus, sse_broadcaster
from app.core.models import (
    ActivityEntry,
    AuditLog,
    Event,
    EventMetrics,
    Notification,
    ProcessedEvent,
    Registration,
    Subscription,
    User,
)

logger = logging.getLogger("uems.subscribers")


def _mark_processed(db: Session, subscriber_id: str, event_id: str) -> bool:
    """Idempotency guard (NFR-10): returns True if this is the first time processing."""
    exists = (
        db.query(ProcessedEvent)
        .filter(ProcessedEvent.subscriber_id == subscriber_id, ProcessedEvent.event_id == event_id)
        .first()
    )
    if exists:
        return False
    db.add(ProcessedEvent(subscriber_id=subscriber_id, event_id=event_id))
    return True


# ============================================================================
# Strategy Pattern: Notification Channels (InAppChannel, EmailChannel)
# ============================================================================

class NotificationChannel(ABC):
    @abstractmethod
    def send(self, db: Session, user_id: int, source_event_id: str, notif_type: str, title: str, message: str) -> None:
        pass


class InAppChannel(NotificationChannel):
    def send(self, db: Session, user_id: int, source_event_id: str, notif_type: str, title: str, message: str) -> None:
        dedup_key = f"inapp:{user_id}:{source_event_id}:{notif_type}"
        exists = db.query(Notification).filter(Notification.deduplication_key == dedup_key).first()
        if exists:
            return
        notif = Notification(
            user_id=user_id,
            source_event_id=source_event_id,
            notif_type=notif_type,
            title=title,
            message=message,
            channel="InApp",
            deduplication_key=dedup_key,
        )
        db.add(notif)
        sse_broadcaster.publish_sync(
            "notification",
            {"user_id": user_id, "title": title, "message": message, "type": notif_type},
        )


class EmailChannel(NotificationChannel):
    """Simulates transactional email delivery (can be swapped to SMTP without changing callers)."""

    def send(self, db: Session, user_id: int, source_event_id: str, notif_type: str, title: str, message: str) -> None:
        user = db.query(User).filter(User.id == user_id).first()
        if user:
            logger.info("[EMAIL -> %s] %s: %s", user.username, title, message)


_in_app_channel = InAppChannel()
_email_channel = EmailChannel()


def _notify_user(
    db: Session,
    user_id: int,
    event_id: str,
    notif_type: str,
    title: str,
    message: str,
    send_email: bool = False,
) -> None:
    _in_app_channel.send(db, user_id, event_id, notif_type, title, message)
    if send_email:
        _email_channel.send(db, user_id, event_id, notif_type, title, message)


# ============================================================================
# Subscriber 1: Notification & Subscription Subscriber
# ============================================================================

def notification_subscriber(envelope: Dict[str, Any], db: Session) -> None:
    sub_id = "notification_worker"
    event_id = envelope["eventId"]
    etype = envelope["eventType"]
    payload = envelope["payload"]

    if not _mark_processed(db, sub_id, event_id):
        return

    if etype == "EventPublished":
        ev_id = payload["event_id"]
        org_id = payload["host_organization_id"]
        cat_id = payload["category_id"]
        title = payload["title"]
        # Find followers without duplicates (FR-09.02)
        subs = (
            db.query(Subscription.user_id)
            .filter((Subscription.organization_id == org_id) | (Subscription.category_id == cat_id))
            .distinct()
            .all()
        )
        for (uid,) in subs:
            _notify_user(
                db,
                uid,
                event_id,
                "EventPublished",
                f"New Event: {title}",
                f"A new event '{title}' has been published.",
            )

    elif etype == "EventApproved":
        _notify_user(
            db,
            payload["created_by"],
            event_id,
            "EventApproved",
            "Event Approved",
            f"Your event '{payload['title']}' was approved.",
            send_email=True,
        )

    elif etype == "EventRejected":
        _notify_user(
            db,
            payload["created_by"],
            event_id,
            "EventRejected",
            "Event Rejected",
            f"Your event '{payload['title']}' was rejected: {payload.get('reason', '')}",
            send_email=True,
        )

    elif etype == "StudentRegistered":
        _notify_user(
            db,
            payload["student_id"],
            event_id,
            "StudentRegistered",
            "Registration Confirmed",
            f"You are confirmed for '{payload['event_title']}'. Your QR ticket is ready.",
            send_email=True,
        )

    elif etype == "SeatOffered":
        _notify_user(
            db,
            payload["student_id"],
            event_id,
            "SeatOffered",
            "Waitlist Seat Offered!",
            f"A seat opened for '{payload['event_title']}'. Accept before {payload['expires_at']}.",
            send_email=True,
        )

    elif etype == "EventCancelled":
        ev_id = payload["event_id"]
        regs = (
            db.query(Registration.student_id)
            .filter(Registration.event_id == ev_id)
            .distinct()
            .all()
        )
        for (sid,) in regs:
            _notify_user(
                db,
                sid,
                event_id,
                "EventCancelled",
                "Event Cancelled",
                f"'{payload['event_title']}' has been cancelled.",
                send_email=True,
            )

    db.commit()


# ============================================================================
# Subscriber 2: Reporting & Live Dashboard Projection Subscriber
# ============================================================================

def _recompute_event_metrics(db: Session, ev_id: int) -> EventMetrics:
    confirmed = (
        db.query(Registration)
        .filter(Registration.event_id == ev_id, Registration.status.in_(["Confirmed", "Attended", "NoShow"]))
        .count()
    )
    held = db.query(Registration).filter(Registration.event_id == ev_id, Registration.status == "Offered").count()
    waitlisted = (
        db.query(Registration).filter(Registration.event_id == ev_id, Registration.status == "Waitlisted").count()
    )
    attended = db.query(Registration).filter(Registration.event_id == ev_id, Registration.status == "Attended").count()
    no_show = db.query(Registration).filter(Registration.event_id == ev_id, Registration.status == "NoShow").count()

    metrics = db.query(EventMetrics).filter(EventMetrics.event_id == ev_id).first()
    now = datetime.now(timezone.utc)
    if not metrics:
        metrics = EventMetrics(
            event_id=ev_id,
            confirmed_count=confirmed,
            held_seats_count=held,
            waitlist_count=waitlisted,
            attended_count=attended,
            no_show_count=no_show,
            refreshed_at=now,
            version=1,
        )
        db.add(metrics)
    else:
        metrics.confirmed_count = confirmed
        metrics.held_seats_count = held
        metrics.waitlist_count = waitlisted
        metrics.attended_count = attended
        metrics.no_show_count = no_show
        metrics.refreshed_at = now
        metrics.version += 1
    return metrics


def reporting_subscriber(envelope: Dict[str, Any], db: Session) -> None:
    sub_id = "reporting_worker"
    event_id = envelope["eventId"]
    payload = envelope["payload"]

    if not _mark_processed(db, sub_id, event_id):
        return

    ev_id = payload.get("event_id")
    if ev_id is not None:
        ev = db.query(Event).filter(Event.id == ev_id).first()
        if ev:
            metrics = _recompute_event_metrics(db, ev_id)
            db.commit()
            sse_broadcaster.publish_sync(
                "metrics_updated",
                {
                    "event_id": ev_id,
                    "confirmed_count": metrics.confirmed_count,
                    "held_seats_count": metrics.held_seats_count,
                    "waitlist_count": metrics.waitlist_count,
                    "attended_count": metrics.attended_count,
                    "no_show_count": metrics.no_show_count,
                    "refreshed_at": metrics.refreshed_at.isoformat(),
                },
            )
            return
    db.commit()


# ============================================================================
# Subscriber 3: Student Activity Passport Subscriber
# ============================================================================

def passport_subscriber(envelope: Dict[str, Any], db: Session) -> None:
    sub_id = "passport_worker"
    event_id = envelope["eventId"]
    etype = envelope["eventType"]
    payload = envelope["payload"]

    if not _mark_processed(db, sub_id, event_id):
        return

    if etype == "AttendanceMarked":
        entry = (
            db.query(ActivityEntry)
            .filter(ActivityEntry.source_type == "Attendance", ActivityEntry.source_id == payload["attendance_id"])
            .first()
        )
        if not entry:
            db.add(
                ActivityEntry(
                    student_id=payload["student_id"],
                    event_id=payload["event_id"],
                    participation_type="Attendee",
                    source_type="Attendance",
                    source_id=payload["attendance_id"],
                    verification_status="Verified",
                    verification_code=f"UEMS-{secrets.token_hex(4).upper()}",
                )
            )
        else:
            entry.verification_status = "Verified"

    elif etype == "AttendanceRevoked":
        entry = (
            db.query(ActivityEntry)
            .filter(ActivityEntry.source_type == "Attendance", ActivityEntry.source_id == payload["attendance_id"])
            .first()
        )
        if entry:
            entry.verification_status = "Revoked"

    elif etype == "OrganizerContributionVerified":
        entry = (
            db.query(ActivityEntry)
            .filter(
                ActivityEntry.source_type == "EventTeamMember",
                ActivityEntry.source_id == payload["team_member_id"],
            )
            .first()
        )
        if not entry:
            db.add(
                ActivityEntry(
                    student_id=payload["user_id"],
                    event_id=payload["event_id"],
                    participation_type="Organizer",
                    source_type="EventTeamMember",
                    source_id=payload["team_member_id"],
                    verification_status="Verified",
                    verification_code=f"UEMS-{secrets.token_hex(4).upper()}",
                )
            )
        else:
            entry.verification_status = "Verified"

    elif etype == "OrganizerContributionRevoked":
        entry = (
            db.query(ActivityEntry)
            .filter(
                ActivityEntry.source_type == "EventTeamMember",
                ActivityEntry.source_id == payload["team_member_id"],
            )
            .first()
        )
        if entry:
            entry.verification_status = "Revoked"

    db.commit()


# ============================================================================
# Subscriber 4: Audit Log Subscriber
# ============================================================================

def audit_subscriber(envelope: Dict[str, Any], db: Session) -> None:
    sub_id = "audit_worker"
    event_id = envelope["eventId"]
    etype = envelope["eventType"]
    payload = envelope["payload"]

    if not _mark_processed(db, sub_id, event_id):
        return

    db.add(
        AuditLog(
            actor_id=payload.get("actor_id"),
            action=etype,
            target=str(payload.get("event_id") or payload.get("organization_id") or payload.get("user_id") or "system"),
            reason=payload.get("reason"),
            correlation_id=envelope.get("correlationId"),
        )
    )
    db.commit()


# ============================================================================
# Subscriber 5: Pluggable Extension Demo Subscriber (NFR-06)
# ============================================================================

def certificate_demo_subscriber(envelope: Dict[str, Any], db: Session) -> None:
    """Demonstrates NFR-06: added independently with zero publisher changes."""
    sub_id = "certificate_worker"
    event_id = envelope["eventId"]
    if not _mark_processed(db, sub_id, event_id):
        return
    if envelope["eventType"] == "AttendanceMarked":
        logger.info(
            "[CERTIFICATE WORKER] Queued participation certificate for student=%s event=%s",
            envelope["payload"].get("student_id"),
            envelope["payload"].get("event_id"),
        )
    db.commit()


def register_all_subscribers() -> None:
    """Bind all independent subscribers to topic patterns on the EventBus."""
    event_bus.subscribe("#", audit_subscriber)
    event_bus.subscribe("EventPublished", notification_subscriber)
    event_bus.subscribe("EventApproved", notification_subscriber)
    event_bus.subscribe("EventRejected", notification_subscriber)
    event_bus.subscribe("EventCancelled", notification_subscriber)
    event_bus.subscribe("StudentRegistered", notification_subscriber)
    event_bus.subscribe("SeatOffered", notification_subscriber)

    for topic in (
        "EventPublished",
        "EventCancelled",
        "EventCompleted",
        "StudentRegistered",
        "RegistrationCancelled",
        "WaitlistJoined",
        "SeatOffered",
        "OfferAccepted",
        "OfferDeclined",
        "OfferExpired",
        "AttendanceMarked",
        "AttendanceRevoked",
    ):
        event_bus.subscribe(topic, reporting_subscriber)

    for topic in (
        "AttendanceMarked",
        "AttendanceRevoked",
        "OrganizerContributionVerified",
        "OrganizerContributionRevoked",
    ):
        event_bus.subscribe(topic, passport_subscriber)

    # Pluggable extension subscriber (NFR-06)
    event_bus.subscribe("AttendanceMarked", certificate_demo_subscriber)
