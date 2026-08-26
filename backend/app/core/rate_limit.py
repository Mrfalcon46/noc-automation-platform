"""
Distributed rate limiting backed by Redis cache (C-6).

Best-effort: if Redis is unreachable, the limiter fails OPEN so that a cache
outage never fully locks out legitimate operators. Login throttling is applied
per (client-IP + email) key.
"""

from app.core.cache import redis_cache


async def is_rate_limited(
    key: str,
    limit: int,
    window_seconds: int = 60,
    prefix: str = "rl",
) -> bool:
    """
    Return True if the key has exceeded `limit` calls within `window_seconds`.

    Uses atomic Redis INCR + EXPIRE. On Redis failure we permit the request
    (fail-open) but log nothing to avoid noisy logs.
    """
    if limit <= 0:
        return False

    full_key = f"{prefix}:{key}"
    try:
        current = await redis_cache.incr(full_key)
        if current == 1:
            await redis_cache.expire(full_key, window_seconds)
        return current > limit
    except Exception:
        # Redis down → fail open (availability over strict throttling)
        return False
