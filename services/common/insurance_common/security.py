"""JWT issue/verify and FastAPI auth dependencies shared by every service."""
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from . import config

ROLES = {"client", "admin", "service"}
_bearer = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class Principal:
    id: int
    email: str
    name: str
    role: str
    token: str

    @property
    def is_admin(self) -> bool:
        return self.role == "admin"

    @property
    def is_staff(self) -> bool:
        return self.role in ("admin", "service")


def create_token(sub: int | str, email: str, name: str, role: str, minutes: int | None = None) -> str:
    if role not in ROLES:
        raise ValueError(f"unknown role {role}")
    now = datetime.now(UTC)
    payload = {
        "sub": str(sub),
        "email": email,
        "name": name,
        "role": role,
        "iat": now,
        "exp": now + timedelta(minutes=minutes or config.ACCESS_TOKEN_MINUTES),
    }
    return jwt.encode(payload, config.JWT_SECRET, algorithm=config.JWT_ALG)


def decode_token(token: str) -> Principal:
    try:
        data = jwt.decode(token, config.JWT_SECRET, algorithms=[config.JWT_ALG])
    except jwt.PyJWTError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired token") from exc
    if data.get("role") not in ROLES:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid role")
    return Principal(int(data["sub"]), data.get("email", ""), data.get("name", ""), data["role"], token)


def service_token(service_name: str) -> str:
    """Short-lived token for system-to-system workflow calls."""
    return create_token(0, f"{service_name}@internal", service_name, "service", minutes=5)


def get_current_user(creds: HTTPAuthorizationCredentials | None = Depends(_bearer)) -> Principal:
    if creds is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated")
    return decode_token(creds.credentials)


def require_roles(*roles: str):
    def dep(user: Principal = Depends(get_current_user)) -> Principal:
        if user.role not in roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Insufficient role")
        return user

    return dep


def ensure_owner_or_staff(user: Principal, owner_id: int) -> None:
    """Clients may only touch their own records; admin and service tokens may touch any."""
    if user.is_staff:
        return
    if user.id != owner_id:
        # 404 rather than 403 so record existence is not leaked
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
