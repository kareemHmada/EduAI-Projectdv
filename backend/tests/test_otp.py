"""OTP + token tests (Step 3)."""
from __future__ import annotations

from datetime import timedelta

import pytest

from backend.authentication.security import (
    OtpError,
    RateLimitedError,
    create_access_token,
    create_refresh_token,
    decode_access_token,
    generate_otp,
    hash_otp,
    request_otp,
    rotate_refresh_token,
    verify_otp,
)
from backend.database.models import RoleName, utcnow
from backend.tests.conftest import make_user

SECRET = "test-secret-key"


def test_otp_is_numeric_and_random():
    codes = {generate_otp(6) for _ in range(50)}
    assert all(len(c) == 6 and c.isdigit() for c in codes)
    assert len(codes) > 1


def test_otp_stored_only_as_hmac_hash(db, settings):
    user = make_user(db, RoleName.STUDENT, "s@x")
    code = request_otp(db, "s@x", settings=settings)
    from sqlalchemy import select
    from backend.database.models import AuthCode

    rec = db.scalar(select(AuthCode).where(AuthCode.email == "s@x"))
    assert rec.code_hash == hash_otp(SECRET, "s@x", code)
    assert code not in rec.code_hash  # plaintext not stored
    # case-insensitive email
    assert hash_otp(SECRET, "S@X", code) == rec.code_hash


def test_otp_verify_success_and_single_use(db, settings):
    make_user(db, RoleName.STUDENT, "s@x")
    code = request_otp(db, "s@x", settings=settings)
    verify_otp(db, "s@x", code, settings=settings)  # ok
    with pytest.raises(OtpError):  # consumed -> can't reuse
        verify_otp(db, "s@x", code, settings=settings)


def test_otp_wrong_code_attempts_limit(db, settings):
    make_user(db, RoleName.STUDENT, "s@x")
    code = request_otp(db, "s@x", settings=settings)
    for _ in range(settings.otp_max_attempts):
        with pytest.raises(OtpError):
            verify_otp(db, "s@x", "000000", settings=settings)
    # after 5 failed attempts the code is locked out even with the right code
    with pytest.raises(OtpError):
        verify_otp(db, "s@x", code, settings=settings)


def test_otp_expires_in_10_minutes(db, settings):
    make_user(db, RoleName.STUDENT, "s@x")
    code = request_otp(db, "s@x", settings=settings)
    from sqlalchemy import select
    from backend.database.models import AuthCode

    rec = db.scalar(select(AuthCode).where(AuthCode.email == "s@x"))
    rec.expires_at = utcnow() - timedelta(seconds=1)
    db.commit()
    with pytest.raises(OtpError, match="expired"):
        verify_otp(db, "s@x", code, settings=settings)
    assert settings.otp_expire_minutes == 10


def test_otp_request_rate_limited(db, settings):
    make_user(db, RoleName.STUDENT, "s@x")
    for _ in range(settings.otp_max_requests_per_10_min):
        request_otp(db, "s@x", settings=settings)
    with pytest.raises(RateLimitedError):
        request_otp(db, "s@x", settings=settings)


def test_jwt_access_token_roundtrip(db, settings):
    user = make_user(db, RoleName.QUALITY, "q@x", faculty_id=1)
    token = create_access_token(user, settings)
    payload = decode_access_token(token, settings)
    assert payload["sub"] == str(user.id)
    assert payload["role"] == "quality"
    assert payload["type"] == "access"
    assert payload["exp"] > payload["iat"]


def test_refresh_token_rotation_and_revocation(db, settings):
    user = make_user(db, RoleName.STUDENT, "s@x")
    raw = create_refresh_token(db, user.id, settings)
    user2, new_raw = rotate_refresh_token(db, raw, settings)
    assert user2.id == user.id and new_raw != raw
    with pytest.raises(OtpError):  # old token revoked
        rotate_refresh_token(db, raw, settings)
