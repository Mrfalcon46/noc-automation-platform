"""
FastAPI Application Entry Point.

Sets up:
  - Application lifespan (startup/shutdown hooks)
  - CORS middleware
  - Request logging middleware
  - API v1 router mounting
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import api_v1_router
from app.config import get_settings
from app.core.logging import RequestLoggingMiddleware, setup_logging

settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Application lifespan manager.
    Startup: initialize logging, verify connections.
    Shutdown: close database pools and Redis connections.
    """
    # ── Startup ──────────────────────────────────────────────────
    setup_logging(debug=settings.DEBUG)

    from app.core.logging import get_logger
    logger = get_logger("app.startup")
    logger.info(f"Starting {settings.APP_NAME}")
    logger.info(f"Debug mode: {settings.DEBUG}")

    yield

    # ── Shutdown ─────────────────────────────────────────────────
    logger.info("Shutting down — closing connection pools")

    from app.core.database import async_engine
    await async_engine.dispose()

    from app.core.cache import redis_cache
    await redis_cache.close()

    logger.info("Shutdown complete")


# ── Create FastAPI App ───────────────────────────────────────────
app = FastAPI(
    title=settings.APP_NAME,
    description="Network Operations Center Automation Platform",
    version="1.0.0",
    docs_url="/api/docs",
    redoc_url="/api/redoc",
    openapi_url="/api/openapi.json",
    lifespan=lifespan,
)

# ── Middleware ───────────────────────────────────────────────────
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_origin_regex=r"https?://.*",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Request logging with tracing IDs
app.add_middleware(RequestLoggingMiddleware)


@app.get("/docs", include_in_schema=False)
async def redirect_docs():
    from fastapi.responses import RedirectResponse
    return RedirectResponse(url="/api/docs")


# ── Mount Routers ────────────────────────────────────────────────
app.include_router(api_v1_router)
