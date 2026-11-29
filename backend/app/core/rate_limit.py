"""
Distributed rate limiting backed by Redis cache (C-6) & trusted proxy IP extraction (M9).
"""

import ipaddress

from fastapi import HTTPException, Request, status

from app.config import get_settings
from app.core.cache import redis_cache
from app.core.logging import get_logger

logger = get_logger("rate_limit")


def get_real_client_ip(request: Request) -> str:
    """Extract client IP, honoring X-Forwarded-For only when direct peer is a trusted proxy."""
    peer_ip = request.client.host if request.client else "unknown"
    forwarded_for = request.headers.get("x-forwarded-for")
    if not forwarded_for or peer_ip == "unknown":
        return peer_ip
    settings = get_settings()
    trusted_nets = []
    for item in (settings.TRUSTED_PROXY_IPS or "").split(","):
        s = item.strip()
        if not s:
            continue
        try:
            trusted_nets.append(ipaddress.ip_network(s, strict=False))
        except ValueError:
            continue
    try:
        peer_addr = ipaddress.ip_address(peer_ip)
        if any(peer_addr in net for net in trusted_nets):
            return forwarded_for.split(",")[0].strip() or peer_ip
    except ValueError:
        pass
    return peer_ip


async def is_rate_limited(
    key: str,
    limit: int,
    window_seconds: int = 60,
    prefix: str = "rl",
) -> bool:
    """
    Return True if the key has exceeded `limit` calls within `window_seconds`.
    Fails open on Redis outage and logs a warning (M9).
    """
    if limit <= 0:
        return False

    full_key = f"{prefix}:{key}"
    try:
        current = await redis_cache.incr(full_key)
        if current == 1:
            await redis_cache.expire(full_key, window_seconds)
        return current > limit
    except Exception as exc:
        logger.warning(f"Rate limiter failing open due to Redis error ({full_key}): {exc}")
        return False


class RateLimiter:
    """FastAPI dependency for rate limiting endpoints per client IP."""

    def __init__(self, limit: int = 100, window_seconds: int = 60, prefix: str = "api_rl"):
        self.limit = limit
        self.window_seconds = window_seconds
        self.prefix = prefix

    async def __call__(self, request: Request) -> None:
        client_ip = get_real_client_ip(request)
        key = f"{client_ip}:{request.url.path}"
        if await is_rate_limited(key, self.limit, self.window_seconds, prefix=self.prefix):
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Rate limit exceeded. Please try again later.",
            )
