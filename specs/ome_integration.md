# OME Integration Spec — Redis Streams

**Status:** Draft  
**Scope:** Message contracts and Docker setup for integrating [fmstephe/matching_engine](https://github.com/fmstephe/matching_engine) as a drop-in OME with `order_service` and `portfolio_service` via Redis Streams.

---

## 1. Stream Topology

```
  order_service                    OME                    order_service
                                (Go service)              portfolio_service
       │  XADD                       │  XADD
       ├─ orders:commands:{mid} ────▶ │─ trade:events ──▶ (consumer groups)

  keyed per market_id               single stream,
  for strict ordering               fan-out via consumer groups
```

| Stream | Producer | Consumers |
|--------|----------|-----------|
| `orders:commands:{market_id}` | `order_service` | OME |
| `trade:events` | OME | `order_service`, `portfolio_service` |

---

## 2. Consumer Groups

```
Stream: orders:commands:{market_id}
  └── group: ome-workers
        └── consumer: ome-{market_id}

Stream: trade:events
  ├── group: order-service
  └── group: portfolio-service
```

Each consumer group maintains its own read cursor — both `order_service` and `portfolio_service` receive every event on `trade:events` independently.

---

## 3. Message Schemas

All fields are Redis Stream key-value strings.

### 3.1 Published by order_service → `orders:commands:{market_id}`

#### OrderPlaced
```
type          = "OrderPlaced"
order_id      = "ord-uuid"
user_id       = "usr-uuid"
market_id     = "mkt-001"
side          = "BUY" | "SELL"
price         = "150.00"          # decimal, 2dp
qty           = "10"              # integer
timestamp     = "1718400000000"   # unix ms
```
Trigger: user places a new order via the API.

#### OrderCancelled
```
type          = "OrderCancelled"
order_id      = "ord-uuid"
market_id     = "mkt-001"
timestamp     = "1718400000000"
```
Trigger: user cancels an existing order via the API.

---

### 3.2 Consumed by order_service ← `trade:events` (group: order-service)

#### OrderStatusUpdated
```
type            = "OrderStatusUpdated"
order_id        = "ord-uuid"
market_id       = "mkt-001"
status          = "FILLED" | "PARTIALLY_FILLED" | "CANCELLED"
filled_qty      = "10"
remaining_qty   = "0"
timestamp       = "1718400000000"
```
Action: update the order row's `status` and `filled_qty` in DB.

#### TradeFilled _(informational — no DB write required)_
```
type            = "TradeFilled"
trade_id        = "trd-uuid"
market_id       = "mkt-001"
buy_order_id    = "ord-uuid"
sell_order_id   = "ord-uuid"
price           = "150.00"
qty             = "10"
timestamp       = "1718400000000"
```
`order_service` may consume and XACK this without acting on it, or skip it entirely by filtering on `type`.

---

### 3.3 Consumed by portfolio_service ← `trade:events` (group: portfolio-service)

#### TradeFilled
```
type            = "TradeFilled"
trade_id        = "trd-uuid"
market_id       = "mkt-001"
buy_order_id    = "ord-uuid"
sell_order_id   = "ord-uuid"
price           = "150.00"
qty             = "10"
timestamp       = "1718400000000"
```
Action: insert `Trade` record (idempotent on `trade_id`), update buyer position `+qty`, update seller position `-qty`.

#### OrderStatusUpdated _(skip)_
Not relevant to portfolio_service. Consume and XACK without acting.

---

## 4. OME Service — order_matching_service

### 4.1 Repository Layout

```
order_matching_service/
  ├── main.go
  ├── coordinator/
  │     └── redis_streams.go    # Redis Streams adapter (replaces flib queue)
  ├── config/
  │     └── config.go
  ├── Dockerfile
  ├── go.mod
  └── go.sum
```

One goroutine per market. Each goroutine owns one in-memory order book — matching is strictly single-threaded per market.

### 4.2 Dockerfile

```dockerfile
FROM golang:1.22-alpine AS builder
WORKDIR /app
COPY go.mod go.sum ./
RUN go mod download
COPY . .
RUN CGO_ENABLED=0 GOOS=linux go build -o ome ./main.go

FROM alpine:3.19
RUN apk add --no-cache ca-certificates
WORKDIR /app
COPY --from=builder /app/ome .
ENTRYPOINT ["./ome"]
```

### 4.3 Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `REDIS_ADDR` | `redis:6379` | Redis host:port |
| `MARKETS` | `mkt-001` | Comma-separated market IDs to manage |
| `OME_GROUP` | `ome-workers` | Consumer group name |

---

## 5. Docker Compose (Local Dev)

```yaml
version: "3.9"

services:

  redis:
    image: redis:7.2-alpine
    command: >
      redis-server
      --appendonly yes
      --appendfsync everysec
    ports:
      - "6379:6379"
    volumes:
      - redis_data:/data
    healthcheck:
      test: ["CMD", "redis-cli", "ping"]
      interval: 5s
      retries: 5

  ome:
    build: ./order_matching_service
    environment:
      REDIS_ADDR: redis:6379
      MARKETS: mkt-001,mkt-002
      OME_GROUP: ome-workers
    depends_on:
      redis:
        condition: service_healthy
    restart: on-failure

  order_service:
    build: ./order_service
    environment:
      REDIS_URL: redis://redis:6379
      DATABASE_URL: postgresql+asyncpg://user:pass@postgres:5432/pollx
    ports:
      - "8001:8001"
    depends_on:
      redis:
        condition: service_healthy
    restart: on-failure

  portfolio_service:
    build: ./portfolio_service
    environment:
      REDIS_URL: redis://redis:6379
      DATABASE_URL: postgresql+asyncpg://user:pass@postgres:5432/pollx
    ports:
      - "8002:8002"
    depends_on:
      redis:
        condition: service_healthy
    restart: on-failure

  postgres:
    image: postgres:16-alpine
    environment:
      POSTGRES_USER: user
      POSTGRES_PASSWORD: pass
      POSTGRES_DB: pollx
    ports:
      - "5432:5432"
    volumes:
      - pg_data:/var/lib/postgresql/data

volumes:
  redis_data:
  pg_data:
```

### Local Verification Commands

```bash
# start everything
docker compose up --build

# publish a test order
docker compose exec redis redis-cli XADD orders:commands:mkt-001 '*' \
  type OrderPlaced order_id ord-1 user_id usr-1 market_id mkt-001 \
  side BUY price 100.00 qty 5 timestamp 1718400000000

# watch trade:events output
docker compose exec redis redis-cli XREAD COUNT 10 STREAMS trade:events 0

# inspect pending (unacked) messages
docker compose exec redis redis-cli XPENDING orders:commands:mkt-001 ome-workers - + 10
docker compose exec redis redis-cli XPENDING trade:events order-service - + 10
docker compose exec redis redis-cli XPENDING trade:events portfolio-service - + 10
```

---

## 6. State Recovery

| Scenario | Recovery |
|----------|----------|
| OME crashes mid-match | On restart, `XAUTOCLAIM` reclaims unacked messages from the Pending Entry List (PEL) and reprocesses them. |
| order_service consumer crashes | Unacked entries remain in PEL. On reconnect, `XREADGROUP ... >` delivers PEL entries first. DB writes are idempotent (upsert on `order_id`). |
| portfolio_service consumer crashes | Same as above. Idempotent on `trade_id` (`INSERT ... ON CONFLICT DO NOTHING`). |
| Full OME state loss | Replay `orders:commands:{market_id}` from `0-0` to rebuild the in-memory order book. Requires stream retention — do not set aggressive `MAXLEN`. |
| Redis restart | AOF (`appendonly yes`) ensures all stream entries survive without message loss. |

---

## 7. Migration Path (Drop-in → Own OME)

The stream contract (`orders:commands:{market_id}` in, `trade:events` out) is the only interface.  
When you replace `fmstephe/matching_engine`:

1. `order_service` and `portfolio_service` consumers are unaffected.
2. Only `order_matching_service/` is rewritten.
3. Cut-over: deploy new OME, drain the old one, start new one — no consumer changes needed.
