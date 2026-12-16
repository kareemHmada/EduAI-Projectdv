"""Auth routes: passwordless OTP -> JWT access + refresh tokens."""
from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.authentication.dependencies import get_current_user
from backend.authentication.permissions import capabilities_for, dashboard_role
from backend.authentication.security import (
    OtpError,
    RateLimitedError,
    create_access_token,
    create_refresh_token,
    request_otp,
    revoke_refresh_token,
    rotate_refresh_token,
    send_otp_email,
    verify_otp,
)
from backend.config import get_settings
from backend.database.models import User, UserProfile
from backend.database.session import get_db
from backend.schemas.auth import (
    DemoLoginRequest,
    DemoUserOut,
    LogoutRequest,
    RefreshRequest,
    RegisterRequest,
    RegisterResponse,
    RequestCodeRequest,
    RequestCodeResponse,
    TokenResponse,
    UserOut,
    VerifyCodeRequest,
)

logger = logging.getLogger("auth")
router = APIRouter(prefix="/auth", tags=["auth"])

_GENERIC = "If an account exists for that email, a one-time code has been sent."


@router.post("/request-code", response_model=RequestCodeResponse)
def request_code(payload: RequestCodeRequest, request: Request, db: Session = Depends(get_db)):
    """Request a one-time code. Rate-limited; never reveals whether the email exists."""
    settings = request.app.state.settings
    email = payload.email.strip().lower()
    try:
        code = request_otp(db, email, settings=settings, requested_ip=request.client.host if request.client else None)
    except RateLimitedError as exc:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, str(exc))

    # Deliver: SMTP if configured; otherwise console (development) + optional dev echo.
    delivered = send_otp_email(settings, email, code)
    if not delivered and not settings.is_production:
        logger.warning("OTP for %s: %s", email, code)
    debug = code if settings.otp_dev_echo and not settings.is_production else None
    return RequestCodeResponse(message=_GENERIC, debug_code=debug)


def _verify(payload: VerifyCodeRequest, request: Request, db: Session) -> TokenResponse:
    """Verify a one-time code; issue JWT access + refresh tokens."""
    settings = request.app.state.settings
    email = payload.email.strip().lower()
    try:
        verify_otp(db, email, payload.code, settings=settings)
    except OtpError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, str(exc))

    user = db.scalar(select(User).where(User.email == email))
    if user is None:
        # Development convenience: allow a brand-new email to become a student account
        # after OTP verification (no privileged role). Disabled in production by default.
        if settings.otp_auto_provision and not settings.is_production:
            from backend.database.models import Role, RoleName
            student_role = db.scalar(select(Role).where(Role.name == RoleName.STUDENT))
            if student_role is None:
                raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, "Student role not seeded")
            display_name = email.split("@", 1)[0].replace(".", " ").replace("_", " ").strip().title() or "New User"
            user = User(email=email, name=display_name, role_id=student_role.id, is_active=True)
            db.add(user)
            db.commit()
            db.refresh(user)
        else:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "No account exists for this email. Contact an administrator.")
    if not user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid email or code")

    access = create_access_token(user, settings)
    refresh = create_refresh_token(db, user.id, settings)
    return TokenResponse(
        access_token=access,
        refresh_token=refresh,
        expires_in_minutes=settings.access_token_expire_minutes,
        user=_user_out(user),
        dashboard=dashboard_role(user),
    )


@router.post("/verify", response_model=TokenResponse)
def verify(payload: VerifyCodeRequest, request: Request, db: Session = Depends(get_db)):
    return _verify(payload, request, db)


@router.post("/verify-code", response_model=TokenResponse)
def verify_code(payload: VerifyCodeRequest, request: Request, db: Session = Depends(get_db)):
    """Alias matching the mobile/app spec."""
    return _verify(payload, request, db)


@router.post("/refresh", response_model=TokenResponse)
def refresh(payload: RefreshRequest, request: Request, db: Session = Depends(get_db)):
    """Rotate a refresh token and issue a new access token."""
    settings = request.app.state.settings
    try:
        user, new_refresh = rotate_refresh_token(db, payload.refresh_token, settings)
    except OtpError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, str(exc))
    return TokenResponse(
        access_token=create_access_token(user, settings),
        refresh_token=new_refresh,
        expires_in_minutes=settings.access_token_expire_minutes,
        user=_user_out(user),
        dashboard=dashboard_role(user),
    )


@router.post("/logout")
def logout(payload: LogoutRequest, db: Session = Depends(get_db)):
    revoke_refresh_token(db, payload.refresh_token)
    return {"message": "Logged out."}


def _user_out(user: User) -> UserOut:
    return UserOut(
        id=user.id,
        email=user.email,
        name=user.name,
        role=user.role_name,
        faculty_id=user.faculty_id,
        department_id=user.department_id,
        university_id=user.university_id,
        dashboard=dashboard_role(user),
        capabilities=capabilities_for(user),
    )


DEMO_EMAILS = {
    "student": "student@university.example",
    "doctor": "doctor@university.example",
    "teaching_assistant": "ta@university.example",
    "quality": "quality@university.example",
    "admin": "admin@university.example",
}


@router.get("/demo-users", response_model=list[DemoUserOut])
def demo_users(request: Request, db: Session = Depends(get_db)):
    """Development-only: list seeded demo accounts for one-click login."""
    settings = request.app.state.settings
    if settings.is_production or not settings.demo_quick_login:
        return []
    rows = db.scalars(select(User).where(User.email.in_(DEMO_EMAILS.values()), User.is_active.is_(True))).all()
    by_email = {u.email: u for u in rows}
    out: list[DemoUserOut] = []
    for key, email in DEMO_EMAILS.items():
        u = by_email.get(email)
        if not u:
            continue
        out.append(DemoUserOut(key=key, email=u.email, name=u.name, role=u.role_name, dashboard=dashboard_role(u)))
    return out


@router.post("/demo-login", response_model=TokenResponse)
def demo_login(payload: DemoLoginRequest, request: Request, db: Session = Depends(get_db)):
    """Development-only: sign in as a seeded demo user without OTP."""
    settings = request.app.state.settings
    if settings.is_production or not settings.demo_quick_login:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Demo login is disabled")
    email = DEMO_EMAILS.get(payload.key)
    if not email:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Unknown demo user")
    user = db.scalar(select(User).where(User.email == email))
    if user is None or not user.is_active:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Demo user not found. Run: python -m backend.database.seed --demo-users")
    access = create_access_token(user, settings)
    refresh = create_refresh_token(db, user.id, settings)
    return TokenResponse(
        access_token=access,
        refresh_token=refresh,
        expires_in_minutes=settings.access_token_expire_minutes,
        user=_user_out(user),
        dashboard=dashboard_role(user),
    )


ALLOWED_REGISTER_ROLES = {
    "student": "student",
    "instructor": "instructor",
    "doctor": "instructor",
    "teaching_assistant": "teaching_assistant",
    "quality": "quality",
}


@router.post("/register", response_model=RegisterResponse)
def register(payload: RegisterRequest, request: Request, db: Session = Depends(get_db)):
    """Create an account (no privilege escalation) then send an OTP for first login."""
    settings = request.app.state.settings
    email = payload.email.strip().lower()
    name = payload.name.strip()
    role_key = payload.role.strip().lower()
    role_name = ALLOWED_REGISTER_ROLES.get(role_key)
    if not role_name:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid role")

    existing = db.scalar(select(User).where(User.email == email))
    if existing:
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email already exists. Please log in.")

    from backend.database.models import Role
    role = db.scalar(select(Role).where(Role.name == role_name))
    if role is None:
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, "Role not configured. Run seed.")

    user = User(email=email, name=name, role_id=role.id, is_active=True)
    db.add(user)
    db.flush()

    profile = UserProfile(
        user_id=user.id,
        full_name_ar=(payload.full_name_ar or '').strip() or None,
        phone=(payload.phone or '').strip() or None,
        gender=(payload.gender or '').strip() or None,
        date_of_birth=(payload.date_of_birth or '').strip() or None,
        national_id=(payload.national_id or '').strip() or None,
        student_id=(payload.student_id or '').strip() or None,
        employee_id=(payload.employee_id or '').strip() or None,
        faculty_name=(payload.faculty_name or '').strip() or None,
        department_name=(payload.department_name or '').strip() or None,
        academic_year=(payload.academic_year or '').strip() or None,
        level=(payload.level or '').strip() or None,
        section=(payload.section or '').strip() or None,
        address=(payload.address or '').strip() or None,
        city=(payload.city or '').strip() or None,
        governorate=(payload.governorate or '').strip() or None,
        notes=(payload.notes or '').strip() or None,
        extra={},
    )
    db.add(profile)
    db.commit()
    db.refresh(user)

    # Send OTP so the user can verify/login immediately (same flow as login).
    try:
        code = request_otp(db, email, settings=settings, requested_ip=request.client.host if request.client else None)
    except RateLimitedError:
        # Account was created; user can request a code from login screen.
        return RegisterResponse(message="Account created. Please request a login code.", email=email, role=role_name)

    delivered = send_otp_email(settings, email, code)
    if not delivered and not settings.is_production:
        logger.warning("OTP for %s: %s", email, code)
    debug = code if settings.otp_dev_echo and not settings.is_production else None
    return RegisterResponse(message="Account created. Enter the code sent to your email to sign in.", email=email, role=role_name, debug_code=debug)


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    return _user_out(user)

from pydantic import BaseModel

class UpdateProfileRequest(BaseModel):
    name: str | None = None

@router.patch("/me", response_model=UserOut)
def update_profile(
    payload: UpdateProfileRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    if payload.name:
        user.name = payload.name.strip()
        db.commit()
        db.refresh(user)
    return _user_out(user)