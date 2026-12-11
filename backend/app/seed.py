"""Seeds demo data so the UEMS application is immediately usable."""
from datetime import datetime, timedelta, timezone
from sqlalchemy.orm import Session

from app.core.events import flush_outbox, record_outbox_event
from app.core.models import Category, Event, EventTeamMember, Membership, Organization, User, Venue, VenueReservation
from app.core.security import hash_password


def seed_database(db: Session) -> None:
    if db.query(User).first():
        return

    admin = User(
        email="admin@university.edu",
        full_name="Dr. Sarah Ahmed (Admin)",
        university_id="ADM-001",
        password_hash=hash_password("admin123"),
        platform_role="Admin",
        is_active=True,
    )
    lead = User(
        email="lead@university.edu",
        full_name="Ali Raza (ACM Lead)",
        university_id="CS-2022-014",
        password_hash=hash_password("lead123"),
        platform_role="Student",
        is_active=True,
    )
    staff = User(
        email="staff@university.edu",
        full_name="Zainab Khan (Check-in Staff)",
        university_id="CS-2023-088",
        password_hash=hash_password("staff123"),
        platform_role="Student",
        is_active=True,
    )
    student = User(
        email="student@university.edu",
        full_name="Hamza Tariq (Student)",
        university_id="SE-2024-102",
        password_hash=hash_password("student123"),
        platform_role="Student",
        is_active=True,
    )
    db.add_all([admin, lead, staff, student])
    db.flush()

    acm = Organization(
        name="ACM Student Chapter",
        org_type="Society",
        description="Computing, hackathons, and technical workshops.",
        status="Active",
    )
    ieee = Organization(
        name="IEEE Robotics Society",
        org_type="Society",
        description="Hardware, robotics, and AI competitions.",
        status="Active",
    )
    db.add_all([acm, ieee])
    db.flush()

    db.add(Membership(organization_id=acm.id, user_id=lead.id, role="Lead", status="Active"))
    db.add(Membership(organization_id=acm.id, user_id=staff.id, role="Organizer", status="Active"))

    cats = [
        Category(name="Tech & Coding"),
        Category(name="Robotics & AI"),
        Category(name="Career & Seminars"),
        Category(name="Sports & Culture"),
    ]
    db.add_all(cats)
    db.flush()

    v1 = Venue(name="Main Auditorium", location="Block A, Ground Floor", capacity=250, is_available=True)
    v2 = Venue(name="CS Seminar Hall", location="Block C, 2nd Floor", capacity=80, is_available=True)
    v3 = Venue(name="Innovation Lab", location="Block D, 1st Floor", capacity=40, is_available=True)
    db.add_all([v1, v2, v3])
    db.flush()

    now = datetime.now(timezone.utc)
    ev1 = Event(
        host_organization_id=acm.id,
        category_id=cats[0].id,
        venue_id=v2.id,
        title="Full-Stack & Pub/Sub Architecture Workshop",
        description="Hands-on workshop building scalable event-driven web apps with React, FastAPI, and RabbitMQ.",
        start_time=now + timedelta(minutes=10),  # Already inside 30-min check-in window for easy demo!
        end_time=now + timedelta(hours=3),
        registration_deadline=now + timedelta(hours=2),
        capacity=50,
        status="Published",
        created_by=lead.id,
    )
    ev2 = Event(
        host_organization_id=ieee.id,
        category_id=cats[1].id,
        venue_id=v1.id,
        title="Annual RoboWars & AI Expo 2026",
        description="University-wide robotics showdown and AI project showcase.",
        start_time=now + timedelta(days=3),
        end_time=now + timedelta(days=3, hours=5),
        registration_deadline=now + timedelta(days=2),
        capacity=200,
        status="Published",
        created_by=admin.id,
    )
    db.add_all([ev1, ev2])
    db.flush()

    db.add(
        VenueReservation(
            venue_id=v2.id, event_id=ev1.id, start_time=ev1.start_time, end_time=ev1.end_time, status="Confirmed"
        )
    )
    db.add(
        VenueReservation(
            venue_id=v1.id, event_id=ev2.id, start_time=ev2.start_time, end_time=ev2.end_time, status="Confirmed"
        )
    )
    db.add(
        EventTeamMember(
            event_id=ev1.id,
            user_id=lead.id,
            organization_id=acm.id,
            role="EventManager",
            permissions="host,manage",
            status="Active",
        )
    )
    db.add(
        EventTeamMember(
            event_id=ev1.id,
            user_id=staff.id,
            organization_id=acm.id,
            role="CheckInStaff",
            permissions="checkin",
            status="Active",
        )
    )

    record_outbox_event(
        db,
        "EventPublished",
        {
            "actor_id": lead.id,
            "event_id": ev1.id,
            "title": ev1.title,
            "host_organization_id": acm.id,
            "category_id": cats[0].id,
        },
    )
    record_outbox_event(
        db,
        "EventPublished",
        {
            "actor_id": admin.id,
            "event_id": ev2.id,
            "title": ev2.title,
            "host_organization_id": ieee.id,
            "category_id": cats[1].id,
        },
    )
    db.commit()
    flush_outbox(db)
