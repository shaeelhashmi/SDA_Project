from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.models import EventTeamMember, Membership, User
from app.core.security import decode_access_token

bearer_scheme = HTTPBearer(auto_error=False)


def get_current_user(
    creds: HTTPAuthorizationCredentials = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    if not creds:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")
    payload = decode_access_token(creds.credentials)
    if not payload or "sub" not in payload:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired token")
    user = db.query(User).filter(User.id == int(payload["sub"])).first()
    if not user or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User inactive or not found")
    return user


def require_admin(user: User = Depends(get_current_user)) -> User:
    if user.platform_role != "Admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Administrator role required")
    return user


def user_can_manage_org(db: Session, user: User, org_id: int) -> bool:
    if user.platform_role == "Admin":
        return False
    m = (
        db.query(Membership)
        .filter(
            Membership.organization_id == org_id,
            Membership.user_id == user.id,
            Membership.status == "Active",
            Membership.role.in_(["Lead", "Organizer"]),
        )
        .first()
    )
    return m is not None


def user_is_org_lead(db: Session, user: User, org_id: int) -> bool:
    if user.platform_role == "Admin":
        return True
    m = (
        db.query(Membership)
        .filter(
            Membership.organization_id == org_id,
            Membership.user_id == user.id,
            Membership.status == "Active",
            Membership.role == "Lead",
        )
        .first()
    )
    return m is not None


def user_can_manage_event(db: Session, user: User, event_id: int, host_org_id: int) -> bool:
    if user.platform_role == "Admin":
        return False
    if user_can_manage_org(db, user, host_org_id):
        return True
    tm = (
        db.query(EventTeamMember)
        .filter(
            EventTeamMember.event_id == event_id,
            EventTeamMember.user_id == user.id,
            EventTeamMember.status == "Active",
            EventTeamMember.role == "EventManager",
        )
        .first()
    )
    return tm is not None


def user_can_checkin_event(db: Session, user: User, event_id: int, host_org_id: int) -> bool:
    if user_can_manage_event(db, user, event_id, host_org_id):
        return True
    tm = (
        db.query(EventTeamMember)
        .filter(
            EventTeamMember.event_id == event_id,
            EventTeamMember.user_id == user.id,
            EventTeamMember.status == "Active",
            EventTeamMember.role.in_(["EventManager", "CheckInStaff"]),
        )
        .first()
    )
    return tm is not None
