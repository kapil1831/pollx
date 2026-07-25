# Market Service — TDD Test Plan — Agent Specification

## Requirements

- Implement `market_service` (models → schemas → repositories → services → routers) test-first,
  against the test enumeration in `spec.md` (same directory), section "Test Plan".
- Layering must match `design.md`: `router → service → repository → ORM → DB`. Routers have zero
  business logic. Services own the state machine and transaction boundaries
  (`async with self.session.begin()`). Repositories extend
  `SQLAlchemyAsyncRepository[T]` from `advanced-alchemy`.
- Auth/role enforcement is explicitly **out of scope** for this pass — do not add 401/403 checks or
  tests. Use a fixed/mocked current-user context everywhere `created_by` is needed.

## Constraints

- Python >=3.12, FastAPI, SQLAlchemy 2.0 async, `advanced-alchemy`, pytest + pytest-asyncio (already
  in `pyproject.toml`).
- No real Postgres in unit tests — see mocking strategy below.
- `README.md` is authoritative for business rules; `design.md` is authoritative for internal
  architecture. All README/design.md contradictions found during brainstorming have been resolved and
  woven into `spec.md`'s Test Plan directly — only three items remain genuinely open (see `spec.md`'s
  "Open Items remaining" section: the categories/events pagination-envelope-consistency question, and
  two flagged assumptions, A4 and A5, that the user asked the agent to decide pragmatically). Do not
  silently resolve anything else that looks ambiguous — surface it the same way instead.
- `POST /markets/{id}/reject/` and `MarketService.reject()` are **not implemented this round** — README
  marks the `DRAFT → REJECTED` flow "not planned in current version." Do not build this endpoint or
  service method, and do not write tests for it (the `rejected` status value itself is still used as a
  fixture in other tests' 409-matrix parametrization, constructed directly, not via a `reject()` call).
- All primary keys (`Market.market_id`, `Outcome.id`, `MarketCategory.id`, `MarketEvent.id`) are
  **DB-generated**, not app-level UUIDs — implementation should rely on the DB/ORM default and must not
  pre-compute IDs in application code; tests can only assert "a non-null ID is present," never an exact
  value.

## Approach

**Endpoint-layer tests**: build the FastAPI app under test with `TestClient` (or
`httpx.AsyncClient` + `ASGITransport`), and override the relevant `*ServiceDep`
(`MarketServiceDep`, `CategoryServiceDep`, `EventServiceDep`) via
`app.dependency_overrides[...] = lambda: mock_service` where `mock_service` is an
`AsyncMock(spec=MarketService)` (etc). Assert only: HTTP status code, request-validation errors
(422/400 from Pydantic schemas), response JSON shape, and that the mock was called with expected
arguments. Do not re-verify business/state-machine logic at this layer — that's covered below.

**Service-layer tests**: instantiate the real service class directly (no FastAPI, no HTTP) with
`AsyncMock(spec=MarketRepository)` / `AsyncMock(spec=EventRepository)` / `AsyncMock(spec=CategoryRepository)`
injected. For `session.begin()`, use a small async context-manager stub/fake — either a real
`sqlalchemy.ext.asyncio.AsyncSession` bound to an in-memory SQLite engine (simplest — gives real
transaction semantics for the atomicity tests) or a hand-rolled fake session whose `begin()` yields a
context manager that raises on `__aexit__` if any mocked repo call raised. Prefer the in-memory SQLite
route if `Market`/`Outcome`/`MarketEvent` models are already defined by the time services are tested —
it makes the "atomic commit / rollback on event-insert failure" tests (see `spec.md` §2, `create()` and
`approve()`) trivially real rather than mock-choreography.

**State-machine tests**: `_assert_transition` and `VALID_TRANSITIONS` (module-level in
`services/market.py`) should get a dedicated parametrized test enumerating the full status×status
matrix — not spot checks. There are 6 statuses → 36 combinations; ~9 are valid edges (draft→active,
draft→rejected, active→pending_resolution, active→closed, pending_resolution→resolved,
pending_resolution→closed, plus each status's implicit "no-op" is NOT valid — every transition not
explicitly in `VALID_TRANSITIONS[status]` must raise, including self-transitions). Note: `draft→rejected`
is tested here purely as a guard-table entry — this exercises the pure `_assert_transition` helper only,
**not** an actual `reject()` service method or endpoint (which is out of scope this round, see Requirements).

## Design

### Key Components

| Component | Responsibility | Location |
|-----------|---------------|----------|
| `MarketService` | State machine, cross-repo transactions, event staging | `services/market.py` |
| `CategoryService` | Thin CRUD + uniqueness/reference-conflict checks | `services/category.py` |
| `EventService` | Read-only CRUD + best-effort Redis publish | `services/event.py` |
| `MarketRepository` | `list_markets(filters)`, `find_active_expired(before)` + inherited CRUD | `repositories/market.py` |
| `CategoryRepository` | Inherited CRUD only | `repositories/category.py` |
| `EventRepository` | `find_by_market_id(market_id)`, filter by `kind` + inherited CRUD | `repositories/event.py` |
| routers | `routers/markets/crud.py`, `routers/markets/actions.py`, `routers/categories.py`, `routers/events.py` | 2-line HTTP wiring, no logic |
| `MarketListEnvelope` (or similarly-named response schema) | Wraps `GET /markets/` list responses as `{total, count, page, total_page, data}` instead of a flat array | `schemas/market.py` |

### Data Flow

`POST /markets/{id}/approve/` example (see `design.md` "Event emission" section for the full worked
example): router → `MarketService.approve(id)` → `async with session.begin()`: `market_repo.get`,
`_assert_transition`, mutate `market.status`, `market_repo.update(auto_commit=False)`,
`event_repo.add(MarketEvent(...), auto_commit=False)` → commit on clean exit → **after** the block,
best-effort `EventService.publish(...)` → return market. Tests must be able to assert both halves
independently: (a) DB write atomicity inside `session.begin()`, (b) publish() called only after commit
and never causing rollback on failure.

`GET /markets/` response shape: the router wraps `MarketService.list_markets(filters)`'s plain
`list[Market]` result into the envelope `{total, count, page, total_page, data}` at the schema/router
layer — the service method itself keeps returning a plain list (see `spec.md` §2 note). Envelope
construction (counting, pagination metadata) belongs in the router or a dedicated response schema, not
in `MarketService` — keep it out of the service layer's business-logic surface.

`market_id`/`Outcome.id`/`MarketCategory.id`/`MarketEvent.id`: DB-generated (e.g. `UUID` server default
or serial PK) — do not generate IDs in application code; `create()`/`add()` calls should return the
row with its DB-assigned ID populated.

### Code Patterns

Follow `design.md` verbatim for:
- Repository class shape (`SQLAlchemyAsyncRepository[T]` subclassing, only add domain methods)
- Service constructor DI pattern (repos + session injected, never self-constructed)
- Transaction pattern (`session.begin()` only for multi-repo writes; single-repo writes use default
  `auto_commit=True`)
- DI provider functions in `dependencies/dependencies.py`
- Router sub-package pattern for `routers/markets/`

## File References

Read before planning/implementing:
- `/Users/kapil/code/pyws/fastapiws/pollx/market_service/README.md` — business rules, authoritative
- `/Users/kapil/code/pyws/fastapiws/pollx/market_service/design.md` — architecture, code patterns, authoritative
- `/Users/kapil/code/pyws/fastapiws/pollx/market_service/docs/design/2026-07-16-tdd-test-plan/spec.md` — full enumerated test list (this doc's companion) — this IS the test contract, section-by-section
- `/Users/kapil/code/pyws/fastapiws/pollx/market_service/tests/conftest.py` — currently near-empty (just sys.path setup); will need FastAPI app fixture, mock-service fixtures, and (if SQLite route chosen) an async engine/session fixture
- `/Users/kapil/code/pyws/fastapiws/pollx/market_service/tests/fixtures/conftest.py` — currently a stub `MarketServiceClient` pointing at `http://localhost:8080`; unclear if this is meant for a live-server integration style or should be replaced by `TestClient` — flag if the plan agent finds this in tension with the mock-service approach above
- `/Users/kapil/code/pyws/fastapiws/pollx/market_service/models/base.py` — `Base(DeclarativeBase)`, only file that exists in `models/` so far

## Success Criteria

- [ ] Every test-case bullet in `spec.md` §1–7 has a corresponding test function before any
      implementation code is written for that behavior (TDD ordering)
- [ ] The three remaining "Open Items" in `spec.md` (pagination-envelope consistency for
      categories/events, Assumption A4, Assumption A5) are confirmed or corrected by the user before
      the corresponding test is treated as final
- [ ] `_assert_transition` has full matrix coverage (all 36 status×status pairs, not samples);
      `reject()` itself is not implemented and has no service/endpoint test this round
- [ ] Atomicity claims (`create()`, `approve()`, `close()`, `resolve()` — market write + event write
      committing/rolling-back together) each have at least one test forcing a failure mid transaction
      and asserting no partial write lands
- [ ] Redis `publish()` best-effort claim has a test simulating Redis failure with no exception
      propagation and no DB impact
- [ ] `GET /markets/` envelope shape (`total`, `count`, `page`, `total_page`, `data`) has dedicated
      assertions distinct from the underlying data-filtering tests
