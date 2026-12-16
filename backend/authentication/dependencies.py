"""FastAPI auth dependencies."""
from __future__ import annotations

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

import jwt

from backend.authentication.permissions import can_manage_quality, can_upload, is_admin
from backend.authentication.security import decode_access_token
from backend.config import get_settings
from backend.database.models import User
from backend.database.session import get_db

_bearer = HTTPBearer(auto_error=False)


def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    db: Session = Depends(get_db),
) -> User:
    if credentials is None or not credentials.credentials:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Missing bearer token", headers={"WWW-Authenticate": "Bearer"})
    settings = getattr(request.app.state, "settings", None) or get_settings()
    try:
        payload = decode_access_token(credentials.credentials, settings)
    except jwt.ExpiredSignatureError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Token expired", headers={"WWW-Authenticate": "Bearer"})
    except jwt.PyJWTError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid token", headers={"WWW-Authenticate": "Bearer"})
    if payload.get("type") != "access":
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid token type", headers={"WWW-Authenticate": "Bearer"})
    user = db.get(User, int(payload["sub"]))
    if user is None or not user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "User not found or inactive")
    return user


def require_admin(user: User = Depends(get_current_user)) -> User:
    if not is_admin(user):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Admin role required")
    return user


def require_uploader(user: User = Depends(get_current_user)) -> User:
    if not can_upload(user):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You are not allowed to upload documents")
    return user


def require_quality(user: User = Depends(get_current_user)) -> User:
    if not can_manage_quality(user):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Quality or admin role required")
    return user
