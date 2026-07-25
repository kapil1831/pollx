# Market Service
Python version: >=3.12

**Responsibility:**  
Owns lifecycle of markets

- Create market  
- List markets  
- Get market details  
- Manage market status (OPEN / CLOSED / RESOLVED)  
- Trigger market resolution (set winning outcome)  

# models

### market status
`draft` | `active` | `pending_resolution` | `resolved` | `closed` | `rejected`

### market category
| field | type | constraint |
|-------|------|------------|
| id    | string | pk       |
| name  | string |          |

ex — `POLITICS`, `SPORTS`, `ECONOMY`, `GEOPOLITICS`

### market
| field                  | type      | constraint |
|------------------------|-----------|------------|
| market_id              | string    | pk         |
| title                  | string    |            |
| description            | string    |            |
| category_id            | string    | fk         |
| status                 | market_status |        |
| expiration_date        | timestamp |            |
| resolution_date        | timestamp |            |
| resolution_outcome_id  | string    | fk         |
| created_by             | string    | fk         |

### outcome
| field     | type   | constraint |
|-----------|--------|------------|
| id        | string | pk         |
| market_id | string | fk         |
| name      | string |            |

### market events
| field      | type   | constraint |
|------------|--------|------------|
| id         | string | pk         |
| kind       | string |            |
| market_id  | string | fk         |
| meta_data  | json   |            |

`kind` values: `MARKET_CREATED` / `MARKET_UPDATED` / `MARKET_PENDING_RESOLUTION` / `MARKET_CLOSED` / `MARKET_RESOLVED`

# market lifecycle

```mermaid
flowchart TD
    A([Creator publishes market]) --> B[DRAFT\n🔒 not visible]
    B -->|Admin/creator approves| C[ACTIVE\n✅ accepts orders]
    B -->|Admin rejects| G[REJECTED\n🔒 immutable]

    C -->|Expiration date reached| D[PENDING_RESOLUTION\n⏸ orders halted]
    C -->|Admin force-closes| F[CLOSED\n🚫 rejects orders]

    D -->|Admin/oracle sets winning outcome| E[RESOLVED\n📌 outcome_id NOT NULL]
    D -->|No resolution possible / disputed| F[CLOSED\n🚫 rejects orders]

    %% Events emitted on status entry
    B -.->|emits| EV1>MARKET_CREATED]
    C -.->|emits| EV2>MARKET_UPDATED]
    G -.->|emits| EV3>MARKET_UPDATED]
    D -.->|emits| EV4>MARKET_PENDING_RESOLUTION]
    F -.->|emits| EV5>MARKET_CLOSED]
    E -.->|emits| EV6>MARKET_RESOLVED]

    style B fill:#f0e68c
    style C fill:#90ee90
    style D fill:#ffa07a
    style E fill:#87ceeb
    style F fill:#d3d3d3
    style G fill:#ffb6c1
    style EV1 fill:#e8e8ff,stroke:#9999cc
    style EV2 fill:#e8e8ff,stroke:#9999cc
    style EV3 fill:#e8e8ff,stroke:#9999cc
    style EV4 fill:#e8e8ff,stroke:#9999cc
    style EV5 fill:#e8e8ff,stroke:#9999cc
    style EV6 fill:#e8e8ff,stroke:#9999cc
```

# constraints

| status               | invariant                                              |
|----------------------|--------------------------------------------------------|
| `DRAFT`              | not visible to other users; no orders accepted         |
| `ACTIVE`             | accepts new orders                                     |
| `PENDING_RESOLUTION` | no new orders; awaiting outcome from admin/oracle      |
| `RESOLVED`           | `resolution_outcome_id` NOT NULL                       |
| `CLOSED`             | rejects new orders; no resolution outcome required     |
| `REJECTED`           | immutable; no further status transitions allowed       |


# database design

```mermaid
erDiagram
    market_category {
        string id PK
        string name
    }
    market {
        string market_id PK
        string title
        string description
        string category_id FK
        string status
        timestamp expiration_date
        timestamp resolution_date
        string resolution_outcome_id FK
        string created_by FK
    }
    outcome {
        string id PK
        string market_id FK
        string name
    }
    market_events {
        string id PK
        string kind
        string market_id FK
        json meta_data
    }
    user {
        string user_id PK
        string name
    }

    market_category ||--o{ market : "categorizes"
    user ||--o{ market : "creates"
    market ||--|{ outcome : "has"
    outcome ||--o| market : "resolves"
    market ||--o{ market_events : "triggers"
```


# API design

> Auth: all endpoints require a valid user token. Role-based enforcement (`admin` vs `user`) to be implemented later.

## Collection

### `GET /markets/`
List all markets.

**Visibility:**
- `admin` / `creator` — all statuses visible
- other authenticated users — only markets with status `ACTIVE`, `PENDING_RESOLUTION`, `RESOLVED`, `CLOSED`

**Query params:**

| param      | type   | required | description             |
|------------|--------|----------|-------------------------|
| status     | string | no       | filter by market_status |
| category   | string | no       | filter by category id   |

**Response `200`** — array of market objects  
> pagination support planned

---

### `POST /markets/`
Create a new market in `DRAFT` status.

**Request body:**

| field           | type      | required |
|-----------------|-----------|----------|
| title           | string    | yes      |
| description     | string    | yes      |
| resolution_date | timestamp | yes      |
| expiration_date | timestamp | no       |
| category_id     | string    | yes      |

**Response `201`** — created market object  
**Errors:** `400` invalid payload

> On creation, two outcomes are auto-seeded: `yes` and `no`.

---

## Resource

### `GET /markets/{id}/`
Get a single market.

**Response `200`** — full market object  
**Errors:** `404`

---

### `GET /markets/{id}/outcomes/`
List outcomes for a market. Outcomes are auto-seeded (`yes` / `no`) on market creation.

**Response `200`** — array of outcome objects  
**Errors:** `404`

---

### `PUT /markets/{id}/`
Full update of a market. Only allowed in `DRAFT`.

**Auth role:** creator or admin  
**Allowed states:** `DRAFT`  
**Request body:** same as POST  
**Response `200`** — updated market object  
**Errors:** `404`, `409` market not in DRAFT

---

### `PATCH /markets/{id}/`
Partial update of a market. Only allowed in `DRAFT`.

**Auth role:** creator or admin  
**Allowed states:** `DRAFT`  
**Request body:** any subset of POST fields  
**Response `200`** — updated market object  
**Errors:** `404`, `409` market not in DRAFT

---

### `DELETE /markets/{id}/`
Delete a market. Only allowed in `DRAFT`.

**Auth role:** creator or admin  
**Allowed states:** `DRAFT`  
**Response `204`**  
**Errors:** `404`, `409` market not in DRAFT

---

## Actions

### `POST /markets/{id}/approve/`
Approve a draft market → `ACTIVE`. Emits `MARKET_UPDATED`.

**Auth role:** admin  
**Allowed states:** `DRAFT`  
**Response `200`** — market with `status: active`  
**Errors:** `404`, `409` market not in DRAFT

---

### `POST /markets/{id}/reject/`
Reject a draft market → `REJECTED`. Emits `MARKET_UPDATED`.

> ⚠️ Not planned in current version. User re-submission flow deferred.

**Auth role:** admin  
**Allowed states:** `DRAFT`  
**Response `200`** — market with `status: rejected`  
**Errors:** `404`, `409` market not in DRAFT

---

### `POST /markets/{id}/close/`
Force-close a market → `CLOSED`. Emits `MARKET_CLOSED`.

**Auth role:** admin  
**Allowed states:** `ACTIVE`, `PENDING_RESOLUTION`  
**Response `200`** — market with `status: closed`  
**Errors:** `404`, `409` market not in ACTIVE or PENDING_RESOLUTION

---

### `POST /markets/{id}/resolve/`
Set a winning outcome → `RESOLVED`. Emits `MARKET_RESOLVED`.

**Auth role:** admin  
**Allowed states:** `PENDING_RESOLUTION`  
**Request body:**

| field      | type   | required | description                            |
|------------|--------|----------|----------------------------------------|
| outcome_id | string | yes      | winning outcome id (must belong to this market) |

**Response `200`** — market with `status: resolved`, `resolution_outcome_id` set  
**Errors:** `404`, `409` market not in PENDING_RESOLUTION, `400` outcome_id does not belong to this market

---

### Background: `ACTIVE → PENDING_RESOLUTION`
> Not an API endpoint. A background scheduler periodically checks for markets where `expiration_date` has passed and status is `ACTIVE`, then calls the service layer directly (`market_service.transition_to_pending(market_id)`) to transition them to `PENDING_RESOLUTION` and emit `MARKET_PENDING_RESOLUTION`.


## Category

### `GET /categories/`
List all categories.

**Response `200`** — array of category objects

---

### `GET /categories/{id}/`
Get a single category.

**Response `200`** — category object  
**Errors:** `404`

---

### `POST /categories/`
Create a new category.

**Auth role:** admin  
**Request body:**

| field | type   | required |
|-------|--------|----------|
| name  | string | yes      |

**Response `201`** — created category object  
**Errors:** `400` invalid payload, `409` name already exists

---

### `PUT /categories/{id}/`
Replace a category.

**Auth role:** admin  
**Request body:** same as POST  
**Response `200`** — updated category object  
**Errors:** `404`, `409` name conflict

---

### `PATCH /categories/{id}/`
Partial update of a category.

**Auth role:** admin  
**Request body:** any subset of POST fields  
**Response `200`** — updated category object  
**Errors:** `404`

---

### `DELETE /categories/{id}/`
Delete a category.

**Auth role:** admin  
**Response `204`**  
**Errors:** `404`, `409` category still referenced by one or more markets

---

## Market Events

> Events are system-generated on market status transitions. Read-only except for admin hard-delete.

### `GET /market_events/`
List market events.

**Query params:**

| param     | type   | required | description            |
|-----------|--------|----------|------------------------|
| market_id | string | no       | filter events by market |

**Response `200`** — array of event objects (ordered by creation time)

---

### `GET /market_events/{id}/`
Get a single event.

**Response `200`** — event object  
**Errors:** `404`

---

### `DELETE /market_events/{id}/`
Hard-delete an event (e.g. purge test/bad data).

**Auth role:** admin  
**Response `204`**  
**Errors:** `404`
