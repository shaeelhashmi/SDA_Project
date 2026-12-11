import re
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, field_validator
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user, require_admin
from app.core.events import flush_outbox, record_outbox_event
from app.core.models import Membership, User
from app.core.security import create_access_token, hash_password, verify_password

router = APIRouter(prefix="/api/auth", tags=["Identity"])

USERNAME_RE = re.compile(r"^[A-Za-z0-9]+$")


class RegisterRequest(BaseModel):
    full_name: str
    username: str
    password: str

    @field_validator("full_name")
    @classmethod
    def validate_full_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Full name is required")
        return cleaned

    @field_validator("username")
    @classmethod
    def validate_username(cls, value: str) -> str:
        cleaned = value.strip()
        if not USERNAME_RE.fullmatch(cleaned):
            raise ValueError("Username must contain only letters and numbers (no spaces or special characters)")
        if len(cleaned) < 3 or len(cleaned) > 32:
            raise ValueError("Username must be between 3 and 32 characters")
        return cleaned.lower()

    @field_validator("password")
    @classmethod
    def validate_password(cls, value: str) -> str:
        if len(value) < 6:
            raise ValueError("Password must be at least 6 characters")
        return value


class LoginRequest(BaseModel):
    username: str
    password: str


class UserStatusUpdate(BaseModel):
    is_active: bool


@router.post("/register", status_code=status.HTTP_201_CREATED)
def register_student(req: RegisterRequest, db: Session = Depends(get_db)):
    if db.query(User).filter(User.username == req.username).first():
        raise HTTPException(status_code=409, detail="Username already taken")

    platform_role = "Admin" if db.query(User).count() == 0 else "Student"
    user = User(
        username=req.username,
        full_name=req.full_name,
        university_id=None,
        password_hash=hash_password(req.password),
        platform_role=platform_role,
        is_active=True,
    )
    db.add(user)
    db.flush()
    record_outbox_event(db, "UserRegistered", {"actor_id": user.id, "user_id": user.id, "username": user.username})
    db.commit()
    flush_outbox(db)
    token = create_access_token(user.id, user.username, user.platform_role)
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": _serialize_user(db, user),
    }


@router.post("/login")
def login(req: LoginRequest, db: Session = Depends(get_db)):
    username = req.username.strip().lower()
    user = db.query(User).filter(User.username == username).first()
    if not user or not verify_password(req.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid username or password")
    if not user.is_active:
        raise HTTPException(status_code=403, detail="Account is deactivated")
    token = create_access_token(user.id, user.username, user.platform_role)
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
        "username": user.username,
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
