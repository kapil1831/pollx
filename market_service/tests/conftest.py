import sys
from pathlib import Path
from unittest.mock import AsyncMock

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

sys.path.insert(0, str(Path(__file__).parent.parent))

from models.base import Base  # noqa: E402
from main import app  # noqa: E402
from tests.factories import (  # noqa: E402
    MarketCategoryFactory,
    MarketEventFactory,
    MarketFactory,
    OutcomeFactory,
)


@pytest_asyncio.fixture
async def db_session() -> AsyncSession:
    """Fresh in-memory SQLite DB per test, real transaction semantics."""
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    async with session_factory() as session:
        yield session

    await engine.dispose()


@pytest.fixture
def market_category_factory(db_session: AsyncSession):
    """Binds MarketCategoryFactory to the current test's session (factory_boy's documented pattern)."""
    MarketCategoryFactory._meta.sqlalchemy_session = db_session
    return MarketCategoryFactory


@pytest.fixture
def market_factory(db_session: AsyncSession):
    MarketFactory._meta.sqlalchemy_session = db_session
    return MarketFactory


@pytest.fixture
def outcome_factory(db_session: AsyncSession):
    OutcomeFactory._meta.sqlalchemy_session = db_session
    return OutcomeFactory


@pytest.fixture
def market_event_factory(db_session: AsyncSession):
    MarketEventFactory._meta.sqlalchemy_session = db_session
    return MarketEventFactory


@pytest.fixture
def mock_market_repo() -> AsyncMock:
    return AsyncMock()


@pytest.fixture
def mock_event_repo() -> AsyncMock:
    return AsyncMock()


@pytest.fixture
def mock_category_repo() -> AsyncMock:
    return AsyncMock()


@pytest_asyncio.fixture
async def client() -> AsyncClient:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


@pytest.fixture
def mock_market_service() -> AsyncMock:
    return AsyncMock()


@pytest.fixture
def mock_category_service() -> AsyncMock:
    return AsyncMock()


@pytest.fixture
def mock_event_service() -> AsyncMock:
    return AsyncMock()


@pytest.fixture(autouse=True)
def _clear_dependency_overrides():
    yield
    app.dependency_overrides.clear()
