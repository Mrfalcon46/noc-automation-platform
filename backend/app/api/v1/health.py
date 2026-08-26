"""
Health Check Endpoints.

  GET /api/v1/health        → Liveness probe (always 200 if app is running)
  GET /api/v1/health/ready  → Readiness probe (checks DB + both Redis instances)
"""

import redis.asyncio as aioredis

from fastapi import APIRouter
from sqlalchemy import text

from app.config import get_settings
from app.core.cache import redis_cache
from app.core.database import AsyncSessionLocal

router = APIRouter()
settings = get_settings()

# Broker client used by the readiness probe (M-8)
_broker_client = aioredis.from_url(settings.CELERY_BROKER_URL, decode_responses=True)


@router.get("")
async def liveness():
    """Liveness probe — returns 200 if the application process is running."""
    return {"status": "ok"}


@router.get("/ready")
async def readiness():
    """
    Readiness probe — verifies database, cache Redis and broker Redis.
    Returns 503 if any dependency is unreachable.
    """
    checks = {"db": "fail", "redis": "fail", "redis_broker": "fail"}

    # Check PostgreSQL
    try:
        async with AsyncSessionLocal() as session:
            await session.execute(text("SELECT 1"))
            checks["db"] = "ok"
    except Exception:
        pass

    # Check Redis Cache
    try:
        await redis_cache.ping()
        checks["redis"] = "ok"
    except Exception:
        pass

    # Check Redis Broker (Celery queues)
    try:
        await _broker_client.ping()
        checks["redis_broker"] = "ok"
    except Exception:
        pass

    all_ok = all(v == "ok" for v in checks.values())
    status_code = 200 if all_ok else 503

    from fastapi.responses import JSONResponse
    return JSONResponse(
        content={"status": "ready" if all_ok else "degraded", **checks},
        status_code=status_code,
    )
