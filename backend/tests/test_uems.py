import os
import sys
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

os.environ["DATABASE_URL"] = "sqlite:///./test_uems.db"
os.environ["RABBITMQ_URL"] = ""

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.core.database import Base, engine
from app.main import app


@pytest.fixture(scope="module")
def client():
    if os.path.exists("test_uems.db"):
        os.remove("test_uems.db")
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    with TestClient(app) as c:
        yield c
    engine.dispose()
    if os.path.exists("test_uems.db"):
        os.remove("test_uems.db")


def _login(client: TestClient, email: str, password: str) -> dict:
    res = client.post("/api/auth/login", json={"email": email, "password": password})
    assert res.status_code == 200, res.text
    token = res.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_university_email_enforcement(client: TestClient):
    res = client.post(
        "/api/auth/register",
        json={
            "email": "outsider@gmail.com",
            "full_name": "Outsider",
            "university_id": "EXT-1",
            "password": "password123",
        },
    )
    assert res.status_code == 400

    res2 = client.post(
        "/api/auth/register",
        json={
            "email": "ayesha@university.edu",
            "full_name": "Ayesha Noor",
            "university_id": "CS-2024-200",
            "password": "password123",
        },
    )
    assert res2.status_code == 201
    assert res2.json()["user"]["email"] == "ayesha@university.edu"


def test_event_lifecycle_venue_conflict_and_capacity_guard(client: TestClient):
    lead_h = _login(client, "lead@university.edu", "lead123")
    admin_h = _login(client, "admin@university.edu", "admin123")

    now = datetime.now(timezone.utc)
    # Create event 1 in Innovation Lab (capacity 40), set event capacity=1 to test waitlist
    ev_res = client.post(
        "/api/events",
        headers=lead_h,
        json={
            "host_organization_id": 1,
            "category_id": 1,
            "venue_id": 3,
            "title": "AI Hackathon",
            "description": "Mini hackathon",
            "start_time": (now + timedelta(minutes=5)).isoformat(),
            "end_time": (now + timedelta(hours=3)).isoformat(),
            "registration_deadline": (now + timedelta(hours=2)).isoformat(),
            "capacity": 1,
        },
    )
    assert ev_res.status_code == 201, ev_res.text
    ev1_id = ev_res.json()["id"]

    # Create overlapping event 2 in same venue
    ev2_res = client.post(
        "/api/events",
        headers=lead_h,
        json={
            "host_organization_id": 1,
            "category_id": 1,
            "venue_id": 3,
            "title": "Overlapping Event",
            "description": "Conflict test",
            "start_time": (now + timedelta(minutes=30)).isoformat(),
            "end_time": (now + timedelta(hours=2)).isoformat(),
            "registration_deadline": (now + timedelta(hours=1)).isoformat(),
            "capacity": 10,
        },
    )
    assert ev2_res.status_code == 201
    ev2_id = ev2_res.json()["id"]

    # Submit and approve event 1
    assert client.post(f"/api/events/{ev1_id}/submit", headers=lead_h).status_code == 200
    assert client.post(f"/api/events/{ev1_id}/approve", headers=admin_h, json={}).status_code == 200

    # Submit and try to approve overlapping event 2 -> 409 Conflict
    assert client.post(f"/api/events/{ev2_id}/submit", headers=lead_h).status_code == 200
    conflict_res = client.post(f"/api/events/{ev2_id}/approve", headers=admin_h, json={})
    assert conflict_res.status_code == 409

    # Publish event 1
    pub_res = client.post(f"/api/events/{ev1_id}/publish", headers=lead_h)
    assert pub_res.status_code == 200
    assert pub_res.json()["status"] == "Published"


def test_sync_waitlist_promotion_qr_checkin_and_passport(client: TestClient):
    s1_h = _login(client, "student@university.edu", "student123")
    s2_h = _login(client, "ayesha@university.edu", "password123")
    staff_h = _login(client, "staff@university.edu", "staff123")
    lead_h = _login(client, "lead@university.edu", "lead123")

    # Find AI Hackathon (capacity 1)
    events = client.get("/api/events?search=AI Hackathon").json()
    ev_id = events[0]["id"]

    # Student 1 gets confirmed seat
    r1 = client.post(f"/api/registrations/events/{ev_id}", headers=s1_h)
    assert r1.status_code == 201
    assert r1.json()["status"] == "Confirmed"

    # Student 2 goes to waitlist
    r2 = client.post(f"/api/registrations/events/{ev_id}", headers=s2_h)
    assert r2.status_code == 201
    assert r2.json()["status"] == "Waitlisted"

    # Student 1 cancels -> Student 2 is synchronously offered seat
    cancel_res = client.delete(f"/api/registrations/events/{ev_id}", headers=s1_h)
    assert cancel_res.status_code == 200
    offer_id = cancel_res.json()["promoted_offer_id"]
    assert offer_id is not None

    # Student 2 accepts offer -> Confirmed + QR token
    acc_res = client.post(f"/api/registrations/offers/{offer_id}/accept", headers=s2_h)
    assert acc_res.status_code == 200
    assert acc_res.json()["status"] == "Confirmed"
    qr_token = acc_res.json()["qr_token"]

    # Staff scans QR -> Present
    scan_res = client.post(
        "/api/attendance/scan",
        headers=staff_h,
        json={"event_id": ev_id, "qr_token": qr_token},
    )
    assert scan_res.status_code == 200, scan_res.text
    assert scan_res.json()["student"]["full_name"] == "Ayesha Noor"

    # Duplicate scan -> 409 Conflict
    dup_res = client.post(
        "/api/attendance/scan",
        headers=staff_h,
        json={"event_id": ev_id, "qr_token": qr_token},
    )
    assert dup_res.status_code == 409

    # Student 2's Activity Passport has verified entry & public verification works
    passport = client.get("/api/passport/me", headers=s2_h).json()
    assert len(passport["entries"]) == 1
    code = passport["entries"][0]["verification_code"]
    verify = client.get(f"/api/passport/verify/{code}")
    assert verify.status_code == 200
    assert verify.json()["valid"] is True

    # Live reporting metrics reflect 1 confirmed & 1 attended
    metrics = client.get(f"/api/reporting/events/{ev_id}", headers=lead_h).json()
    assert metrics["attended_count"] == 1
    assert metrics["attendance_percentage"] == 100.0
