"""
API Dependency Injection.

Provides:
  - get_db: Async database session for FastAPI endpoints
  - get_current_user: JWT token validation → User object
  - require_role: RBAC enforcement (admin, engineer, viewer)
"""

from typing import Annotated

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import AsyncSessionLocal
from app.core.security import decode_token
from app.models.user import User, UserRole

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login")


# ── Database Session ─────────────────────────────────────────────
async def get_db() -> AsyncSession:
    """Yield an async database session with auto-commit on success.

    The session automatically commits when the request handler completes
    without exception. On error, the session is rolled back.

    Note: For new endpoints, prefer explicit ``await session.commit()``
    after mutations for clarity. The auto-commit serves as a safety net
    for the existing codebase.
    """
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


# ── Current User from JWT ────────────────────────────────────────
async def get_current_user(
    token: Annotated[str, Depends(oauth2_scheme)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> User:
    """
    Extract and validate JWT from Authorization header.
    Returns the User object if token is valid and user exists.
    """
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or expired token",
        headers={"WWW-Authenticate": "Bearer"},
    )

    payload = decode_token(token)
    if payload is None:
        raise credentials_exception

    if payload.get("type") != "access":
        raise credentials_exception

    user_email: str = payload.get("sub")
    if user_email is None:
        raise credentials_exception

    result = await db.execute(select(User).where(User.email == user_email))
    user = result.scalar_one_or_none()

    if user is None or not user.is_active:
        raise credentials_exception

    # Token revocation check (M-7): reject tokens issued before the last logout
    token_version = payload.get("ver", 0)
    if token_version != user.token_version:
        raise credentials_exception

    return user


# ── Role-Based Access Control ────────────────────────────────────
def require_role(*allowed_roles: UserRole):
    """
    Dependency factory that enforces RBAC.

    Usage:
        @router.get("/admin-only", dependencies=[Depends(require_role(UserRole.ADMIN))])
    """
    async def role_checker(
        current_user: Annotated[User, Depends(get_current_user)],
    ) -> User:
        if current_user.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{current_user.role.value}' is not authorized. Required: {[r.value for r in allowed_roles]}",
            )
        return current_user

    return role_checker
