import hashlib
import hmac
import os
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

import jwt

from app.core.config import get_settings

settings = get_settings()


def hash_password(password: str) -> str:
    """Hash password with PBKDF2-HMAC-SHA256 and random salt."""
    salt = os.urandom(16).hex()
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 100_000)
    return f"{salt}${dk.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        salt, expected_hex = stored_hash.split("$", 1)
    except ValueError:
        return False
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 100_000)
    return hmac.compare_digest(dk.hex(), expected_hex)


def create_access_token(user_id: int, username: str, platform_role: str) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "username": username,
        "role": platform_role,
        "iat": now,
        "exp": now + timedelta(minutes=settings.jwt_expire_minutes),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> Optional[Dict[str, Any]]:
    try:
        return jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
    except jwt.PyJWTError:
        return None


def generate_signed_qr_token(registration_id: int, event_id: int, student_id: int) -> tuple[str, str]:
    """Generate an unpredictable HMAC-signed QR token and its SHA-256 hash."""
    nonce = secrets.token_urlsafe(12)
    payload = {
        "rid": registration_id,
        "eid": event_id,
        "sid": student_id,
        "nonce": nonce,
    }
    token = jwt.encode(payload, settings.qr_hmac_secret, algorithm="HS256")
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    return token, token_hash


def verify_signed_qr_token(token: str) -> Optional[Dict[str, Any]]:
    try:
        return jwt.decode(token, settings.qr_hmac_secret, algorithms=["HS256"])
    except jwt.PyJWTError:
        return None
