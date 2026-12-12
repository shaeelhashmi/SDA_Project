from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user, require_admin, user_is_org_lead
from app.core.events import flush_outbox, record_outbox_event
from app.core.models import Category, Event, EventOrganization, Membership, Organization, User

router = APIRouter(prefix="/api/organizations", tags=["Organizations"])


class OrgCreate(BaseModel):
    name: str
    org_type: str = "Society"
    description: Optional[str] = None


class CategoryCreate(BaseModel):
    name: str


class MemberAssign(BaseModel):
    username: str
    role: str = "Organizer"  # Lead | Organizer


@router.get("")
def list_organizations(db: Session = Depends(get_db)):
    orgs = db.query(Organization).order_by(Organization.name.asc()).all()
    return [
        {
            "id": o.id,
            "name": o.name,
            "org_type": o.org_type,
            "description": o.description,
            "status": o.status,
        }
        for o in orgs
    ]


@router.get("/categories")
def list_categories(db: Session = Depends(get_db)):
    cats = db.query(Category).order_by(Category.name.asc()).all()
    return [{"id": c.id, "name": c.name} for c in cats]


@router.post("/categories", status_code=status.HTTP_201_CREATED)
def create_category(
    body: CategoryCreate,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    name = body.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="Category name is required")
    if db.query(Category).filter(Category.name == name).first():
        raise HTTPException(status_code=409, detail="Category already exists")
    cat = Category(name=name)
    db.add(cat)
    db.commit()
    db.refresh(cat)
    return {"id": cat.id, "name": cat.name}


@router.post("", status_code=status.HTTP_201_CREATED)
def create_organization(
    body: OrgCreate,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    if db.query(Organization).filter(Organization.name == body.name.strip()).first():
        raise HTTPException(status_code=409, detail="Organization already exists")
    org = Organization(
        name=body.name.strip(),
        org_type=body.org_type,
        description=body.description,
        status="Active",
    )
    db.add(org)
    db.flush()
    record_outbox_event(
        db,
        "OrganizationCreated",
        {"actor_id": admin.id, "organization_id": org.id, "name": org.name},
    )
    db.commit()
    flush_outbox(db)
    return {"id": org.id, "name": org.name, "org_type": org.org_type, "status": org.status}


@router.patch("/{org_id}/status")
def set_org_status(
    org_id: int,
    status_val: str,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    org = db.query(Organization).filter(Organization.id == org_id).first()
    if not org:
        raise HTTPException(status_code=404, detail="Organization not found")
    if status_val not in {"Active", "Inactive", "Pending"}:
        raise HTTPException(status_code=400, detail="Invalid status")
    org.status = status_val
    db.commit()
    return {"id": org.id, "status": org.status}


@router.get("/{org_id}/members")
def list_members(org_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    members = (
        db.query(Membership)
        .filter(Membership.organization_id == org_id, Membership.status == "Active")
        .all()
    )
    return [
        {
            "id": m.id,
            "user_id": m.user_id,
            "full_name": m.user.full_name,
            "username": m.user.username,
            "role": m.role,
        }
        for m in members
    ]


@router.post("/{org_id}/members")
def assign_member(
    org_id: int,
    body: MemberAssign,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not user_is_org_lead(db, user, org_id):
        raise HTTPException(status_code=403, detail="Only Organization Lead or Admin can assign members")
    target_user = db.query(User).filter(User.username == body.username.strip().lower()).first()
    if not target_user:
        raise HTTPException(status_code=404, detail="User not found")
    if body.role not in {"Lead", "Organizer"}:
        raise HTTPException(status_code=400, detail="Role must be Lead or Organizer")

    replaced_lead: Optional[str] = None
    if body.role == "Lead":
        old_leads = (
            db.query(Membership)
            .filter(
                Membership.organization_id == org_id,
                Membership.role == "Lead",
                Membership.status == "Active",
                Membership.user_id != target_user.id,
            )
            .all()
        )
        for old_lead in old_leads:
            old_lead.status = "Removed"
            if old_lead.user:
                replaced_lead = old_lead.user.username
            record_outbox_event(
                db,
                "MemberChanged",
                {
                    "actor_id": user.id,
                    "organization_id": org_id,
                    "user_id": old_lead.user_id,
                    "role": "Removed",
                },
            )

    existing = (
        db.query(Membership)
        .filter(Membership.organization_id == org_id, Membership.user_id == target_user.id)
        .first()
    )
    if existing:
        existing.role = body.role
        existing.status = "Active"
    else:
        db.add(Membership(organization_id=org_id, user_id=target_user.id, role=body.role, status="Active"))

    record_outbox_event(
        db,
        "MemberChanged",
        {
            "actor_id": user.id,
            "organization_id": org_id,
            "user_id": target_user.id,
            "role": body.role,
        },
    )
    db.commit()
    flush_outbox(db)
    return {
        "message": "Member updated",
        "user_id": target_user.id,
        "role": body.role,
        "replaced_lead": replaced_lead,
    }


@router.delete("/{org_id}/members/{target_user_id}")
def remove_member(
    org_id: int,
    target_user_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not user_is_org_lead(db, user, org_id):
        raise HTTPException(status_code=403, detail="Only Organization Lead or Admin can remove members")
    m = (
        db.query(Membership)
        .filter(Membership.organization_id == org_id, Membership.user_id == target_user_id, Membership.status == "Active")
        .first()
    )
    if not m:
        raise HTTPException(status_code=404, detail="Active membership not found")
    m.status = "Removed"
    record_outbox_event(
        db,
        "MemberChanged",
        {"actor_id": user.id, "organization_id": org_id, "user_id": target_user_id, "role": "Removed"},
    )
    db.commit()
    flush_outbox(db)
    return {"message": "Member removed"}


@router.get("/{org_id}/cohosts")
def list_cohost_invitations(
    org_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not user_is_org_lead(db, user, org_id):
        raise HTTPException(status_code=403, detail="Only Organization Lead or Admin can view co-host invitations")
    rows = (
        db.query(EventOrganization, Event)
        .join(Event, Event.id == EventOrganization.event_id)
        .filter(EventOrganization.organization_id == org_id)
        .order_by(EventOrganization.id.desc())
        .all()
    )
    return [
        {
            "id": eo.id,
            "event_id": ev.id,
            "event_title": ev.title,
            "host_organization_name": ev.host_organization.name if ev.host_organization else None,
            "start_time": ev.start_time.isoformat(),
            "collaboration_status": eo.collaboration_status,
        }
        for eo, ev in rows
    ]
