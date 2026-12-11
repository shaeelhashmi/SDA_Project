from datetime import datetime, timezone
from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship

from app.core.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


# ============================================================================
# MODULE: identity (Users, Roles, Organizations, Memberships)
# ============================================================================

class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String(64), unique=True, nullable=False, index=True)
    full_name = Column(String(255), nullable=False)
    university_id = Column(String(64), unique=True, nullable=True)
    password_hash = Column(String(255), nullable=False)
    platform_role = Column(String(32), nullable=False, default="Student")  # Admin | Student
    is_active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class Organization(Base):
    __tablename__ = "organizations"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(255), unique=True, nullable=False)
    org_type = Column(String(64), nullable=False, default="Society")  # Society | Department
    description = Column(Text, nullable=True)
    status = Column(String(32), nullable=False, default="Active")  # Pending | Active | Inactive
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class Membership(Base):
    __tablename__ = "memberships"
    __table_args__ = (UniqueConstraint("organization_id", "user_id", name="uq_org_user"),)

    id = Column(Integer, primary_key=True, index=True)
    organization_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    role = Column(String(32), nullable=False, default="Organizer")  # Lead | Organizer
    status = Column(String(32), nullable=False, default="Active")  # Active | Removed
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    organization = relationship("Organization")
    user = relationship("User")


# ============================================================================
# MODULE: events & venues (Venues, Reservations, Events, Co-hosts, Team, Approvals)
# ============================================================================

class Category(Base):
    __tablename__ = "categories"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(120), unique=True, nullable=False)


class Venue(Base):
    __tablename__ = "venues"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(255), unique=True, nullable=False)
    location = Column(String(255), nullable=False)
    capacity = Column(Integer, nullable=False)
    is_available = Column(Boolean, nullable=False, default=True)


class Event(Base):
    __tablename__ = "events"

    id = Column(Integer, primary_key=True, index=True)
    host_organization_id = Column(Integer, ForeignKey("organizations.id"), nullable=False, index=True)
    category_id = Column(Integer, ForeignKey("categories.id"), nullable=False, index=True)
    venue_id = Column(Integer, ForeignKey("venues.id"), nullable=False, index=True)
    title = Column(String(255), nullable=False)
    description = Column(Text, nullable=False)
    start_time = Column(DateTime(timezone=True), nullable=False)
    end_time = Column(DateTime(timezone=True), nullable=False)
    registration_deadline = Column(DateTime(timezone=True), nullable=False)
    capacity = Column(Integer, nullable=False)
    status = Column(String(32), nullable=False, default="Draft", index=True)  # Draft|Submitted|Approved|Published|Completed|Cancelled
    version = Column(Integer, nullable=False, default=1)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    host_organization = relationship("Organization")
    category = relationship("Category")
    venue = relationship("Venue")


class VenueReservation(Base):
    __tablename__ = "venue_reservations"

    id = Column(Integer, primary_key=True, index=True)
    venue_id = Column(Integer, ForeignKey("venues.id"), nullable=False, index=True)
    event_id = Column(Integer, ForeignKey("events.id", ondelete="CASCADE"), nullable=False, index=True)
    start_time = Column(DateTime(timezone=True), nullable=False)
    end_time = Column(DateTime(timezone=True), nullable=False)
    status = Column(String(32), nullable=False, default="Confirmed")  # Confirmed | Released
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class EventOrganization(Base):
    __tablename__ = "event_organizations"
    __table_args__ = (UniqueConstraint("event_id", "organization_id", name="uq_event_cohost"),)

    id = Column(Integer, primary_key=True, index=True)
    event_id = Column(Integer, ForeignKey("events.id", ondelete="CASCADE"), nullable=False, index=True)
    organization_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True)
    collaboration_status = Column(String(32), nullable=False, default="Invited")  # Invited|Accepted|Declined|Removed
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class EventTeamMember(Base):
    __tablename__ = "event_team_members"
    __table_args__ = (UniqueConstraint("event_id", "user_id", name="uq_event_team_user"),)

    id = Column(Integer, primary_key=True, index=True)
    event_id = Column(Integer, ForeignKey("events.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    organization_id = Column(Integer, ForeignKey("organizations.id"), nullable=False, index=True)
    role = Column(String(32), nullable=False)  # EventManager | CheckInStaff
    permissions = Column(String(255), nullable=False, default="manage")  # comma-separated scoped perms
    status = Column(String(32), nullable=False, default="Active")  # Active | Removed
    contribution_verified = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    user = relationship("User")


class Approval(Base):
    __tablename__ = "approvals"

    id = Column(Integer, primary_key=True, index=True)
    event_id = Column(Integer, ForeignKey("events.id", ondelete="CASCADE"), nullable=False, index=True)
    reviewer_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    decision = Column(String(32), nullable=False)  # Approved | Rejected
    reason = Column(Text, nullable=True)
    event_version = Column(Integer, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


# ============================================================================
# MODULE: registration (Registrations, Waitlist, SeatOffers)
# ============================================================================

class Registration(Base):
    __tablename__ = "registrations"
    __table_args__ = (UniqueConstraint("event_id", "student_id", name="uq_reg_event_student"),)

    id = Column(Integer, primary_key=True, index=True)
    event_id = Column(Integer, ForeignKey("events.id", ondelete="CASCADE"), nullable=False, index=True)
    student_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    status = Column(String(32), nullable=False, default="Confirmed")  # Confirmed|Waitlisted|Offered|Cancelled|Expired|Attended|NoShow
    registered_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    event = relationship("Event")
    student = relationship("User")


class WaitlistEntry(Base):
    __tablename__ = "waitlist_entries"
    __table_args__ = (UniqueConstraint("event_id", "student_id", name="uq_waitlist_event_student"),)

    id = Column(Integer, primary_key=True, index=True)
    event_id = Column(Integer, ForeignKey("events.id", ondelete="CASCADE"), nullable=False, index=True)
    student_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    status = Column(String(32), nullable=False, default="Waiting")  # Waiting | Offered | Promoted | Left | Expired
    joined_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    student = relationship("User")


class SeatOffer(Base):
    __tablename__ = "seat_offers"

    id = Column(Integer, primary_key=True, index=True)
    waitlist_entry_id = Column(Integer, ForeignKey("waitlist_entries.id", ondelete="CASCADE"), nullable=False, index=True)
    event_id = Column(Integer, ForeignKey("events.id", ondelete="CASCADE"), nullable=False, index=True)
    student_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    status = Column(String(32), nullable=False, default="Pending")  # Pending | Accepted | Declined | Expired | Cancelled
    expires_at = Column(DateTime(timezone=True), nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


# ============================================================================
# MODULE: attendance (QRCredentials, Attendances)
# ============================================================================

class QRCredential(Base):
    __tablename__ = "qr_credentials"

    id = Column(Integer, primary_key=True, index=True)
    registration_id = Column(Integer, ForeignKey("registrations.id", ondelete="CASCADE"), unique=True, nullable=False)
    token = Column(Text, nullable=False)
    token_hash = Column(String(128), unique=True, nullable=False)
    is_valid = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class Attendance(Base):
    __tablename__ = "attendances"

    id = Column(Integer, primary_key=True, index=True)
    registration_id = Column(Integer, ForeignKey("registrations.id", ondelete="CASCADE"), unique=True, nullable=False)
    event_id = Column(Integer, ForeignKey("events.id", ondelete="CASCADE"), nullable=False, index=True)
    student_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    status = Column(String(32), nullable=False, default="Present")  # Present | Revoked
    marked_by = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    correction_reason = Column(Text, nullable=True)
    check_in_time = Column(DateTime(timezone=True), default=utcnow, nullable=False)


# ============================================================================
# MODULE: notifications (Subscriptions, Notifications)
# ============================================================================

class Subscription(Base):
    __tablename__ = "subscriptions"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    organization_id = Column(Integer, ForeignKey("organizations.id", ondelete="CASCADE"), nullable=True, index=True)
    category_id = Column(Integer, ForeignKey("categories.id", ondelete="CASCADE"), nullable=True, index=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class Notification(Base):
    __tablename__ = "notifications"
    __table_args__ = (UniqueConstraint("deduplication_key", name="uq_notif_dedup"),)

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    source_event_id = Column(String(64), nullable=False)
    notif_type = Column(String(64), nullable=False)
    title = Column(String(255), nullable=False)
    message = Column(Text, nullable=False)
    channel = Column(String(32), nullable=False, default="InApp")
    deduplication_key = Column(String(128), nullable=False)
    read_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


# ============================================================================
# MODULE: reporting (EventMetrics projection)
# ============================================================================

class EventMetrics(Base):
    __tablename__ = "event_metrics"

    event_id = Column(Integer, ForeignKey("events.id", ondelete="CASCADE"), primary_key=True)
    confirmed_count = Column(Integer, nullable=False, default=0)
    held_seats_count = Column(Integer, nullable=False, default=0)
    waitlist_count = Column(Integer, nullable=False, default=0)
    attended_count = Column(Integer, nullable=False, default=0)
    no_show_count = Column(Integer, nullable=False, default=0)
    refreshed_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    version = Column(Integer, nullable=False, default=1)


# ============================================================================
# MODULE: passport (ActivityEntry projection)
# ============================================================================

class ActivityEntry(Base):
    __tablename__ = "activity_entries"
    __table_args__ = (UniqueConstraint("source_type", "source_id", name="uq_passport_source"),)

    id = Column(Integer, primary_key=True, index=True)
    student_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    event_id = Column(Integer, ForeignKey("events.id", ondelete="CASCADE"), nullable=False, index=True)
    participation_type = Column(String(32), nullable=False)  # Attendee | Organizer
    source_type = Column(String(32), nullable=False)  # Attendance | EventTeamMember
    source_id = Column(Integer, nullable=False)
    verification_status = Column(String(32), nullable=False, default="Verified")  # Verified | Revoked
    verification_code = Column(String(64), unique=True, nullable=False)
    recorded_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


# ============================================================================
# INFRASTRUCTURE: Outbox, ProcessedEvent (Idempotency), AuditLog
# ============================================================================

class OutboxEvent(Base):
    __tablename__ = "outbox_events"

    id = Column(Integer, primary_key=True, index=True)
    event_id = Column(String(64), unique=True, nullable=False)
    event_type = Column(String(128), nullable=False)
    correlation_id = Column(String(64), nullable=False)
    payload_json = Column(Text, nullable=False)
    status = Column(String(32), nullable=False, default="Pending", index=True)  # Pending | Published | DeadLetter
    retry_count = Column(Integer, nullable=False, default=0)
    last_error = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    published_at = Column(DateTime(timezone=True), nullable=True)


class ProcessedEvent(Base):
    __tablename__ = "processed_events"
    __table_args__ = (UniqueConstraint("subscriber_id", "event_id", name="uq_sub_event"),)

    id = Column(Integer, primary_key=True, index=True)
    subscriber_id = Column(String(64), nullable=False)
    event_id = Column(String(64), nullable=False)
    processed_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id = Column(Integer, primary_key=True, index=True)
    actor_id = Column(Integer, nullable=True)
    action = Column(String(128), nullable=False)
    target = Column(String(255), nullable=False)
    reason = Column(Text, nullable=True)
    correlation_id = Column(String(64), nullable=True)
    occurred_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
