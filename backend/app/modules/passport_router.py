import io
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Response
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user
from app.core.models import ActivityEntry, Event, User

router = APIRouter(prefix="/api/passport", tags=["Activity Passport"])


def _serialize_entry(db: Session, entry: ActivityEntry) -> dict:
    ev = db.query(Event).filter(Event.id == entry.event_id).first()
    return {
        "id": entry.id,
        "event_id": entry.event_id,
        "event_title": ev.title if ev else None,
        "event_date": ev.start_time.isoformat() if ev else None,
        "category_name": ev.category.name if ev and ev.category else None,
        "organization_name": ev.host_organization.name if ev and ev.host_organization else None,
        "participation_type": entry.participation_type,
        "verification_status": entry.verification_status,
        "verification_code": entry.verification_code,
        "recorded_at": entry.recorded_at.isoformat(),
    }


@router.get("/me")
def my_passport(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    entries = (
        db.query(ActivityEntry)
        .filter(ActivityEntry.student_id == user.id, ActivityEntry.verification_status == "Verified")
        .order_by(ActivityEntry.recorded_at.desc())
        .all()
    )
    return {
        "student": {
            "id": user.id,
            "full_name": user.full_name,
            "university_id": user.university_id,
            "username": user.username,
        },
        "entries": [_serialize_entry(db, e) for e in entries],
    }


@router.get("/me/export")
def export_passport_pdf(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    entries = (
        db.query(ActivityEntry)
        .filter(ActivityEntry.student_id == user.id, ActivityEntry.verification_status == "Verified")
        .order_by(ActivityEntry.recorded_at.desc())
        .all()
    )
    buf = io.BytesIO()
    p = canvas.Canvas(buf, pagesize=letter)
    p.setFont("Helvetica-Bold", 15)
    p.drawString(40, 750, "UEMS Verified Student Activity Passport")
    p.setFont("Helvetica", 11)
    p.drawString(40, 730, f"Student: {user.full_name} ({user.university_id or user.username})")
    p.drawString(40, 714, f"Exported: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}")

    y = 680
    if not entries:
        p.drawString(40, y, "No verified activities recorded yet.")
    for e in entries:
        if y < 60:
            p.showPage()
            y = 750
        ev = db.query(Event).filter(Event.id == e.event_id).first()
        org = ev.host_organization.name if ev and ev.host_organization else "-"
        cat = ev.category.name if ev and ev.category else "-"
        title = ev.title if ev else f"Event #{e.event_id}"
        p.setFont("Helvetica-Bold", 10)
        p.drawString(40, y, f"{title} [{e.participation_type}]")
        p.setFont("Helvetica", 9)
        p.drawString(40, y - 13, f"Org: {org} | Category: {cat} | Verify Code: {e.verification_code}")
        y -= 34
    p.save()
    return Response(
        content=buf.getvalue(),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="passport_{user.id}.pdf"'},
    )


@router.get("/verify/{code}")
def verify_passport_code(code: str, db: Session = Depends(get_db)):
    """Public read-only verification endpoint for exported Activity Passport entries."""
    entry = db.query(ActivityEntry).filter(ActivityEntry.verification_code == code.strip().upper()).first()
    if not entry:
        raise HTTPException(status_code=404, detail="Verification code not found")
    student = db.query(User).filter(User.id == entry.student_id).first()
    ev = db.query(Event).filter(Event.id == entry.event_id).first()
    return {
        "valid": entry.verification_status == "Verified",
        "verification_status": entry.verification_status,
        "verification_code": entry.verification_code,
        "student_name": student.full_name if student else None,
        "university_id": student.university_id if student else None,
        "username": student.username if student else None,
        "event_title": ev.title if ev else None,
        "organization_name": ev.host_organization.name if ev and ev.host_organization else None,
        "participation_type": entry.participation_type,
        "recorded_at": entry.recorded_at.isoformat(),
    }
