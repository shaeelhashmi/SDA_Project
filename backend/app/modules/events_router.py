from datetime import datetime, timezone
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user, require_admin, user_can_manage_event, user_can_manage_org, user_is_org_lead
from app.core.events import flush_outbox, record_outbox_event
from app.core.models import (
    Approval,
    Category,
    Event,
    EventOrganization,
    EventTeamMember,
    Membership,
    Organization,
    QRCredential,
    Registration,
    SeatOffer,
    User,
    Venue,
    VenueReservation,
)
from app.core.state_machines import EventStateMachine, InvalidStateTransition

router = APIRouter(prefix="/api/events", tags=["Events"])


def _ensure_aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


class EventCreate(BaseModel):
    host_organization_id: int
    category_id: int
    venue_id: int
    title: str
    description: str
    start_time: datetime
    end_time: datetime
    registration_deadline: datetime
    capacity: int


class EventUpdate(BaseModel):
    category_id: Optional[int] = None
    venue_id: Optional[int] = None
    title: Optional[str] = None
    description: Optional[str] = None
    start_time: Optional[datetime] = None
    end_time: Optional[datetime] = None
    registration_deadline: Optional[datetime] = None
    capacity: Optional[int] = None


class ApprovalAction(BaseModel):
    reason: Optional[str] = None


class CoHostInvite(BaseModel):
    organization_id: int


class TeamAssign(BaseModel):
    username: str
    organization_id: int
    role: str = "EventManager"  # EventManager | CheckInStaff
    permissions: str = "manage"


def serialize_event(db: Session, ev: Event) -> dict:
    now = datetime.now(timezone.utc)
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
    waitlisted = (
        db.query(Registration)
        .filter(Registration.event_id == ev.id, Registration.status == "Waitlisted")
        .count()
    )
    cohosts = (
        db.query(EventOrganization, Organization)
        .join(Organization, Organization.id == EventOrganization.organization_id)
        .filter(EventOrganization.event_id == ev.id)
        .all()
    )
    team = (
        db.query(EventTeamMember)
        .filter(EventTeamMember.event_id == ev.id, EventTeamMember.status == "Active")
        .all()
    )
    return {
        "id": ev.id,
        "title": ev.title,
        "description": ev.description,
        "host_organization_id": ev.host_organization_id,
        "host_organization_name": ev.host_organization.name if ev.host_organization else None,
        "category_id": ev.category_id,
        "category_name": ev.category.name if ev.category else None,
        "venue_id": ev.venue_id,
        "venue_name": ev.venue.name if ev.venue else None,
        "venue_capacity": ev.venue.capacity if ev.venue else None,
        "start_time": _ensure_aware(ev.start_time).isoformat(),
        "end_time": _ensure_aware(ev.end_time).isoformat(),
        "registration_deadline": _ensure_aware(ev.registration_deadline).isoformat(),
        "capacity": ev.capacity,
        "confirmed_count": confirmed,
        "held_count": held,
        "waitlist_count": waitlisted,
        "seats_available": max(0, ev.capacity - confirmed - held),
        "status": ev.status,
        "version": ev.version,
        "created_by": ev.created_by,
        "cohosts": [
            {
                "organization_id": c.organization_id,
                "organization_name": org.name,
                "status": c.collaboration_status,
            }
            for c, org in cohosts
        ],
        "team": [
            {
                "id": t.id,
                "user_id": t.user_id,
                "full_name": t.user.full_name if t.user else None,
                "username": t.user.username if t.user else None,
                "organization_id": t.organization_id,
                "role": t.role,
                "permissions": t.permissions,
                "contribution_verified": t.contribution_verified,
            }
            for t in team
        ],
    }


@router.get("")
def list_events(
    search: Optional[str] = Query(None),
    category_id: Optional[int] = Query(None),
    organization_id: Optional[int] = Query(None),
    include_all: bool = Query(False),
    db: Session = Depends(get_db),
):
    q = db.query(Event)
    if not include_all:
        q = q.filter(Event.status == "Published")
    if category_id is not None:
        q = q.filter(Event.category_id == category_id)
    if organization_id is not None:
        q = q.filter(Event.host_organization_id == organization_id)
    if search:
        q = q.filter(Event.title.ilike(f"%{search}%"))
    events = q.order_by(Event.start_time.asc()).all()
    return [serialize_event(db, ev) for ev in events]


@router.get("/managed")
def list_managed_events(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Return only events belonging to societies or event teams the user manages."""
    if user.platform_role == "Admin":
        return []
    org_ids = [
        m.organization_id
        for m in db.query(Membership)
        .filter(
            Membership.user_id == user.id,
            Membership.status == "Active",
            Membership.role.in_(["Lead", "Organizer"]),
        )
        .all()
    ]
    team_event_ids = [
        t.event_id
        for t in db.query(EventTeamMember)
        .filter(
            EventTeamMember.user_id == user.id,
            EventTeamMember.status == "Active",
            EventTeamMember.role == "EventManager",
        )
        .all()
    ]
    conditions = []
    if org_ids:
        conditions.append(Event.host_organization_id.in_(org_ids))
    if team_event_ids:
        conditions.append(Event.id.in_(team_event_ids))
    if not conditions:
        return []
    events = db.query(Event).filter(or_(*conditions)).order_by(Event.start_time.asc()).all()
    return [serialize_event(db, ev) for ev in events]


@router.get("/checkin")
def list_checkin_events(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Return only Published events the user is authorized to check in."""
    org_ids = (
        []
        if user.platform_role == "Admin"
        else [
            m.organization_id
            for m in db.query(Membership)
            .filter(
                Membership.user_id == user.id,
                Membership.status == "Active",
                Membership.role.in_(["Lead", "Organizer"]),
            )
            .all()
        ]
    )
    team_event_ids = [
        t.event_id
        for t in db.query(EventTeamMember)
        .filter(
            EventTeamMember.user_id == user.id,
            EventTeamMember.status == "Active",
            EventTeamMember.role.in_(["EventManager", "CheckInStaff"]),
        )
        .all()
    ]
    conditions = []
    if org_ids:
        conditions.append(Event.host_organization_id.in_(org_ids))
    if team_event_ids:
        conditions.append(Event.id.in_(team_event_ids))
    if not conditions:
        return []
    events = (
        db.query(Event)
        .filter(Event.status == "Published", or_(*conditions))
        .order_by(Event.start_time.asc())
        .all()
    )
    return [serialize_event(db, ev) for ev in events]


@router.get("/{event_id}")
def get_event(event_id: int, db: Session = Depends(get_db)):
    ev = db.query(Event).filter(Event.id == event_id).first()
    if not ev:
        raise HTTPException(status_code=404, detail="Event not found")
    return serialize_event(db, ev)


@router.post("", status_code=status.HTTP_201_CREATED)
def create_event(body: EventCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not user_can_manage_org(db, user, body.host_organization_id):
        raise HTTPException(status_code=403, detail="Not authorized for this host organization")
    venue = db.query(Venue).filter(Venue.id == body.venue_id).first()
    if not venue:
        raise HTTPException(status_code=404, detail="Venue not found")
    if body.capacity <= 0 or body.capacity > venue.capacity:
        raise HTTPException(status_code=400, detail=f"Capacity must be between 1 and venue capacity ({venue.capacity})")
    if _ensure_aware(body.end_time) <= _ensure_aware(body.start_time):
        raise HTTPException(status_code=400, detail="End time must be after start time")

    ev = Event(
        host_organization_id=body.host_organization_id,
        category_id=body.category_id,
        venue_id=body.venue_id,
        title=body.title.strip(),
        description=body.description.strip(),
        start_time=_ensure_aware(body.start_time),
        end_time=_ensure_aware(body.end_time),
        registration_deadline=_ensure_aware(body.registration_deadline),
        capacity=body.capacity,
        status="Draft",
        created_by=user.id,
    )
    db.add(ev)
    db.flush()
    db.add(
        EventTeamMember(
            event_id=ev.id,
            user_id=user.id,
            organization_id=body.host_organization_id,
            role="EventManager",
            permissions="host,manage",
            status="Active",
        )
    )
    db.commit()
    db.refresh(ev)
    return serialize_event(db, ev)


@router.put("/{event_id}")
def update_event(
    event_id: int,
    body: EventUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ev = db.query(Event).filter(Event.id == event_id).first()
    if not ev:
        raise HTTPException(status_code=404, detail="Event not found")
    if not user_can_manage_event(db, user, ev.id, ev.host_organization_id):
        raise HTTPException(status_code=403, detail="Not authorized to edit this event")
    if ev.status in {"Completed", "Cancelled"}:
        raise HTTPException(status_code=400, detail="Cannot edit completed or cancelled event")

    now = datetime.now(timezone.utc)
    if body.capacity is not None:
        if body.capacity <= 0:
            raise HTTPException(status_code=400, detail="Capacity must be positive")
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
        if body.capacity < confirmed + held:
            raise HTTPException(
                status_code=400,
                detail=f"Capacity cannot be reduced below confirmed + held seats ({confirmed + held})",
            )
        target_venue = db.query(Venue).filter(Venue.id == (body.venue_id or ev.venue_id)).first()
        if target_venue and body.capacity > target_venue.capacity:
            raise HTTPException(status_code=400, detail=f"Capacity exceeds venue capacity ({target_venue.capacity})")

    new_start = _ensure_aware(body.start_time if body.start_time is not None else ev.start_time)
    new_end = _ensure_aware(body.end_time if body.end_time is not None else ev.end_time)
    if new_end <= new_start:
        raise HTTPException(status_code=400, detail="End time must be after start time")

    material_change = (
        (body.venue_id is not None and body.venue_id != ev.venue_id)
        or (body.start_time is not None and _ensure_aware(body.start_time) != _ensure_aware(ev.start_time))
        or (body.end_time is not None and _ensure_aware(body.end_time) != _ensure_aware(ev.end_time))
        or (body.capacity is not None and body.capacity != ev.capacity)
    )

    if body.title is not None:
        ev.title = body.title.strip()
    if body.description is not None:
        ev.description = body.description.strip()
    if body.category_id is not None:
        ev.category_id = body.category_id
    if body.venue_id is not None:
        ev.venue_id = body.venue_id
    if body.start_time is not None:
        ev.start_time = _ensure_aware(body.start_time)
    if body.end_time is not None:
        ev.end_time = _ensure_aware(body.end_time)
    if body.registration_deadline is not None:
        ev.registration_deadline = _ensure_aware(body.registration_deadline)
    if body.capacity is not None:
        ev.capacity = body.capacity

    if material_change and ev.status == "Published":
        EventStateMachine.ensure_transition(ev.status, "Submitted")
        ev.status = "Submitted"

    ev.version += 1
    record_outbox_event(
        db,
        "EventUpdated",
        {"actor_id": user.id, "event_id": ev.id, "title": ev.title, "material_change": material_change},
    )
    db.commit()
    flush_outbox(db)
    return serialize_event(db, ev)


@router.post("/{event_id}/submit")
def submit_event(event_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    ev = db.query(Event).filter(Event.id == event_id).first()
    if not ev:
        raise HTTPException(status_code=404, detail="Event not found")
    if not user_can_manage_event(db, user, ev.id, ev.host_organization_id):
        raise HTTPException(status_code=403, detail="Not authorized")
    try:
        EventStateMachine.ensure_transition(ev.status, "Submitted")
    except InvalidStateTransition as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    ev.status = "Submitted"
    record_outbox_event(db, "EventSubmitted", {"actor_id": user.id, "event_id": ev.id, "title": ev.title})
    db.commit()
    flush_outbox(db)
    return serialize_event(db, ev)


@router.post("/{event_id}/approve")
def approve_event(
    event_id: int,
    body: ApprovalAction = ApprovalAction(),
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    ev = db.query(Event).filter(Event.id == event_id).first()
    if not ev:
        raise HTTPException(status_code=404, detail="Event not found")
    try:
        EventStateMachine.ensure_transition(ev.status, "Approved")
    except InvalidStateTransition as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    venue = db.query(Venue).filter(Venue.id == ev.venue_id).first()
    if not venue or not venue.is_available:
        raise HTTPException(status_code=409, detail="Selected venue is not available")
    if ev.capacity > venue.capacity:
        raise HTTPException(status_code=409, detail="Event capacity exceeds venue capacity")

    # Release any old reservation for this event (e.g. material rescheduling)
    old_res = (
        db.query(VenueReservation)
        .filter(VenueReservation.event_id == ev.id, VenueReservation.status == "Confirmed")
        .all()
    )
    for r in old_res:
        r.status = "Released"

    # Check overlapping confirmed reservations
    conflict = (
        db.query(VenueReservation)
        .filter(
            VenueReservation.venue_id == ev.venue_id,
            VenueReservation.status == "Confirmed",
            VenueReservation.event_id != ev.id,
            VenueReservation.start_time < ev.end_time,
            VenueReservation.end_time > ev.start_time,
        )
        .first()
    )
    if conflict:
        raise HTTPException(status_code=409, detail="Venue conflict detected with another confirmed event")

    db.add(
        VenueReservation(
            venue_id=ev.venue_id,
            event_id=ev.id,
            start_time=ev.start_time,
            end_time=ev.end_time,
            status="Confirmed",
        )
    )
    db.add(
        Approval(
            event_id=ev.id,
            reviewer_id=admin.id,
            decision="Approved",
            reason=body.reason,
            event_version=ev.version,
        )
    )
    ev.status = "Approved"
    record_outbox_event(
        db,
        "EventApproved",
        {
            "actor_id": admin.id,
            "event_id": ev.id,
            "title": ev.title,
            "created_by": ev.created_by,
            "reason": body.reason,
        },
    )
    db.commit()
    flush_outbox(db)
    return serialize_event(db, ev)


@router.post("/{event_id}/reject")
def reject_event(
    event_id: int,
    body: ApprovalAction,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    ev = db.query(Event).filter(Event.id == event_id).first()
    if not ev:
        raise HTTPException(status_code=404, detail="Event not found")
    try:
        EventStateMachine.ensure_transition(ev.status, "Draft")
    except InvalidStateTransition as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    db.add(
        Approval(
            event_id=ev.id,
            reviewer_id=admin.id,
            decision="Rejected",
            reason=body.reason or "Rejected by administrator",
            event_version=ev.version,
        )
    )
    ev.status = "Draft"
    record_outbox_event(
        db,
        "EventRejected",
        {
            "actor_id": admin.id,
            "event_id": ev.id,
            "title": ev.title,
            "created_by": ev.created_by,
            "reason": body.reason or "Rejected by administrator",
        },
    )
    db.commit()
    flush_outbox(db)
    return serialize_event(db, ev)


@router.post("/{event_id}/publish")
def publish_event(event_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    ev = db.query(Event).filter(Event.id == event_id).first()
    if not ev:
        raise HTTPException(status_code=404, detail="Event not found")
    if not user_can_manage_event(db, user, ev.id, ev.host_organization_id):
        raise HTTPException(status_code=403, detail="Not authorized")
    try:
        EventStateMachine.ensure_transition(ev.status, "Published")
    except InvalidStateTransition as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    ev.status = "Published"
    record_outbox_event(
        db,
        "EventPublished",
        {
            "actor_id": user.id,
            "event_id": ev.id,
            "title": ev.title,
            "host_organization_id": ev.host_organization_id,
            "category_id": ev.category_id,
        },
    )
    db.commit()
    flush_outbox(db)
    return serialize_event(db, ev)


@router.post("/{event_id}/cancel")
def cancel_event(
    event_id: int,
    body: ApprovalAction = ApprovalAction(),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ev = db.query(Event).filter(Event.id == event_id).first()
    if not ev:
        raise HTTPException(status_code=404, detail="Event not found")
    if not user_can_manage_event(db, user, ev.id, ev.host_organization_id):
        raise HTTPException(status_code=403, detail="Not authorized")
    try:
        EventStateMachine.ensure_transition(ev.status, "Cancelled")
    except InvalidStateTransition as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    ev.status = "Cancelled"
    # Release venue reservations
    for r in db.query(VenueReservation).filter(VenueReservation.event_id == ev.id, VenueReservation.status == "Confirmed").all():
        r.status = "Released"
    # Invalidate pending offers & QR credentials
    for off in db.query(SeatOffer).filter(SeatOffer.event_id == ev.id, SeatOffer.status == "Pending").all():
        off.status = "Cancelled"
    reg_ids = [r.id for r in db.query(Registration).filter(Registration.event_id == ev.id).all()]
    if reg_ids:
        for qr in db.query(QRCredential).filter(QRCredential.registration_id.in_(reg_ids)).all():
            qr.is_valid = False

    record_outbox_event(
        db,
        "EventCancelled",
        {"actor_id": user.id, "event_id": ev.id, "event_title": ev.title, "reason": body.reason},
    )
    db.commit()
    flush_outbox(db)
    return serialize_event(db, ev)


@router.post("/{event_id}/complete")
def complete_event(event_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    ev = db.query(Event).filter(Event.id == event_id).first()
    if not ev:
        raise HTTPException(status_code=404, detail="Event not found")
    if not user_can_manage_event(db, user, ev.id, ev.host_organization_id):
        raise HTTPException(status_code=403, detail="Not authorized")
    try:
        EventStateMachine.ensure_transition(ev.status, "Completed")
    except InvalidStateTransition as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    ev.status = "Completed"
    # FR-08.06: Transition unchecked Confirmed registrations to NoShow
    for reg in db.query(Registration).filter(Registration.event_id == ev.id, Registration.status == "Confirmed").all():
        reg.status = "NoShow"

    record_outbox_event(db, "EventCompleted", {"actor_id": user.id, "event_id": ev.id, "title": ev.title})
    db.commit()
    flush_outbox(db)
    return serialize_event(db, ev)


@router.post("/{event_id}/cohosts")
def invite_cohost(
    event_id: int,
    body: CoHostInvite,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ev = db.query(Event).filter(Event.id == event_id).first()
    if not ev:
        raise HTTPException(status_code=404, detail="Event not found")
    if not user_can_manage_event(db, user, ev.id, ev.host_organization_id):
        raise HTTPException(status_code=403, detail="Not authorized")
    if body.organization_id == ev.host_organization_id:
        raise HTTPException(status_code=400, detail="Host organization cannot be co-host")
    existing = (
        db.query(EventOrganization)
        .filter(EventOrganization.event_id == ev.id, EventOrganization.organization_id == body.organization_id)
        .first()
    )
    if existing:
        existing.collaboration_status = "Invited"
    else:
        db.add(EventOrganization(event_id=ev.id, organization_id=body.organization_id, collaboration_status="Invited"))
    record_outbox_event(
        db,
        "CollaborationInvited",
        {"actor_id": user.id, "event_id": ev.id, "organization_id": body.organization_id},
    )
    db.commit()
    flush_outbox(db)
    return serialize_event(db, ev)


@router.post("/{event_id}/cohosts/{org_id}/respond")
def respond_cohost(
    event_id: int,
    org_id: int,
    accept: bool = Query(True),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not user_is_org_lead(db, user, org_id):
        raise HTTPException(status_code=403, detail="Organization Lead role required")
    cohost = (
        db.query(EventOrganization)
        .filter(EventOrganization.event_id == event_id, EventOrganization.organization_id == org_id)
        .first()
    )
    if not cohost:
        raise HTTPException(status_code=404, detail="Collaboration invitation not found")
    cohost.collaboration_status = "Accepted" if accept else "Declined"
    record_outbox_event(
        db,
        "CollaborationAccepted" if accept else "CollaborationDeclined",
        {"actor_id": user.id, "event_id": event_id, "organization_id": org_id},
    )
    db.commit()
    flush_outbox(db)
    return {"status": cohost.collaboration_status}


@router.post("/{event_id}/team")
def assign_team_member(
    event_id: int,
    body: TeamAssign,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ev = db.query(Event).filter(Event.id == event_id).first()
    if not ev:
        raise HTTPException(status_code=404, detail="Event not found")
    if not user_can_manage_event(db, user, ev.id, ev.host_organization_id):
        raise HTTPException(status_code=403, detail="Not authorized")
    if body.role not in {"EventManager", "CheckInStaff"}:
        raise HTTPException(status_code=400, detail="Role must be EventManager or CheckInStaff")
    target = db.query(User).filter(User.username == body.username.strip().lower()).first()
    if not target:
        raise HTTPException(status_code=404, detail="User not found")

    existing = (
        db.query(EventTeamMember)
        .filter(EventTeamMember.event_id == ev.id, EventTeamMember.user_id == target.id)
        .first()
    )
    if existing:
        existing.role = body.role
        existing.permissions = body.permissions
        existing.organization_id = body.organization_id
        existing.status = "Active"
    else:
        db.add(
            EventTeamMember(
                event_id=ev.id,
                user_id=target.id,
                organization_id=body.organization_id,
                role=body.role,
                permissions=body.permissions,
                status="Active",
            )
        )
    record_outbox_event(
        db,
        "EventTeamAssigned",
        {"actor_id": user.id, "event_id": ev.id, "user_id": target.id, "role": body.role},
    )
    db.commit()
    flush_outbox(db)
    return serialize_event(db, ev)


@router.post("/{event_id}/team/{team_member_id}/verify-contribution")
def verify_organizer_contribution(
    event_id: int,
    team_member_id: int,
    verify: bool = Query(True),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """FR-11.05: Verify or revoke completed organizer contribution for Activity Passport."""
    ev = db.query(Event).filter(Event.id == event_id).first()
    if not ev:
        raise HTTPException(status_code=404, detail="Event not found")
    if not user_can_manage_event(db, user, ev.id, ev.host_organization_id):
        raise HTTPException(status_code=403, detail="Not authorized")
    if ev.status != "Completed":
        raise HTTPException(status_code=400, detail="Contributions can only be verified after event completion")

    tm = (
        db.query(EventTeamMember)
        .filter(EventTeamMember.id == team_member_id, EventTeamMember.event_id == ev.id)
        .first()
    )
    if not tm:
        raise HTTPException(status_code=404, detail="Team member not found")
    tm.contribution_verified = verify
    etype = "OrganizerContributionVerified" if verify else "OrganizerContributionRevoked"
    record_outbox_event(
        db,
        etype,
        {
            "actor_id": user.id,
            "event_id": ev.id,
            "team_member_id": tm.id,
            "user_id": tm.user_id,
        },
    )
    db.commit()
    flush_outbox(db)
    return {"team_member_id": tm.id, "contribution_verified": tm.contribution_verified}
