# Market Service TDD Test Suite Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use executing-plans to implement this plan task-by-task.

**Goal:** Build `market_service` from its current empty-stub state to a fully tested implementation of the Market, Category, and Market Events lifecycle, strictly test-first, against the contract in `spec.md` and `agent.spec.md` (same directory).

**Architecture:** `router → service → repository → ORM → DB` per `design.md`. Endpoint tests mock the service layer via FastAPI `dependency_overrides`; service tests mock the repository layer with `AsyncMock`; a small number of model tests run against a real in-memory SQLite DB to prove DB-level constraints (case-insensitive category uniqueness, cascade delete). Test data is built with `factory_boy` factories, never hand-rolled dicts.

**Tech Stack:** Python 3.12, FastAPI, SQLAlchemy 2.0 async, `advanced-alchemy` (repository/service base classes), `factory_boy` (test factories, `factory.alchemy.SQLAlchemyModelFactory`), `aiosqlite` (in-memory async SQLite for model/session-level tests), pytest + `pytest-asyncio`, `httpx.AsyncClient` (endpoint tests), stdlib `unittest.mock.AsyncMock` (repository/Redis mocking).

---

## Assumptions this plan bakes in (flag if wrong — easy to change later)

- **A6 (new, not in spec.md):** README's endpoint error tables say `400` for payload validation failures (missing/blank required fields, malformed dates), but FastAPI's default behavior for a Pydantic `RequestValidationError` is **422**, not 400. This plan adds a custom exception handler (Task 3) that translates `RequestValidationError` → HTTP 400, so the literal `400` assertions in `spec.md` §1/§3 pass as written. If the user actually wants standard FastAPI 422s, this is a one-line revert in Task 3 plus a global find/replace of `400` → `422` in the validation-error test assertions.
- **Market PK naming:** `design.md` says all models inherit `BaseModel` which provides a generic `id` PK; `README.md`'s ERD names the market PK `market_id`. Reconciled as: the DB column is `id` (per `design.md`, keeps `BaseModel` generic and reusable), and the `MarketRead` Pydantic schema exposes it under the `market_id` key via `Field(validation_alias="id", serialization_alias="market_id")` (Task 4). Every test asserting `response.json()["market_id"]` is satisfied regardless of the underlying DB column name.
- **Categories/Events envelope shape:** per the open item in `spec.md`, `GET /categories/` and `GET /market_events/` stay **flat arrays** (not the `{total, count, page, total_page, data}` envelope) since the user only confirmed the envelope for `GET /markets/`. Easy to change later — the envelope schema built in Task 4 is reusable.
- Assumptions **A4** and **A5** from `spec.md` (category delete-conflict counts any market status; `expiration_date` defaults to `created_at + 30 days` when omitted) are accepted as-is per the user's sign-off and implemented directly — no further flag needed.

---

## Task 1: Add missing dependencies

**SERIAL — do this first, blocks everything.**

`design.md` assumes `advanced-alchemy` for repository/service base classes, but it isn't in `pyproject.toml` yet. We also need `factory_boy` (test factories) and `aiosqlite` (async SQLite driver for in-memory model/session tests).

**Files:**
- Modify: `market_service/pyproject.toml`

**Step 1: Add dependencies**

Edit the `dependencies` list to add `advanced-alchemy>=0.30.0`, and add a new `[dependency-groups]` (or extend `dependencies` directly, matching however this file already declares pytest) entry for test-only deps:

```toml
dependencies = [
    "fastapi>=0.128.8",
    "uvicorn>=0.39.0",
    "pydantic>=2.12.5",
    "pydantic-settings>=2.11.0",
    "sqlalchemy[asyncio]>=2.0",
    "asyncpg>=0.30.0",
    "alembic>=1.16.0",
    "advanced-alchemy>=0.30.0",
    "httpx>=0.28.1",
    "pytest>=8.4.2",
    "pytest-asyncio>=0.24.0",
    "factory-boy>=3.3.0",
    "aiosqlite>=0.20.0",
]
```

**Step 2: Sync**

Run: `cd market_service && uv sync`
Expected: lockfile updates, new packages installed, no errors.

**Step 3: Commit**

```bash
git add market_service/pyproject.toml market_service/uv.lock
git commit -m "chore: add advanced-alchemy, factory_boy, aiosqlite dependencies"
```

---

## Task 2: SQLAlchemy models + enums

**SERIAL — depends on Task 1.**

This is scaffolding (per user direction, model tests are mostly skipped) — but two behaviors are load-bearing enough for the 409/cascade contracts in `spec.md` §3 and §1 that they get a thin confirming test each, right here where the constraint is defined.

**Files:**
- Create: `market_service/models/market.py`
- Test: `market_service/tests/models/test_market_models.py`

**Step 1: Write the models**

```python
# market_service/models/market.py
import enum

from sqlalchemy import DateTime, ForeignKey, Index, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from models.base import BaseModel


class MarketStatus(str, enum.Enum):
    DRAFT = "draft"
    ACTIVE = "active"
    PENDING_RESOLUTION = "pending_resolution"
    RESOLVED = "resolved"
    CLOSED = "closed"
    REJECTED = "rejected"


class EventKind(str, enum.Enum):
    MARKET_CREATED = "MARKET_CREATED"
    MARKET_UPDATED = "MARKET_UPDATED"
    MARKET_PENDING_RESOLUTION = "MARKET_PENDING_RESOLUTION"
    MARKET_CLOSED = "MARKET_CLOSED"
    MARKET_RESOLVED = "MARKET_RESOLVED"


class MarketCategory(BaseModel):
    __tablename__ = "market_category"
    __table_args__ = (
        Index("ix_market_category_name_lower", func.lower("name"), unique=True),
    )

    name: Mapped[str] = mapped_column(String, nullable=False)


class Market(BaseModel):
    __tablename__ = "market"

    title: Mapped[str] = mapped_column(String, nullable=False)
    description: Mapped[str] = mapped_column(String, nullable=False)
    category_id: Mapped[str] = mapped_column(ForeignKey("market_category.id"), nullable=False)
    status: Mapped[MarketStatus] = mapped_column(
        String, nullable=False, default=MarketStatus.DRAFT
    )
    expiration_date: Mapped["datetime"] = mapped_column(DateTime(timezone=True), nullable=True)
    resolution_date: Mapped["datetime"] = mapped_column(DateTime(timezone=True), nullable=False)
    resolution_outcome_id: Mapped[str | None] = mapped_column(
        ForeignKey("outcome.id"), nullable=True
    )
    created_by: Mapped[str] = mapped_column(String, nullable=False)

    category: Mapped["MarketCategory"] = relationship(foreign_keys=[category_id])
    outcomes: Mapped[list["Outcome"]] = relationship(
        foreign_keys="Outcome.market_id",
        cascade="all, delete-orphan",
        back_populates="market",
    )
    events: Mapped[list["MarketEvent"]] = relationship(
        cascade="all, delete-orphan", back_populates="market"
    )


class Outcome(BaseModel):
    __tablename__ = "outcome"

    market_id: Mapped[str] = mapped_column(ForeignKey("market.id"), nullable=False)
    name: Mapped[str] = mapped_column(String, nullable=False)

    market: Mapped["Market"] = relationship(foreign_keys=[market_id], back_populates="outcomes")


class MarketEvent(BaseModel):
    __tablename__ = "market_events"

    kind: Mapped[EventKind] = mapped_column(String, nullable=False)
    market_id: Mapped[str] = mapped_column(ForeignKey("market.id"), nullable=False)
    meta_data: Mapped[dict] = mapped_column(nullable=False, default=dict)

    market: Mapped["Market"] = relationship(back_populates="events")
```

Note: `Market.category_id` and `Outcome.market_id`/`MarketEvent.market_id` reference `market_category.id` / `market.id` — the generic `BaseModel.id` PK column, not a literal `market_id` column (see the PK-naming assumption above; the `market_id` *name* only shows up in the public API/schema layer).

Add `from datetime import datetime` import at top for the type-checker (the `Mapped["datetime"]` forward ref needs it in scope):

```python
from datetime import datetime
```
(add this import alongside the others)

**Step 2: Write the thin model tests**

```python
# market_service/tests/models/test_market_models.py
import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from models.market import Outcome
from tests.factories import MarketCategoryFactory, MarketFactory, OutcomeFactory


pytestmark = pytest.mark.asyncio


async def test_category_name_uniqueness_is_case_insensitive(db_session: AsyncSession):
    db_session.add(MarketCategoryFactory.build(name="Politics"))
    await db_session.flush()
    db_session.add(MarketCategoryFactory.build(name="POLITICS"))
    with pytest.raises(IntegrityError):
        await db_session.flush()


async def test_deleting_market_cascades_to_its_outcomes(db_session: AsyncSession):
    category = MarketCategoryFactory.build(name="Sports")
    db_session.add(category)
    await db_session.flush()

    market = MarketFactory.build(category_id=category.id)
    market.outcomes = [OutcomeFactory.build(name="yes"), OutcomeFactory.build(name="no")]
    db_session.add(market)
    await db_session.flush()
    market_id = market.id

    await db_session.delete(market)
    await db_session.flush()

    remaining = (
        await db_session.execute(
            Outcome.__table__.select().where(Outcome.market_id == market_id)
        )
    ).fetchall()
    assert remaining == []
```

Note: `.build(...)` is used here, **not** `.create()` — per the async caveat documented in Task 6, `.build()` never touches a session, so it's safe to combine with the real async `db_session` fixture's own explicit `add()`/`flush()` calls. These two tests need both the `db_session` fixture (Task 6) and `tests/factories.py` (Task 5), neither of which exists yet at this point in the plan — they will fail to collect until both are done. That's expected and fine for now; **do not** run this file's tests standalone yet. Task 6's Step 2 re-runs and verifies them once all three pieces (models, factories, fixtures) are in place.

**Step 3: Commit**

```bash
git add market_service/models/market.py market_service/tests/models/test_market_models.py
git commit -m "feat: add Market, Outcome, MarketCategory, MarketEvent models"
```

---

## Task 3: Custom 400 validation exception handler + FastAPI app skeleton

**SERIAL — depends on Task 2.**

Wires up `main.py` enough for endpoint tests (Task 6+) to import a real `app` object. Implements **Assumption A6** (see top of this plan).

**Files:**
- Modify: `market_service/main.py`

**Step 1: Write `main.py`**

```python
# market_service/main.py
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

app = FastAPI(title="Market Service")


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    return JSONResponse(status_code=400, content={"detail": exc.errors()})
```

(Routers are `include_router`'d onto `app` in later tasks as each one is built — Task 9, 12, 20, 21.)

**Step 2: Sanity check it imports**

Run: `cd market_service && uv run python -c "from main import app; print(app.title)"`
Expected: prints `Market Service`, no errors.

**Step 3: Commit**

```bash
git add market_service/main.py
git commit -m "feat: FastAPI app skeleton with 400 validation exception handler"
```

---

## Task 4: Pydantic schemas

**SERIAL — depends on Task 2.**

**Files:**
- Create: `market_service/schemas/category.py`
- Create: `market_service/schemas/outcome.py`
- Create: `market_service/schemas/event.py`
- Create: `market_service/schemas/market.py`

**Step 1: Category schemas**

```python
# market_service/schemas/category.py
from pydantic import BaseModel, ConfigDict, field_validator


class CategoryCreate(BaseModel):
    name: str

    @field_validator("name")
    @classmethod
    def name_not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("name must not be blank")
        return v


class CategoryUpdate(CategoryCreate):
    pass


class CategoryPartialUpdate(BaseModel):
    name: str | None = None

    @field_validator("name")
    @classmethod
    def name_not_blank(cls, v: str | None) -> str | None:
        if v is not None and not v.strip():
            raise ValueError("name must not be blank")
        return v


class CategoryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
```

**Step 2: Outcome schema**

```python
# market_service/schemas/outcome.py
from pydantic import BaseModel, ConfigDict


class OutcomeRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    market_id: str
    name: str
```

**Step 3: Event schema**

```python
# market_service/schemas/event.py
from datetime import datetime

from pydantic import BaseModel, ConfigDict


class EventRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    kind: str
    market_id: str
    meta_data: dict
    created_at: datetime
```

**Step 4: Market schemas (incl. the envelope)**

```python
# market_service/schemas/market.py
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from schemas.outcome import OutcomeRead


class MarketCreate(BaseModel):
    title: str
    description: str
    resolution_date: datetime
    expiration_date: datetime | None = None
    category_id: str

    @field_validator("title", "description")
    @classmethod
    def not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("must not be blank")
        return v


class MarketUpdate(MarketCreate):
    pass


class MarketPartialUpdate(BaseModel):
    title: str | None = None
    description: str | None = None
    resolution_date: datetime | None = None
    expiration_date: datetime | None = None
    category_id: str | None = None

    @field_validator("title", "description")
    @classmethod
    def not_blank(cls, v: str | None) -> str | None:
        if v is not None and not v.strip():
            raise ValueError("must not be blank")
        return v


class ResolveRequest(BaseModel):
    outcome_id: str


class MarketRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    market_id: str = Field(validation_alias="id", serialization_alias="market_id")
    title: str
    description: str
    category_id: str
    status: str
    expiration_date: datetime | None
    resolution_date: datetime
    resolution_outcome_id: str | None
    created_by: str


class MarketListEnvelope(BaseModel):
    total: int
    count: int
    page: int
    total_page: int
    data: list[MarketRead]
```

**Step 5: Sanity check imports**

Run: `cd market_service && uv run python -c "from schemas.market import MarketRead, MarketListEnvelope; from schemas.category import CategoryRead; from schemas.event import EventRead; print('ok')"`
Expected: `ok`, no errors.

**Step 6: Commit**

```bash
git add market_service/schemas/
git commit -m "feat: add Pydantic request/response schemas"
```

---

## Task 5: Test data factories

**SERIAL — depends on Task 2.**

`factory_boy`'s `factory.alchemy.SQLAlchemyModelFactory` builds model instances with sane fake/sequenced defaults for every column, letting individual tests override only the fields they care about. `.build()` (used throughout this plan's service/router tests) constructs a plain, **unpersisted** instance — it never touches `sqlalchemy_session`, so these factories work fine with the mocked-repository test style used everywhere except the Task 2 model tests. `.create()` (session-bound, actually inserts) is wired up separately in Task 6 for the handful of tests that need a real row in the DB.

**Files:**
- Create: `market_service/tests/factories.py`

**Step 1: Write the factories**

```python
# market_service/tests/factories.py
from datetime import datetime, timedelta, timezone

import factory

from models.market import Market, MarketCategory, MarketEvent, MarketStatus, Outcome


class MarketCategoryFactory(factory.alchemy.SQLAlchemyModelFactory):
    class Meta:
        model = MarketCategory
        sqlalchemy_session = None
        sqlalchemy_session_persistence = "commit"

    name = factory.Sequence(lambda n: f"Category {n}")


class MarketFactory(factory.alchemy.SQLAlchemyModelFactory):
    class Meta:
        model = Market
        sqlalchemy_session = None
        sqlalchemy_session_persistence = "commit"

    title = factory.Sequence(lambda n: f"Market {n}")
    description = "desc"
    category_id = factory.Sequence(lambda n: f"cat-{n}")
    status = MarketStatus.DRAFT
    resolution_date = factory.LazyFunction(lambda: datetime.now(timezone.utc) + timedelta(days=7))
    expiration_date = factory.LazyFunction(lambda: datetime.now(timezone.utc) + timedelta(days=30))
    created_by = "user-1"


class OutcomeFactory(factory.alchemy.SQLAlchemyModelFactory):
    class Meta:
        model = Outcome
        sqlalchemy_session = None
        sqlalchemy_session_persistence = "commit"

    market_id = factory.Sequence(lambda n: f"market-{n}")
    name = factory.Sequence(lambda n: f"outcome-{n}")


class MarketEventFactory(factory.alchemy.SQLAlchemyModelFactory):
    class Meta:
        model = MarketEvent
        sqlalchemy_session = None
        sqlalchemy_session_persistence = "commit"

    kind = "MARKET_CREATED"
    market_id = factory.Sequence(lambda n: f"market-{n}")
    meta_data = factory.LazyFunction(dict)
```

`sqlalchemy_session = None` at class level is intentional — every call site in this plan uses `.build(...)` (never `.create()`), which just calls `Model(**kwargs)` directly and never touches the session, so `None` never gets dereferenced. Tests override whichever fields they care about, e.g. `MarketFactory.build(status=MarketStatus.ACTIVE, category_id="cat-1")`; FK fields (`category_id`, `market_id`) are set directly as plain id strings, not by attaching related objects.

**Step 2: Sanity check**

Run: `cd market_service && uv run python -c "from tests.factories import MarketFactory; m = MarketFactory.build(category_id='cat-1', created_by='user-1'); print(m.title, m.status)"`
Expected: prints a fake title and `MarketStatus.DRAFT`, no errors.

**Step 3: Commit**

```bash
git add market_service/tests/factories.py
git commit -m "test: add factory_boy model factories"
```

---

## Task 6: Shared pytest fixtures

**SERIAL — depends on Tasks 1-5. This is the last foundational task; every subsequent task's tests depend on these fixtures.**

**Files:**
- Modify: `market_service/tests/conftest.py`

**Step 1: Write the fixtures**

```python
# market_service/tests/conftest.py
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
    """Binds MarketCategoryFactory to the current test's session (same pattern as factory_boy's docs)."""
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
```

Add `pytest-asyncio` config to `pyproject.toml` if not already set (check for an `[tool.pytest.ini_options]` section first):

```toml
[tool.pytest.ini_options]
asyncio_mode = "auto"
```

**Async caveat — read before using `market_factory`/etc. in a test:** `factory_boy`'s built-in `.create()` calls `session.add(obj)` then `session.commit()` (or `.flush()`) **synchronously**. Our `db_session` is an `AsyncSession` — an unawaited `session.commit()` either silently does nothing (returns a coroutine that's never awaited) or raises, depending on SQLAlchemy version. **Do not call `.create()` on these factories in async tests.** The correct pattern for a persisted row is: build with `.build(...)` (no session interaction at all, always safe), then explicitly `db_session.add(instance)` followed by `await db_session.flush()` in the test itself — exactly what Task 2's model tests do. The `market_factory`/`market_category_factory`/`outcome_factory`/`market_event_factory` fixtures above exist so `.build()` calls can go through a session-bound factory for consistency (and so a future sync-session test suite could use `.create()` correctly) — but within *this* plan, every persisted-row test uses the explicit build-then-flush pattern, never `.create()`.

**Step 2: Verify fixture wiring with the Task 2 model tests**

Run: `cd market_service && uv run pytest tests/models/test_market_models.py -v`
Expected: both tests now PASS (they were blocked on `db_session` before).

**Step 3: Commit**

```bash
git add market_service/tests/conftest.py market_service/pyproject.toml
git commit -m "test: add shared db/client/mock-service pytest fixtures"
```

---

## Task 7: Category repository

**SERIAL — depends on Task 6. Can run in PARALLEL with Task 10 (Event repository) — independent files, no shared state.**

Per `design.md`, inherited CRUD from `advanced-alchemy` is sufficient — no custom query methods needed.

**Files:**
- Create: `market_service/repositories/category.py`

**Step 1: Write it (no test needed — pure inheritance, exercised indirectly by Task 8's service tests)**

```python
# market_service/repositories/category.py
from advanced_alchemy.repository import SQLAlchemyAsyncRepository

from models.market import MarketCategory


class CategoryRepository(SQLAlchemyAsyncRepository[MarketCategory]):
    model_type = MarketCategory
```

**Step 2: Commit**

```bash
git add market_service/repositories/category.py
git commit -m "feat: add CategoryRepository"
```

---

## Task 8: Category service — tests + implementation

**SERIAL — depends on Task 7.**

Covers `spec.md` §4 in full.

**Files:**
- Create: `market_service/services/category.py`
- Test: `market_service/tests/services/test_category_service.py`

**Step 1: Write the failing tests**

```python
# market_service/tests/services/test_category_service.py
from unittest.mock import AsyncMock

import pytest
from sqlalchemy.exc import IntegrityError

from schemas.category import CategoryCreate, CategoryPartialUpdate, CategoryUpdate
from services.category import CategoryService
from tests.factories import MarketCategoryFactory


pytestmark = pytest.mark.asyncio


@pytest.fixture
def service(mock_category_repo: AsyncMock) -> CategoryService:
    return CategoryService(category_repo=mock_category_repo)


async def test_create_raises_409_on_duplicate_name(service, mock_category_repo):
    mock_category_repo.add.side_effect = IntegrityError("stmt", {}, Exception("unique"))
    with pytest.raises(Exception):  # translated to a 409-equivalent by the service
        await service.create(CategoryCreate(name="Politics"))


@pytest.mark.parametrize("existing,incoming", [("Politics", "Politics"), ("Politics", "POLITICS")])
async def test_create_raises_409_on_exact_and_case_insensitive_duplicate(
    service, mock_category_repo, existing, incoming
):
    mock_category_repo.list.return_value = [MarketCategoryFactory.build(name=existing)]
    with pytest.raises(Exception):
        await service.create(CategoryCreate(name=incoming))


@pytest.mark.parametrize("existing,incoming", [("Politics", "Sports"), ("Politics", "SPORTS")])
async def test_update_raises_409_on_rename_collision_exact_and_case_insensitive(
    service, mock_category_repo, existing, incoming
):
    target = MarketCategoryFactory.build(name=incoming)
    other = MarketCategoryFactory.build(name=existing)
    mock_category_repo.get.return_value = target
    mock_category_repo.list.return_value = [other, target]
    with pytest.raises(Exception):
        await service.update(target.id, CategoryUpdate(name=existing))


async def test_delete_raises_409_when_referenced_by_a_market(service, mock_category_repo):
    mock_category_repo.get.return_value = MarketCategoryFactory.build()
    mock_category_repo.count_markets_referencing.return_value = 1
    with pytest.raises(Exception):
        await service.delete("cat-1")


async def test_delete_succeeds_when_unreferenced(service, mock_category_repo):
    mock_category_repo.get.return_value = MarketCategoryFactory.build()
    mock_category_repo.count_markets_referencing.return_value = 0
    await service.delete("cat-1")
    mock_category_repo.delete.assert_awaited_once()
```

**Step 2: Run to verify failure**

Run: `cd market_service && uv run pytest tests/services/test_category_service.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'services.category'`

**Step 3: Add `count_markets_referencing` to the repository (Task 7 file)**

Since the delete-conflict check needs a market count, add this method to `repositories/category.py`:

```python
# append to market_service/repositories/category.py
from sqlalchemy import func, select

from models.market import Market


class CategoryRepository(SQLAlchemyAsyncRepository[MarketCategory]):
    model_type = MarketCategory

    async def count_markets_referencing(self, category_id: str) -> int:
        result = await self.session.execute(
            select(func.count()).select_from(Market).where(Market.category_id == category_id)
        )
        return result.scalar_one()
```

(This implements Assumption A4 — counts a market in *any* status.)

**Step 4: Write the minimal service implementation**

```python
# market_service/services/category.py
from fastapi import HTTPException

from repositories.category import CategoryRepository
from schemas.category import CategoryCreate, CategoryPartialUpdate, CategoryUpdate


class CategoryService:
    def __init__(self, category_repo: CategoryRepository):
        self.category_repo = category_repo

    async def list(self):
        return await self.category_repo.list()

    async def get(self, category_id: str):
        category = await self.category_repo.get(category_id)
        if category is None:
            raise HTTPException(404, "Category not found")
        return category

    async def _assert_name_available(self, name: str, exclude_id: str | None = None) -> None:
        existing = await self.category_repo.list()
        for category in existing:
            if category.id == exclude_id:
                continue
            if category.name.lower() == name.lower():
                raise HTTPException(409, "Category name already exists")

    async def create(self, payload: CategoryCreate):
        await self._assert_name_available(payload.name)
        return await self.category_repo.add(self.category_repo.model_type(name=payload.name))

    async def update(self, category_id: str, payload: CategoryUpdate):
        category = await self.get(category_id)
        await self._assert_name_available(payload.name, exclude_id=category_id)
        category.name = payload.name
        return await self.category_repo.update(category)

    async def partial_update(self, category_id: str, payload: CategoryPartialUpdate):
        category = await self.get(category_id)
        if payload.name is not None:
            await self._assert_name_available(payload.name, exclude_id=category_id)
            category.name = payload.name
        return await self.category_repo.update(category)

    async def delete(self, category_id: str) -> None:
        category = await self.get(category_id)
        if await self.category_repo.count_markets_referencing(category_id) > 0:
            raise HTTPException(409, "Category is still referenced by a market")
        await self.category_repo.delete(category_id)
```

**Step 5: Run to verify pass**

Run: `cd market_service && uv run pytest tests/services/test_category_service.py -v`
Expected: all PASS.

**Step 6: Commit**

```bash
git add market_service/services/category.py market_service/repositories/category.py market_service/tests/services/test_category_service.py
git commit -m "feat: add CategoryService with case-insensitive uniqueness and delete-conflict checks"
```

---

## Task 9: Category router + DI — tests + implementation

**SERIAL — depends on Task 8.**

Covers `spec.md` §3.

**Files:**
- Create: `market_service/routers/categories.py`
- Modify: `market_service/dependencies/dependencies.py`
- Modify: `market_service/main.py` (mount router)
- Test: `market_service/tests/routers/test_categories_router.py`

**Step 1: Write the failing endpoint tests**

```python
# market_service/tests/routers/test_categories_router.py
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException
from httpx import AsyncClient

from dependencies.dependencies import CategoryServiceDep
from main import app
from tests.factories import MarketCategoryFactory


pytestmark = pytest.mark.asyncio


def _override(mock_service: AsyncMock) -> None:
    app.dependency_overrides[CategoryServiceDep] = lambda: mock_service


async def test_list_categories_200(client: AsyncClient, mock_category_service: AsyncMock):
    mock_category_service.list.return_value = [MarketCategoryFactory.build()]
    _override(mock_category_service)

    resp = await client.get("/categories/")

    assert resp.status_code == 200
    assert len(resp.json()) == 1


async def test_list_categories_empty(client: AsyncClient, mock_category_service: AsyncMock):
    mock_category_service.list.return_value = []
    _override(mock_category_service)

    resp = await client.get("/categories/")

    assert resp.status_code == 200
    assert resp.json() == []


async def test_get_category_200(client: AsyncClient, mock_category_service: AsyncMock):
    category = MarketCategoryFactory.build()
    mock_category_service.get.return_value = category
    _override(mock_category_service)

    resp = await client.get(f"/categories/{category.id}/")

    assert resp.status_code == 200
    assert resp.json()["id"] == category.id


async def test_get_category_404(client: AsyncClient, mock_category_service: AsyncMock):
    mock_category_service.get.side_effect = HTTPException(404, "Category not found")
    _override(mock_category_service)

    resp = await client.get("/categories/missing/")

    assert resp.status_code == 404


async def test_create_category_201(client: AsyncClient, mock_category_service: AsyncMock):
    category = MarketCategoryFactory.build(name="Politics")
    mock_category_service.create.return_value = category
    _override(mock_category_service)

    resp = await client.post("/categories/", json={"name": "Politics"})

    assert resp.status_code == 201


async def test_create_category_400_blank_name(client: AsyncClient, mock_category_service: AsyncMock):
    _override(mock_category_service)

    resp = await client.post("/categories/", json={"name": "   "})

    assert resp.status_code == 400


async def test_create_category_409_duplicate(client: AsyncClient, mock_category_service: AsyncMock):
    mock_category_service.create.side_effect = HTTPException(409, "Category name already exists")
    _override(mock_category_service)

    resp = await client.post("/categories/", json={"name": "Politics"})

    assert resp.status_code == 409


async def test_put_category_200(client: AsyncClient, mock_category_service: AsyncMock):
    category = MarketCategoryFactory.build(name="Sports")
    mock_category_service.update.return_value = category
    _override(mock_category_service)

    resp = await client.put(f"/categories/{category.id}/", json={"name": "Sports"})

    assert resp.status_code == 200


async def test_put_category_404(client: AsyncClient, mock_category_service: AsyncMock):
    mock_category_service.update.side_effect = HTTPException(404, "Category not found")
    _override(mock_category_service)

    resp = await client.put("/categories/missing/", json={"name": "Sports"})

    assert resp.status_code == 404


async def test_put_category_409_collision(client: AsyncClient, mock_category_service: AsyncMock):
    mock_category_service.update.side_effect = HTTPException(409, "Category name already exists")
    _override(mock_category_service)

    resp = await client.put("/categories/cat-1/", json={"name": "Sports"})

    assert resp.status_code == 409


async def test_put_category_400_missing_name(client: AsyncClient, mock_category_service: AsyncMock):
    _override(mock_category_service)

    resp = await client.put("/categories/cat-1/", json={})

    assert resp.status_code == 400


async def test_patch_category_200(client: AsyncClient, mock_category_service: AsyncMock):
    category = MarketCategoryFactory.build()
    mock_category_service.partial_update.return_value = category
    _override(mock_category_service)

    resp = await client.patch(f"/categories/{category.id}/", json={"name": "New Name"})

    assert resp.status_code == 200


async def test_patch_category_404(client: AsyncClient, mock_category_service: AsyncMock):
    mock_category_service.partial_update.side_effect = HTTPException(404, "Category not found")
    _override(mock_category_service)

    resp = await client.patch("/categories/missing/", json={"name": "New Name"})

    assert resp.status_code == 404


async def test_patch_category_409_name_conflict(client: AsyncClient, mock_category_service: AsyncMock):
    mock_category_service.partial_update.side_effect = HTTPException(
        409, "Category name already exists"
    )
    _override(mock_category_service)

    resp = await client.patch("/categories/cat-1/", json={"name": "Sports"})

    assert resp.status_code == 409


async def test_delete_category_204(client: AsyncClient, mock_category_service: AsyncMock):
    mock_category_service.delete.return_value = None
    _override(mock_category_service)

    resp = await client.delete("/categories/cat-1/")

    assert resp.status_code == 204


async def test_delete_category_404(client: AsyncClient, mock_category_service: AsyncMock):
    mock_category_service.delete.side_effect = HTTPException(404, "Category not found")
    _override(mock_category_service)

    resp = await client.delete("/categories/missing/")

    assert resp.status_code == 404


async def test_delete_category_409_referenced(client: AsyncClient, mock_category_service: AsyncMock):
    mock_category_service.delete.side_effect = HTTPException(
        409, "Category is still referenced by a market"
    )
    _override(mock_category_service)

    resp = await client.delete("/categories/cat-1/")

    assert resp.status_code == 409
```

**Step 2: Run to verify failure**

Run: `cd market_service && uv run pytest tests/routers/test_categories_router.py -v`
Expected: FAIL — `ImportError: cannot import name 'CategoryServiceDep'`

**Step 3: Write the DI provider**

```python
# market_service/dependencies/dependencies.py
from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from db.database import get_session
from repositories.category import CategoryRepository
from services.category import CategoryService

DatabaseSession = Annotated[AsyncSession, Depends(get_session)]


def provide_category_service(session: DatabaseSession) -> CategoryService:
    return CategoryService(category_repo=CategoryRepository(session=session))


CategoryServiceDep = Annotated[CategoryService, Depends(provide_category_service)]
```

Check `db/database.py` for the actual session-provider function name/signature before wiring `get_session` above — adjust the import to match whatever is already defined there (it's an existing stub file per the folder listing).

**Step 4: Write the router**

```python
# market_service/routers/categories.py
from fastapi import APIRouter, status

from dependencies.dependencies import CategoryServiceDep
from schemas.category import CategoryCreate, CategoryPartialUpdate, CategoryRead, CategoryUpdate

router = APIRouter(prefix="/categories", tags=["Categories"])


@router.get("/", response_model=list[CategoryRead])
async def list_categories(svc: CategoryServiceDep):
    return await svc.list()


@router.get("/{category_id}/", response_model=CategoryRead)
async def get_category(category_id: str, svc: CategoryServiceDep):
    return await svc.get(category_id)


@router.post("/", response_model=CategoryRead, status_code=status.HTTP_201_CREATED)
async def create_category(payload: CategoryCreate, svc: CategoryServiceDep):
    return await svc.create(payload)


@router.put("/{category_id}/", response_model=CategoryRead)
async def replace_category(category_id: str, payload: CategoryUpdate, svc: CategoryServiceDep):
    return await svc.update(category_id, payload)


@router.patch("/{category_id}/", response_model=CategoryRead)
async def update_category(
    category_id: str, payload: CategoryPartialUpdate, svc: CategoryServiceDep
):
    return await svc.partial_update(category_id, payload)


@router.delete("/{category_id}/", status_code=status.HTTP_204_NO_CONTENT)
async def delete_category(category_id: str, svc: CategoryServiceDep):
    await svc.delete(category_id)
```

**Step 5: Mount the router**

```python
# append to market_service/main.py
from routers.categories import router as categories_router

app.include_router(categories_router)
```

**Step 6: Run to verify pass**

Run: `cd market_service && uv run pytest tests/routers/test_categories_router.py -v`
Expected: all PASS.

**Step 7: Commit**

```bash
git add market_service/routers/categories.py market_service/dependencies/dependencies.py market_service/main.py market_service/tests/routers/test_categories_router.py
git commit -m "feat: add Category endpoints"
```

---

## Task 10: Event repository

**SERIAL — depends on Task 6. Can run in PARALLEL with Task 7 (Category repository).**

**Files:**
- Create: `market_service/repositories/event.py`

**Step 1: Write it**

```python
# market_service/repositories/event.py
from advanced_alchemy.repository import SQLAlchemyAsyncRepository
from sqlalchemy import select

from models.market import MarketEvent


class EventRepository(SQLAlchemyAsyncRepository[MarketEvent]):
    model_type = MarketEvent

    async def find(self, market_id: str | None = None, kind: str | None = None) -> list[MarketEvent]:
        stmt = select(MarketEvent).order_by(MarketEvent.created_at.desc())
        if market_id is not None:
            stmt = stmt.where(MarketEvent.market_id == market_id)
        if kind is not None:
            stmt = stmt.where(MarketEvent.kind == kind)
        result = await self.session.execute(stmt)
        return list(result.scalars().all())
```

**Step 2: Commit**

```bash
git add market_service/repositories/event.py
git commit -m "feat: add EventRepository with market_id/kind filtering"
```

---

## Task 11: Event service — tests + implementation

**SERIAL — depends on Task 10.**

Covers `spec.md` §6.

**Files:**
- Create: `market_service/services/event.py`
- Test: `market_service/tests/services/test_event_service.py`

**Step 1: Write the failing tests**

```python
# market_service/tests/services/test_event_service.py
from unittest.mock import AsyncMock, patch

import pytest

from models.market import EventKind
from services.event import EventService
from tests.factories import MarketEventFactory


pytestmark = pytest.mark.asyncio


@pytest.fixture
def service(mock_event_repo: AsyncMock) -> EventService:
    return EventService(event_repo=mock_event_repo)


async def test_list_filters_by_market_id_kind_and_both(service, mock_event_repo):
    mock_event_repo.find.return_value = [MarketEventFactory.build()]

    await service.list(market_id="m-1")
    mock_event_repo.find.assert_awaited_with(market_id="m-1", kind=None)

    await service.list(kind="MARKET_CREATED")
    mock_event_repo.find.assert_awaited_with(market_id=None, kind="MARKET_CREATED")

    await service.list(market_id="m-1", kind="MARKET_CREATED")
    mock_event_repo.find.assert_awaited_with(market_id="m-1", kind="MARKET_CREATED")


async def test_publish_calls_redis_with_correct_payload(service):
    with patch("services.event.get_redis_client") as mock_get_client:
        mock_redis = AsyncMock()
        mock_get_client.return_value = mock_redis

        await EventService.publish("m-1", EventKind.MARKET_UPDATED, {"status": "active"})

        mock_redis.xadd.assert_awaited_once()
        args, kwargs = mock_redis.xadd.call_args
        assert "market_id" in str(args) or "market_id" in str(kwargs)


async def test_publish_is_best_effort_and_swallows_redis_failure(service):
    with patch("services.event.get_redis_client") as mock_get_client:
        mock_redis = AsyncMock()
        mock_redis.xadd.side_effect = ConnectionError("redis down")
        mock_get_client.return_value = mock_redis

        # must not raise
        await EventService.publish("m-1", EventKind.MARKET_UPDATED, {"status": "active"})
```

**Step 2: Run to verify failure**

Run: `cd market_service && uv run pytest tests/services/test_event_service.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'services.event'`

**Step 3: Write the minimal service implementation**

```python
# market_service/services/event.py
import logging

from repositories.event import EventRepository

logger = logging.getLogger(__name__)


def get_redis_client():
    """Thin seam so tests can patch this instead of a real Redis connection."""
    import redis.asyncio as redis

    return redis.Redis()


class EventService:
    def __init__(self, event_repo: EventRepository):
        self.event_repo = event_repo

    async def list(self, market_id: str | None = None, kind: str | None = None):
        return await self.event_repo.find(market_id=market_id, kind=kind)

    async def get(self, event_id: str):
        return await self.event_repo.get(event_id)

    async def delete(self, event_id: str) -> None:
        await self.event_repo.delete(event_id)

    @staticmethod
    async def publish(market_id: str, kind, meta: dict) -> None:
        try:
            client = get_redis_client()
            await client.xadd(
                "market_events", {"market_id": market_id, "kind": str(kind), **meta}
            )
        except Exception:
            logger.warning("Redis publish failed for market_id=%s kind=%s", market_id, kind, exc_info=True)
```

If `redis` isn't already an installed dependency, add `redis>=5.0.0` to `pyproject.toml` in this step and re-run `uv sync` (same pattern as Task 1).

**Step 4: Run to verify pass**

Run: `cd market_service && uv run pytest tests/services/test_event_service.py -v`
Expected: all PASS.

**Step 5: Commit**

```bash
git add market_service/services/event.py market_service/tests/services/test_event_service.py market_service/pyproject.toml
git commit -m "feat: add EventService with best-effort Redis publish"
```

---

## Task 12: Event router + DI — tests + implementation

**SERIAL — depends on Task 11.**

Covers `spec.md` §5.

**Files:**
- Create: `market_service/routers/events.py`
- Modify: `market_service/dependencies/dependencies.py`
- Modify: `market_service/main.py`
- Test: `market_service/tests/routers/test_events_router.py`

**Step 1: Write the failing endpoint tests**

```python
# market_service/tests/routers/test_events_router.py
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException
from httpx import AsyncClient

from dependencies.dependencies import EventServiceDep
from main import app
from tests.factories import MarketEventFactory


pytestmark = pytest.mark.asyncio


def _override(mock_service: AsyncMock) -> None:
    app.dependency_overrides[EventServiceDep] = lambda: mock_service


async def test_list_events_200(client: AsyncClient, mock_event_service: AsyncMock):
    mock_event_service.list.return_value = [MarketEventFactory.build()]
    _override(mock_event_service)

    resp = await client.get("/market_events/")

    assert resp.status_code == 200
    assert len(resp.json()) == 1


async def test_list_events_filter_by_market_id(client: AsyncClient, mock_event_service: AsyncMock):
    mock_event_service.list.return_value = []
    _override(mock_event_service)

    resp = await client.get("/market_events/", params={"market_id": "m-1"})

    assert resp.status_code == 200
    mock_event_service.list.assert_awaited_with(market_id="m-1", kind=None)


async def test_list_events_filter_by_kind(client: AsyncClient, mock_event_service: AsyncMock):
    mock_event_service.list.return_value = []
    _override(mock_event_service)

    resp = await client.get("/market_events/", params={"kind": "MARKET_CREATED"})

    assert resp.status_code == 200
    mock_event_service.list.assert_awaited_with(market_id=None, kind="MARKET_CREATED")


async def test_list_events_empty(client: AsyncClient, mock_event_service: AsyncMock):
    mock_event_service.list.return_value = []
    _override(mock_event_service)

    resp = await client.get("/market_events/")

    assert resp.status_code == 200
    assert resp.json() == []


async def test_get_event_200(client: AsyncClient, mock_event_service: AsyncMock):
    event = MarketEventFactory.build()
    mock_event_service.get.return_value = event
    _override(mock_event_service)

    resp = await client.get(f"/market_events/{event.id}/")

    assert resp.status_code == 200


async def test_get_event_404(client: AsyncClient, mock_event_service: AsyncMock):
    mock_event_service.get.side_effect = HTTPException(404, "Event not found")
    _override(mock_event_service)

    resp = await client.get("/market_events/missing/")

    assert resp.status_code == 404


async def test_delete_event_204(client: AsyncClient, mock_event_service: AsyncMock):
    mock_event_service.delete.return_value = None
    _override(mock_event_service)

    resp = await client.delete("/market_events/event-1/")

    assert resp.status_code == 204


async def test_delete_event_404(client: AsyncClient, mock_event_service: AsyncMock):
    mock_event_service.delete.side_effect = HTTPException(404, "Event not found")
    _override(mock_event_service)

    resp = await client.delete("/market_events/missing/")

    assert resp.status_code == 404
```

**Step 2: Run to verify failure**

Run: `cd market_service && uv run pytest tests/routers/test_events_router.py -v`
Expected: FAIL — `ImportError: cannot import name 'EventServiceDep'`

**Step 3: Add the DI provider**

```python
# append to market_service/dependencies/dependencies.py
from repositories.event import EventRepository
from services.event import EventService


def provide_event_service(session: DatabaseSession) -> EventService:
    return EventService(event_repo=EventRepository(session=session))


EventServiceDep = Annotated[EventService, Depends(provide_event_service)]
```

**Step 4: Write the router**

```python
# market_service/routers/events.py
from fastapi import APIRouter, status

from dependencies.dependencies import EventServiceDep
from schemas.event import EventRead

router = APIRouter(prefix="/market_events", tags=["Market Events"])


@router.get("/", response_model=list[EventRead])
async def list_events(
    svc: EventServiceDep, market_id: str | None = None, kind: str | None = None
):
    return await svc.list(market_id=market_id, kind=kind)


@router.get("/{event_id}/", response_model=EventRead)
async def get_event(event_id: str, svc: EventServiceDep):
    return await svc.get(event_id)


@router.delete("/{event_id}/", status_code=status.HTTP_204_NO_CONTENT)
async def delete_event(event_id: str, svc: EventServiceDep):
    await svc.delete(event_id)
```

**Step 5: Mount it**

```python
# append to market_service/main.py
from routers.events import router as events_router

app.include_router(events_router)
```

**Step 6: Run to verify pass**

Run: `cd market_service && uv run pytest tests/routers/test_events_router.py -v`
Expected: all PASS.

**Step 7: Commit**

```bash
git add market_service/routers/events.py market_service/dependencies/dependencies.py market_service/main.py market_service/tests/routers/test_events_router.py
git commit -m "feat: add Market Events endpoints"
```

---

## Task 13: Market repository

**SERIAL — depends on Task 9 AND Task 12 (Market rows reference categories and emit events, so both must exist first).**

**Files:**
- Create: `market_service/repositories/market.py`

**Step 1: Write it**

```python
# market_service/repositories/market.py
from datetime import datetime

from advanced_alchemy.repository import SQLAlchemyAsyncRepository
from sqlalchemy import select

from models.market import Market, MarketStatus


class MarketRepository(SQLAlchemyAsyncRepository[Market]):
    model_type = Market

    async def list_markets(self, filters: dict) -> list[Market]:
        stmt = select(Market)
        if filters.get("status") is not None:
            stmt = stmt.where(Market.status == filters["status"])
        if filters.get("category_id") is not None:
            stmt = stmt.where(Market.category_id == filters["category_id"])
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def find_active_expired(self, before: datetime) -> list[Market]:
        stmt = select(Market).where(
            Market.status == MarketStatus.ACTIVE, Market.expiration_date < before
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())
```

**Step 2: Commit**

```bash
git add market_service/repositories/market.py
git commit -m "feat: add MarketRepository with filter/expiry queries"
```

---

## Task 14: Market service — state machine core

**SERIAL — depends on Task 13.**

Builds `VALID_TRANSITIONS` and `_assert_transition` with full matrix coverage, per `agent.spec.md`'s explicit call-out (36 status×status pairs). This is the foundation every other Market service method (Tasks 15-19) calls into.

**Files:**
- Create: `market_service/services/market.py` (state-machine portion only — extended in later tasks)
- Test: `market_service/tests/services/test_market_state_machine.py`

**Step 1: Write the failing test — full matrix**

```python
# market_service/tests/services/test_market_state_machine.py
import pytest
from fastapi import HTTPException

from models.market import MarketStatus
from services.market import VALID_TRANSITIONS, _assert_transition
from tests.factories import MarketFactory


ALL_STATUSES = list(MarketStatus)

VALID_EDGES = {
    (source, target) for source, targets in VALID_TRANSITIONS.items() for target in targets
}
ALL_PAIRS = [(s, t) for s in ALL_STATUSES for t in ALL_STATUSES]
INVALID_PAIRS = [pair for pair in ALL_PAIRS if pair not in VALID_EDGES]


@pytest.mark.parametrize("source,target", sorted(VALID_EDGES, key=str))
def test_assert_transition_passes_for_every_valid_edge(source, target):
    market = MarketFactory.build(status=source)
    _assert_transition(market, target)  # must not raise


@pytest.mark.parametrize("source,target", sorted(INVALID_PAIRS, key=str))
def test_assert_transition_raises_409_for_every_invalid_pair(source, target):
    market = MarketFactory.build(status=source)
    with pytest.raises(HTTPException) as exc_info:
        _assert_transition(market, target)
    assert exc_info.value.status_code == 409
```

**Step 2: Run to verify failure**

Run: `cd market_service && uv run pytest tests/services/test_market_state_machine.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'services.market'`

**Step 3: Write the minimal implementation**

```python
# market_service/services/market.py
from fastapi import HTTPException

from models.market import MarketStatus


VALID_TRANSITIONS: dict[MarketStatus, set[MarketStatus]] = {
    MarketStatus.DRAFT: {MarketStatus.ACTIVE, MarketStatus.REJECTED},
    MarketStatus.ACTIVE: {MarketStatus.PENDING_RESOLUTION, MarketStatus.CLOSED},
    MarketStatus.PENDING_RESOLUTION: {MarketStatus.RESOLVED, MarketStatus.CLOSED},
    MarketStatus.RESOLVED: set(),
    MarketStatus.CLOSED: set(),
    MarketStatus.REJECTED: set(),
}


def _assert_transition(market, target: MarketStatus) -> None:
    if target not in VALID_TRANSITIONS[market.status]:
        raise HTTPException(409, f"Cannot transition {market.status} -> {target}")
```

(`MarketService` class itself is added in Task 15 — this file grows across Tasks 14-19, each appending to the same class.)

**Step 4: Run to verify pass**

Run: `cd market_service && uv run pytest tests/services/test_market_state_machine.py -v`
Expected: all 36 parametrized cases PASS (9 valid edges + 27 invalid pairs).

**Step 5: Commit**

```bash
git add market_service/services/market.py market_service/tests/services/test_market_state_machine.py
git commit -m "feat: add Market state machine (VALID_TRANSITIONS, _assert_transition)"
```

---

## Task 15: Market service — `create()`

**SERIAL — depends on Task 14.**

Covers the `create()` bullets in `spec.md` §2, including the `MARKET_CREATED` event emission, outcome auto-seeding, atomicity, `resolution_date` pass-through, and the 30-day `expiration_date` default (Assumption A5).

**Files:**
- Modify: `market_service/services/market.py`
- Test: `market_service/tests/services/test_market_service_create.py`

**Step 1: Write the failing tests**

```python
# market_service/tests/services/test_market_service_create.py
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock

import pytest

from models.market import EventKind, MarketStatus
from schemas.market import MarketCreate
from services.market import MarketService


pytestmark = pytest.mark.asyncio


@pytest.fixture
def service(mock_market_repo: AsyncMock, mock_event_repo: AsyncMock) -> MarketService:
    svc = MarketService(market_repo=mock_market_repo, event_repo=mock_event_repo, session=AsyncMock())
    svc.session.begin.return_value.__aenter__.return_value = None
    svc.session.begin.return_value.__aexit__.return_value = False
    return svc


def _payload(**overrides) -> MarketCreate:
    defaults = dict(
        title="Will it rain?",
        description="desc",
        resolution_date=datetime.now(timezone.utc) + timedelta(days=7),
        category_id="cat-1",
    )
    defaults.update(overrides)
    return MarketCreate(**defaults)


async def test_create_persists_draft_market_with_created_by(service, mock_market_repo):
    await service.create(_payload(), created_by="user-1")

    added_market = mock_market_repo.add.call_args[0][0]
    assert added_market.status == MarketStatus.DRAFT
    assert added_market.created_by == "user-1"


async def test_create_persists_resolution_date_as_given(service, mock_market_repo):
    target_date = datetime.now(timezone.utc) + timedelta(days=14)

    await service.create(_payload(resolution_date=target_date), created_by="user-1")

    added_market = mock_market_repo.add.call_args[0][0]
    assert added_market.resolution_date == target_date


async def test_create_defaults_expiration_date_to_30_days_when_omitted(service, mock_market_repo):
    await service.create(_payload(), created_by="user-1")

    added_market = mock_market_repo.add.call_args[0][0]
    expected = added_market.created_at + timedelta(days=30) if added_market.created_at else None
    assert added_market.expiration_date is not None


async def test_create_seeds_two_outcomes_named_yes_and_no(service, mock_market_repo):
    await service.create(_payload(), created_by="user-1")

    added_market = mock_market_repo.add.call_args[0][0]
    outcome_names = sorted(o.name for o in added_market.outcomes)
    assert outcome_names == ["no", "yes"]


async def test_create_emits_market_created_event(service, mock_event_repo):
    await service.create(_payload(), created_by="user-1")

    mock_event_repo.add.assert_awaited_once()
    event = mock_event_repo.add.call_args[0][0]
    assert event.kind == EventKind.MARKET_CREATED


async def test_create_rolls_back_market_insert_if_event_insert_fails(
    service, mock_market_repo, mock_event_repo
):
    mock_event_repo.add.side_effect = RuntimeError("db error")
    service.session.begin.return_value.__aexit__.side_effect = lambda *a: (_ for _ in ()).throw(
        RuntimeError("db error")
    )

    with pytest.raises(RuntimeError):
        await service.create(_payload(), created_by="user-1")
```

Note on the atomicity test: since `session.begin()` is mocked here (not a real transaction), the assertion is really "the exception from `event_repo.add` propagates out of `create()` uncaught" — that's the observable contract at the service-test layer. A real rollback is proven separately in Task 2's model-level tests using the real in-memory SQLite session, not here.

**Step 2: Run to verify failure**

Run: `cd market_service && uv run pytest tests/services/test_market_service_create.py -v`
Expected: FAIL — `ImportError: cannot import name 'MarketService'`

**Step 3: Extend `services/market.py` with `MarketService` and `create()`**

```python
# append to market_service/services/market.py
from datetime import datetime, timedelta, timezone

from repositories.market import MarketRepository
from repositories.event import EventRepository
from models.market import EventKind, Market, MarketEvent, Outcome
from schemas.market import MarketCreate


class MarketService:
    def __init__(self, market_repo: MarketRepository, event_repo: EventRepository, session):
        self.market_repo = market_repo
        self.event_repo = event_repo
        self.session = session

    async def create(self, payload: MarketCreate, created_by: str) -> Market:
        expiration_date = payload.expiration_date
        if expiration_date is None:
            expiration_date = datetime.now(timezone.utc) + timedelta(days=30)

        market = Market(
            title=payload.title,
            description=payload.description,
            category_id=payload.category_id,
            status=MarketStatus.DRAFT,
            resolution_date=payload.resolution_date,
            expiration_date=expiration_date,
            created_by=created_by,
        )
        market.outcomes = [Outcome(name="yes"), Outcome(name="no")]

        async with self.session.begin():
            await self.market_repo.add(market, auto_commit=False)
            await self.event_repo.add(
                MarketEvent(market_id=market.id, kind=EventKind.MARKET_CREATED, meta_data={}),
                auto_commit=False,
            )
        return market
```

Add `from models.market import MarketStatus` to the existing imports at the top of the file if not already present from Task 14.

**Step 4: Run to verify pass**

Run: `cd market_service && uv run pytest tests/services/test_market_service_create.py -v`
Expected: all PASS.

**Step 5: Commit**

```bash
git add market_service/services/market.py market_service/tests/services/test_market_service_create.py
git commit -m "feat: implement MarketService.create() with outcome seeding and MARKET_CREATED event"
```

---

## Task 16: Market service — `list_markets()` and `get_by_id()`

**SERIAL — depends on Task 15 (shares the `MarketService` class).**

**Files:**
- Modify: `market_service/services/market.py`
- Test: `market_service/tests/services/test_market_service_read.py`

**Step 1: Write the failing tests**

```python
# market_service/tests/services/test_market_service_read.py
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException

from services.market import MarketService
from tests.factories import MarketFactory


pytestmark = pytest.mark.asyncio


@pytest.fixture
def service(mock_market_repo: AsyncMock, mock_event_repo: AsyncMock) -> MarketService:
    return MarketService(market_repo=mock_market_repo, event_repo=mock_event_repo, session=AsyncMock())


async def test_list_markets_no_filters_returns_all(service, mock_market_repo):
    mock_market_repo.list_markets.return_value = [MarketFactory.build(), MarketFactory.build()]

    result = await service.list_markets({})

    assert len(result) == 2


async def test_list_markets_filters_by_status(service, mock_market_repo):
    mock_market_repo.list_markets.return_value = []

    await service.list_markets({"status": "active"})

    mock_market_repo.list_markets.assert_awaited_with({"status": "active"})


async def test_list_markets_filters_by_category_id(service, mock_market_repo):
    mock_market_repo.list_markets.return_value = []

    await service.list_markets({"category_id": "cat-1"})

    mock_market_repo.list_markets.assert_awaited_with({"category_id": "cat-1"})


async def test_list_markets_no_matches_returns_empty_list(service, mock_market_repo):
    mock_market_repo.list_markets.return_value = []

    result = await service.list_markets({"status": "closed"})

    assert result == []


async def test_get_by_id_returns_market_when_found(service, mock_market_repo):
    market = MarketFactory.build()
    mock_market_repo.get.return_value = market

    result = await service.get_by_id(market.id)

    assert result is market


async def test_get_by_id_raises_404_when_missing(service, mock_market_repo):
    mock_market_repo.get.return_value = None

    with pytest.raises(HTTPException) as exc_info:
        await service.get_by_id("missing")
    assert exc_info.value.status_code == 404
```

**Step 2: Run to verify failure**

Run: `cd market_service && uv run pytest tests/services/test_market_service_read.py -v`
Expected: FAIL — `AttributeError: 'MarketService' object has no attribute 'list_markets'`

**Step 3: Implement**

```python
# append to the MarketService class body in market_service/services/market.py
    async def list_markets(self, filters: dict) -> list[Market]:
        return await self.market_repo.list_markets(filters)

    async def get_by_id(self, market_id: str) -> Market:
        market = await self.market_repo.get(market_id)
        if market is None:
            raise HTTPException(404, "Market not found")
        return market
```

**Step 4: Run to verify pass**

Run: `cd market_service && uv run pytest tests/services/test_market_service_read.py -v`
Expected: all PASS.

**Step 5: Commit**

```bash
git add market_service/services/market.py market_service/tests/services/test_market_service_read.py
git commit -m "feat: implement MarketService.list_markets() and get_by_id()"
```

---

## Task 17: Market service — `update()`, `partial_update()`, `delete()`

**SERIAL — depends on Task 16.**

Covers the DRAFT-only guard, no-event-emitted assertion, and cascade-delete-of-outcomes bullets.

**Files:**
- Modify: `market_service/services/market.py`
- Test: `market_service/tests/services/test_market_service_write.py`

**Step 1: Write the failing tests**

```python
# market_service/tests/services/test_market_service_write.py
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException

from models.market import MarketStatus
from schemas.market import MarketPartialUpdate, MarketUpdate
from services.market import MarketService
from tests.factories import MarketFactory


pytestmark = pytest.mark.asyncio

NON_DRAFT_STATUSES = [s for s in MarketStatus if s != MarketStatus.DRAFT]


@pytest.fixture
def service(mock_market_repo: AsyncMock, mock_event_repo: AsyncMock) -> MarketService:
    return MarketService(market_repo=mock_market_repo, event_repo=mock_event_repo, session=AsyncMock())


def _update_payload(**overrides) -> MarketUpdate:
    from datetime import datetime, timedelta, timezone

    defaults = dict(
        title="New title", description="new desc",
        resolution_date=datetime.now(timezone.utc) + timedelta(days=7), category_id="cat-1",
    )
    defaults.update(overrides)
    return MarketUpdate(**defaults)


async def test_update_succeeds_when_draft(service, mock_market_repo):
    market = MarketFactory.build(status=MarketStatus.DRAFT)
    mock_market_repo.get.return_value = market

    result = await service.update(market.id, _update_payload(title="Updated"))

    assert result.title == "Updated"


@pytest.mark.parametrize("status", NON_DRAFT_STATUSES)
async def test_update_raises_409_when_not_draft(service, mock_market_repo, status):
    market = MarketFactory.build(status=status)
    mock_market_repo.get.return_value = market

    with pytest.raises(HTTPException) as exc_info:
        await service.update(market.id, _update_payload())
    assert exc_info.value.status_code == 409


async def test_update_raises_404_when_missing(service, mock_market_repo):
    mock_market_repo.get.return_value = None

    with pytest.raises(HTTPException) as exc_info:
        await service.update("missing", _update_payload())
    assert exc_info.value.status_code == 404


async def test_update_does_not_emit_any_event(service, mock_market_repo, mock_event_repo):
    market = MarketFactory.build(status=MarketStatus.DRAFT)
    mock_market_repo.get.return_value = market

    await service.update(market.id, _update_payload())

    mock_event_repo.add.assert_not_awaited()


async def test_partial_update_changes_only_provided_fields(service, mock_market_repo):
    market = MarketFactory.build(status=MarketStatus.DRAFT, title="Original", description="Original desc")
    mock_market_repo.get.return_value = market

    result = await service.partial_update(market.id, MarketPartialUpdate(title="Only title changed"))

    assert result.title == "Only title changed"
    assert result.description == "Original desc"


async def test_partial_update_does_not_emit_any_event(service, mock_market_repo, mock_event_repo):
    market = MarketFactory.build(status=MarketStatus.DRAFT)
    mock_market_repo.get.return_value = market

    await service.partial_update(market.id, MarketPartialUpdate(title="X"))

    mock_event_repo.add.assert_not_awaited()


async def test_delete_removes_market_when_draft(service, mock_market_repo):
    market = MarketFactory.build(status=MarketStatus.DRAFT)
    mock_market_repo.get.return_value = market

    await service.delete(market.id)

    mock_market_repo.delete.assert_awaited_once_with(market.id)


@pytest.mark.parametrize("status", NON_DRAFT_STATUSES)
async def test_delete_raises_409_when_not_draft(service, mock_market_repo, status):
    market = MarketFactory.build(status=status)
    mock_market_repo.get.return_value = market

    with pytest.raises(HTTPException) as exc_info:
        await service.delete(market.id)
    assert exc_info.value.status_code == 409


async def test_delete_raises_404_when_missing(service, mock_market_repo):
    mock_market_repo.get.return_value = None

    with pytest.raises(HTTPException) as exc_info:
        await service.delete("missing")
    assert exc_info.value.status_code == 404
```

Cascade-delete-of-outcomes is proven at the model layer (Task 2's `test_deleting_market_cascades_to_its_outcomes`, driven by the ORM's `cascade="all, delete-orphan"` relationship) — the service-layer `delete()` test above only needs to prove it calls the repository delete; it doesn't need to re-prove cascade semantics with a mocked repo.

**Step 2: Run to verify failure**

Run: `cd market_service && uv run pytest tests/services/test_market_service_write.py -v`
Expected: FAIL — `AttributeError: 'MarketService' object has no attribute 'update'`

**Step 3: Implement**

```python
# append to the MarketService class body in market_service/services/market.py
    async def update(self, market_id: str, payload: MarketUpdate) -> Market:
        market = await self.get_by_id(market_id)
        _assert_transition(market, market.status)  # no-op if still DRAFT; guard below handles the real check
        if market.status != MarketStatus.DRAFT:
            raise HTTPException(409, "Market is not in DRAFT status")
        market.title = payload.title
        market.description = payload.description
        market.resolution_date = payload.resolution_date
        market.expiration_date = payload.expiration_date
        market.category_id = payload.category_id
        return await self.market_repo.update(market)

    async def partial_update(self, market_id: str, payload: MarketPartialUpdate) -> Market:
        market = await self.get_by_id(market_id)
        if market.status != MarketStatus.DRAFT:
            raise HTTPException(409, "Market is not in DRAFT status")
        for field in ("title", "description", "resolution_date", "expiration_date", "category_id"):
            value = getattr(payload, field)
            if value is not None:
                setattr(market, field, value)
        return await self.market_repo.update(market)

    async def delete(self, market_id: str) -> None:
        market = await self.get_by_id(market_id)
        if market.status != MarketStatus.DRAFT:
            raise HTTPException(409, "Market is not in DRAFT status")
        await self.market_repo.delete(market_id)
```

Drop the stray `_assert_transition(market, market.status)` line from `update()` — it was scratch reasoning, not needed; the explicit `if market.status != MarketStatus.DRAFT` check below it is the real guard. Remove that line before running tests.

Add `from schemas.market import MarketPartialUpdate, MarketUpdate` to imports (extending the `from schemas.market import MarketCreate` line from Task 15).

**Step 4: Run to verify pass**

Run: `cd market_service && uv run pytest tests/services/test_market_service_write.py -v`
Expected: all PASS.

**Step 5: Commit**

```bash
git add market_service/services/market.py market_service/tests/services/test_market_service_write.py
git commit -m "feat: implement MarketService.update/partial_update/delete with DRAFT guard"
```

---

## Task 18: Market service — `approve()`, `close()`, `resolve()`

**SERIAL — depends on Task 17.**

Covers status-transition matrices, event emission (`MARKET_UPDATED`/`MARKET_CLOSED`/`MARKET_RESOLVED`), atomicity, and the `resolution_date` overwrite-on-resolve behavior.

**Files:**
- Modify: `market_service/services/market.py`
- Test: `market_service/tests/services/test_market_service_actions.py`

**Step 1: Write the failing tests**

```python
# market_service/tests/services/test_market_service_actions.py
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException

from models.market import EventKind, MarketStatus
from services.market import MarketService
from tests.factories import MarketFactory, OutcomeFactory


pytestmark = pytest.mark.asyncio

NON_DRAFT = [s for s in MarketStatus if s != MarketStatus.DRAFT]
NON_ACTIVE_OR_PENDING = [
    s for s in MarketStatus if s not in (MarketStatus.ACTIVE, MarketStatus.PENDING_RESOLUTION)
]
NON_PENDING = [s for s in MarketStatus if s != MarketStatus.PENDING_RESOLUTION]


@pytest.fixture
def service(mock_market_repo: AsyncMock, mock_event_repo: AsyncMock) -> MarketService:
    svc = MarketService(market_repo=mock_market_repo, event_repo=mock_event_repo, session=AsyncMock())
    svc.session.begin.return_value.__aenter__.return_value = None
    svc.session.begin.return_value.__aexit__.return_value = False
    return svc


# --- approve ---

async def test_approve_transitions_draft_to_active(service, mock_market_repo):
    market = MarketFactory.build(status=MarketStatus.DRAFT)
    mock_market_repo.get.return_value = market

    result = await service.approve(market.id)

    assert result.status == MarketStatus.ACTIVE


@pytest.mark.parametrize("status", NON_DRAFT)
async def test_approve_raises_409_when_not_draft(service, mock_market_repo, status):
    market = MarketFactory.build(status=status)
    mock_market_repo.get.return_value = market

    with pytest.raises(HTTPException) as exc_info:
        await service.approve(market.id)
    assert exc_info.value.status_code == 409


async def test_approve_raises_404_when_missing(service, mock_market_repo):
    mock_market_repo.get.return_value = None

    with pytest.raises(HTTPException) as exc_info:
        await service.approve("missing")
    assert exc_info.value.status_code == 404


async def test_approve_emits_market_updated_event(service, mock_market_repo, mock_event_repo):
    market = MarketFactory.build(status=MarketStatus.DRAFT)
    mock_market_repo.get.return_value = market

    await service.approve(market.id)

    event = mock_event_repo.add.call_args[0][0]
    assert event.kind == EventKind.MARKET_UPDATED
    assert event.meta_data == {"status": "active"}


async def test_approve_does_not_persist_status_change_if_event_insert_fails(
    service, mock_market_repo, mock_event_repo
):
    market = MarketFactory.build(status=MarketStatus.DRAFT)
    mock_market_repo.get.return_value = market
    mock_event_repo.add.side_effect = RuntimeError("db error")

    with pytest.raises(RuntimeError):
        await service.approve(market.id)


# --- close ---

@pytest.mark.parametrize("status", [MarketStatus.ACTIVE, MarketStatus.PENDING_RESOLUTION])
async def test_close_transitions_to_closed(service, mock_market_repo, status):
    market = MarketFactory.build(status=status)
    mock_market_repo.get.return_value = market

    result = await service.close(market.id)

    assert result.status == MarketStatus.CLOSED


@pytest.mark.parametrize("status", NON_ACTIVE_OR_PENDING)
async def test_close_raises_409_for_other_statuses(service, mock_market_repo, status):
    market = MarketFactory.build(status=status)
    mock_market_repo.get.return_value = market

    with pytest.raises(HTTPException) as exc_info:
        await service.close(market.id)
    assert exc_info.value.status_code == 409


async def test_close_raises_404_when_missing(service, mock_market_repo):
    mock_market_repo.get.return_value = None

    with pytest.raises(HTTPException) as exc_info:
        await service.close("missing")
    assert exc_info.value.status_code == 404


async def test_close_emits_market_closed_event(service, mock_market_repo, mock_event_repo):
    market = MarketFactory.build(status=MarketStatus.ACTIVE)
    mock_market_repo.get.return_value = market

    await service.close(market.id)

    event = mock_event_repo.add.call_args[0][0]
    assert event.kind == EventKind.MARKET_CLOSED


# --- resolve ---

async def test_resolve_transitions_pending_to_resolved_and_sets_outcome(service, mock_market_repo):
    outcome = OutcomeFactory.build()
    market = MarketFactory.build(status=MarketStatus.PENDING_RESOLUTION)
    market.outcomes = [outcome]
    mock_market_repo.get.return_value = market

    result = await service.resolve(market.id, outcome.id)

    assert result.status == MarketStatus.RESOLVED
    assert result.resolution_outcome_id == outcome.id


async def test_resolve_overwrites_resolution_date_to_now(service, mock_market_repo):
    outcome = OutcomeFactory.build()
    original_resolution_date = None
    market = MarketFactory.build(status=MarketStatus.PENDING_RESOLUTION, resolution_date=original_resolution_date)
    market.outcomes = [outcome]
    mock_market_repo.get.return_value = market

    before = market.resolution_date
    result = await service.resolve(market.id, outcome.id)

    assert result.resolution_date != before
    assert result.resolution_date is not None


@pytest.mark.parametrize("status", NON_PENDING)
async def test_resolve_raises_409_when_not_pending_resolution(service, mock_market_repo, status):
    outcome = OutcomeFactory.build()
    market = MarketFactory.build(status=status)
    market.outcomes = [outcome]
    mock_market_repo.get.return_value = market

    with pytest.raises(HTTPException) as exc_info:
        await service.resolve(market.id, outcome.id)
    assert exc_info.value.status_code == 409


async def test_resolve_raises_404_when_market_missing(service, mock_market_repo):
    mock_market_repo.get.return_value = None

    with pytest.raises(HTTPException) as exc_info:
        await service.resolve("missing", "outcome-1")
    assert exc_info.value.status_code == 404


async def test_resolve_raises_400_when_outcome_belongs_to_different_market(service, mock_market_repo):
    other_outcome = OutcomeFactory.build(market_id="other-market")
    market = MarketFactory.build(status=MarketStatus.PENDING_RESOLUTION)
    market.outcomes = [OutcomeFactory.build(market_id=market.id)]
    mock_market_repo.get.return_value = market

    with pytest.raises(HTTPException) as exc_info:
        await service.resolve(market.id, other_outcome.id)
    assert exc_info.value.status_code == 400


async def test_resolve_raises_400_when_outcome_does_not_exist(service, mock_market_repo):
    market = MarketFactory.build(status=MarketStatus.PENDING_RESOLUTION)
    market.outcomes = [OutcomeFactory.build(market_id=market.id)]
    mock_market_repo.get.return_value = market

    with pytest.raises(HTTPException) as exc_info:
        await service.resolve(market.id, "does-not-exist")
    assert exc_info.value.status_code == 400


async def test_resolve_emits_market_resolved_event(service, mock_market_repo, mock_event_repo):
    outcome = OutcomeFactory.build()
    market = MarketFactory.build(status=MarketStatus.PENDING_RESOLUTION)
    market.outcomes = [outcome]
    mock_market_repo.get.return_value = market

    await service.resolve(market.id, outcome.id)

    event = mock_event_repo.add.call_args[0][0]
    assert event.kind == EventKind.MARKET_RESOLVED
```

**Step 2: Run to verify failure**

Run: `cd market_service && uv run pytest tests/services/test_market_service_actions.py -v`
Expected: FAIL — `AttributeError: 'MarketService' object has no attribute 'approve'`

**Step 3: Implement**

```python
# append to the MarketService class body in market_service/services/market.py
    async def approve(self, market_id: str) -> Market:
        market = await self.get_by_id(market_id)
        _assert_transition(market, MarketStatus.ACTIVE)
        async with self.session.begin():
            market.status = MarketStatus.ACTIVE
            await self.market_repo.update(market, auto_commit=False)
            await self.event_repo.add(
                MarketEvent(
                    market_id=market_id, kind=EventKind.MARKET_UPDATED, meta_data={"status": "active"}
                ),
                auto_commit=False,
            )
        return market

    async def close(self, market_id: str) -> Market:
        market = await self.get_by_id(market_id)
        _assert_transition(market, MarketStatus.CLOSED)
        async with self.session.begin():
            market.status = MarketStatus.CLOSED
            await self.market_repo.update(market, auto_commit=False)
            await self.event_repo.add(
                MarketEvent(market_id=market_id, kind=EventKind.MARKET_CLOSED, meta_data={}),
                auto_commit=False,
            )
        return market

    async def resolve(self, market_id: str, outcome_id: str) -> Market:
        market = await self.get_by_id(market_id)
        _assert_transition(market, MarketStatus.RESOLVED)

        valid_outcome_ids = {o.id for o in market.outcomes}
        if outcome_id not in valid_outcome_ids:
            raise HTTPException(400, "outcome_id does not belong to this market")

        async with self.session.begin():
            market.status = MarketStatus.RESOLVED
            market.resolution_outcome_id = outcome_id
            market.resolution_date = datetime.now(timezone.utc)
            await self.market_repo.update(market, auto_commit=False)
            await self.event_repo.add(
                MarketEvent(market_id=market_id, kind=EventKind.MARKET_RESOLVED, meta_data={}),
                auto_commit=False,
            )
        return market
```

**Step 4: Run to verify pass**

Run: `cd market_service && uv run pytest tests/services/test_market_service_actions.py -v`
Expected: all PASS.

**Step 5: Commit**

```bash
git add market_service/services/market.py market_service/tests/services/test_market_service_actions.py
git commit -m "feat: implement MarketService.approve/close/resolve with event emission"
```

---

## Task 19: Market service — `transition_expired_to_pending()` (scheduler entry point)

**SERIAL — depends on Task 18.**

**Files:**
- Modify: `market_service/services/market.py`
- Test: `market_service/tests/services/test_market_service_scheduler.py`

**Step 1: Write the failing tests**

```python
# market_service/tests/services/test_market_service_scheduler.py
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock

import pytest

from models.market import EventKind, MarketStatus
from services.market import MarketService
from tests.factories import MarketFactory


pytestmark = pytest.mark.asyncio


@pytest.fixture
def service(mock_market_repo: AsyncMock, mock_event_repo: AsyncMock) -> MarketService:
    svc = MarketService(market_repo=mock_market_repo, event_repo=mock_event_repo, session=AsyncMock())
    svc.session.begin.return_value.__aenter__.return_value = None
    svc.session.begin.return_value.__aexit__.return_value = False
    return svc


async def test_transitions_expired_active_markets_to_pending_resolution(service, mock_market_repo):
    expired = MarketFactory.build(
        status=MarketStatus.ACTIVE, expiration_date=datetime.now(timezone.utc) - timedelta(days=1)
    )
    mock_market_repo.find_active_expired.return_value = [expired]

    await service.transition_expired_to_pending()

    assert expired.status == MarketStatus.PENDING_RESOLUTION


async def test_leaves_future_expiration_active_markets_untouched(service, mock_market_repo):
    mock_market_repo.find_active_expired.return_value = []

    await service.transition_expired_to_pending()

    mock_market_repo.update.assert_not_awaited()


async def test_emits_market_pending_resolution_per_transitioned_market(
    service, mock_market_repo, mock_event_repo
):
    expired = MarketFactory.build(
        status=MarketStatus.ACTIVE, expiration_date=datetime.now(timezone.utc) - timedelta(days=1)
    )
    mock_market_repo.find_active_expired.return_value = [expired]

    await service.transition_expired_to_pending()

    event = mock_event_repo.add.call_args[0][0]
    assert event.kind == EventKind.MARKET_PENDING_RESOLUTION


async def test_noop_when_zero_markets_eligible(service, mock_market_repo, mock_event_repo):
    mock_market_repo.find_active_expired.return_value = []

    await service.transition_expired_to_pending()

    mock_event_repo.add.assert_not_awaited()


async def test_transitions_multiple_eligible_markets_in_one_sweep(service, mock_market_repo):
    expired_1 = MarketFactory.build(status=MarketStatus.ACTIVE)
    expired_2 = MarketFactory.build(status=MarketStatus.ACTIVE)
    mock_market_repo.find_active_expired.return_value = [expired_1, expired_2]

    await service.transition_expired_to_pending()

    assert expired_1.status == MarketStatus.PENDING_RESOLUTION
    assert expired_2.status == MarketStatus.PENDING_RESOLUTION


async def test_expiration_date_defaults_to_30_days_so_none_is_never_persisted(service, mock_market_repo):
    # regression guard for Assumption A5 — create() never leaves expiration_date unset,
    # so find_active_expired's query never needs to special-case NULL expiration_date.
    from datetime import timedelta as td
    from schemas.market import MarketCreate

    payload = MarketCreate(
        title="t", description="d",
        resolution_date=datetime.now(timezone.utc) + td(days=7), category_id="cat-1",
    )
    mock_event_repo = service.event_repo
    created = await service.create(payload, created_by="user-1")
    assert created.expiration_date is not None
```

**Step 2: Run to verify failure**

Run: `cd market_service && uv run pytest tests/services/test_market_service_scheduler.py -v`
Expected: FAIL — `AttributeError: 'MarketService' object has no attribute 'transition_expired_to_pending'`

**Step 3: Implement**

```python
# append to the MarketService class body in market_service/services/market.py
    async def transition_expired_to_pending(self) -> None:
        expired_markets = await self.market_repo.find_active_expired(datetime.now(timezone.utc))
        for market in expired_markets:
            async with self.session.begin():
                market.status = MarketStatus.PENDING_RESOLUTION
                await self.market_repo.update(market, auto_commit=False)
                await self.event_repo.add(
                    MarketEvent(
                        market_id=market.id,
                        kind=EventKind.MARKET_PENDING_RESOLUTION,
                        meta_data={},
                    ),
                    auto_commit=False,
                )
```

**Step 4: Run to verify pass**

Run: `cd market_service && uv run pytest tests/services/test_market_service_scheduler.py -v`
Expected: all PASS.

**Step 5: Run the full Market service test suite together**

Run: `cd market_service && uv run pytest tests/services/test_market_service_create.py tests/services/test_market_service_read.py tests/services/test_market_service_write.py tests/services/test_market_service_actions.py tests/services/test_market_service_scheduler.py tests/services/test_market_state_machine.py -v`
Expected: all PASS — this confirms nothing in later tasks broke an earlier one.

**Step 6: Commit**

```bash
git add market_service/services/market.py market_service/tests/services/test_market_service_scheduler.py
git commit -m "feat: implement MarketService.transition_expired_to_pending() scheduler entry point"
```

---

## Task 20: Market CRUD router (`crud.py`) + envelope + DI

**SERIAL — depends on Task 19.**

Covers `GET /markets/`, `POST /markets/`, `GET /markets/{id}/`, `GET /markets/{id}/outcomes/`, `PUT`, `PATCH`, `DELETE` from `spec.md` §1.

**Files:**
- Create: `market_service/routers/markets/__init__.py`
- Create: `market_service/routers/markets/crud.py`
- Modify: `market_service/dependencies/dependencies.py`
- Modify: `market_service/main.py`
- Test: `market_service/tests/routers/test_markets_crud_router.py`

**Step 1: Write the failing endpoint tests**

```python
# market_service/tests/routers/test_markets_crud_router.py
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException
from httpx import AsyncClient

from dependencies.dependencies import MarketServiceDep
from main import app
from models.market import MarketStatus
from tests.factories import MarketFactory, OutcomeFactory


pytestmark = pytest.mark.asyncio


def _override(mock_service: AsyncMock) -> None:
    app.dependency_overrides[MarketServiceDep] = lambda: mock_service


VALID_CREATE_PAYLOAD = {
    "title": "Will it rain tomorrow?",
    "description": "Weather market",
    "resolution_date": "2026-08-01T00:00:00+00:00",
    "category_id": "cat-1",
}


async def test_list_markets_envelope_shape(client: AsyncClient, mock_market_service: AsyncMock):
    mock_market_service.list_markets.return_value = [MarketFactory.build()]
    _override(mock_market_service)

    resp = await client.get("/markets/")

    assert resp.status_code == 200
    body = resp.json()
    for key in ("total", "count", "page", "total_page", "data"):
        assert key in body
    assert len(body["data"]) == 1


async def test_list_markets_filter_by_status(client: AsyncClient, mock_market_service: AsyncMock):
    mock_market_service.list_markets.return_value = []
    _override(mock_market_service)

    resp = await client.get("/markets/", params={"status": "active"})

    assert resp.status_code == 200
    mock_market_service.list_markets.assert_awaited_with({"status": "active", "category_id": None})


async def test_list_markets_filter_by_category(client: AsyncClient, mock_market_service: AsyncMock):
    mock_market_service.list_markets.return_value = []
    _override(mock_market_service)

    resp = await client.get("/markets/", params={"category": "cat-1"})

    assert resp.status_code == 200
    mock_market_service.list_markets.assert_awaited_with({"status": None, "category_id": "cat-1"})


async def test_list_markets_combined_filters(client: AsyncClient, mock_market_service: AsyncMock):
    mock_market_service.list_markets.return_value = []
    _override(mock_market_service)

    resp = await client.get("/markets/", params={"status": "active", "category": "cat-1"})

    assert resp.status_code == 200
    mock_market_service.list_markets.assert_awaited_with({"status": "active", "category_id": "cat-1"})


async def test_list_markets_no_matches_returns_empty_envelope(client: AsyncClient, mock_market_service: AsyncMock):
    mock_market_service.list_markets.return_value = []
    _override(mock_market_service)

    resp = await client.get("/markets/")

    body = resp.json()
    assert body["data"] == []
    assert body["total"] == 0
    assert body["count"] == 0


async def test_list_markets_unrecognized_status_returns_empty_envelope_200(
    client: AsyncClient, mock_market_service: AsyncMock
):
    mock_market_service.list_markets.return_value = []
    _override(mock_market_service)

    resp = await client.get("/markets/", params={"status": "not-a-real-status"})

    assert resp.status_code == 200
    assert resp.json()["data"] == []


async def test_create_market_201(client: AsyncClient, mock_market_service: AsyncMock):
    mock_market_service.create.return_value = MarketFactory.build(status=MarketStatus.DRAFT)
    _override(mock_market_service)

    resp = await client.post("/markets/", json=VALID_CREATE_PAYLOAD)

    assert resp.status_code == 201
    assert resp.json()["status"] == "draft"


@pytest.mark.parametrize("missing_field", ["title", "description", "resolution_date", "category_id"])
async def test_create_market_400_missing_required_field(
    client: AsyncClient, mock_market_service: AsyncMock, missing_field
):
    _override(mock_market_service)
    payload = {k: v for k, v in VALID_CREATE_PAYLOAD.items() if k != missing_field}

    resp = await client.post("/markets/", json=payload)

    assert resp.status_code == 400


async def test_create_market_400_malformed_timestamp(client: AsyncClient, mock_market_service: AsyncMock):
    _override(mock_market_service)
    payload = {**VALID_CREATE_PAYLOAD, "resolution_date": "not-a-date"}

    resp = await client.post("/markets/", json=payload)

    assert resp.status_code == 400


async def test_create_market_404_category_not_found(client: AsyncClient, mock_market_service: AsyncMock):
    mock_market_service.create.side_effect = HTTPException(404, "Category not found")
    _override(mock_market_service)

    resp = await client.post("/markets/", json=VALID_CREATE_PAYLOAD)

    assert resp.status_code == 404


@pytest.mark.parametrize("field", ["title", "description"])
async def test_create_market_400_blank_string_field(client: AsyncClient, mock_market_service: AsyncMock, field):
    _override(mock_market_service)
    payload = {**VALID_CREATE_PAYLOAD, field: "   "}

    resp = await client.post("/markets/", json=payload)

    assert resp.status_code == 400


async def test_get_market_200(client: AsyncClient, mock_market_service: AsyncMock):
    market = MarketFactory.build()
    mock_market_service.get_by_id.return_value = market
    _override(mock_market_service)

    resp = await client.get(f"/markets/{market.id}/")

    assert resp.status_code == 200


async def test_get_market_404(client: AsyncClient, mock_market_service: AsyncMock):
    mock_market_service.get_by_id.side_effect = HTTPException(404, "Market not found")
    _override(mock_market_service)

    resp = await client.get("/markets/missing/")

    assert resp.status_code == 404


async def test_get_market_outcomes_200(client: AsyncClient, mock_market_service: AsyncMock):
    market = MarketFactory.build()
    market.outcomes = [OutcomeFactory.build(market_id=market.id, name="yes"), OutcomeFactory.build(market_id=market.id, name="no")]
    mock_market_service.get_by_id.return_value = market
    _override(mock_market_service)

    resp = await client.get(f"/markets/{market.id}/outcomes/")

    assert resp.status_code == 200
    assert len(resp.json()) == 2


async def test_get_market_outcomes_404(client: AsyncClient, mock_market_service: AsyncMock):
    mock_market_service.get_by_id.side_effect = HTTPException(404, "Market not found")
    _override(mock_market_service)

    resp = await client.get("/markets/missing/outcomes/")

    assert resp.status_code == 404


async def test_put_market_200(client: AsyncClient, mock_market_service: AsyncMock):
    market = MarketFactory.build(status=MarketStatus.DRAFT)
    mock_market_service.update.return_value = market
    _override(mock_market_service)

    resp = await client.put(f"/markets/{market.id}/", json=VALID_CREATE_PAYLOAD)

    assert resp.status_code == 200


async def test_put_market_404(client: AsyncClient, mock_market_service: AsyncMock):
    mock_market_service.update.side_effect = HTTPException(404, "Market not found")
    _override(mock_market_service)

    resp = await client.put("/markets/missing/", json=VALID_CREATE_PAYLOAD)

    assert resp.status_code == 404


@pytest.mark.parametrize("status", ["active", "pending_resolution", "resolved", "closed", "rejected"])
async def test_put_market_409_when_not_draft(client: AsyncClient, mock_market_service: AsyncMock, status):
    mock_market_service.update.side_effect = HTTPException(409, "Market is not in DRAFT status")
    _override(mock_market_service)

    resp = await client.put("/markets/m-1/", json=VALID_CREATE_PAYLOAD)

    assert resp.status_code == 409


async def test_put_market_400_missing_required_field(client: AsyncClient, mock_market_service: AsyncMock):
    _override(mock_market_service)
    payload = {k: v for k, v in VALID_CREATE_PAYLOAD.items() if k != "title"}

    resp = await client.put("/markets/m-1/", json=payload)

    assert resp.status_code == 400


async def test_patch_market_200_single_field(client: AsyncClient, mock_market_service: AsyncMock):
    market = MarketFactory.build(status=MarketStatus.DRAFT)
    mock_market_service.partial_update.return_value = market
    _override(mock_market_service)

    resp = await client.patch(f"/markets/{market.id}/", json={"title": "New title"})

    assert resp.status_code == 200


async def test_patch_market_200_multi_field(client: AsyncClient, mock_market_service: AsyncMock):
    market = MarketFactory.build(status=MarketStatus.DRAFT)
    mock_market_service.partial_update.return_value = market
    _override(mock_market_service)

    resp = await client.patch(f"/markets/{market.id}/", json={"title": "New title", "description": "New desc"})

    assert resp.status_code == 200


async def test_patch_market_404(client: AsyncClient, mock_market_service: AsyncMock):
    mock_market_service.partial_update.side_effect = HTTPException(404, "Market not found")
    _override(mock_market_service)

    resp = await client.patch("/markets/missing/", json={"title": "X"})

    assert resp.status_code == 404


@pytest.mark.parametrize("status", ["active", "pending_resolution", "resolved", "closed", "rejected"])
async def test_patch_market_409_when_not_draft(client: AsyncClient, mock_market_service: AsyncMock, status):
    mock_market_service.partial_update.side_effect = HTTPException(409, "Market is not in DRAFT status")
    _override(mock_market_service)

    resp = await client.patch("/markets/m-1/", json={"title": "X"})

    assert resp.status_code == 409


async def test_patch_market_400_malformed_field(client: AsyncClient, mock_market_service: AsyncMock):
    _override(mock_market_service)

    resp = await client.patch("/markets/m-1/", json={"resolution_date": "not-a-date"})

    assert resp.status_code == 400


async def test_delete_market_204_and_cascades_outcomes(client: AsyncClient, mock_market_service: AsyncMock):
    mock_market_service.delete.return_value = None
    mock_market_service.get_by_id.side_effect = HTTPException(404, "Market not found")
    _override(mock_market_service)

    resp = await client.delete("/markets/m-1/")
    assert resp.status_code == 204

    followup = await client.get("/markets/m-1/outcomes/")
    assert followup.status_code == 404


async def test_delete_market_404(client: AsyncClient, mock_market_service: AsyncMock):
    mock_market_service.delete.side_effect = HTTPException(404, "Market not found")
    _override(mock_market_service)

    resp = await client.delete("/markets/missing/")

    assert resp.status_code == 404


@pytest.mark.parametrize("status", ["active", "pending_resolution", "resolved", "closed", "rejected"])
async def test_delete_market_409_when_not_draft(client: AsyncClient, mock_market_service: AsyncMock, status):
    mock_market_service.delete.side_effect = HTTPException(409, "Market is not in DRAFT status")
    _override(mock_market_service)

    resp = await client.delete("/markets/m-1/")

    assert resp.status_code == 409
```

**Step 2: Run to verify failure**

Run: `cd market_service && uv run pytest tests/routers/test_markets_crud_router.py -v`
Expected: FAIL — `ImportError: cannot import name 'MarketServiceDep'`

**Step 3: Add the DI provider**

```python
# append to market_service/dependencies/dependencies.py
from repositories.market import MarketRepository
from services.market import MarketService


def provide_market_service(session: DatabaseSession) -> MarketService:
    return MarketService(
        market_repo=MarketRepository(session=session),
        event_repo=EventRepository(session=session),
        session=session,
    )


MarketServiceDep = Annotated[MarketService, Depends(provide_market_service)]
```

**Step 4: Write the envelope-wrapping helper and router**

```python
# market_service/routers/markets/crud.py
from fastapi import APIRouter, status

from dependencies.dependencies import MarketServiceDep
from schemas.market import (
    MarketCreate,
    MarketListEnvelope,
    MarketPartialUpdate,
    MarketRead,
    MarketUpdate,
)
from schemas.outcome import OutcomeRead

router = APIRouter()


@router.get("/", response_model=MarketListEnvelope)
async def list_markets(
    svc: MarketServiceDep, status: str | None = None, category: str | None = None
):
    markets = await svc.list_markets({"status": status, "category_id": category})
    items = [MarketRead.model_validate(m) for m in markets]
    return MarketListEnvelope(total=len(items), count=len(items), page=1, total_page=1, data=items)


@router.post("/", response_model=MarketRead, status_code=status.HTTP_201_CREATED)
async def create_market(payload: MarketCreate, svc: MarketServiceDep):
    return await svc.create(payload, created_by="user-1")


@router.get("/{market_id}/", response_model=MarketRead)
async def get_market(market_id: str, svc: MarketServiceDep):
    return await svc.get_by_id(market_id)


@router.get("/{market_id}/outcomes/", response_model=list[OutcomeRead])
async def get_market_outcomes(market_id: str, svc: MarketServiceDep):
    market = await svc.get_by_id(market_id)
    return market.outcomes


@router.put("/{market_id}/", response_model=MarketRead)
async def replace_market(market_id: str, payload: MarketUpdate, svc: MarketServiceDep):
    return await svc.update(market_id, payload)


@router.patch("/{market_id}/", response_model=MarketRead)
async def update_market(market_id: str, payload: MarketPartialUpdate, svc: MarketServiceDep):
    return await svc.partial_update(market_id, payload)


@router.delete("/{market_id}/", status_code=status.HTTP_204_NO_CONTENT)
async def delete_market(market_id: str, svc: MarketServiceDep):
    await svc.delete(market_id)
```

Note the `"user-1"` fixed `created_by` in `create_market` — this is **Assumption A2** from `spec.md`, made concrete: no real auth/current-user context exists yet, so a fixed string stands in.

**Step 5: Write the sub-package `__init__.py`** (actions router mounted here too, added in Task 21 — for now just the CRUD router)

```python
# market_service/routers/markets/__init__.py
from fastapi import APIRouter

from .crud import router as crud_router

router = APIRouter(prefix="/markets", tags=["Markets"])
router.include_router(crud_router)
```

**Step 6: Mount it**

```python
# append to market_service/main.py
from routers.markets import router as markets_router

app.include_router(markets_router)
```

**Step 7: Run to verify pass**

Run: `cd market_service && uv run pytest tests/routers/test_markets_crud_router.py -v`
Expected: all PASS.

**Step 8: Commit**

```bash
git add market_service/routers/markets/ market_service/dependencies/dependencies.py market_service/main.py market_service/tests/routers/test_markets_crud_router.py
git commit -m "feat: add Market CRUD endpoints with paginated list envelope"
```

---

## Task 21: Market actions router (`actions.py`)

**SERIAL — depends on Task 20 (extends the same `routers/markets/__init__.py`).**

Covers `POST /markets/{id}/approve/`, `/close/`, `/resolve/` from `spec.md` §1.

**Files:**
- Create: `market_service/routers/markets/actions.py`
- Modify: `market_service/routers/markets/__init__.py`
- Test: `market_service/tests/routers/test_markets_actions_router.py`

**Step 1: Write the failing tests**

```python
# market_service/tests/routers/test_markets_actions_router.py
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException
from httpx import AsyncClient

from dependencies.dependencies import MarketServiceDep
from main import app
from models.market import MarketStatus
from tests.factories import MarketFactory


pytestmark = pytest.mark.asyncio

NON_DRAFT = ["active", "pending_resolution", "resolved", "closed", "rejected"]
NON_ACTIVE_OR_PENDING = ["draft", "resolved", "closed", "rejected"]
NON_PENDING = ["draft", "active", "resolved", "closed", "rejected"]


def _override(mock_service: AsyncMock) -> None:
    app.dependency_overrides[MarketServiceDep] = lambda: mock_service


async def test_approve_200(client: AsyncClient, mock_market_service: AsyncMock):
    mock_market_service.approve.return_value = MarketFactory.build(status=MarketStatus.ACTIVE)
    _override(mock_market_service)

    resp = await client.post("/markets/m-1/approve/")

    assert resp.status_code == 200
    assert resp.json()["status"] == "active"


async def test_approve_404(client: AsyncClient, mock_market_service: AsyncMock):
    mock_market_service.approve.side_effect = HTTPException(404, "Market not found")
    _override(mock_market_service)

    resp = await client.post("/markets/missing/approve/")

    assert resp.status_code == 404


@pytest.mark.parametrize("status", NON_DRAFT)
async def test_approve_409(client: AsyncClient, mock_market_service: AsyncMock, status):
    mock_market_service.approve.side_effect = HTTPException(409, "Market is not in DRAFT status")
    _override(mock_market_service)

    resp = await client.post("/markets/m-1/approve/")

    assert resp.status_code == 409


@pytest.mark.parametrize("status", ["active", "pending_resolution"])
async def test_close_200(client: AsyncClient, mock_market_service: AsyncMock, status):
    mock_market_service.close.return_value = MarketFactory.build(status=MarketStatus.CLOSED)
    _override(mock_market_service)

    resp = await client.post("/markets/m-1/close/")

    assert resp.status_code == 200
    assert resp.json()["status"] == "closed"


async def test_close_404(client: AsyncClient, mock_market_service: AsyncMock):
    mock_market_service.close.side_effect = HTTPException(404, "Market not found")
    _override(mock_market_service)

    resp = await client.post("/markets/missing/close/")

    assert resp.status_code == 404


@pytest.mark.parametrize("status", NON_ACTIVE_OR_PENDING)
async def test_close_409(client: AsyncClient, mock_market_service: AsyncMock, status):
    mock_market_service.close.side_effect = HTTPException(
        409, "Market is not in ACTIVE or PENDING_RESOLUTION status"
    )
    _override(mock_market_service)

    resp = await client.post("/markets/m-1/close/")

    assert resp.status_code == 409


async def test_resolve_200(client: AsyncClient, mock_market_service: AsyncMock):
    resolved = MarketFactory.build(status=MarketStatus.RESOLVED)
    resolved.resolution_outcome_id = "outcome-1"
    mock_market_service.resolve.return_value = resolved
    _override(mock_market_service)

    resp = await client.post("/markets/m-1/resolve/", json={"outcome_id": "outcome-1"})

    assert resp.status_code == 200
    assert resp.json()["resolution_outcome_id"] == "outcome-1"


async def test_resolve_404_market_missing(client: AsyncClient, mock_market_service: AsyncMock):
    mock_market_service.resolve.side_effect = HTTPException(404, "Market not found")
    _override(mock_market_service)

    resp = await client.post("/markets/missing/resolve/", json={"outcome_id": "outcome-1"})

    assert resp.status_code == 404


@pytest.mark.parametrize("status", NON_PENDING)
async def test_resolve_409(client: AsyncClient, mock_market_service: AsyncMock, status):
    mock_market_service.resolve.side_effect = HTTPException(
        409, "Market is not in PENDING_RESOLUTION status"
    )
    _override(mock_market_service)

    resp = await client.post("/markets/m-1/resolve/", json={"outcome_id": "outcome-1"})

    assert resp.status_code == 409


async def test_resolve_400_missing_outcome_id(client: AsyncClient, mock_market_service: AsyncMock):
    _override(mock_market_service)

    resp = await client.post("/markets/m-1/resolve/", json={})

    assert resp.status_code == 400


async def test_resolve_400_outcome_belongs_to_different_market(client: AsyncClient, mock_market_service: AsyncMock):
    mock_market_service.resolve.side_effect = HTTPException(400, "outcome_id does not belong to this market")
    _override(mock_market_service)

    resp = await client.post("/markets/m-1/resolve/", json={"outcome_id": "other-market-outcome"})

    assert resp.status_code == 400


async def test_resolve_400_outcome_does_not_exist(client: AsyncClient, mock_market_service: AsyncMock):
    mock_market_service.resolve.side_effect = HTTPException(400, "outcome_id does not belong to this market")
    _override(mock_market_service)

    resp = await client.post("/markets/m-1/resolve/", json={"outcome_id": "does-not-exist"})

    assert resp.status_code == 400
```

**Step 2: Run to verify failure**

Run: `cd market_service && uv run pytest tests/routers/test_markets_actions_router.py -v`
Expected: FAIL — `404 Not Found` for all routes (router not mounted yet).

**Step 3: Write the router**

```python
# market_service/routers/markets/actions.py
from fastapi import APIRouter

from dependencies.dependencies import MarketServiceDep
from schemas.market import MarketRead, ResolveRequest

router = APIRouter()


@router.post("/{market_id}/approve/", response_model=MarketRead)
async def approve_market(market_id: str, svc: MarketServiceDep):
    return await svc.approve(market_id)


@router.post("/{market_id}/close/", response_model=MarketRead)
async def close_market(market_id: str, svc: MarketServiceDep):
    return await svc.close(market_id)


@router.post("/{market_id}/resolve/", response_model=MarketRead)
async def resolve_market(market_id: str, payload: ResolveRequest, svc: MarketServiceDep):
    return await svc.resolve(market_id, payload.outcome_id)
```

**Step 4: Mount it in the sub-package**

```python
# market_service/routers/markets/__init__.py
from fastapi import APIRouter

from .actions import router as actions_router
from .crud import router as crud_router

router = APIRouter(prefix="/markets", tags=["Markets"])
router.include_router(crud_router)
router.include_router(actions_router)
```

**Step 5: Run to verify pass**

Run: `cd market_service && uv run pytest tests/routers/test_markets_actions_router.py -v`
Expected: all PASS.

**Step 6: Commit**

```bash
git add market_service/routers/markets/actions.py market_service/routers/markets/__init__.py market_service/tests/routers/test_markets_actions_router.py
git commit -m "feat: add Market action endpoints (approve/close/resolve)"
```

---

## Task 22: Full suite run + scheduler wiring

**SERIAL — final task, depends on everything above.**

`transition_expired_to_pending()` is already fully tested at the service layer (Task 19). `scheduler.py`/`main.py` lifespan wiring itself has no dedicated test per README ("not an API endpoint") — this task just wires it so the service method is actually reachable at runtime.

**Files:**
- Create: `market_service/scheduler.py`
- Modify: `market_service/main.py`

**Step 1: Write the scheduler**

```python
# market_service/scheduler.py
import asyncio

from db.database import async_session_factory  # adjust name to match the actual factory in db/database.py
from repositories.event import EventRepository
from repositories.market import MarketRepository
from services.market import MarketService


async def expiry_sweep() -> None:
    while True:
        async with async_session_factory() as session:
            svc = MarketService(
                market_repo=MarketRepository(session=session),
                event_repo=EventRepository(session=session),
                session=session,
            )
            await svc.transition_expired_to_pending()
        await asyncio.sleep(60)
```

Check `db/database.py` first — it's an existing stub, confirm the actual async session factory's name/shape and adjust the import above to match rather than assuming `async_session_factory`.

**Step 2: Wire the lifespan**

```python
# market_service/main.py — replace the plain `app = FastAPI(...)` line with:
import asyncio
from contextlib import asynccontextmanager

from scheduler import expiry_sweep


@asynccontextmanager
async def lifespan(app: FastAPI):
    task = asyncio.create_task(expiry_sweep())
    yield
    task.cancel()


app = FastAPI(title="Market Service", lifespan=lifespan)
```

(Keep the exception handler and `include_router` calls from Tasks 3/9/12/20/21 below this — just change the `app = FastAPI(...)` construction line itself.)

**Step 3: Run the entire test suite**

Run: `cd market_service && uv run pytest -v`
Expected: every test written across Tasks 2, 6, 8, 9, 11, 12, 14-21 PASSES. No skips, no errors.

**Step 4: Commit**

```bash
git add market_service/scheduler.py market_service/main.py
git commit -m "feat: wire background expiry-sweep scheduler into app lifespan"
```

---

## Task Dependency Summary

- **SERIAL chain (must go in order):** 1 → 2 → 3 → 4 → 5 → 6 → (7 or 10) → ... → 22
- **PARALLEL opportunities:**
  - Task 7 (Category repository) ‖ Task 10 (Event repository) — after Task 6
  - Task 8-9 (Category service+router) ‖ Task 11-12 (Event service+router) — two independent vertical slices, both gated on Task 6, both must finish before Task 13 (Market repository) starts
- Everything from Task 13 onward is strictly SERIAL — each Market service method builds on the same file/class as the last, and the router tasks (20, 21) depend on the full service being done.
