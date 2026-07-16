# Integration TODO

Tracks all cross-service wiring that needs to be done once individual services are implemented.

---

## 1. market_service

- [ ] Implement `GET /markets` endpoint returning `[{"id": "...", "name": "..."}]`
  - OME calls this on startup to discover which markets to manage
- [ ] Publish `MarketCreated` event to `market:events` Redis stream when a new market is created
  - Payload: `{type: "MarketCreated", market_id, name, created_at}`
  - OME will consume this for live market sync (phase 2)
- [ ] Publish `MarketResolved` event to `market:events` Redis stream on resolution
  - Payload: `{type: "MarketResolved", market_id, final_price (0 or 1), resolved_at}`
  - Settlement service will consume this

---

## 2. order_matching_service (OME)

- [ ] Fetch initial market list from `market_service` (`GET /markets`) on startup instead of `MARKETS` env var
  - Add `MARKET_SERVICE_URL` env var (default: `http://market_service:8000`)
  - Add retry with backoff (market_service may not be up yet)
- [ ] (Phase 2) Subscribe to `market:events` stream for `MarketCreated` — spin up a new coordinator goroutine dynamically
- [ ] Add `MARKET_SERVICE_URL` to `docker-compose.yml` OME env block

---

## 3. order_service

- [ ] On `POST /orders`: persist order to DB, then publish `OrderPlaced` to `orders:commands:{market_id}` Redis stream
  - Payload: `{type: "OrderPlaced", order_id, user_id, side (BUY/SELL), price, qty}`
  - Must validate market exists (call market_service or cache) before publishing
- [ ] On `DELETE /orders/{id}`: persist cancellation to DB, then publish `OrderCancelled` to `orders:commands:{market_id}`
  - Payload: `{type: "OrderCancelled", order_id}`
- [ ] Consume `trade:events` stream for `OrderStatusUpdated` events — update order status in DB (OPEN → PARTIAL → FILLED / CANCELLED)
  - Use a Redis consumer group so multiple instances don't double-process
- [ ] Add `GET /orders/{id}` and `GET /orders?user_id=&market_id=` for order tracking

---

## 4. portfolio_service

- [ ] Consume `trade:events` stream for `TradeFilled` events — persist trade record and update user position
  - Position update: `quantity += filled_qty` (BUY) or `quantity -= filled_qty` (SELL), recompute `avg_price`
- [ ] Write a `LedgerEntry` per trade fill
  - BUY: `{type: TRADE, pnl: 0, cash_delta: -(price × qty)}`
  - SELL: `{type: TRADE, pnl: 0, cash_delta: +(price × qty)}`
- [ ] Consume `market:events` stream for `MarketResolved` — run settlement for all positions in that market
  - For each open position: `pnl = quantity × (final_price − avg_price)`
  - Write `LedgerEntry` `{type: SETTLEMENT, pnl, cash_delta: pnl if winner else 0}`
  - Mark settlement idempotent via `UNIQUE(market_id, user_id)` on a settlements table
- [ ] Expose `GET /portfolio/{user_id}` — returns positions and balance (derived from ledger)

---

## 5. user_service

- [ ] Expose `GET /users/{id}` — called by other services to validate user existence
- [ ] User balance is owned by portfolio_service ledger — do NOT store balance in user_service

---

## 6. auth_service

- [ ] Expose `POST /auth/token` (login) and `POST /auth/register`
- [ ] All other services must validate JWT on protected routes — decide: shared secret vs. introspection endpoint
- [ ] Add auth middleware/dependency to: order_service, market_service, portfolio_service, user_service

---

## 7. docker-compose

- [ ] Add `market_service`, `user_service`, `auth_service` services to `docker-compose.yml`
- [ ] Add `MARKET_SERVICE_URL` to OME env block
- [ ] Add `AUTH_SERVICE_URL` (or `JWT_SECRET`) to all Python services
- [ ] Ensure OME `depends_on` includes `market_service` once that service is in compose
- [ ] `order_service` and `portfolio_service` already have `DATABASE_URL` and `REDIS_URL` — verify port assignments don't collide

---

## 8. Redis Streams — consumer group conventions

All services reading from streams must:
- Create consumer group with `XGROUP CREATE ... $ MKSTREAM` on startup (ignore "already exists")
- Process pending (unACKed) messages on restart before reading new ones
- ACK messages after successful processing

| Stream | Producer | Consumers |
|---|---|---|
| `orders:commands:{market_id}` | order_service | OME |
| `trade:events` | OME | order_service, portfolio_service |
| `market:events` | market_service | OME (phase 2), portfolio_service |

---

## 9. End-to-end flows to verify after integration

- [ ] User places BUY → order persisted → OME receives → no match → order stays OPEN
- [ ] Second user places matching SELL → OME matches → `TradeFilled` emitted → both orders update to FILLED → positions updated → ledger entries written
- [ ] Partial fill: BUY qty=10, SELL qty=3 → BUY stays PARTIAL, SELL FILLED → position reflects qty=3
- [ ] Order cancel: user cancels open BUY → `OrderCancelled` to OME → OME emits CANCELLED → order status updated
- [ ] Market resolved: admin resolves market → `MarketResolved` event → settlement runs → PnL credited to winners
- [ ] OME restart: pending unACKed messages replayed correctly, order book rebuilt from reprocessed stream
