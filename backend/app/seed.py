"""Seeds bootstrap accounts, societies, categories, and venues."""
from sqlalchemy.orm import Session

from app.core.models import Category, Membership, Organization, User, Venue
from app.core.security import hash_password


def seed_database(db: Session) -> None:
    if db.query(User).first():
        return

    admin = User(
        username="admin",
        full_name="Dr. Sarah Ahmed (Admin)",
        university_id="ADM-001",
        password_hash=hash_password("admin123"),
        platform_role="Admin",
        is_active=True,
    )
    lead = User(
        username="lead",
        full_name="Ali Raza (ACM Lead)",
        university_id="CS-2022-014",
        password_hash=hash_password("lead123"),
        platform_role="Student",
        is_active=True,
    )
    staff = User(
        username="staff",
        full_name="Zainab Khan (Check-in Staff)",
        university_id="CS-2023-088",
        password_hash=hash_password("staff123"),
        platform_role="Student",
        is_active=True,
    )
    student = User(
        username="student",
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
    db.commit()
