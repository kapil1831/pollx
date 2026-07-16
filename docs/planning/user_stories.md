# Prediction Market - User Stories

## User Service

As a user I want to manage my account and balance:

1. Create an account with initial balance  
2. Login and authenticate  
3. View my profile information  
4. View my current balance  
5. Have my balance updated after trades and settlement  

---

## Market Service

As a user I want to explore and track markets:

1. View list of available markets  
2. View details of a market (status, prices)  
3. See whether market is OPEN, CLOSED, or RESOLVED  

As an admin I want to manage markets:

4. Create new markets  
5. Resolve markets by setting final outcome  

---

## Order Service

As a user I want to place and manage orders:

1. Place BUY YES order  
2. Place SELL YES order  
3. Cancel an existing order  
4. View status of my orders (OPEN, PARTIAL, FILLED, CANCELLED)  

As a system I want to ensure validity:

5. Validate market is OPEN before accepting order  
6. Validate sufficient balance for BUY orders  

---

## Matching Engine Service

As a system I want to execute trades efficiently:

1. Maintain order book for BUY and SELL orders  
2. Insert new orders into order book  
3. Match BUY and SELL orders using price-time priority  
4. Support partial order execution  
5. Update remaining quantities after match  
6. Remove fully filled orders  
7. Generate trades from matches  
8. Emit trade and order update events  

---

## Portfolio Service

As a user I want to track my trading outcome:

1. View my current positions (YES/NO exposure)  
2. View my portfolio details  

As a system I want to maintain financial state:

3. Record trades as immutable history  
4. Update positions after each trade  
5. Calculate profit/loss  
6. Perform settlement after market resolution  
7. Update user balances after settlement  
8. Record settlement transactions  