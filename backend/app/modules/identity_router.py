from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, EmailStr
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.core.deps import get_current_user, require_admin
from app.core.events import flush_outbox, record_outbox_event
from app.core.models import Membership, User
from app.core.security import create_access_token, hash_password, verify_password

router = APIRouter(prefix="/api/auth", tags=["Identity"])
settings = get_settings()


class RegisterRequest(BaseModel):
    email: EmailStr
    full_name: str
    university_id: str
    password: str


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class UserStatusUpdate(BaseModel):
    is_active: bool


@router.post("/register", status_code=status.HTTP_201_CREATED)
def register_student(req: RegisterRequest, db: Session = Depends(get_db)):
    domain = req.email.split("@")[-1].lower()
    if domain != settings.university_email_domain.lower():
        raise HTTPException(
            status_code=400,
            detail=f"Registration requires a valid @{settings.university_email_domain} email address.",
        )
    if db.query(User).filter(User.email == req.email.lower()).first():
        raise HTTPException(status_code=409, detail="Email already registered")
    if db.query(User).filter(User.university_id == req.university_id).first():
        raise HTTPException(status_code=409, detail="University ID already registered")

    user = User(
        email=req.email.lower(),
        full_name=req.full_name.strip(),
        university_id=req.university_id.strip(),
        password_hash=hash_password(req.password),
        platform_role="Student",
        is_active=True,
    )
    db.add(user)
    db.flush()
    record_outbox_event(db, "UserRegistered", {"actor_id": user.id, "user_id": user.id, "email": user.email})
    db.commit()
    flush_outbox(db)
    token = create_access_token(user.id, user.email, user.platform_role)
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": _serialize_user(db, user),
    }


@router.post("/login")
def login(req: LoginRequest, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == req.email.lower()).first()
    if not user or not verify_password(req.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid email or password")
    if not user.is_active:
        raise HTTPException(status_code=403, detail="Account is deactivated")
    token = create_access_token(user.id, user.email, user.platform_role)
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": _serialize_user(db, user),
    }


@router.get("/me")
def get_me(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _serialize_user(db, user)


@router.get("/users")
def list_users(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    users = db.query(User).order_by(User.id.asc()).all()
    return [_serialize_user(db, u) for u in users]


@router.patch("/users/{user_id}/status")
def update_user_status(
    user_id: int,
    body: UserStatusUpdate,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    user.is_active = body.is_active
    record_outbox_event(
        db,
        "UserStatusChanged",
        {"actor_id": admin.id, "user_id": user.id, "is_active": body.is_active},
    )
    db.commit()
    flush_outbox(db)
    return _serialize_user(db, user)


def _serialize_user(db: Session, user: User) -> dict:
    memberships = (
        db.query(Membership)
        .filter(Membership.user_id == user.id, Membership.status == "Active")
        .all()
    )
    return {
        "id": user.id,
        "email": user.email,
        "full_name": user.full_name,
        "university_id": user.university_id,
        "platform_role": user.platform_role,
        "is_active": user.is_active,
        "memberships": [
            {
                "organization_id": m.organization_id,
                "organization_name": m.organization.name if m.organization else None,
                "role": m.role,
            }
            for m in memberships
        ],
    }
