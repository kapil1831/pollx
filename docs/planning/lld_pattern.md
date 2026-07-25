# FastAPI Service — LLD Pattern

Reusable low-level design pattern extracted from `market_service`. Apply this when building any
other service in this workspace (`auth_service`, `user_service`, `order_service`,
`portfolio_service`). Business logic below is illustrative (`Item`/`Widget`) — swap in the real
domain, keep the structure.

## 1. Layers

```
router → service → repository → ORM model → DB
```

| Layer | Responsibility |
|---|---|
| `routers/` | HTTP wiring only — parse request, call one service method, return it. No business logic, no repo/session knowledge. |
| `services/` | All business logic and transaction boundaries. Zero raw SQL — goes through repositories only. |
| `repositories/` | Thin SQLAlchemy query layer. Inherits full CRUD; add only domain-specific queries. |
| `models/` | SQLAlchemy ORM classes only. |
| `schemas/` | Pydantic v2 request/response shapes, kept separate from ORM models. |
| `dependencies/` | Wires sessions → repos → services for FastAPI `Depends`. |

## 2. Libraries

| Library | Role |
|---|---|
| FastAPI | HTTP layer, DI (`Depends`), validation errors |
| SQLAlchemy 2.0 (async) | ORM, `AsyncSession`, `mapped_column` typed models |
| `advanced-alchemy` | `SQLAlchemyAsyncRepository[T]` (repo base) and `SQLAlchemyAsyncRepositoryService[T]` (service base) |
| `asyncpg` / `aiosqlite` | Postgres driver (real) / SQLite driver (in-memory tests) |
| `pytest` + `pytest-asyncio` | Test runner (`asyncio_mode = "auto"` in `pyproject.toml`) |
| `httpx.AsyncClient` + `ASGITransport` | Endpoint tests against the real app, no network |
| `factory_boy` | Test data builders (`SQLAlchemyModelFactory`) |
| `redis.asyncio` | Best-effort event publish (only if the service emits events) |

## 3. Model layer

One abstract base, inherited by every table:

```python
class BaseModel(Base):
    __abstract__ = True
    id: Mapped[str] = mapped_column(String, primary_key=True, default=lambda: str(uuid4()))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, onupdate=_now)
```

- Enums as string columns (`Mapped[MyEnum] = mapped_column(String, ...)`), not native DB enums — keeps migrations simple.
- Cascade child rows via the relationship, not app code: `relationship(cascade="all, delete-orphan")`.
- If two tables reference each other's PK (a circular FK), break the cycle with `ForeignKey(..., use_alter=True)` on one side.

## 4. Repository layer

```python
class ItemRepository(SQLAlchemyAsyncRepository[Item]):
    model_type = Item
    # get(), list(), add(), update(), delete(), upsert() — inherited, free

    async def find_by_owner(self, owner_id: str) -> list[Item]:   # only add what advanced-alchemy can't do
        ...
```

No business logic here. If a table needs zero custom queries, the repository class body is just `model_type = X`.

## 5. Service layer — two shapes

**Shape A — hand-rolled class.** Use when a method writes to more than one repo atomically, or
enforces a state machine.

```python
class ItemService:
    def __init__(self, item_repo: ItemRepository, event_repo: EventRepository, session: AsyncSession):
        self.item_repo = item_repo
        self.event_repo = event_repo
        self.session = session   # used only for session.begin()

    async def approve(self, item_id: str) -> Item:
        item = await self.item_repo.get(item_id)
        _assert_transition(item, ItemStatus.APPROVED)
        async with self.session.begin():
            item.status = ItemStatus.APPROVED
            await self.item_repo.update(item, auto_commit=False)
            await self.event_repo.add(Event(item_id=item_id, kind="ITEM_APPROVED"), auto_commit=False)
        return item
```

**Shape B — `SQLAlchemyAsyncRepositoryService` subclass.** Use for plain single-model CRUD plus a
few business rules (uniqueness checks, reference-conflict checks) — no cross-repo writes.

```python
class CategoryService(SQLAlchemyAsyncRepositoryService[Category]):
    repository_type = CategoryRepository
    # list(), get(), create(), update(), delete() inherited via self.repository

    async def delete(self, category_id: str) -> None:
        category = await self.get(category_id)
        if await self.repository.count_markets_referencing(category_id) > 0:
            raise HTTPException(409, "still referenced")
        await self.repository.delete(category_id)
```

**Decision rule:** state machine or multi-repo atomic write → Shape A. Single model, CRUD +
a couple of guard checks → Shape B.

State machines live as a module-level table next to the service, not inline conditionals:

```python
VALID_TRANSITIONS: dict[Status, set[Status]] = {Status.DRAFT: {Status.ACTIVE, Status.REJECTED}, ...}

def _assert_transition(entity, target: Status) -> None:
    if target not in VALID_TRANSITIONS[entity.status]:
        raise HTTPException(409, f"Cannot transition {entity.status} -> {target}")
```

## 6. Dependency injection

```python
DatabaseSession = Annotated[AsyncSession, Depends(get_session)]

# Shape A: plain constructor, sync provider
def provide_item_service(session: DatabaseSession) -> ItemService:
    return ItemService(item_repo=ItemRepository(session=session), event_repo=EventRepository(session=session), session=session)

# Shape B: async-generator provider using .new()
async def provide_category_service(session: DatabaseSession) -> AsyncGenerator[CategoryService, None]:
    async with CategoryService.new(session=session) as service:
        yield service

ItemServiceDep     = Annotated[ItemService, Depends(provide_item_service)]
CategoryServiceDep = Annotated[CategoryService, Depends(provide_category_service)]
```

Services never construct their own repos/session — DI does it, and every repo in one request shares one session so `session.begin()` covers all of them.

## 7. Router pattern

Two-line handlers, no logic:

```python
@router.get("/{item_id}/", response_model=ItemRead)
async def get_item(item_id: str, svc: ItemServiceDep):
    return await svc.get_by_id(item_id)
```

If an entity has both CRUD and custom actions, split into a sub-package:

```python
routers/items/
├── __init__.py   # router = APIRouter(prefix="/items"); include_router(crud) + include_router(actions)
├── crud.py        # GET/POST/PUT/PATCH/DELETE
└── actions.py     # POST /{id}/approve/, etc.
```

## 8. Transaction pattern

- Multi-repo atomic write → `async with self.session.begin(): ...` with `auto_commit=False` on every call inside the block. Auto-commits on clean exit, auto-rolls-back on exception.
- Single-repo write with no atomicity need → default `auto_commit=True`, no `session.begin()`.
- Best-effort side effects (e.g. publishing to Redis) happen **after** the `session.begin()` block exits, and must swallow their own failures — they never roll back a DB write that already committed.

## 9. Testing pattern

| Layer | What's real | What's mocked |
|---|---|---|
| Router | The real FastAPI `app`, real HTTP round-trip via `httpx.AsyncClient(transport=ASGITransport(app=app))` | The service, via `app.dependency_overrides` |
| Service | The real service class | The repositories (`AsyncMock`), and `session` for atomicity tests |
| Model | A real in-memory SQLite `AsyncSession` (only for DB-level constraints — uniqueness, cascade) | Nothing — this is the one place with a real DB |

Test data always comes from a `factory_boy` `SQLAlchemyModelFactory`, built with `.build(...)`, never hand-rolled dicts.

## 10. Gotchas

1. **FastAPI: empty prefix + empty path.** A router with `APIRouter()` (no prefix) cannot register a route at `""` when it's later mounted under a parent prefix — use `@router.get("/", ...)`, not `@router.get("", ...)`.
2. **`dependency_overrides` keys by function, not the `Annotated` alias.** `app.dependency_overrides[ItemServiceDep] = ...` silently does nothing. Override the underlying provider function: `app.dependency_overrides[provide_item_service] = lambda: mock_service`.
3. **`RequestValidationError.errors()` isn't always JSON-serializable.** A `field_validator` that raises `ValueError` gets its raw exception embedded in Pydantic's error `ctx`. Wrap with `fastapi.encoders.jsonable_encoder(exc.errors())` in any custom exception handler.
4. **`factory_boy` + `AsyncSession` don't mix via `.create()`.** `.create()` calls a synchronous `session.commit()`, which is wrong against an `AsyncSession`. Use `.build()` only, and persist explicitly with `session.add(obj)` + `await session.flush()` when a test needs a real row.
5. **`.build()` skips DB-generated defaults.** Columns like `id`/`created_at` only get their default on INSERT. A `.build()`'d (never-persisted) instance has `id=None` — if it's serialized directly through a response schema (e.g. a mocked service's return value in a router test), give the factory an explicit `factory.LazyFunction` default for every such column.
6. **Mocking `session.begin()` for atomicity tests.** A bare `AsyncMock()` makes `.begin` itself async-callable, breaking `async with self.session.begin():`. Pin it explicitly:
   ```python
   session = AsyncMock()
   session.begin = MagicMock()
   session.begin.return_value.__aenter__ = AsyncMock(return_value=None)
   session.begin.return_value.__aexit__ = AsyncMock(return_value=False)
   ```
7. **Circular FKs at table-creation time.** If two models reference each other's PK, add `use_alter=True` to one `ForeignKey` so SQLAlchemy can defer that constraint.
