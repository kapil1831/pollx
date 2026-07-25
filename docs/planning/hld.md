# HLD

# requirements

# Functional
1. Users can place, cancel, and track orders
2. orders are executed and trades are generated.
3. Resolve markets and compute final PnL for users.
4. push notification on order execution.
5. real-time position updates.

# Non-functional
1. high Availablity and Scalability
2. strong data consistency
3. 10K orders per sec
4. 1M DAU
5. 100 Active Market
6. 


flows:
1. Users can place, cancel, and track orders :

Client → Order Service
    ↓
Order Service:
  - validate
  - persist
  - emit ORDER_CREATED / CANCELLED
    ↓
MQ (partitioned by market_id)
    ↓
OME:
  - update in-memory order book
  - match orders
  - emit:
      TRADE_EXECUTED
      ORDER_UPDATED
    ↓
Order Service:
  - update order state
    ↓
Trade Service:
  - store trades
  - update positions
  - update balances

2. Resolve markets and compute final PnL for users.
Admin Client → Market Service (PUT /market/{id}/resolve)
    ↓
Market Service:
  - validate (market exists, not already RESOLVED)
  - update market status → RESOLVED (DB)
  - emit MARKET_RESOLVED event
    ↓
MQ (partitioned by market_id)
    ↓
Settlement Service:
  - mark settlement → IN_PROGRESS (market_settlement table)
  - fetch positions by market_id (batched via cursor)
    ↓
For each batch:
  - for each user position:
      - compute PnL = quantity × (final_price − avg_price)
      - INSERT transaction (idempotent via UNIQUE constraint)
      - IF insert succeeds:
          - update user balance (atomic with transaction)
      - ELSE:
          - skip (already processed)
    ↓
  - update cursor / progress
    ↓
Repeat until all positions processed
    ↓
Settlement Service:
  - mark settlement → COMPLETED

3. orders are executed and trades are generated.
