# Market Service — Dependency Manifest

Checklist of everything the unit test suite (per `spec.md`) needs to import/reference before the
tests themselves can be written. This is a **scaffolding contract, not implementation** — no
business logic lives here. Models/schemas are fully defined (they're plain data shape, nothing to
stub). Repository/service methods that involve actual business logic are listed as **signature-only
stubs** (`raise NotImplementedError`) — the corresponding unit test is what drives the real body in,
per normal TDD red→green, once this scaffolding exists. Routers have no business logic per
`design.md`, so they're listed as "thin, written in full" rather than stubbed.

---

## 1. Package dependencies (`pyproject.toml`)

| Package | Why |
|---|---|
| `advanced-alchemy` | `SQLAlchemyAsyncRepository` / `SQLAlchemyAsyncRepositoryService` base classes (assumed by `design.md`, currently missing from `pyproject.toml`) |
| `factory-boy` | test data factories |
| `aiosqlite` | async SQLite driver for the in-memory `db_session` test fixture |
| `redis` | async Redis client used by `EventService.publish` (only if not already present — check first) |

Existing (already in `pyproject.toml`): `fastapi`, `uvicorn`, `pydantic`, `pydantic-settings`,
`sqlalchemy[asyncio]`, `asyncpg`, `alembic`, `httpx`, `pytest`, `pytest-asyncio`.

---

## 2. Models — `models/market.py` (fully defined, no stubbing needed)

**Enums**
- `MarketStatus`: `draft`, `active`, `pending_resolution`, `resolved`, `closed`, `rejected`
- `EventKind`: `MARKET_CREATED`, `MARKET_UPDATED`, `MARKET_PENDING_RESOLUTION`, `MARKET_CLOSED`, `MARKET_RESOLVED`

**`MarketCategory(BaseModel)`**
- `name: str` — unique **case-insensitively** (`Index(func.lower(name), unique=True)`)

**`Market(BaseModel)`**
- `title: str`, `description: str`
- `category_id: str` (FK → `market_category.id`)
- `status: MarketStatus` (default `DRAFT`)
- `expiration_date: datetime | None`
- `resolution_date: datetime` (not null)
- `resolution_outcome_id: str | None` (FK → `outcome.id`)
- `created_by: str`
- relationships: `category`, `outcomes` (`cascade="all, delete-orphan"`), `events` (`cascade="all, delete-orphan"`)

**`Outcome(BaseModel)`**
- `market_id: str` (FK → `market.id`), `name: str`

**`MarketEvent(BaseModel)`**
- `kind: EventKind`, `market_id: str` (FK → `market.id`), `meta_data: dict` (JSON)

> **Assumption carried from `plan.md`:** the PK column is the generic `BaseModel.id` on every
> table (per `design.md`) — README's `market_id` naming only shows up at the schema layer (see §3).

---

## 3. Schemas (fully defined, no stubbing needed)

| File | Classes |
|---|---|
| `schemas/category.py` | `CategoryCreate`, `CategoryUpdate`, `CategoryPartialUpdate`, `CategoryRead` — `name` validated non-blank |
| `schemas/outcome.py` | `OutcomeRead` |
| `schemas/event.py` | `EventRead` |
| `schemas/market.py` | `MarketCreate`, `MarketUpdate`, `MarketPartialUpdate`, `ResolveRequest`, `MarketRead` (exposes PK as `market_id` via `Field(validation_alias="id", serialization_alias="market_id")`), `MarketListEnvelope` (`total`, `count`, `page`, `total_page`, `data: list[MarketRead]`) |

`title`/`description` (Market) and `name` (Category) get a `field_validator` rejecting blank/whitespace-only strings.

---

## 4. Repositories

| File / Class | Inherited (free) | Custom methods — **stub, `raise NotImplementedError`** |
|---|---|---|
| `repositories/category.py` — `CategoryRepository(SQLAlchemyAsyncRepository[MarketCategory])` | `get/list/add/update/delete` | `count_markets_referencing(category_id: str) -> int` |
| `repositories/event.py` — `EventRepository(SQLAlchemyAsyncRepository[MarketEvent])` | `get/list/add/delete` | `find(market_id: str \| None = None, kind: str \| None = None) -> list[MarketEvent]` |
| `repositories/market.py` — `MarketRepository(SQLAlchemyAsyncRepository[Market])` | `get/add/update/delete` | `list_markets(filters: dict) -> list[Market]`, `find_active_expired(before: datetime) -> list[Market]` |

---

## 5. Services — **stub, `raise NotImplementedError`** on every method body

**`services/category.py` — `CategoryService(category_repo)`**
- `list()`, `get(category_id)`, `create(payload)`, `update(category_id, payload)`, `partial_update(category_id, payload)`, `delete(category_id)`

**`services/event.py` — `EventService(event_repo)`**
- `list(market_id=None, kind=None)`, `get(event_id)`, `delete(event_id)`
- `publish(market_id, kind, meta)` — `@staticmethod`, best-effort Redis publish
- module-level `get_redis_client()` seam for mocking

**`services/market.py`**
- Module-level `VALID_TRANSITIONS: dict[MarketStatus, set[MarketStatus]]` — **fully defined, not stubbed** (it's pure data, the state table itself)
- Module-level `_assert_transition(market, target)` — **fully defined, not stubbed** (trivial lookup against the table above; this is the one piece of "logic" simple enough to not need a red phase)
- `MarketService(market_repo, event_repo, session)`:
  - `list_markets(filters)`, `get_by_id(id)`
  - `create(payload, created_by)`
  - `update(id, payload)`, `partial_update(id, payload)`, `delete(id)`
  - `approve(id)`, `close(id)`, `resolve(id, outcome_id)`
  - `transition_expired_to_pending()`
  - (`reject(id)` intentionally **not** stubbed — out of scope this round, see `spec.md`)

---

## 6. Routers — thin, written in full (no business logic to stub per `design.md`)

| File | Routes |
|---|---|
| `routers/categories.py` | `GET /`, `GET /{id}/`, `POST /`, `PUT /{id}/`, `PATCH /{id}/`, `DELETE /{id}/` |
| `routers/events.py` | `GET /`, `GET /{id}/`, `DELETE /{id}/` |
| `routers/markets/crud.py` | `GET ""`, `POST ""`, `GET /{id}/`, `GET /{id}/outcomes/`, `PUT /{id}/`, `PATCH /{id}/`, `DELETE /{id}/` |
| `routers/markets/actions.py` | `POST /{id}/approve/`, `POST /{id}/close/`, `POST /{id}/resolve/` |
| `routers/markets/__init__.py` | mounts `crud.py` + `actions.py` under `/markets` |

---

## 7. Dependency injection — `dependencies/dependencies.py`

- `DatabaseSession = Annotated[AsyncSession, Depends(<actual session provider from db/database.py>)]` — **check `db/database.py`'s real provider name before wiring this**, it's an existing stub
- `provide_category_service` / `CategoryServiceDep`
- `provide_event_service` / `EventServiceDep`
- `provide_market_service` / `MarketServiceDep`

---

## 8. App wiring — `main.py`

- `app = FastAPI(title="Market Service")`
- Custom `RequestValidationError` → **HTTP 400** exception handler (Assumption A6 — FastAPI defaults to 422; `spec.md` explicitly wants 400 for payload validation errors)
- `app.include_router(...)` for categories, events, markets
- `lifespan` wiring for the background expiry-sweep scheduler (`scheduler.py` — can itself be a stub/no-op initially; not directly unit-tested per README, "not an API endpoint")

---

## 9. Test infrastructure (`tests/`)

- `tests/factories.py` — `factory_boy` factories: `MarketCategoryFactory`, `MarketFactory`, `OutcomeFactory`, `MarketEventFactory` (all `.build()`-safe, no session interaction)
- `tests/conftest.py`:
  - `db_session` — function-scoped in-memory SQLite `AsyncSession`, real transaction semantics
  - `market_category_factory` / `market_factory` / `outcome_factory` / `market_event_factory` — session-bound factory fixtures (see async caveat below)
  - `client` — `httpx.AsyncClient` over the real `app` via `ASGITransport`
  - `mock_market_repo` / `mock_event_repo` / `mock_category_repo` — bare `AsyncMock()`
  - `mock_market_service` / `mock_category_service` / `mock_event_service` — bare `AsyncMock()`
  - autouse fixture clearing `app.dependency_overrides` after each test

> **Async caveat:** `factory_boy`'s `.create()` does a synchronous `session.commit()`, incompatible
> with our `AsyncSession`. Every test in this suite uses `.build()` (session-agnostic) and, where a
> row must actually be persisted, does the persistence explicitly (`db_session.add(...)` +
> `await db_session.flush()`) rather than calling `.create()`.

---

## Open items / assumptions carried over from `spec.md` and `plan.md`

- **A6** (new): 400 vs FastAPI's default 422 for validation errors — resolved via custom exception handler.
- PK naming: DB column `id` everywhere, aliased to `market_id` only in `MarketRead`.
- Categories/Events list endpoints stay flat arrays; only `GET /markets/` gets the `{total, count, page, total_page, data}` envelope.
- **A4**: category delete-conflict check counts a market in *any* status as "referenced."
- **A5**: `expiration_date` defaults to `created_at + 30 days` when omitted at creation.

---

## Next step

Once this scaffolding exists (models/schemas fully implemented; repositories/services stubbed with
`NotImplementedError`; routers/DI/app wiring fully implemented; test infra in place), the actual
unit test files get written against these interfaces per `spec.md`'s Test Plan — each stubbed
method's tests will fail with `NotImplementedError` (red), and implementing the real body per
`agent.spec.md`'s Approach section turns them green, one method at a time.
