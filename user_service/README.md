# User Service
Python version: >=3.12

**Responsibility:**
Owns user profile and account data for the prediction market platform (registration, profile
lookup, account status) — distinct from `auth_service`, which owns credentials/tokens.

## Architecture

Call chain: `router → service → repository → ORM → DB`

**Router** — HTTP wiring only: parse request, inject service dependency, return response.
No business logic, no repo/session knowledge.

**Service** — business logic. Constructor-injected with repos (never constructs its own —
this is the DIP boundary). Pure single-model CRUD services extend advanced-alchemy's
`SQLAlchemyAsyncRepositoryService[T]` directly; anything needing multi-repo atomic writes
should be hand-rolled with an injected `AsyncSession` used only for `session.begin()`.

**Repository** — extends advanced-alchemy's `SQLAlchemyAsyncRepository[T]` for free
`get/list/add/update/delete`; only adds domain-specific query methods on top.

**Dependency injection** — `dependencies/dependencies.py` constructs repos/services and
exposes them as `Annotated[..., Depends(...)]` types. Routers only ever see the `...Dep`
type, never a repo or session directly.

## Folder structure

```
user_service/
├── main.py
├── pyproject.toml
├── config/
│   └── settings.py
├── db/
│   └── database.py
├── models/
│   ├── base.py
│   └── user.py
├── schemas/
│   └── user.py
├── repositories/
│   └── user.py
├── services/
│   └── user.py
├── routers/
│   └── user.py
├── dependencies/
│   └── dependencies.py
└── tests/
    ├── conftest.py
    └── fixtures/
        └── conftest.py
```
