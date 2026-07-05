"""Shared JWT creation/verification and FastAPI auth dependencies — used by
all three services (auth-service creates tokens, all three verify them)."""

from datetime import datetime, timedelta, timezone
from typing import Callable, Optional, Tuple

import jwt
from fastapi import Depends, Header, HTTPException

from .config import Settings


def create_access_token(settings: Settings, *, subject: str, role: str, name: str, email: str) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": subject,
        "role": role,
        "name": name,
        "email": email,
        "iat": now,
        "exp": now + timedelta(minutes=settings.jwt_expiry_minutes),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_access_token(settings: Settings, token: str) -> dict:
    return jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])


def make_auth_dependencies(settings: Settings) -> Tuple[Callable, Callable]:
    """Returns (require_authenticated, require_admin) FastAPI dependencies
    bound to this service's settings — call once per service at startup."""

    def require_authenticated(authorization: Optional[str] = Header(default=None)) -> dict:
        if not authorization or not authorization.startswith("Bearer "):
            raise HTTPException(status_code=401, detail="Missing or invalid authorization header.")
        token = authorization.removeprefix("Bearer ").strip()
        try:
            return decode_access_token(settings, token)
        except Exception:
            raise HTTPException(status_code=401, detail="Invalid or expired token.")

    def require_admin(user: dict = Depends(require_authenticated)) -> dict:
        if user.get("role") != "admin":
            raise HTTPException(status_code=403, detail="Admin access required.")
        return user

    return require_authenticated, require_admin
