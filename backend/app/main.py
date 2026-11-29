"""
FastAPI Application Entry Point.

Sets up:
  - Application lifespan (startup/shutdown hooks)
  - CORS middleware
  - Request logging middleware
  - API v1 router mounting
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse

from app.api.v1.router import api_v1_router
from app.config import get_settings
from app.core.logging import RequestLoggingMiddleware, get_logger, request_id_ctx, setup_logging

settings = get_settings()
error_logger = get_logger("app.errors")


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
    version="0.4.1",
    docs_url="/api/docs" if settings.DEBUG else None,
    redoc_url="/api/redoc" if settings.DEBUG else None,
    openapi_url="/api/openapi.json" if settings.DEBUG else None,
    lifespan=lifespan,
)

# ── Middleware ───────────────────────────────────────────────────
# CORS is locked to an explicit allow-list (C-4) — NO wildcard regex,
# because allow_credentials=True + wildcard origins is unsafe.
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Webhook-Secret", "X-Request-ID"],
)

# Request logging with tracing IDs
app.add_middleware(RequestLoggingMiddleware)


@app.get("/docs", include_in_schema=False)
async def redirect_docs():
    if not settings.DEBUG:
        return JSONResponse(status_code=404, content={"detail": "API documentation is disabled in production"})
    return RedirectResponse(url="/api/docs")


# ── Global Exception Handler (H4) ──────────────────────────────


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    """Catch-all unhandled exception handler to avoid leaking internal tracebacks."""
    req_id = request_id_ctx.get("-")
    error_logger.exception(f"Unhandled exception on {request.method} {request.url.path}: {exc}")
    return JSONResponse(
        status_code=500,
        content={
            "detail": "Internal server error." if not settings.DEBUG else str(exc),
            "request_id": req_id,
        },
    )


# ── Mount Routers ────────────────────────────────────────────────
app.include_router(api_v1_router)

