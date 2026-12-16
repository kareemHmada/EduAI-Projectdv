"""Auth schemas."""
from __future__ import annotations

from pydantic import BaseModel, EmailStr, Field


class RequestCodeRequest(BaseModel):
    email: EmailStr


class RequestCodeResponse(BaseModel):
    message: str
    # Present ONLY when OTP_DEV_ECHO=true (development). Never store/return plaintext otherwise.
    debug_code: str | None = None


class VerifyCodeRequest(BaseModel):
    email: EmailStr
    code: str = Field(min_length=4, max_length=10)


class UserOut(BaseModel):
    id: int
    email: str
    name: str
    role: str
    faculty_id: int | None = None
    department_id: int | None = None
    university_id: int | None = None
    # The dashboard the client should show. Derived from the database role,
    # never supplied by the client.
    dashboard: str | None = None
    capabilities: dict[str, bool] = Field(default_factory=dict)

    model_config = {"from_attributes": True}


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in_minutes: int
    # Returned immediately so the client can route by role without a second
    # round-trip. The role is always read from the database, never chosen by
    # the client.
    user: UserOut | None = None
    dashboard: str | None = None


class RefreshRequest(BaseModel):
    refresh_token: str


class LogoutRequest(BaseModel):
    refresh_token: str


class DemoLoginRequest(BaseModel):
    key: str = Field(pattern=r'^(student|doctor|teaching_assistant|quality|admin)$')


class DemoUserOut(BaseModel):
    key: str
    email: str
    name: str
    role: str
    dashboard: str


class RegisterRequest(BaseModel):
    email: EmailStr
    name: str = Field(min_length=2, max_length=120)
    role: str = Field(pattern=r'^(student|instructor|teaching_assistant|quality)$')
    # Profile fields (all optional except core account fields) - stored in user_profiles
    full_name_ar: str | None = Field(default=None, max_length=255)
    phone: str | None = Field(default=None, max_length=32)
    gender: str | None = Field(default=None, pattern=r'^(male|female)?$')
    date_of_birth: str | None = Field(default=None, max_length=20)
    national_id: str | None = Field(default=None, max_length=32)
    student_id: str | None = Field(default=None, max_length=64)
    employee_id: str | None = Field(default=None, max_length=64)
    faculty_name: str | None = Field(default=None, max_length=255)
    department_name: str | None = Field(default=None, max_length=255)
    academic_year: str | None = Field(default=None, max_length=64)
    level: str | None = Field(default=None, max_length=64)
    section: str | None = Field(default=None, max_length=64)
    address: str | None = Field(default=None, max_length=512)
    city: str | None = Field(default=None, max_length=128)
    governorate: str | None = Field(default=None, max_length=128)
    notes: str | None = Field(default=None, max_length=1000)


class RegisterResponse(BaseModel):
    message: str
    email: str
    role: str
    debug_code: str | None = None

class ProfileUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    full_name_ar: str | None = Field(default=None, max_length=255)
    phone: str | None = Field(default=None, max_length=32)
    avatar_url: str | None = Field(default=None, max_length=512) # جديد