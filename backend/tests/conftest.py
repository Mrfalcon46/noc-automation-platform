"""
Pytest configuration and global fixtures.

Important (C-2): the hardened Settings validator requires real SECRET_KEY /
ENCRYPTION_KEY, so this module sets dedicated test values BEFORE any `app.*`
module is imported. `get_settings()` is lru-cached on first import, therefore
the env must be set here at the very top.
"""

import os

os.environ["SECRET_KEY"] = "test-secret-key-0123456789abcdef0123456789abcdef"
os.environ["ENCRYPTION_KEY"] = "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA="  # valid 32-byte Fernet key
os.environ.setdefault("WEBHOOK_SECRET", "test-webhook-secret")

import pytest
from app.api.deps import get_current_user, get_db
from app.celery_app import celery_app
from app.core.database import Base
from app.core.security import create_access_token
from app.main import app
from app.models.user import User, UserRole
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

celery_app.conf.update(
    task_always_eager=True,
    task_eager_propagates=True,
)

# SQLite in-memory engine for async tests
TEST_ASYNC_DB_URL = "sqlite+aiosqlite:///:memory:"

# Header used by authenticated webhook tests (C-5)
WEBHOOK_TEST_HEADERS = {"X-Webhook-Secret": os.environ["WEBHOOK_SECRET"]}


@pytest.fixture(autouse=True)
def mock_rate_limit_and_redis():
    from unittest.mock import AsyncMock, patch
    with patch("app.core.rate_limit.is_rate_limited", new=AsyncMock(return_value=False)):
        yield


@pytest.fixture(scope="function")
async def test_async_session():
    """Async database session connected to an in-memory SQLite database."""
    engine = create_async_engine(
        TEST_ASYNC_DB_URL,
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
        echo=False,
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    AsyncSessionMaker = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    async with AsyncSessionMaker() as session:
        yield session

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await engine.dispose()


@pytest.fixture
def test_admin_user() -> User:
    """Mock admin user object."""
    return User(
        id=1,
        email="admin@noc.local",
        full_name="NOC Admin",
        role=UserRole.ADMIN,
        is_active=True,
    )


@pytest.fixture
def admin_token() -> str:
    """Valid JWT access token for admin user."""
    return create_access_token(subject="admin@noc.local", role="admin")


@pytest.fixture
def auth_headers(admin_token: str) -> dict:
    """Authorization headers with admin Bearer token."""
    return {"Authorization": f"Bearer {admin_token}"}


@pytest.fixture
async def async_client(test_async_session: AsyncSession, test_admin_user: User):
    """Async HTTP client with DB and Auth dependency overrides."""
    async def override_get_db():
        yield test_async_session

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_current_user] = lambda: test_admin_user

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client

    app.dependency_overrides.clear()
