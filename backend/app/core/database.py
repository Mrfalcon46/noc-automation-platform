"""
Dual Database Engine — Contract C2.

Provides:
  - async_engine + AsyncSessionLocal  →  FastAPI REST/WebSocket endpoints (asyncpg)
  - sync_engine  + SessionLocal       →  Celery workers, CLI, Alembic (psycopg2)

Why two engines:
  Celery's prefork workers are synchronous. Using an async engine inside
  asyncio.run() per task breaks asyncpg's connection pool (connections are
  bound to the event loop that created them). The sync engine avoids this
  entirely — no event loop gymnastics needed.
"""

from sqlalchemy import create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.types import JSON

from app.config import get_settings


class Base(DeclarativeBase):
    """SQLAlchemy declarative base for all models."""


# Cross-dialect JSON type (JSONB in PostgreSQL, standard JSON in SQLite/testing)
JSON_TYPE = JSON().with_variant(JSONB, "postgresql")


settings = get_settings()

# ── Engine Initialization ─────────────────────────────────────────
is_sqlite = "sqlite" in settings.DATABASE_ASYNC_URL

if is_sqlite:
    async_engine = create_async_engine(
        settings.DATABASE_ASYNC_URL,
        echo=settings.DEBUG,
    )
    sync_engine = create_engine(
        settings.DATABASE_SYNC_URL,
        echo=settings.DEBUG,
    )
else:
    async_engine = create_async_engine(
        settings.DATABASE_ASYNC_URL,
        echo=settings.DEBUG,
        pool_size=10,
        max_overflow=20,
        pool_timeout=30,
        pool_recycle=1800,
        pool_pre_ping=True,
    )
    sync_engine = create_engine(
        settings.DATABASE_SYNC_URL,
        echo=settings.DEBUG,
        pool_size=5,
        max_overflow=10,
        pool_timeout=30,
        pool_recycle=1800,
        pool_pre_ping=True,
    )

AsyncSessionLocal = async_sessionmaker(
    bind=async_engine,
    class_=AsyncSession,
    expire_on_commit=False,
)

SessionLocal = sessionmaker(
    bind=sync_engine,
    class_=Session,
    expire_on_commit=False,
)
