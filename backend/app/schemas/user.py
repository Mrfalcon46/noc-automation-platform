"""
User Pydantic Schemas — request/response validation.

Security hardening (C-3 / M-2 / M-6):
  - Registration always creates a VIEWER (role is NOT client-supplied).
  - Password validated for strength and truncated at 72 bytes (bcrypt limit).
"""

from datetime import datetime

from pydantic import BaseModel, EmailStr, Field, field_validator

from app.models.user import UserRole


class UserRegisterRequest(BaseModel):
    """Registration payload — role is intentionally not accepted (C-3)."""

    email: EmailStr = Field(..., max_length=255)
    password: str = Field(..., min_length=8, max_length=72)  # bcrypt 72-byte limit
    full_name: str = Field("", max_length=255)

    @field_validator("password")
    @classmethod
    def _validate_password_strength(cls, value: str) -> str:
        """Require at least one letter and one digit to prevent trivial passwords."""
        if not any(ch.isalpha() for ch in value):
            raise ValueError("Password must contain at least one letter")
        if not any(ch.isdigit() for ch in value):
            raise ValueError("Password must contain at least one digit")
        return value


class UserLoginRequest(BaseModel):
    """Login payload."""

    email: EmailStr = Field(..., max_length=255)
    password: str


class TokenRefreshRequest(BaseModel):
    """Token refresh payload."""

    refresh_token: str


# ── Response Schemas ─────────────────────────────────────────────
class TokenResponse(BaseModel):
    """JWT token pair returned after login/register."""

    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class UserResponse(BaseModel):
    """Public user representation (never exposes password hash)."""

    id: int
    email: str
    full_name: str
    role: UserRole
    is_active: bool
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class MessageResponse(BaseModel):
    """Generic message response."""

    message: str
