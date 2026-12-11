import hashlib
import io
from datetime import datetime, timedelta, timezone
from typing import Optional

import qrcode
from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.core.deps import get_current_user, user_can_checkin_event, user_can_manage_event
from app.core.events import flush_outbox, record_outbox_event
from app.core.models import Attendance, Event, QRCredential, Registration, User
from app.core.security import verify_signed_qr_token

router = APIRouter(prefix="/api/attendance", tags=["Attendance"])
settings = get_settings()


def _ensure_aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


class QRScanRequest(BaseModel):
    event_id: int
    qr_token: str


class ManualCheckInRequest(BaseModel):
    event_id: int
    registration_id: int


class AttendanceCorrectionRequest(BaseModel):
    status: str  # Present | Revoked
    reason: str


@router.get("/qr-image/{registration_id}")
def get_qr_image(registration_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    reg = db.query(Registration).filter(Registration.id == registration_id).first()
    if not reg:
        raise HTTPException(status_code=404, detail="Registration not found")
    if reg.student_id != user.id and user.platform_role != "Admin":
        raise HTTPException(status_code=403, detail="Not authorized")
    qr = db.query(QRCredential).filter(QRCredential.registration_id == reg.id, QRCredential.is_valid == True).first()
    if not qr:
        raise HTTPException(status_code=404, detail="No valid QR credential")

    img = qrcode.make(qr.token)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return Response(content=buf.getvalue(), media_type="image/png")


def _perform_checkin(db: Session, ev: Event, reg: Registration, staff: User) -> dict:
    now = datetime.now(timezone.utc)
    if ev.status != "Published":
        raise HTTPException(status_code=400, detail=f"Cannot check in for event in '{ev.status}' status")

    # FR-08.03: Check-in window (30 mins before start until event end)
    window_start = _ensure_aware(ev.start_time) - timedelta(minutes=settings.checkin_window_before_minutes)
    window_end = _ensure_aware(ev.end_time)
    if now < window_start or now > window_end:
        raise HTTPException(
            status_code=400,
            detail=f"Check-in window is {window_start.isoformat()} to {window_end.isoformat()}",
        )

    if reg.status == "Attended":
        raise HTTPException(status_code=409, detail="Duplicate check-in prevented: student already checked in")
    if reg.status != "Confirmed":
        raise HTTPException(status_code=400, detail=f"Registration is '{reg.status}', not Confirmed")

    existing_att = db.query(Attendance).filter(Attendance.registration_id == reg.id).first()
    if existing_att and existing_att.status == "Present":
        raise HTTPException(status_code=409, detail="Attendance already recorded")

    if existing_att:
        existing_att.status = "Present"
        existing_att.marked_by = staff.id
        existing_att.check_in_time = now
        att = existing_att
    else:
        att = Attendance(
            registration_id=reg.id,
            event_id=ev.id,
            student_id=reg.student_id,
            status="Present",
            marked_by=staff.id,
            check_in_time=now,
        )
        db.add(att)

    reg.status = "Attended"
    db.flush()
    record_outbox_event(
        db,
        "AttendanceMarked",
        {
            "actor_id": staff.id,
            "event_id": ev.id,
            "attendance_id": att.id,
            "registration_id": reg.id,
            "student_id": reg.student_id,
        },
    )
    db.commit()
    flush_outbox(db)

    student = db.query(User).filter(User.id == reg.student_id).first()
    return {
        "attendance_id": att.id,
        "registration_id": reg.id,
        "status": "Present",
        "check_in_time": _ensure_aware(att.check_in_time).isoformat(),
        "student": {
            "id": student.id,
            "full_name": student.full_name,
            "university_id": student.university_id,
            "username": student.username,
        }
        if student
        else None,
    }


@router.post("/scan")
def scan_qr(body: QRScanRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    ev = db.query(Event).filter(Event.id == body.event_id).first()
    if not ev:
        raise HTTPException(status_code=404, detail="Event not found")
    if not user_can_checkin_event(db, user, ev.id, ev.host_organization_id):
        raise HTTPException(status_code=403, detail="Not authorized for check-in on this event")

    decoded = verify_signed_qr_token(body.qr_token)
    if not decoded or decoded.get("eid") != ev.id:
        raise HTTPException(status_code=400, detail="Invalid QR credential for this event")

    token_hash = hashlib.sha256(body.qr_token.encode("utf-8")).hexdigest()
    qr = (
        db.query(QRCredential)
        .filter(QRCredential.token_hash == token_hash, QRCredential.is_valid == True)
        .first()
    )
    if not qr:
        raise HTTPException(status_code=400, detail="QR credential has been invalidated or not found")

    reg = db.query(Registration).filter(Registration.id == qr.registration_id, Registration.event_id == ev.id).first()
    if not reg:
        raise HTTPException(status_code=404, detail="Registration not found")

    return _perform_checkin(db, ev, reg, user)


@router.post("/manual")
def manual_checkin(body: ManualCheckInRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    ev = db.query(Event).filter(Event.id == body.event_id).first()
    if not ev:
        raise HTTPException(status_code=404, detail="Event not found")
    if not user_can_checkin_event(db, user, ev.id, ev.host_organization_id):
        raise HTTPException(status_code=403, detail="Not authorized for check-in on this event")

    reg = (
        db.query(Registration)
        .filter(Registration.id == body.registration_id, Registration.event_id == ev.id)
        .first()
    )
    if not reg:
        raise HTTPException(status_code=404, detail="Registration not found")
    return _perform_checkin(db, ev, reg, user)


@router.patch("/{attendance_id}/correct")
def correct_attendance(
    attendance_id: int,
    body: AttendanceCorrectionRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    att = db.query(Attendance).filter(Attendance.id == attendance_id).first()
    if not att:
        raise HTTPException(status_code=404, detail="Attendance record not found")
    ev = db.query(Event).filter(Event.id == att.event_id).first()
    if not user_can_manage_event(db, user, ev.id, ev.host_organization_id):
        raise HTTPException(status_code=403, detail="Only Event Managers or Admins can correct attendance")
    if body.status not in {"Present", "Revoked"}:
        raise HTTPException(status_code=400, detail="Status must be Present or Revoked")

    att.status = body.status
    att.correction_reason = body.reason
    reg = db.query(Registration).filter(Registration.id == att.registration_id).first()
    if reg:
        reg.status = "Attended" if body.status == "Present" else "Confirmed"

    etype = "AttendanceMarked" if body.status == "Present" else "AttendanceRevoked"
    record_outbox_event(
        db,
        etype,
        {
            "actor_id": user.id,
            "event_id": ev.id,
            "attendance_id": att.id,
            "registration_id": att.registration_id,
            "student_id": att.student_id,
            "reason": body.reason,
        },
    )
    db.commit()
    flush_outbox(db)
    return {"attendance_id": att.id, "status": att.status, "reason": att.correction_reason}
