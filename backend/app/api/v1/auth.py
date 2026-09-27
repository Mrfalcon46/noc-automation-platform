"""
Authentication Endpoints.

  POST /api/v1/auth/register  → Create a new user account (always VIEWER, C-3)
  POST /api/v1/auth/login     → Authenticate and get JWT tokens (rate-limited)
  POST /api/v1/auth/refresh   → Refresh an expired access token
  POST /api/v1/auth/logout    → Revoke all active tokens for the user (M-7)
  GET  /api/v1/auth/me        → Get current user profile
"""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_db, require_role
from app.config import get_settings
from app.core.rate_limit import is_rate_limited
from app.core.security import (
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    verify_password,
)
from app.models.user import User, UserRole
from app.schemas.user import (
    MessageResponse,
    TokenRefreshRequest,
    TokenResponse,
    UserLoginRequest,
    UserRegisterRequest,
    UserResponse,
)

router = APIRouter()


@router.post("/register", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
async def register(
    payload: UserRegisterRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """Register a new user account — always created as VIEWER (C-3).

    Registration is disabled by default (REGISTRATION_ENABLED=false).
    Users should be provisioned via the admin /auth/set-password endpoint.
    """
    settings = get_settings()
    if not settings.REGISTRATION_ENABLED:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Self-registration is disabled. Contact your administrator to provision an account.",
        )
    result = await db.execute(select(User).where(User.email == payload.email))
    existing_user = result.scalar_one_or_none()
    if existing_user:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A user with this email already exists",
        )

    # Create user — role is hard-coded to VIEWER; escalation is an admin action
    user = User(
        email=payload.email,
        hashed_password=hash_password(payload.password),
        full_name=payload.full_name,
        role=UserRole.VIEWER,
        token_version=0,
    )
    db.add(user)
    await db.flush()
    await db.commit()
    await db.refresh(user)
    return user


@router.post("/login", response_model=TokenResponse)
async def login(
    payload: UserLoginRequest,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """Authenticate with email/password and receive JWT tokens (C-6 rate-limited)."""
    settings = get_settings()
    client_ip = request.client.host if request.client else "unknown"
    throttle_key = f"login:{client_ip}:{payload.email}"

    if await is_rate_limited(
        throttle_key,
        limit=settings.LOGIN_RATE_LIMIT_PER_MINUTE,
        window_seconds=60,
    ):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many login attempts. Please wait a minute and try again.",
        )

    normalized_identifier = payload.email.strip().lower()
    if "@" not in normalized_identifier:
        # If user entered shorthand username like 'admin', map to default domain
        normalized_identifier = f"{normalized_identifier}@noc.local"

    result = await db.execute(select(User).where(User.email.ilike(normalized_identifier)))
    user = result.scalar_one_or_none()

    if not user or not verify_password(payload.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is deactivated",
        )

    return TokenResponse(
        access_token=create_access_token(user.email, user.role.value, token_version=user.token_version),
        refresh_token=create_refresh_token(user.email, token_version=user.token_version),
    )


@router.post("/refresh", response_model=TokenResponse)
async def refresh_token(
    payload: TokenRefreshRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """Exchange a valid refresh token for a new access + refresh token pair."""
    token_data = decode_token(payload.refresh_token)
    if token_data is None or token_data.get("type") != "refresh":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired refresh token",
        )

    user_email = token_data.get("sub")
    result = await db.execute(select(User).where(User.email == user_email))
    user = result.scalar_one_or_none()

    if not user or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found or deactivated",
        )

    # Reject refresh tokens issued before the last logout (M-7)
    if token_data.get("ver", 0) != user.token_version:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token has been revoked",
        )

    return TokenResponse(
        access_token=create_access_token(user.email, user.role.value, token_version=user.token_version),
        refresh_token=create_refresh_token(user.email, token_version=user.token_version),
    )


@router.post("/logout", response_model=MessageResponse)
async def logout(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """
    Revoke every active token for the current user by bumping `token_version`.
    Any previously issued access/refresh JWT becomes invalid immediately.
    """
    current_user.token_version += 1
    await db.flush()
    await db.commit()
    return MessageResponse(message="Successfully logged out — all active tokens revoked")


@router.get("/me", response_model=UserResponse)
async def get_me(
    current_user: Annotated[User, Depends(get_current_user)],
):
    """Get the profile of the currently authenticated user."""
    return current_user


class AdminPasswordResetRequest(BaseModel):
    password: str = Field(..., min_length=8, max_length=72)


@router.get("/users", response_model=list[UserResponse])
async def list_users(
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(require_role(UserRole.ADMIN))],
):
    """List all registered system users (Admin only)."""
    result = await db.execute(select(User).order_by(User.id.asc()))
    return result.scalars().all()


@router.put("/users/{user_id}/password", response_model=MessageResponse)
async def update_user_password(
    user_id: int,
    payload: AdminPasswordResetRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(require_role(UserRole.ADMIN))],
):
    """Reset or change password for a user account (Admin only)."""
    if not any(ch.isalpha() for ch in payload.password) or not any(ch.isdigit() for ch in payload.password):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Password must contain at least one letter and one digit",
        )
    user = await db.scalar(select(User).where(User.id == user_id))
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    user.hashed_password = hash_password(payload.password)
    user.token_version += 1
    await db.flush()
    await db.commit()
    return MessageResponse(message=f"Password for user '{user.email}' updated successfully")


class SetUserPasswordRequest(BaseModel):
    email: str = Field(..., max_length=255)
    password: str = Field(..., min_length=8, max_length=72)
    role: str = Field("engineer")


@router.post("/set-password", response_model=MessageResponse)
async def set_user_password(
    payload: SetUserPasswordRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(require_role(UserRole.ADMIN))],
):
    """Reset password or automatically provision user account if it does not exist yet (Admin only)."""
    if not any(ch.isalpha() for ch in payload.password) or not any(ch.isdigit() for ch in payload.password):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Password must contain at least one letter and one digit",
        )

    user = await db.scalar(select(User).where(User.email == payload.email))
    if not user:
        user_role = UserRole.ENGINEER
        try:
            user_role = UserRole(payload.role.lower())
        except ValueError:
            user_role = UserRole.ENGINEER

        user = User(
            email=payload.email,
            full_name=payload.email.split("@")[0],
            hashed_password=hash_password(payload.password),
            role=user_role,
            is_active=True,
        )
        db.add(user)
        await db.flush()
        await db.commit()
        return MessageResponse(message=f"Created user login for '{user.email}' and set password")

    user.hashed_password = hash_password(payload.password)
    user.token_version += 1
    await db.flush()
    await db.commit()
    return MessageResponse(message=f"Password for '{user.email}' updated successfully")


