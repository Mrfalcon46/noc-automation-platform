"""
Append-only Security Audit Service.

Sanitizes details dictionaries so no secret/password keys can ever be persisted.
"""

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Session

from app.models.audit import AuditLog
from app.models.user import User

_FORBIDDEN_DETAIL_KEYS = {
    "password",
    "encrypted_password",
    "enable_secret",
    "encrypted_enable_secret",
    "secret",
    "token",
    "api_token",
    "api_key",
    "community",
    "passphrase",
    "authorization",
    "hashed_password",
    "private_key",
}


def _is_forbidden_key(key: Any) -> bool:
    k = str(key).lower()
    return (
        k in _FORBIDDEN_DETAIL_KEYS
        or "password" in k
        or "secret" in k
        or "passphrase" in k
        or "api_key" in k
    )


def _sanitize_value(val: Any) -> Any:
    if isinstance(val, dict):
        return sanitize_audit_details(val)
    if isinstance(val, list):
        return [_sanitize_value(item) for item in val]
    return val


def sanitize_audit_details(details: dict[str, Any] | None) -> dict[str, Any] | None:
    """Strip any secret-bearing keys recursively (including inside lists) before writing to audit_logs."""
    if details is None:
        return None
    cleaned: dict[str, Any] = {}
    for k, v in details.items():
        if _is_forbidden_key(k):
            continue
        cleaned[k] = _sanitize_value(v)
    return cleaned


async def record_audit_log(
    db: AsyncSession,
    actor: User | None,
    action: str,
    target_type: str,
    target_id: str | int | None = None,
    outcome: str = "success",
    details: dict[str, Any] | None = None,
    actor_email_override: str | None = None,
) -> AuditLog:
    """Append an immutable audit log entry (async)."""
    entry = AuditLog(
        actor_id=actor.id if actor else None,
        actor_email=actor_email_override or (actor.email if actor else "system"),
        action=action,
        target_type=target_type,
        target_id=str(target_id) if target_id is not None else None,
        outcome=outcome,
        details=sanitize_audit_details(details),
    )
    db.add(entry)
    await db.flush()
    return entry


def record_audit_log_sync(
    db: Session,
    actor_id: int | None,
    actor_email: str,
    action: str,
    target_type: str,
    target_id: str | int | None = None,
    outcome: str = "success",
    details: dict[str, Any] | None = None,
) -> AuditLog:
    """Append an immutable audit log entry (sync)."""
    entry = AuditLog(
        actor_id=actor_id,
        actor_email=actor_email,
        action=action,
        target_type=target_type,
        target_id=str(target_id) if target_id is not None else None,
        outcome=outcome,
        details=sanitize_audit_details(details),
    )
    db.add(entry)
    db.flush()
    return entry
