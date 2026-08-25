"""
User Pydantic Schemas — request/response validation.
"""

from datetime import datetime

from pydantic import BaseModel, EmailStr, Field

from app.models.user import UserRole


class UserRegisterRequest(BaseModel):
    """Registration payload."""
    email: str = Field(..., max_length=255)
    password: str = Field(..., min_length=8, max_length=128)
    full_name: str = Field("", max_length=255)
    role: UserRole = UserRole.VIEWER


class UserLoginRequest(BaseModel):
    """Login payload."""
    email: str = Field(..., max_length=255)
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
