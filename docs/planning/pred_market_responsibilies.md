# Prediction Market System Design

---

## High-Level Responsibilities

1. Manage users and balances  
2. Manage markets (create, list, resolve)  
3. Manage orders (create, cancel, order book)  
4. Match orders and generate trades  
5. Maintain and update positions  
6. Settle markets and update balances  

---

## Service Overview

User Service
- users
- balances

Market Service
- markets
- resolution trigger

Order Service
- orders

Matching Engine Service
- order book
- matching engine

Portfolio Service (Trade + Position + Settlement)
- trades
- positions
- settlement

---

## Service Responsibilities

### User Service

**Responsibility:**  
Owns user identity and account balance

- Create user  
- Authenticate user  
- Manage user profile  
- Maintain user balance  
- Update balance (debit/credit)  

---

### Market Service

**Responsibility:**  
Owns lifecycle of markets

- Create market  
- List markets  
- Get market details  
- Manage market status (OPEN / CLOSED / RESOLVED)  
- Trigger market resolution (set winning outcome)  

---

### Order Service

**Responsibility:**  
Owns user trading intent and order state

- Create order (BUY / SELL YES)  
- Validate order:  
  - market is OPEN  
  - user has sufficient balance (for BUY)  
- Cancel order  
- Store orders (DB) → source of truth  
- Track order status:  
  - OPEN  
  - PARTIALLY_FILLED  
  - FILLED  
  - CANCELLED  

---

### Matching Engine Service

**Responsibility:**  
Owns execution of trades and real-time order matching

- Maintain order book (in-memory / Redis)  
  - BUY side (sorted DESC by price)  
  - SELL side (sorted ASC by price)  
- Receive orders from Order Service  
- Insert orders into order book  
- Match orders (price-time priority)  
- Handle partial fills  
- Update remaining quantities  
- Remove filled orders from order book  
- Generate trades  
- Emit:
  - TRADE_EXECUTED  
  - ORDER_UPDATED  

---

### Portfolio Service (Trade + Position + Settlement)

**Responsibility:**  
Owns financial state derived from trades

- Store trades (immutable)  
- Maintain positions (per user per market):  
  - quantity (can be +ve or -ve)  
  - avg_price  
- Update positions after each trade  
- Provide portfolio view  
- Settlement:  
  - compute PnL  
  - update balances  
  - reset positions  
- Record settlement transactions  

---

## Responsibility Mapping

1 → User Service  
2 → Market Service  
3 → Order Service + Matching Engine  
4 → Matching Engine  
5 → Portfolio Service  
6 → Market Service + Portfolio Service + User Service  

---

## Important Clarifications

- System internally operates only on YES outcome  
- SELL YES = betting NO  
- Orders = source of truth (intent)  
- Order Book = inside Matching Engine  
- Matching Engine is stateful  
- Trades = immutable  
- Positions = derived but stored  
- Positions can be:  
  - +ve → YES exposure  
  - -ve → NO exposure  
- SELL can:
  - close position  
  - open opposite position  
- Partial fills supported  
- Settlement is final accounting step (not a trade)  
- Settlement updates balances  
- Portfolio Service owns financial consistency  

---

## Known Problem / Open Question

### Race Condition: Order Cancel vs Matching

Problem:
- User cancels an order  
- Matching engine may still execute it from order book  

Possible Solutions (to be handled in HLD):

1. Order versioning / status check before execution  
2. Soft cancel (mark cancelled, matching engine verifies before trade)  
3. Idempotent matching with final DB validation  
4. Event ordering guarantees (if async system)  

👉 Final solution will be decided during HLD design.