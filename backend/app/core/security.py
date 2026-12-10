"""Security utilities: password hashing, JWT creation/verification, and RBAC helpers."""
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional

import bcrypt
from jose import JWTError, jwt

from app.core.config import get_settings

settings = get_settings()

ROLE_SUPER_ADMIN = "super_admin"
ROLE_FACILITY_ADMIN = "facility_admin"
ROLE_PHARMACIST = "pharmacist"
ROLE_SUPPLY_CHAIN_MANAGER = "supply_chain_manager"
ROLE_VIEWER = "viewer"

ALL_ROLES = {
    ROLE_SUPER_ADMIN,
    ROLE_FACILITY_ADMIN,
    ROLE_PHARMACIST,
    ROLE_SUPPLY_CHAIN_MANAGER,
    ROLE_VIEWER,
}


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify plaintext password against bcrypt hash."""
    if not plain_password or not hashed_password:
        return False
    return bcrypt.checkpw(plain_password.encode("utf-8"), hashed_password.encode("utf-8"))


def get_password_hash(password: str) -> str:
    """Hash password with bcrypt."""
    salt = bcrypt.gensalt(rounds=10)
    return bcrypt.hashpw(password.encode("utf-8"), salt).decode("utf-8")


def validate_password_strength(password: str) -> Optional[str]:
    """Return an error string if password fails validation rules, else None."""
    if len(password) < 8:
        return "Password must be at least 8 characters long."
    if not any(c.isdigit() for c in password):
        return "Password must contain at least one digit."
    if not any(c.isalpha() for c in password):
        return "Password must contain at least one letter."
    return None


def create_access_token(data: Dict[str, Any], expires_delta: Optional[timedelta] = None) -> str:
    """Create signed JWT access token."""
    to_encode = data.copy()
    now = datetime.now(timezone.utc)
    expire = now + (expires_delta or timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES))
    to_encode.update({"exp": expire, "iat": now})
    return jwt.encode(to_encode, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def decode_access_token(token: str) -> Optional[Dict[str, Any]]:
    """Decode and validate JWT access token."""
    try:
        return jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
    except JWTError:
        return None
