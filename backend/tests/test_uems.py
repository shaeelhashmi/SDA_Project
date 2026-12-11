import os
import sys
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.engine.url import make_url

TEST_DB_URL = os.environ.get("TEST_DATABASE_URL", "sqlite:///./test_uems.db")
os.environ["DATABASE_URL"] = TEST_DB_URL
os.environ["RABBITMQ_URL"] = ""

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.core.database import Base, build_engine_kwargs, engine, normalize_database_url
from app.main import app


@pytest.fixture(scope="module")
def client():
    is_sqlite = TEST_DB_URL.startswith("sqlite")
    if is_sqlite and os.path.exists("test_uems.db"):
        os.remove("test_uems.db")
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    with TestClient(app) as c:
        yield c
    engine.dispose()
    if is_sqlite and os.path.exists("test_uems.db"):
        os.remove("test_uems.db")


def _login(client: TestClient, username: str, password: str) -> dict:
    res = client.post("/api/auth/login", json={"username": username, "password": password})
    assert res.status_code == 200, res.text
    token = res.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_supabase_database_url_normalization_and_engine_kwargs():
    assert (
        normalize_database_url("postgres://u:p@host:6543/postgres")
        == "postgresql+psycopg://u:p@host:6543/postgres"
    )
    assert (
        normalize_database_url("postgresql://u:p@host:6543/postgres")
        == "postgresql+psycopg://u:p@host:6543/postgres"
    )

    supa_kwargs = build_engine_kwargs(
        "postgresql+psycopg://postgres.ref:pw@aws-0-us-east-1.pooler.supabase.com:6543/postgres"
    )
    assert supa_kwargs["connect_args"]["prepare_threshold"] is None
    assert supa_kwargs["connect_args"]["sslmode"] == "require"

    local_kwargs = build_engine_kwargs("postgresql+psycopg://u:p@localhost:5432/postgres")
    assert local_kwargs["connect_args"]["prepare_threshold"] is None
    assert "sslmode" not in local_kwargs["connect_args"]

    raw_special = normalize_database_url(
        "postgresql://postgres:abc@!%^&&*&&^@db.example.supabase.co:5432/postgres"
    )
    parsed_special = make_url(raw_special)
    assert parsed_special.host == "db.example.supabase.co"
    assert parsed_special.port == 5432
    assert parsed_special.password == "abc@!%^&&*&&^"

    already_encoded = normalize_database_url(
        "postgresql://postgres:abc%40123%23@db.example.supabase.co:5432/postgres"
    )
    parsed_encoded = make_url(already_encoded)
    assert parsed_encoded.password == "abc@123#"


def test_clean_startup_has_no_dummy_data_and_first_user_is_admin(client: TestClient):
    assert client.get("/api/events").json() == []
    assert client.get("/api/organizations").json() == []
    assert client.get("/api/organizations/categories").json() == []
    assert client.get("/api/venues").json() == []

    first = client.post(
        "/api/auth/register",
        json={"full_name": "Admin User", "username": "admin", "password": "password123"},
    )
    assert first.status_code == 201, first.text
    assert first.json()["user"]["platform_role"] == "Admin"

    for uname, name in [("lead", "Lead User"), ("staff", "Staff User"), ("student", "Student User")]:
        res = client.post(
            "/api/auth/register",
            json={"full_name": name, "username": uname, "password": "password123"},
        )
        assert res.status_code == 201, res.text
        assert res.json()["user"]["platform_role"] == "Student"


def test_username_registration_validation(client: TestClient):
    for bad_username in ["outsider@gmail.com", "bad_user", "user-1", "has space", "ab"]:
        res = client.post(
            "/api/auth/register",
            json={
                "full_name": "Bad User",
                "username": bad_username,
                "password": "password123",
            },
        )
        assert res.status_code == 422, f"Expected 422 for {bad_username}, got {res.status_code}"

    res2 = client.post(
        "/api/auth/register",
        json={
            "full_name": "Ayesha Noor",
            "username": "ayesha2024",
            "password": "password123",
        },
    )
    assert res2.status_code == 201, res2.text
    assert res2.json()["user"]["username"] == "ayesha2024"
    assert res2.json()["user"]["university_id"] is None

    dup = client.post(
        "/api/auth/register",
        json={
            "full_name": "Duplicate User",
            "username": "Ayesha2024",
            "password": "password123",
        },
    )
    assert dup.status_code == 409


def test_event_lifecycle_venue_conflict_and_capacity_guard(client: TestClient):
    admin_h = _login(client, "admin", "password123")
    lead_h = _login(client, "lead", "password123")

    org_res = client.post(
        "/api/organizations",
        headers=admin_h,
        json={"name": "ACM Student Chapter", "org_type": "Society"},
    )
    assert org_res.status_code == 201, org_res.text
    org_id = org_res.json()["id"]

    assert (
        client.post(
            f"/api/organizations/{org_id}/members",
            headers=admin_h,
            json={"username": "lead", "role": "Lead"},
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/api/organizations/{org_id}/members",
            headers=admin_h,
            json={"username": "staff", "role": "Organizer"},
        ).status_code
        == 200
    )

    cat_res = client.post(
        "/api/organizations/categories",
        headers=admin_h,
        json={"name": "Tech & Coding"},
    )
    assert cat_res.status_code == 201, cat_res.text
    cat_id = cat_res.json()["id"]

    venue_res = client.post(
        "/api/venues",
        headers=admin_h,
        json={"name": "Innovation Lab", "location": "Block D", "capacity": 40},
    )
    assert venue_res.status_code == 201, venue_res.text
    venue_id = venue_res.json()["id"]

    now = datetime.now(timezone.utc)
    # Admins cannot create/manage events as organizers
    admin_create = client.post(
        "/api/events",
        headers=admin_h,
        json={
            "host_organization_id": org_id,
            "category_id": cat_id,
            "venue_id": venue_id,
            "title": "Admin Blocked Event",
            "description": "Should fail",
            "start_time": (now + timedelta(minutes=5)).isoformat(),
            "end_time": (now + timedelta(hours=3)).isoformat(),
            "registration_deadline": (now + timedelta(hours=2)).isoformat(),
            "capacity": 1,
        },
    )
    assert admin_create.status_code == 403

    # Create event 1 in Innovation Lab (capacity 40), set event capacity=1 to test waitlist
    ev_res = client.post(
        "/api/events",
        headers=lead_h,
        json={
            "host_organization_id": org_id,
            "category_id": cat_id,
            "venue_id": venue_id,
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

    # Draft can be edited before submission
    edit_res = client.put(
        f"/api/events/{ev1_id}",
        headers=lead_h,
        json={"description": "Updated mini hackathon", "capacity": 1},
    )
    assert edit_res.status_code == 200, edit_res.text
    assert edit_res.json()["description"] == "Updated mini hackathon"

    # Create overlapping event 2 in same venue
    ev2_res = client.post(
        "/api/events",
        headers=lead_h,
        json={
            "host_organization_id": org_id,
            "category_id": cat_id,
            "venue_id": venue_id,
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

    # Scoped /managed and /checkin views: another society's organizer cannot see ACM events
    assert client.post(
        "/api/auth/register",
        json={"full_name": "AI Lead", "username": "ailead", "password": "password123"},
    ).status_code == 201
    ai_org = client.post(
        "/api/organizations",
        headers=admin_h,
        json={"name": "AI Club", "org_type": "Society"},
    )
    assert ai_org.status_code == 201
    assert client.post(
        f"/api/organizations/{ai_org.json()['id']}/members",
        headers=admin_h,
        json={"username": "ailead", "role": "Lead"},
    ).status_code == 200
    ai_lead_h = _login(client, "ailead", "password123")
    staff_h = _login(client, "staff", "password123")

    assert client.get("/api/events/managed", headers=ai_lead_h).json() == []
    assert client.get("/api/events/checkin", headers=ai_lead_h).json() == []
    assert client.get("/api/events/managed", headers=admin_h).json() == []
    assert any(e["id"] == ev1_id for e in client.get("/api/events/managed", headers=lead_h).json())
    assert [e["id"] for e in client.get("/api/events/checkin", headers=staff_h).json()] == [ev1_id]


def test_sync_waitlist_promotion_qr_checkin_and_passport(client: TestClient):
    s1_h = _login(client, "student", "password123")
    s2_h = _login(client, "ayesha2024", "password123")
    staff_h = _login(client, "staff", "password123")
    lead_h = _login(client, "lead", "password123")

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
