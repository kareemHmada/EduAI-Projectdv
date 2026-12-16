"""Passwordless one-time codes + JWT access tokens + refresh tokens.

- OTP codes are stored ONLY as HMAC-SHA256 hashes (never plaintext).
- OTP expires after `otp_expire_minutes` (10), max `otp_max_attempts` (5) attempts,
  and OTP *requests* are rate-limited per email.
- Access tokens are short-lived JWTs; refresh tokens are random, stored hashed (SHA-256).
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
import smtplib
import ssl
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage

import jwt
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.config import Settings, get_secret_key, get_settings
from backend.database.models import AuthCode, RefreshToken, User, utcnow

# --------------------------------------------------------------------------
# One-time codes
# --------------------------------------------------------------------------
def generate_otp(length: int = 6) -> str:
    """Cryptographically secure numeric one-time code."""
    return "".join(secrets.choice("0123456789") for _ in range(length))


def hash_otp(secret_key: str, email: str, code: str) -> str:
    """HMAC-SHA256 hash of `email:code`. Plaintext codes are never stored."""
    msg = f"{_norm_email(email)}:{code.strip()}".encode("utf-8")
    return hmac.new(secret_key.encode("utf-8"), msg, hashlib.sha256).hexdigest()


def _norm_email(email: str) -> str:
    return email.strip().lower()


class OtpError(Exception):
    """Raised on invalid/expired/used-up codes."""


class RateLimitedError(Exception):
    """Raised when OTP request rate limit is exceeded."""


def request_otp(
    db: Session,
    email: str,
    settings: Settings | None = None,
    requested_ip: str | None = None,
) -> str:
    """Create + store a new OTP; return the plaintext code for delivery (never stored).

    Rate-limited: at most `otp_max_requests_per_10_min` requests per email per 10 minutes.
    Previous unconsumed codes for the email are invalidated.
    """
    settings = settings or get_settings()
    email = _norm_email(email)
    secret = get_secret_key(settings)

    # Rate limit OTP *requests* (separate from per-code attempts).
    window_start = utcnow() - timedelta(minutes=10)
    recent = db.scalar(
        select(func.count(AuthCode.id)).where(AuthCode.email == email, AuthCode.created_at >= window_start)
    ) or 0
    if recent >= settings.otp_max_requests_per_10_min:
        raise RateLimitedError("Too many code requests. Try again in a few minutes.")

    # Invalidate outstanding codes for this email.
    for old in db.scalars(select(AuthCode).where(AuthCode.email == email, AuthCode.consumed.is_(False))):
        old.consumed = True

    code = generate_otp(settings.otp_length)
    db.add(
        AuthCode(
            email=email,
            code_hash=hash_otp(secret, email, code),
            expires_at=utcnow() + timedelta(minutes=settings.otp_expire_minutes),
            attempts=0,
            consumed=False,
            requested_ip=requested_ip,
        )
    )
    db.commit()
    return code


def verify_otp(db: Session, email: str, code: str, settings: Settings | None = None) -> None:
    """Verify + consume a one-time code. Raises OtpError on any failure.

    - expires in `otp_expire_minutes`
    - at most `otp_max_attempts` attempts per code
    """
    settings = settings or get_settings()
    email = _norm_email(email)
    secret = get_secret_key(settings)

    record = db.scalar(
        select(AuthCode)
        .where(AuthCode.email == email, AuthCode.consumed.is_(False))
        .order_by(AuthCode.created_at.desc(), AuthCode.id.desc())
    )
    if record is None:
        raise OtpError("No active code. Request a new one.")
    if _aware(record.expires_at) < utcnow():
        record.consumed = True
        db.commit()
        raise OtpError("Code expired. Request a new one.")
    if record.attempts >= settings.otp_max_attempts:
        record.consumed = True
        db.commit()
        raise OtpError("Too many attempts. Request a new code.")

    record.attempts += 1
    expected = hash_otp(secret, email, code.strip())
    if not hmac.compare_digest(expected, record.code_hash):
        db.commit()
        remaining = max(0, settings.otp_max_attempts - record.attempts)
        raise OtpError(f"Invalid code. {remaining} attempt(s) remaining.")

    record.consumed = True
    db.commit()


def _aware(dt: datetime) -> datetime:
    # SQLite returns naive datetimes; normalize to UTC-aware.
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt


def send_otp_email(settings: Settings, to_email: str, code: str) -> bool:
    """Best-effort SMTP delivery. Returns False (and callers fall back to console/dev echo)."""
    if not settings.smtp_host:
        return False
    msg = EmailMessage()
    msg["Subject"] = f"{settings.app_name}: your one-time code"
    msg["From"] = settings.smtp_from
    msg["To"] = to_email
    msg.set_content(
        f"Your one-time code is: {code}\n\n"
        f"It expires in {settings.otp_expire_minutes} minutes. If you did not request this, ignore this email."
    )
    try:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port) as server:
            server.starttls(context=ssl.create_default_context())
            if settings.smtp_user:
                server.login(settings.smtp_user, settings.smtp_password)
            server.send_message(msg)
        return True
    except Exception:
        return False


# --------------------------------------------------------------------------
# JWT access tokens
# --------------------------------------------------------------------------
def create_access_token(user: User, settings: Settings | None = None) -> str:
    settings = settings or get_settings()
    now = utcnow()
    payload = {
        "sub": str(user.id),
        "email": user.email,
        "role": user.role_name,
        "faculty_id": user.faculty_id,
        "department_id": user.department_id,
        "university_id": user.university_id,
        "type": "access",
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=settings.access_token_expire_minutes)).timestamp()),
    }
    return jwt.encode(payload, get_secret_key(settings), algorithm=settings.jwt_algorithm)


def decode_access_token(token: str, settings: Settings | None = None) -> dict:
    settings = settings or get_settings()
    return jwt.decode(token, get_secret_key(settings), algorithms=[settings.jwt_algorithm])


# --------------------------------------------------------------------------
# Refresh tokens (opaque, stored hashed, rotatable, revocable)
# --------------------------------------------------------------------------
def _hash_refresh(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def create_refresh_token(db: Session, user_id: int, settings: Settings | None = None) -> str:
    settings = settings or get_settings()
    raw = secrets.token_urlsafe(48)
    db.add(
        RefreshToken(
            user_id=user_id,
            token_hash=_hash_refresh(raw),
            expires_at=utcnow() + timedelta(days=settings.refresh_token_expire_days),
            revoked=False,
        )
    )
    db.commit()
    return raw


def rotate_refresh_token(db: Session, raw: str, settings: Settings | None = None) -> tuple[User, str]:
    """Validate a refresh token, revoke it, issue a fresh one. Returns (user, new_raw)."""
    settings = settings or get_settings()
    record = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == _hash_refresh(raw)))
    if record is None or record.revoked or _aware(record.expires_at) < utcnow():
        raise OtpError("Invalid or expired refresh token.")
    record.revoked = True
    user = db.get(User, record.user_id)
    if user is None or not user.is_active:
        db.commit()
        raise OtpError("User no longer active.")
    db.commit()
    return user, create_refresh_token(db, user.id, settings)


def revoke_refresh_token(db: Session, raw: str) -> None:
    record = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == _hash_refresh(raw)))
    if record is not None:
        record.revoked = True
        db.commit()
