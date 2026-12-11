from datetime import datetime, timedelta, timezone
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.core.deps import get_current_user, user_can_checkin_event
from app.core.events import flush_outbox, record_outbox_event
from app.core.models import Event, QRCredential, Registration, SeatOffer, User, WaitlistEntry
from app.core.security import generate_signed_qr_token

router = APIRouter(prefix="/api/registrations", tags=["Registration & Waitlist"])
settings = get_settings()


def _ensure_aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _promote_next_waitlisted_sync(db: Session, ev: Event, actor_id: int) -> SeatOffer | None:
    """FR-07.02: Synchronous FIFO promotion inside the caller's ACID transaction."""
    db.flush()
    now = datetime.now(timezone.utc)
    if ev.status != "Published" or now > _ensure_aware(ev.registration_deadline):
        return None

    confirmed = (
        db.query(Registration)
        .filter(Registration.event_id == ev.id, Registration.status.in_(["Confirmed", "Attended", "NoShow"]))
        .count()
    )
    held = (
        db.query(SeatOffer)
        .filter(SeatOffer.event_id == ev.id, SeatOffer.status == "Pending", SeatOffer.expires_at > now)
        .count()
    )
    if confirmed + held >= ev.capacity:
        return None

    next_entry = (
        db.query(WaitlistEntry)
        .filter(WaitlistEntry.event_id == ev.id, WaitlistEntry.status == "Waiting")
        .order_by(WaitlistEntry.joined_at.asc(), WaitlistEntry.id.asc())
        .first()
    )
    if not next_entry:
        return None

    default_expiry = now + timedelta(minutes=settings.waitlist_offer_minutes)
    deadline = _ensure_aware(ev.registration_deadline)
    expires_at = min(default_expiry, deadline)

    next_entry.status = "Offered"
    reg = (
        db.query(Registration)
        .filter(Registration.event_id == ev.id, Registration.student_id == next_entry.student_id)
        .first()
    )
    if reg:
        reg.status = "Offered"

    offer = SeatOffer(
        waitlist_entry_id=next_entry.id,
        event_id=ev.id,
        student_id=next_entry.student_id,
        status="Pending",
        expires_at=expires_at,
    )
    db.add(offer)
    db.flush()
    record_outbox_event(
        db,
        "SeatOffered",
        {
            "actor_id": actor_id,
            "event_id": ev.id,
            "event_title": ev.title,
            "student_id": next_entry.student_id,
            "offer_id": offer.id,
            "expires_at": expires_at.isoformat(),
        },
    )
    return offer


def _create_qr_for_registration(db: Session, reg: Registration) -> QRCredential:
    token, token_hash = generate_signed_qr_token(reg.id, reg.event_id, reg.student_id)
    existing = db.query(QRCredential).filter(QRCredential.registration_id == reg.id).first()
    if existing:
        existing.token = token
        existing.token_hash = token_hash
        existing.is_valid = True
        return existing
    qr = QRCredential(registration_id=reg.id, token=token, token_hash=token_hash, is_valid=True)
    db.add(qr)
    return qr


@router.get("/me")
def my_registrations(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    regs = (
        db.query(Registration)
        .filter(Registration.student_id == user.id)
        .order_by(Registration.registered_at.desc())
        .all()
    )
    offers = (
        db.query(SeatOffer)
        .filter(SeatOffer.student_id == user.id, SeatOffer.status == "Pending")
        .all()
    )
    offer_by_event = {o.event_id: o for o in offers}
    result = []
    for r in regs:
        qr = db.query(QRCredential).filter(QRCredential.registration_id == r.id, QRCredential.is_valid == True).first()
        off = offer_by_event.get(r.event_id)
        result.append(
            {
                "id": r.id,
                "event_id": r.event_id,
                "event_title": r.event.title if r.event else None,
                "event_start_time": _ensure_aware(r.event.start_time).isoformat() if r.event else None,
                "event_status": r.event.status if r.event else None,
                "venue_name": r.event.venue.name if r.event and r.event.venue else None,
                "status": r.status,
                "registered_at": _ensure_aware(r.registered_at).isoformat(),
                "qr_token": qr.token if qr else None,
                "pending_offer": {
                    "offer_id": off.id,
                    "expires_at": _ensure_aware(off.expires_at).isoformat(),
                }
                if off
                else None,
            }
        )
    return result


@router.get("/event/{event_id}/participants")
def list_event_participants(
    event_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ev = db.query(Event).filter(Event.id == event_id).first()
    if not ev:
        raise HTTPException(status_code=404, detail="Event not found")
    if not user_can_checkin_event(db, user, ev.id, ev.host_organization_id):
        raise HTTPException(status_code=403, detail="Not authorized to view participants")

    regs = db.query(Registration).filter(Registration.event_id == event_id).order_by(Registration.id.asc()).all()
    return [
        {
            "registration_id": r.id,
            "student_id": r.student_id,
            "full_name": r.student.full_name if r.student else None,
            "username": r.student.username if r.student else None,
            "university_id": r.student.university_id if r.student else None,
            "status": r.status,
            "registered_at": _ensure_aware(r.registered_at).isoformat(),
        }
        for r in regs
    ]


@router.post("/events/{event_id}", status_code=status.HTTP_201_CREATED)
def register_for_event(event_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    now = datetime.now(timezone.utc)
    # Lock event row when supported (PostgreSQL)
    ev = db.query(Event).filter(Event.id == event_id).with_for_update().first()
    if not ev:
        raise HTTPException(status_code=404, detail="Event not found")
    if ev.status != "Published":
        raise HTTPException(status_code=400, detail="Event is not open for registration")
    if now > _ensure_aware(ev.registration_deadline):
        raise HTTPException(status_code=400, detail="Registration deadline has passed")

    existing = (
        db.query(Registration)
        .filter(Registration.event_id == event_id, Registration.student_id == user.id)
        .first()
    )
    if existing and existing.status in {"Confirmed", "Waitlisted", "Offered", "Attended"}:
        raise HTTPException(status_code=409, detail=f"Already registered with status '{existing.status}'")

    confirmed = (
        db.query(Registration)
        .filter(Registration.event_id == event_id, Registration.status.in_(["Confirmed", "Attended", "NoShow"]))
        .count()
    )
    held = (
        db.query(SeatOffer)
        .filter(SeatOffer.event_id == event_id, SeatOffer.status == "Pending", SeatOffer.expires_at > now)
        .count()
    )
    waiting_count = (
        db.query(WaitlistEntry)
        .filter(WaitlistEntry.event_id == event_id, WaitlistEntry.status == "Waiting")
        .count()
    )

    # FR-07.05: No direct registration may bypass eligible queued students
    if confirmed + held < ev.capacity and waiting_count == 0:
        if existing:
            existing.status = "Confirmed"
            existing.registered_at = now
            reg = existing
        else:
            reg = Registration(event_id=event_id, student_id=user.id, status="Confirmed")
            db.add(reg)
        db.flush()
        qr = _create_qr_for_registration(db, reg)
        record_outbox_event(
            db,
            "StudentRegistered",
            {
                "actor_id": user.id,
                "event_id": ev.id,
                "event_title": ev.title,
                "student_id": user.id,
                "registration_id": reg.id,
            },
        )
        db.commit()
        flush_outbox(db)
        return {"registration_id": reg.id, "status": "Confirmed", "qr_token": qr.token}

    # Place on FIFO Waitlist
    if existing:
        existing.status = "Waitlisted"
        existing.registered_at = now
        reg = existing
    else:
        reg = Registration(event_id=event_id, student_id=user.id, status="Waitlisted")
        db.add(reg)

    wl = (
        db.query(WaitlistEntry)
        .filter(WaitlistEntry.event_id == event_id, WaitlistEntry.student_id == user.id)
        .first()
    )
    if wl:
        wl.status = "Waiting"
        wl.joined_at = now
    else:
        db.add(WaitlistEntry(event_id=event_id, student_id=user.id, status="Waiting"))

    db.flush()
    record_outbox_event(
        db,
        "WaitlistJoined",
        {"actor_id": user.id, "event_id": ev.id, "student_id": user.id, "registration_id": reg.id},
    )
    db.commit()
    flush_outbox(db)
    return {"registration_id": reg.id, "status": "Waitlisted"}


@router.delete("/events/{event_id}")
def cancel_registration(event_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    ev = db.query(Event).filter(Event.id == event_id).with_for_update().first()
    if not ev:
        raise HTTPException(status_code=404, detail="Event not found")
    reg = (
        db.query(Registration)
        .filter(Registration.event_id == event_id, Registration.student_id == user.id)
        .first()
    )
    if not reg or reg.status not in {"Confirmed", "Waitlisted", "Offered"}:
        raise HTTPException(status_code=404, detail="Active registration not found")

    was_confirmed_or_offered = reg.status in {"Confirmed", "Offered"}
    reg.status = "Cancelled"

    # Invalidate QR credential
    qr = db.query(QRCredential).filter(QRCredential.registration_id == reg.id).first()
    if qr:
        qr.is_valid = False

    # Cancel any waitlist / pending offer for this student
    wl = (
        db.query(WaitlistEntry)
        .filter(WaitlistEntry.event_id == event_id, WaitlistEntry.student_id == user.id)
        .first()
    )
    if wl and wl.status in {"Waiting", "Offered"}:
        wl.status = "Left"
    for off in (
        db.query(SeatOffer)
        .filter(SeatOffer.event_id == event_id, SeatOffer.student_id == user.id, SeatOffer.status == "Pending")
        .all()
    ):
        off.status = "Cancelled"

    record_outbox_event(
        db,
        "RegistrationCancelled",
        {"actor_id": user.id, "event_id": ev.id, "student_id": user.id, "registration_id": reg.id},
    )

    promoted = None
    if was_confirmed_or_offered:
        promoted = _promote_next_waitlisted_sync(db, ev, actor_id=user.id)

    db.commit()
    flush_outbox(db)
    return {"status": "Cancelled", "promoted_offer_id": promoted.id if promoted else None}


@router.post("/offers/{offer_id}/accept")
def accept_seat_offer(offer_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    now = datetime.now(timezone.utc)
    offer = db.query(SeatOffer).filter(SeatOffer.id == offer_id, SeatOffer.student_id == user.id).first()
    if not offer or offer.status != "Pending":
        raise HTTPException(status_code=404, detail="Pending seat offer not found")

    ev = db.query(Event).filter(Event.id == offer.event_id).with_for_update().first()
    if now > _ensure_aware(offer.expires_at):
        offer.status = "Expired"
        wl = db.query(WaitlistEntry).filter(WaitlistEntry.id == offer.waitlist_entry_id).first()
        if wl:
            wl.status = "Expired"
        reg = db.query(Registration).filter(Registration.event_id == ev.id, Registration.student_id == user.id).first()
        if reg:
            reg.status = "Expired"
        _promote_next_waitlisted_sync(db, ev, actor_id=user.id)
        db.commit()
        flush_outbox(db)
        raise HTTPException(status_code=410, detail="Seat offer has expired")

    offer.status = "Accepted"
    wl = db.query(WaitlistEntry).filter(WaitlistEntry.id == offer.waitlist_entry_id).first()
    if wl:
        wl.status = "Promoted"
    reg = db.query(Registration).filter(Registration.event_id == ev.id, Registration.student_id == user.id).first()
    reg.status = "Confirmed"
    reg.registered_at = now
    qr = _create_qr_for_registration(db, reg)

    record_outbox_event(
        db,
        "OfferAccepted",
        {"actor_id": user.id, "event_id": ev.id, "student_id": user.id, "offer_id": offer.id},
    )
    record_outbox_event(
        db,
        "StudentRegistered",
        {
            "actor_id": user.id,
            "event_id": ev.id,
            "event_title": ev.title,
            "student_id": user.id,
            "registration_id": reg.id,
        },
    )
    db.commit()
    flush_outbox(db)
    return {"status": "Confirmed", "registration_id": reg.id, "qr_token": qr.token}


@router.post("/offers/{offer_id}/decline")
def decline_seat_offer(offer_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    offer = db.query(SeatOffer).filter(SeatOffer.id == offer_id, SeatOffer.student_id == user.id).first()
    if not offer or offer.status != "Pending":
        raise HTTPException(status_code=404, detail="Pending seat offer not found")

    ev = db.query(Event).filter(Event.id == offer.event_id).with_for_update().first()
    offer.status = "Declined"
    wl = db.query(WaitlistEntry).filter(WaitlistEntry.id == offer.waitlist_entry_id).first()
    if wl:
        wl.status = "Left"
    reg = db.query(Registration).filter(Registration.event_id == ev.id, Registration.student_id == user.id).first()
    if reg:
        reg.status = "Cancelled"

    record_outbox_event(
        db,
        "OfferDeclined",
        {"actor_id": user.id, "event_id": ev.id, "student_id": user.id, "offer_id": offer.id},
    )
    _promote_next_waitlisted_sync(db, ev, actor_id=user.id)
    db.commit()
    flush_outbox(db)
    return {"status": "Declined"}


@router.post("/expire-offers")
def expire_overdue_offers(db: Session = Depends(get_db)):
    """Scheduler endpoint: expires overdue seat offers and promotes next FIFO student."""
    now = datetime.now(timezone.utc)
    overdue = db.query(SeatOffer).filter(SeatOffer.status == "Pending", SeatOffer.expires_at <= now).all()
    expired_count = 0
    for offer in overdue:
        ev = db.query(Event).filter(Event.id == offer.event_id).with_for_update().first()
        offer.status = "Expired"
        wl = db.query(WaitlistEntry).filter(WaitlistEntry.id == offer.waitlist_entry_id).first()
        if wl:
            wl.status = "Expired"
        reg = db.query(Registration).filter(Registration.event_id == ev.id, Registration.student_id == offer.student_id).first()
        if reg and reg.status == "Offered":
            reg.status = "Expired"
        record_outbox_event(
            db,
            "OfferExpired",
            {"actor_id": None, "event_id": ev.id, "student_id": offer.student_id, "offer_id": offer.id},
        )
        _promote_next_waitlisted_sync(db, ev, actor_id=0)
        expired_count += 1
    db.commit()
    flush_outbox(db)
    return {"expired_count": expired_count}
