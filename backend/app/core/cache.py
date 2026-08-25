"""
Redis Cache Client & Distributed Device Locking — Contract C4.

Provides:
  - Async Redis client for caching (settings, session data, WebSocket pub/sub)
  - Per-device distributed lock using Redis SET NX EX to prevent concurrent
    switch sessions during config pushes (e.g., two jobs pushing to the same
    switch simultaneously)
"""

import redis as sync_redis
import redis.asyncio as aioredis

from app.config import get_settings

settings = get_settings()

# ── Async Redis Client (FastAPI endpoints, WebSocket pub/sub) ────
redis_cache = aioredis.from_url(
    settings.CACHE_REDIS_URL,
    decode_responses=True,
)

# ── Sync Redis Client (Celery tasks) ────────────────────────────
sync_redis_cache = sync_redis.from_url(
    settings.CACHE_REDIS_URL,
    decode_responses=True,
)


# ── Per-Device Distributed Lock ─────────────────────────────────
async def acquire_device_lock(device_id: int, job_id: str) -> bool:
    """
    Attempt to acquire an exclusive lock on a device.
    Uses Redis SET NX (set-if-not-exists) with TTL expiry.

    Returns True if lock acquired, False if device is already locked.
    """
    lock_key = f"lock:device:{device_id}"
    acquired = await redis_cache.set(
        lock_key,
        job_id,
        nx=True,
        ex=settings.DEVICE_LOCK_TTL_SECONDS,
    )
    return acquired is not None


async def release_device_lock(device_id: int, job_id: str) -> bool:
    """
    Release a device lock, but ONLY if we own it (compare job_id).
    Prevents one job from accidentally releasing another job's lock.
    """
    lock_key = f"lock:device:{device_id}"
    current = await redis_cache.get(lock_key)
    if current == job_id:
        await redis_cache.delete(lock_key)
        return True
    return False


def sync_acquire_device_lock(device_id: int, job_id: str) -> bool:
    """Synchronous version for Celery tasks."""
    lock_key = f"lock:device:{device_id}"
    acquired = sync_redis_cache.set(
        lock_key,
        job_id,
        nx=True,
        ex=settings.DEVICE_LOCK_TTL_SECONDS,
    )
    return acquired is not None


def sync_release_device_lock(device_id: int, job_id: str) -> bool:
    """Synchronous version for Celery tasks."""
    lock_key = f"lock:device:{device_id}"
    current = sync_redis_cache.get(lock_key)
    if current == job_id:
        sync_redis_cache.delete(lock_key)
        return True
    return False
