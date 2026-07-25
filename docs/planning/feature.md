# POLLX


# Discussions and Knowledge
Absolutely — here’s a **clean, concise glossary section** you can drop into your docs.

---

# 📘 Core Trading Terms (Frozen Definitions)

## Order

```text
A user’s intent to buy or sell shares at a specified price and quantity.
```

* Fields: type (BUY/SELL), price [0–1], quantity, remaining_quantity, status
* Status: OPEN, PARTIAL, FILLED, CANCELLED

---

## Trade

```text
A single executed match between a BUY and SELL order.
```

* Immutable event (source of truth)
* Fields: buy_order_id, sell_order_id, price, quantity, timestamp

---

## Position

```text
A user’s net exposure in a market derived from trades.
```

* State (stored for fast reads)
* Fields: quantity (can be +/−), avg_price
* Interpretation:

  * quantity > 0 → YES exposure
  * quantity < 0 → NO exposure

---

## Settlement

```text
Final process that converts positions into profit/loss after market resolution.
```

* Not a trade
* Runs once per market
* Updates user balances

---

## Outcome Model

```text
System operates on YES internally; NO = (1 − YES).
```

* Buy YES → positive position
* Sell YES → negative position (or reduces positive)
* Buy NO → Sell YES
* Sell NO → Buy YES

---

## Order Book

```text
In-memory, real-time structure of OPEN orders organized by price.
```

* BUY side: sorted DESC
* SELL side: sorted ASC

---

## Matching Engine

```text
Component that matches BUY and SELL orders using price-time priority.
```

* Rule: buy_price ≥ sell_price
* Produces trades and order updates

---

## Partial Fill

```text
An order is partially executed; remaining quantity stays open.
```

---

## PnL (Profit & Loss)

```text
Value of a position based on final outcome.
```

### Unified Formula

```text
PnL = quantity × (final_price − avg_price)
```

Where:

* final_price = 1 (YES), 0 (NO)

---

## Key Principles

```text
- Trades = source of truth (immutable)
- Positions = derived but stored (for fast reads)
- Positions do NOT change with market price
- Price changes only affect PnL (computed dynamically)
- Matching engine is stateful; order book is in-memory
```

---

## Mental Model

```text
Order → Trade → Position → Settlement
```

---

---

# 📘 Ledger Model (Finalized)

## 🔹 Definition

```text id="8xk1d2"
LedgerEntry records every financial event:
- value change (PnL)
- cash movement (if any)
```

---

## 🔹 Schema (minimal, production-ready)

```text id="3c9v7m"
LedgerEntry:
- id
- user_id
- market_id (nullable for deposits/withdrawals)
- type: TRADE / SETTLEMENT / DEPOSIT / WITHDRAWAL
- pnl: decimal   (can be + / - / 0)
- cash_delta: decimal  (actual wallet change)
- reference_id (order_id / trade_id / settlement_id)
- created_at
```

---

# 🔁 How It Works in Your System

## 1️⃣ Trade (during execution)

### Buy YES (user pays upfront)

```text id="h2k8nq"
pnl: 0
cash_delta: -6
type: TRADE
```

---

### Sell YES (user receives upfront)

```text id="9r1k6t"
pnl: 0
cash_delta: +6
type: TRADE
```

---

## 2️⃣ Settlement

### Winner

```text id="z7d4mw"
pnl: +4
cash_delta: +4
type: SETTLEMENT
```

---

### Loser

```text id="y5m2qs"
pnl: -6
cash_delta: 0
type: SETTLEMENT
```

---

# 🧠 Derived Values

You now get everything cleanly:

```text id="2t8x0v"
User Balance = Σ(cash_delta)
User Total PnL = Σ(pnl)
```

---

# 🔥 Why this is powerful

## 1️⃣ Single source of truth

```text id="c1p7dv"
All financial activity → one table
```

---

## 2️⃣ Easy reconciliation

```text id="6m4s8k"
Balance = ledger sum
PnL = ledger sum
```

---

## 3️⃣ Debuggable system

You can answer:

* “Why did user lose money?”
* “What happened in this market?”
* “Was settlement correct?”

---

# ⚠️ Important Rule

```text id="f9n2la"
NEVER update balances directly without ledger entry
```

Always:

```text id="q3r7tz"
ledger → then derive/update balance
```

---

# 🎯 Final Mental Model

```text id="k8w2mf"
Trade → moves cash
Settlement → realizes value
Ledger → records both
```

---

# 🔥 One-liner (freeze this)

```text id="p0x6vb"
LedgerEntry = unified record of cash flow + economic impact
```


Q. what is order?
Q. what is trade?
Q. executed trades will have details about order execution price and type of share(Yes/No)? 
Q. what is position.
Q. how positions will be stored and how there life cycle works.
    ans: 
        we can store position for each market. or price for each market, and based on that we calculate the current position of user's trade, by using formula, position_diff = SUM(market_position - ith trade price) for all i trades against this market.
Q. 

## Phase - 1
## Functionality Requirements:
    1. List polls -> create Polls, read Polls, update polls, delete the polls.
    2. 
    
## Good to have:
    1. Authentication and Authorisation with a Auth Service.
    2. 
