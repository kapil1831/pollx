# Market Service — TDD Test Plan Specification

**Date:** 2026-07-16 (revised same day — Open Questions answered by user, woven into Test Plan)
**Status:** Draft — pending final sign-off

## Context

`market_service` is design-stage only — models/schemas/repos/services/routers are empty stubs. Before
writing any implementation code, we are enumerating the full unit test contract (endpoint, service,
model layers) for `Market`, `Category`, and `Market Events`, so implementation can proceed TDD-style
against an agreed contract. `README.md` is the authoritative source of business rules; `design.md` is
the authoritative source of internal architecture (layering, transaction pattern, DI). All prior
Contradictions and Open Questions have now been answered by the user and are woven directly into the
Test Plan below — only two items remain genuinely open (see the final section).

## Decision

Test list organized by entity (Market → Category → Events) and by layer (endpoint → service → model),
matching the router → service → repository layering in `design.md`.

**Test architecture (recommended, still pending explicit sign-off):**
- **Endpoint tests**: `TestClient`/`httpx.AsyncClient` against the FastAPI app with the relevant
  `*ServiceDep` **dependency-overridden with a mock**. Endpoint tests assert HTTP contract only:
  status code, request validation (422/400), response shape, and that the mocked service method was
  called with the right arguments. They do **not** re-verify business logic — that's the service
  layer's job.
- **Service tests**: real service class, **mocked repositories** (`MarketRepository`, `EventRepository`,
  `CategoryRepository` as `AsyncMock`), plus a lightweight fake/stub for `session.begin()` so the
  atomic-commit contract can be asserted without a real DB.
- **Model tests**: skipped per user direction, except where a DB-level constraint (e.g. category name
  uniqueness) is load-bearing for a 409 contract — those get one thin confirming test.

## Auth scope for this round (decided)

Per explicit instruction, reconfirmed: **no 401/403 tests at all — endpoints are tested with no auth
consideration whatsoever.** The per-endpoint `Auth role: admin` / `Auth role: creator or admin` rules in
README, and the `GET /markets/` admin/creator-vs-other-user visibility split, are **future work only**,
not implemented or tested now. Endpoint tests below assume a fixed/mocked "current user" (e.g.
`created_by="user-1"`) with no role branching, and `GET /markets/` returns markets across all statuses
unfiltered by visibility (Assumption A1).

---

## Test Plan

### 1. Market — Endpoint tests (`routers/markets/`)

**`GET /markets/`** — response is a **paginated envelope**, not a flat array:
```
{ "total": <int>, "count": <int>, "page": <int>, "total_page": <int>, "data": [ ...markets... ] }
```
- 200, no filters → envelope returned; `data` contains all markets (all statuses — Assumption A1)
- 200, `?status=active` → envelope; `data` contains only `ACTIVE` markets; `total`/`count` reflect the filtered size
- 200, `?category=<id>` → envelope; `data` filtered by category (query param is named `category`, per README — confirmed; internally mapped to the `category_id` field, see §2 note)
- 200, `?status=active&category=<id>` → combined AND filter, envelope
- 200, no matches → envelope with `data: []`, `total: 0`, `count: 0`
- 200, unrecognized/invalid `status` value → envelope with `data: []` (200, not 400 — confirmed)
- envelope has all four metadata fields (`total`, `count`, `page`, `total_page`) present and correctly typed, in addition to `data`
- items inside `data` conform to the `MarketRead` schema

> **Tension to note:** the envelope *shape* is now in scope and must be tested (fields present/correct
> on every response). Actual page-size/page-number query-param filtering logic (`?page=2&size=20`) is
> not specified anywhere and may be minimal/no-op initially (e.g. always `page: 1`, `total_page: 1`
> until real paging is built) — that deeper paging *behavior* remains out of scope for this round; only
> the envelope's presence and correctness for the full (unpaginated) result set is tested now.

**`POST /markets/`**
- 201, valid payload (title, description, resolution_date, category_id; expiration_date omitted) → created, `status=draft`
- 201, valid payload with `expiration_date` provided → created
- 201 → response includes generated `market_id` (DB-generated — assert non-null/present, never an exact pre-computed value), `created_by`
- 201 → exactly two outcomes auto-seeded, named `yes` and `no`, linked to the new `market_id`
- 400, missing `title`
- 400, missing `description`
- 400, missing `resolution_date`
- 400, missing `category_id`.
- 400, malformed timestamp for `resolution_date`/`expiration_date`
- **404**, `category_id` references a non-existent category (confirmed: 404, not 400)
- 400, blank/whitespace-only `title` (confirmed: required, empty not permitted)
- 400, blank/whitespace-only `description` (confirmed: required, empty not permitted)
- 400, empty-string value for `resolution_date` when the key is present (distinct from the key being entirely absent) — confirmed same blank-rejection rule applies to date fields
- 400, empty-string value for `expiration_date` when the key is present (same rule)

**`GET /markets/{id}/`**
- 200, existing market → full market object
- 404, non-existent `id`

**`GET /markets/{id}/outcomes/`**
- 200, existing market → exactly the two seeded outcomes (`yes`, `no`)
- 404, non-existent market

**`PUT /markets/{id}/`**
- 200, market in `DRAFT` → all fields replaced, response reflects new values, status still `draft`
- 404, non-existent `id`
- 409, market not in `DRAFT` — parametrized over `active`, `pending_resolution`, `resolved`, `closed`, `rejected` (the `rejected` fixture is constructed directly at the DB/mock layer, not via a `reject()` call — see §"Out of Scope")
- 400, payload missing a required field (PUT = full replace, same required set as POST)

**`PATCH /markets/{id}/`**
- 200, single-field update (e.g. only `title`) while `DRAFT` → only that field changes
- 200, multi-field subset update while `DRAFT`
- 404, non-existent `id`
- 409, market not in `DRAFT` — parametrized over the other 5 statuses
- 400, malformed field value (e.g. bad date)

**`DELETE /markets/{id}/`**
- 204, market in `DRAFT` deleted
- **204 also cascades**: the market's two seeded `Outcome` rows are deleted in the same operation (confirmed) — assert both outcomes are gone (e.g. subsequent `GET /markets/{id}/outcomes/` → 404, or a direct outcome lookup returns nothing)
- subsequent `GET /markets/{id}/` on the deleted id → 404
- 404, non-existent `id`
- 409, market not in `DRAFT` — parametrized over the other 5 statuses

**`POST /markets/{id}/approve/`**
- 200, `DRAFT → ACTIVE`, response `status: active`
- 404, non-existent `id`
- 409, market not in `DRAFT` — parametrized over the other 5 statuses

**`POST /markets/{id}/close/`**
- 200, `ACTIVE → CLOSED`
- 200, `PENDING_RESOLUTION → CLOSED`
- 404, non-existent `id`
- 409, market in `draft`/`resolved`/`closed`/`rejected` — parametrized over those 4

**`POST /markets/{id}/resolve/`**
- 200, `PENDING_RESOLUTION → RESOLVED` with `outcome_id` belonging to the market → `resolution_outcome_id` set **and** `resolution_date` overwritten to the actual resolution timestamp (now) in the response (confirmed: resolve() updates both status and `resolution_date`)
- 404, non-existent market `id`
- 409, market not in `PENDING_RESOLUTION` — parametrized over the other 5 statuses
- 400, missing `outcome_id` in request body
- 400, `outcome_id` belongs to a *different* market
- 400, `outcome_id` does not exist at all

> `POST /markets/{id}/reject/` is **not implemented or tested this round** — see "Out of Scope" below.

### 2. Market — Service-layer tests (`services/market.py`)

**`list_markets(filters)`**
- no filters → all markets returned (Assumption A1: no visibility scoping in service layer)
- filter by `status`; filter by `category_id` (the service/repository filter key is the internal field name `category_id` — the router is responsible for mapping the public `category` query param onto this key before calling the service; this is a router-layer naming concern only, not a service-layer contradiction)
- filter by both combined
- no matches → `[]`
- returns the raw list; wrapping into the `{total, count, page, total_page, data}` envelope is a router/schema-layer concern, not tested at the service layer

**`get_by_id(id)`**
- returns market when found
- not-found signaling behavior for missing id (needs a defined convention — still open at the implementation level, but not blocking: whichever convention is chosen — exception vs `None` — gets one test either way)

**`create(payload, created_by)`**
- persists market with `status=DRAFT`, `created_by` set from caller
- `resolution_date` is persisted as given (user-supplied target/deadline at creation; not defaulted from `created_at`)
- when `expiration_date` is omitted, it defaults server-side to `created_at + 30 days` (own interpretation — flagged, see final Open Items; user offered two options and this is the one implemented)
- auto-seeds two `Outcome` rows (`yes`, `no`) against the new `market_id`, in the same transaction as the market insert
- emits `MARKET_CREATED` event (confirmed — required test, not conditional; kind/market_id/meta asserted against mocked `event_repo`; the event has no functional significance until the market is later approved, but must still be emitted and tested)
- atomicity: if outcome insert or event insert raises, market insert is rolled back (assert via `session.begin()` stub + mocked repo raising)

**`update(id, payload)` / `partial_update(id, payload)`**
- succeeds when market is `DRAFT`
- `partial_update` changes only provided fields, leaves rest untouched
- raises conflict-equivalent when market is not `DRAFT`
- raises not-found-equivalent when `id` missing
- **confirmed: no event is emitted** for a plain field edit — explicit test asserting `event_repo.add` is **not** called after `update()`/`partial_update()` (event emission is reserved strictly for `approve`, per below)

**`delete(id)`**
- deletes when `DRAFT`
- **cascades to delete the market's two `Outcome` rows** in the same transaction (confirmed)
- raises conflict-equivalent when not `DRAFT`
- raises not-found-equivalent when missing

**`approve(id)`**
- `DRAFT → ACTIVE` only; raises for all 5 other current statuses (full parametrized matrix)
- raises not-found for missing `id`
- emits `MARKET_UPDATED` event with `meta={"status": "active"}` (per `design.md` example) — confirmed this is the only status-transition action (besides the deferred `reject`) that emits `MARKET_UPDATED`
- transactional: status change + event insert commit together; if event insert fails, status change is not persisted (assert via mocked `event_repo.add` raising)

**`close(id)`**
- `ACTIVE → CLOSED` and `PENDING_RESOLUTION → CLOSED`; raises for `draft`/`resolved`/`closed`/`rejected`
- raises not-found for missing `id`
- emits `MARKET_CLOSED` event

**`resolve(id, outcome_id)`**
- `PENDING_RESOLUTION → RESOLVED` only; raises for all 5 other statuses
- sets `resolution_outcome_id`
- **overwrites `resolution_date` to the actual resolve timestamp (now)** in the same write (confirmed — assert both fields change together)
- raises 400-equivalent when `outcome_id` belongs to a different market
- raises 400/404-equivalent when `outcome_id` doesn't exist
- raises not-found for missing market `id`
- emits `MARKET_RESOLVED` event

**`transition_expired_to_pending()`** (scheduler entry point)
- transitions every `ACTIVE` market whose `expiration_date` is in the past → `PENDING_RESOLUTION`
- leaves `ACTIVE` markets with a future `expiration_date` untouched
- does not touch non-`ACTIVE` markets even if `expiration_date` is in the past
- emits `MARKET_PENDING_RESOLUTION` per transitioned market
- no-op, no error, when zero markets are eligible
- multiple eligible markets in one sweep are all transitioned in a single call
- *(the previously-planned "skips markets with `expiration_date = None`" case is dropped: since `create()` now always defaults a missing `expiration_date` to `created_at + 30 days`, a persisted market's `expiration_date` should never be `None` — see the `create()` bullet above, and the flagged assumption in the final Open Items section)*

**`_assert_transition(market, target)`** (module-level helper)
- passes silently for every edge present in `VALID_TRANSITIONS` (as defined in `design.md`, including `DRAFT → REJECTED` as a valid table entry — this tests the pure state-table guard, independent of whether a `reject()` service method exists yet)
- raises `HTTPException(409)` for every (status, target) pair **not** in `VALID_TRANSITIONS` — full matrix, not just spot checks

> `reject(id)` is **not implemented or tested this round** — see "Out of Scope" below.

### 3. Category — Endpoint tests (`routers/categories.py`)

**`GET /categories/`**
- 200, returns all categories
- 200, `[]` when none exist
- *(open question: should this also use the `{total, count, page, total_page, data}` envelope for consistency with `GET /markets/`? Not yet confirmed — see final Open Items)*

**`GET /categories/{id}/`**
- 200, existing category
- 404, non-existent `id`

**`POST /categories/`**
- 201, valid `name`
- 400, missing/empty `name`
- 409, `name` already exists (exact duplicate)
- **409, duplicate differing only in case** (e.g. `"Politics"` vs `"politics"`) — confirmed: uniqueness is case-insensitive

**`PUT /categories/{id}/`**
- 200, name replaced
- 404, non-existent `id`
- 409, new name collides with a *different* existing category (exact match)
- 409, new name collides case-insensitively with a different existing category
- 400, missing `name`

**`PATCH /categories/{id}/`**
- 200, partial update
- 404, non-existent `id`
- **409, name conflict — confirmed to apply to `PATCH` as well as `PUT`** (README's omission of 409 from PATCH's error list was resolved as an oversight, not intentional)
- 409, case-insensitive name conflict on `PATCH` too

**`DELETE /categories/{id}/`**
- 204, deleted when unreferenced
- 404, non-existent `id`
- 409, referenced by ≥1 market — **any market status counts as "referenced"** (Assumption A4: the user flagged this question as not well-formed and asked for a pragmatic default; treating any FK reference regardless of status as blocking is the simplest, most defensible default and is what's implemented/tested — flagged for correction if wrong)

### 4. Category — Service-layer tests (`services/category.py`)

Base CRUD is inherited from `SQLAlchemyAsyncRepositoryService` — only the custom business rules layered
on top need bespoke tests:
- `create()`: 409 (or translated `IntegrityError`) on duplicate name, both exact-match and case-varied (case-insensitive uniqueness, confirmed)
- `update()`: 409 on rename that collides with a different existing category, both exact-match and case-varied
- `delete()`: 409 when `category_id` is referenced by ≥1 market in any status (Assumption A4); succeeds (0 conflicts) when unreferenced

### 5. Market Events — Endpoint tests (`routers/events.py`)

**`GET /market_events/`**
- 200, all events returned, **sorted by `created_at` descending (most recent first) by default** (confirmed)
- 200, `?market_id=<id>` filters to that market's events only
- 200, `?kind=<KIND>` filters to events of that kind only (confirmed: `kind` filter needed, in addition to `market_id`)
- 200, combined `?market_id=<id>&kind=<KIND>` filter
- 200, `[]` when none exist
- *(same envelope-shape open question as Category — see final Open Items)*

**`GET /market_events/{id}/`**
- 200, existing event
- 404, non-existent `id`

**`DELETE /market_events/{id}/`**
- 204, deleted
- 404, non-existent `id`

### 6. Market Events — Service-layer tests (`services/event.py`)

- `find_by_market_id(market_id)` / underlying query logic (via `EventRepository`, exercised through service `list()`): returns events filtered by `market_id`, filtered by `kind`, filtered by both combined, and ordered by `created_at` descending by default
- `EventService.publish(market_id, kind, meta)`:
  - calls Redis stream client with correct payload (Redis client mocked)
  - **best-effort**: a Redis failure does not raise/propagate and does not roll back the DB transaction already committed — this is an explicit design claim in `design.md` and must be tested directly
  - ordering: `publish()` is invoked only *after* the owning `session.begin()` block has committed (cross-cutting; best asserted via call-order on mocks inside a `MarketService.approve()`-style test, noted here for completeness)

### 7. Model-layer (brief, per user direction — mostly skipped)

- `MarketStatus` / `EventKind` enums: trivial membership checks, likely not worth a dedicated test
- All primary keys (`Market.market_id`, `Outcome.id`, `MarketCategory.id`, `MarketEvent.id`) are **DB-generated** (confirmed, not app-level UUIDs) — any test touching an ID can only assert "a non-null ID is present/returned," never an exact pre-computed value
- `Outcome` uniqueness: whether `(market_id, name)` has a DB-level unique constraint is unspecified in README's constraints table; no test unless the constraint is actually implemented
- `MarketCategory.name` uniqueness: since name uniqueness is confirmed case-insensitive, if this is backed by a DB-level constraint (e.g. a functional/expression `UNIQUE` index on `lower(name)`) rather than purely app-level logic, one thin model-level test confirming `IntegrityError` on duplicate/case-varied insert is worth keeping
- FK cascade behavior for `Market → Outcome` on delete is now a confirmed business rule (§1/§2) — if implemented via DB-level `ON DELETE CASCADE` rather than app-level explicit deletes, one thin model-level test is worth adding; otherwise this is fully covered by the service-layer `delete()` test

---

## Assumptions made to keep the list concrete

- **A1**: No visibility/role filtering applied anywhere this round (`GET /markets/` returns all statuses to any caller; `GET /markets/{id}/` and `.../outcomes/` do not 404 non-visible markets for non-owners). Extends the "skip role-based enforcement" decision to the visibility-split behavior described in README.
- **A2**: A fixed/mocked "current user" (e.g. `created_by="user-1"`) is used everywhere `created_by`/auth context is needed, with no branching logic.
- **A3**: Endpoint tests mock the service layer; service tests mock the repository layer (see Decision above).
- **A4** *(own pragmatic default — user asked us to decide, see §3 `DELETE /categories/{id}/`)*: category "referenced by a market" for the 409 delete-conflict check counts a market in **any** status (draft/active/pending_resolution/resolved/closed/rejected), not just "live" ones. Flagged for correction if this over-blocks category cleanup in practice.
- **A5** *(own interpretation — user offered two options, see §2 `create()` and `transition_expired_to_pending()`)*: when `expiration_date` is omitted at creation, it defaults server-side to `created_at + 30 days`, so a persisted market's `expiration_date` is never `None`. Flagged for correction if the intended behavior was instead "no default, expiration_date stays `None` and that market simply never auto-expires."

## Out of Scope

- 401/403 authorization and role-based access tests (deferred per explicit decision)
- `POST /markets/{id}/reject/` endpoint and `MarketService.reject()` — README explicitly marks the `DRAFT → REJECTED` flow "not planned in current version"; no endpoint or service test is written for it this round. (The `rejected` *status* itself still appears as a fixture value in other tests' parametrized 409 matrices — those markets are constructed directly via test fixtures/DB rows, not by calling a `reject()` action.)
- Deep pagination behavior for `GET /markets/` (actual `?page=`/`?size=` filtering logic) — only the envelope *shape* is in scope this round, see the tension note in §1
- Concurrency/race-condition tests (e.g. two simultaneous `resolve()` calls) — explicitly deferred; will be addressed in a later round, not this one
- Integration/E2E tests against a real Postgres instance — this plan is unit-level only

## Open Items remaining (everything else above is resolved)

1. **Genuinely open — needs a decision:** should `GET /categories/` and `GET /market_events/` also return the `{total, count, page, total_page, data}` envelope shape for consistency with `GET /markets/`, or stay flat arrays? The user only confirmed the envelope for `GET /markets/`.
2. **Flagged assumption A4** (category-delete "referenced" check counts any market status) — the user explicitly asked us to make this call rather than answering it directly; please confirm or correct.
3. **Flagged assumption A5** (`expiration_date` defaults to `created_at + 30 days` when omitted) — the user offered two options and we picked one; please confirm or correct.

## Success Criteria

- [x] All prior Open Questions / Contradictions have been answered and woven into the Test Plan
- [ ] User confirms/adjusts the test architecture recommendation (mock-service endpoint tests + mock-repo service tests)
- [ ] User signs off on (or corrects) the two remaining flagged assumptions, A4 and A5
- [ ] User decides the categories/events pagination-envelope-consistency question
- [ ] Test list above is accepted as the final TDD contract to implement against
