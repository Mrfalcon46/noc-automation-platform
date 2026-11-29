"""
Redis Cache Client & Distributed Device Locking — Contract C4.

Provides:
  - Async Redis client for caching (settings, session data, WebSocket pub/sub)
  - Per-device distributed lock using Redis SET NX EX to prevent concurrent
    switch sessions during config pushes (e.g., two jobs pushing to the same
    switch simultaneously)

Lock release uses an atomic Lua script to prevent race conditions where one
job could accidentally release another job's lock between a GET and DELETE.
"""

from urllib.parse import urlparse, urlunparse

import redis as sync_redis
import redis.asyncio as aioredis

from app.config import get_settings

settings = get_settings()


def derive_lock_redis_url(lock_url: str, broker_url: str) -> str:
    """Use explicit LOCK_REDIS_URL or the noeviction broker Redis on its own DB index (/1)."""
    if lock_url:
        return lock_url
    parsed = urlparse(broker_url)
    return urlunparse(parsed._replace(path="/1"))


_LOCK_URL = derive_lock_redis_url(settings.LOCK_REDIS_URL, settings.CELERY_BROKER_URL)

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

# ── Dedicated Noeviction Redis Clients for Distributed Locks (M1) ─
redis_lock = aioredis.from_url(
    _LOCK_URL,
    decode_responses=True,
)

sync_redis_lock = sync_redis.from_url(
    _LOCK_URL,
    decode_responses=True,
)

# ── Atomic Compare-and-Delete Lua Script (Contract C5) ──────────
# Ensures lock release is a single atomic operation: only the holder
# (identified by job_id) can delete the lock, preventing race conditions.
_RELEASE_LOCK_SCRIPT = """
if redis.call('get', KEYS[1]) == ARGV[1] then
    return redis.call('del', KEYS[1])
else
    return 0
end
"""


# ── Per-Device Distributed Lock (noeviction Redis) ──────────────
async def is_device_locked(device_id: int) -> bool:
    """Return True if a device currently holds an active distributed lock."""
    try:
        return bool(await redis_lock.exists(f"lock:device:{device_id}"))
    except Exception:
        return False


async def acquire_device_lock(device_id: int, job_id: str) -> bool:
    """
    Attempt to acquire an exclusive lock on a device.
    Uses Redis SET NX (set-if-not-exists) with TTL expiry on noeviction Redis.
    """
    lock_key = f"lock:device:{device_id}"
    acquired = await redis_lock.set(
        lock_key,
        job_id,
        nx=True,
        ex=settings.DEVICE_LOCK_TTL_SECONDS,
    )
    return acquired is not None


async def release_device_lock(device_id: int, job_id: str) -> bool:
    """
    Atomically release a device lock, but ONLY if we own it (compare job_id).
    """
    lock_key = f"lock:device:{device_id}"
    result = await redis_lock.eval(_RELEASE_LOCK_SCRIPT, 1, lock_key, job_id)
    return result == 1


def sync_acquire_device_lock(device_id: int, job_id: str) -> bool:
    """Synchronous version for Celery tasks (uses noeviction Redis)."""
    lock_key = f"lock:device:{device_id}"
    acquired = sync_redis_lock.set(
        lock_key,
        job_id,
        nx=True,
        ex=settings.DEVICE_LOCK_TTL_SECONDS,
    )
    return acquired is not None


def sync_release_device_lock(device_id: int, job_id: str) -> bool:
    """Synchronous atomic lock release for Celery tasks."""
    lock_key = f"lock:device:{device_id}"
    result = sync_redis_lock.eval(_RELEASE_LOCK_SCRIPT, 1, lock_key, job_id)
    return result == 1

