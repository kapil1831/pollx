# Internal Design

## Call chain

```
router → service → repository → ORM → DB
```

## Layer responsibilities

**Router** (`routers/`)
- HTTP wiring only: parse request, inject service dependency, return response
- Declares `response_model`; no business logic, no repo knowledge, no session knowledge

**Service** (`services/`)
- Pure business logic and state machine enforcement
- Receives injected repos + `AsyncSession` (session used only for `session.begin()`)
- Owns transaction boundaries via `async with self.session.begin()`
- Zero raw SQL — all DB access goes through repositories

**Repository** (`repositories/`)
- Extends `SQLAlchemyAsyncRepository[T]` from advanced-alchemy
- Gets `get()`, `list()`, `add()`, `update()`, `delete()`, `upsert()` for free
- Only adds domain-specific query methods that advanced-alchemy cannot cover
- No business logic, some transaction commits controlled with auto_commit=False parameter

**Models** (`models/`)
- SQLAlchemy ORM definitions only
- All domain models inherit from `BaseModel` which provides `id`, `created_at`, `updated_at`
- `BaseModel` is `__abstract__` — no table is created for it

**Schemas** (`schemas/`)
- Pydantic v2 request/response shapes, separate from ORM models

---

## Folder structure

```
market_service/
├── main.py
├── pyproject.toml
├── config/
│   └── settings.py
├── db/
│   └── database.py          # async engine + AsyncSession factory
├── models/
│   ├── base.py              # Base (DeclarativeBase) + BaseModel (id, created_at, updated_at)
│   └── market.py            # Market, Outcome, MarketCategory, MarketEvent + Enums
├── schemas/
│   ├── market.py
│   ├── outcome.py
│   ├── category.py
│   └── event.py
├── repositories/
│   ├── market.py            # MarketRepository
│   ├── category.py          # CategoryRepository
│   └── event.py             # EventRepository
├── services/
│   ├── market.py            # MarketService — lifecycle + state machine
│   ├── category.py          # CategoryService
│   └── event.py             # EventService — Redis publish only
├── routers/
│   ├── markets/
│   │   ├── __init__.py      # combines sub-routers, mounts at /markets
│   │   ├── crud.py          # GET / POST / PUT / PATCH / DELETE
│   │   └── actions.py       # approve / reject / close / resolve
│   ├── categories.py
│   └── events.py
├── scheduler.py             # background task: ACTIVE → PENDING_RESOLUTION sweep
├── dependencies/
│   └── dependencies.py      # DatabaseSession, MarketServiceDep, etc.
└── tests/
    ├── conftest.py
    └── fixtures/
        └── conftest.py
```

---

## Repositories

Extend `SQLAlchemyAsyncRepository[T]` from advanced-alchemy. Basic CRUD is inherited — only
domain-specific queries are added.

```python
from advanced_alchemy.repository import SQLAlchemyAsyncRepository

class MarketRepository(SQLAlchemyAsyncRepository[Market]):
    model_type = Market

    # get(), list(), add(), update(), delete() — inherited from advanced-alchemy

    async def list_markets(self, filters: dict) -> list[Market]:
        # filter by status, category_id
        ...

    async def find_active_expired(self, before: datetime) -> list[Market]:
        # used by the background scheduler
        ...


class CategoryRepository(SQLAlchemyAsyncRepository[MarketCategory]):
    model_type = MarketCategory
    # inherited CRUD is sufficient — no custom methods needed


class EventRepository(SQLAlchemyAsyncRepository[MarketEvent]):
    model_type = MarketEvent

    async def find_by_market_id(self, market_id: str) -> list[MarketEvent]:
        ...

    # add(), get(), delete() — inherited; no custom write methods
    # service constructs MarketEvent and calls add(event, auto_commit=False) directly
```

---

## Services

### `MarketService` — hand-rolled

Repos and session injected via DI. Owns transaction boundaries via `session.begin()`.

```python
class MarketService:
    def __init__(
        self,
        market_repo: MarketRepository,
        event_repo: EventRepository,
        session: AsyncSession,         # only used for session.begin()
    ): ...

    async def list_markets(self, filters): ...
    async def get_by_id(self, id): ...
    async def create(self, payload, created_by): ...       # seeds Yes/No outcomes
    async def update(self, id, payload): ...               # asserts DRAFT
    async def partial_update(self, id, payload): ...       # asserts DRAFT
    async def delete(self, id): ...                        # asserts DRAFT
    async def approve(self, id): ...                       # _assert_transition → ACTIVE
    async def reject(self, id): ...                        # _assert_transition → REJECTED
    async def close(self, id): ...                         # _assert_transition → CLOSED
    async def resolve(self, id, outcome_id): ...           # validates outcome, → RESOLVED
    async def transition_expired_to_pending(self): ...     # called by scheduler
```

### `CategoryService` and `EventService` — `SQLAlchemyAsyncRepositoryService`

Pure single-model CRUD — no cross-repo writes, no state machine. `repository_type` points to
the external repo class defined in `repositories/` — the nested class convention from the docs
is not used here.

```python
# repositories/category.py
class CategoryRepository(SQLAlchemyAsyncRepository[MarketCategory]):
    model_type = MarketCategory
    # inherited CRUD is sufficient — no custom methods needed

# services/category.py
from repositories.category import CategoryRepository

class CategoryService(SQLAlchemyAsyncRepositoryService[MarketCategory]):
    repository_type = CategoryRepository
    # list(), get(), create(), update(), delete() — all inherited
    # add custom business methods (e.g. 409 check on delete) here if needed
```

```python
# repositories/event.py
class EventRepository(SQLAlchemyAsyncRepository[MarketEvent]):
    model_type = MarketEvent

    async def find_by_market_id(self, market_id: str) -> list[MarketEvent]: ...
    # add(), get(), delete() — inherited

# services/event.py
from repositories.event import EventRepository

class EventService(SQLAlchemyAsyncRepositoryService[MarketEvent]):
    repository_type = EventRepository
    # list(), get(), delete() — inherited

    @staticmethod
    async def publish(market_id: str, kind: EventKind, meta: dict) -> None:
        ...  # Redis Streams only — best-effort, no session
```

---

## Transaction pattern

`async with self.session.begin()` is the single commit point for any operation that writes to
multiple repos. It auto-commits on clean exit and auto-rolls back on any exception.

`auto_commit=False` is passed **per-call** only for operations inside a `session.begin()` block —
not at repo construction time.

```python
# services/market.py
async def approve(self, market_id: str) -> Market:
    async with self.session.begin():             # BEGIN
        market = await self.market_repo.get(market_id)
        _assert_transition(market, MarketStatus.ACTIVE)
        market.status = MarketStatus.ACTIVE
        await self.market_repo.update(market, auto_commit=False)   # flushed, not committed
        await self.event_repo.add(                                 # service builds the object
            MarketEvent(market_id=market_id, kind=EventKind.MARKET_UPDATED, meta={"status": "active"}),
            auto_commit=False,
        )
                                                 # COMMIT — both writes land atomically
    return market                                # reached only if commit succeeded
```

Single-op methods (no cross-repo atomicity needed) use the default `auto_commit=True` — no
`session.begin()` required:

```python
# services/category.py
async def create(self, payload: CategoryCreate) -> MarketCategory:
    return await self.category_repo.add(MarketCategory(...))  # auto_commit=True → commits
```

---

## State machine

Defined once in `services/market.py` as a module-level dict. Every action method calls
`_assert_transition` before touching the DB.

```python
VALID_TRANSITIONS: dict[MarketStatus, set[MarketStatus]] = {
    MarketStatus.DRAFT:              {MarketStatus.ACTIVE, MarketStatus.REJECTED},
    MarketStatus.ACTIVE:             {MarketStatus.PENDING_RESOLUTION, MarketStatus.CLOSED},
    MarketStatus.PENDING_RESOLUTION: {MarketStatus.RESOLVED, MarketStatus.CLOSED},
    MarketStatus.RESOLVED:           set(),
    MarketStatus.CLOSED:             set(),
    MarketStatus.REJECTED:           set(),
}

def _assert_transition(market: Market, target: MarketStatus) -> None:
    if target not in VALID_TRANSITIONS[market.status]:
        raise HTTPException(409, f"Cannot transition {market.status} → {target}")
```

---

## Dependency injection

The DI layer constructs repos and services — services never build their own dependencies.
All repos receive the same session so `session.begin()` covers all of them.

```python
# dependencies/dependencies.py
from advanced_alchemy.extensions.fastapi import provide_session
from sqlalchemy.ext.asyncio import AsyncSession
from typing import Annotated
from fastapi import Depends

DatabaseSession = Annotated[AsyncSession, Depends(provide_session)]

def provide_market_service(session: DatabaseSession) -> MarketService:
    return MarketService(
        market_repo=MarketRepository(session=session),
        event_repo=EventRepository(session=session),
        session=session,
    )

async def provide_category_service(session: DatabaseSession) -> AsyncGenerator[CategoryService, None]:
    async with CategoryService.new(session=session) as svc:
        yield svc

async def provide_event_service(session: DatabaseSession) -> AsyncGenerator[EventService, None]:
    async with EventService.new(session=session) as svc:
        yield svc

MarketServiceDep   = Annotated[MarketService,   Depends(provide_market_service)]
CategoryServiceDep = Annotated[CategoryService, Depends(provide_category_service)]
EventServiceDep    = Annotated[EventService,    Depends(provide_event_service)]
```

---

## Router pattern

Routers are 2-liners: inject the service dep, call the method, return the result.

```python
# routers/markets/actions.py
@router.post("/{id}/approve", response_model=MarketRead)
async def approve(id: str, svc: MarketServiceDep):
    return await svc.approve(id)

# routers/markets/crud.py
@router.get("", response_model=list[MarketRead])
async def list_markets(svc: MarketServiceDep, status: str | None = None, category_id: str | None = None):
    return await svc.list_markets({"status": status, "category_id": category_id})
```

---

## Router sub-package pattern

Markets has both CRUD and action endpoints so it gets its own sub-package.

```python
# routers/markets/__init__.py
from fastapi import APIRouter
from .crud import router as crud_router
from .actions import router as actions_router

router = APIRouter(prefix="/markets", tags=["Markets"])
router.include_router(crud_router)
router.include_router(actions_router)
```

---

## Background scheduler

Runs as an `asyncio` task at startup. Uses the same service + `session.begin()` pattern.

```python
# scheduler.py
async def expiry_sweep(session_factory) -> None:
    while True:
        async with session_factory() as session:
            svc = MarketService(
                market_repo=MarketRepository(session=session),
                event_repo=EventRepository(session=session),
                session=session,
            )
            await svc.transition_expired_to_pending()
        await asyncio.sleep(60)

# main.py
@asynccontextmanager
async def lifespan(app: FastAPI):
    task = asyncio.create_task(expiry_sweep(async_session_factory))
    yield
    task.cancel()
```

---

## Event emission

The service constructs a `MarketEvent` directly and calls `event_repo.add(event, auto_commit=False)` —
no business-semantic wrapper method lives in the repository (see "Repositories" above).
The service's `session.begin()` block commits both the status change and the event row atomically.
Redis publish (`EventService.publish`) is called **after** the `session.begin()` block exits — it is
best-effort and never causes a DB rollback.

```python
async def approve(self, market_id: str) -> Market:
    async with self.session.begin():
        ...
        await self.event_repo.add(
            MarketEvent(market_id=market_id, kind=EventKind.MARKET_UPDATED, meta={"status": "active"}),
            auto_commit=False,
        )
    # DB commit happened — now publish to Redis (best-effort)
    await EventService.publish(market_id, EventKind.MARKET_UPDATED, {"status": "active"})
    return market
```
