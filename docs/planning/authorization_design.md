Here is the complete blueprint for your 4-service microservice architecture: **IAM Service**, **`authz` Service**, **User Service**, and **Resource Service**.

---

## 1. System Map & Responsibilities

```
                               ┌────────────────────────────────────────┐
                               │               Client                   │
                               └──────────────────┬─────────────────────┘
                                                  │
                 ┌────────────────────────────────┼────────────────────────────────┐
                 │                                │                                │
                 ▼                                ▼                                ▼
       ┌──────────────────┐             ┌──────────────────┐             ┌──────────────────┐
       │   IAM Service    │             │   User Service   │             │ Resource Service │
       │ (Authentication) │             │ (Profile Domain) │             │  (Orders/API)    │
       └────────┬─────────┘             └──────────────────┘             └────────┬─────────┘
                │                                                                 │
          Issues JWT (sub: user-123)                                      Queries Policy Engine
                │                                                                 │
                └─────────────────────────────────────────────────────────────────┼─────────┐
                                                                                  │         │
                                                                                  ▼         ▼
                                                                        ┌──────────────────────┐
                                                                        │    authz Service     │
                                                                        │ (Policy Engine / PDP)│
                                                                        └──────────────────────┘

```

---

## 2. Service Definitions & Supported APIs

### 1️⃣ IAM Service (Identity Provider / AuthN)

* 
**Core Responsibility:** Handles security infrastructure—user onboarding, credential validation, password hashing, JWT issuing (RS256 signing), token refresh/rotation, and session management.


* 
**Database Owned:** `users_auth` (`user_id`, `email`, `password_hash`, `status`, `refresh_token_hash`).



#### Supported APIs:

| Method | Endpoint | Description | Request Payload | Response |
| --- | --- | --- | --- | --- |
| `POST` | `/auth/register` | Creates security credentials.

 | `{"email", "password"}` | `{"user_id": "user-123"}` |
| `POST` | `/auth/login` | Authenticates and issues tokens.

 | `{"email", "password"}` | `{"access_token", "refresh_token"}` |
| `POST` | `/auth/refresh` | Rotates access token via refresh token.

 | `{"refresh_token"}` | `{"access_token", "refresh_token"}` |
| `POST` | `/auth/logout` | Revokes refresh token session.

 | `{"refresh_token"}` | `{"message": "Logged out"}` |
| `GET` | `/.well-known/jwks.json` | Exposes Public Key for local JWT signature checks.

 | *None* | `{"keys": [...]}` |

---

### 2️⃣ `authz` Service (Policy Decision Point / PDP)

* 
**Core Responsibility:** Evaluates whether a specific principal (`user_id`) is allowed to perform an action on a resource. Manages roles, permissions, and policy rules.


* 
**Database Owned:** `policies`, `roles`, `permissions`, `principal_roles` (`user_id` $\rightarrow$ `role` bindings).



#### Supported APIs (gRPC or REST):

| Method | Endpoint / Method | Description | Request Payload | Response |
| --- | --- | --- | --- | --- |
| `POST` | `/v1/allowed` (gRPC `IsAllowed`) | Evaluates an authorization decision.

 | `{"principal": "user-123", "resource": "orders", "action": "create"}` | `{"allowed": true}` |
| `POST` | `/v1/principals/roles` | Assigns a role to a user (Admin/Internal).

 | `{"principal": "user-123", "role": "Editor"}` | `{"status": "assigned"}` |
| `POST` | `/v1/policies` | Creates a new policy rule (Admin/Internal).

 | `{"role": "Editor", "resource": "orders", "action": "create"}` | `{"status": "created"}` |

---

### 3️⃣ User Service (Account & Profile Domain)

* 
**Core Responsibility:** Manages human application profile data (business domain). Holds zero security/password data.


* 
**Database Owned:** `user_profiles` (`user_id`, `first_name`, `last_name`, `phone`, `shipping_address`, `avatar_url`).



#### Supported APIs:

| Method | Endpoint | Description | Headers Required | Response |
| --- | --- | --- | --- | --- |
| `POST` | `/profiles` | Internal webhook/event handler to create initial profile during signup.

 | Internal API Key / Service Token | `{"user_id": "user-123", "status": "created"}` |
| `GET` | `/profiles/me` | Fetches the logged-in user's profile.

 | `Authorization: Bearer <JWT>` | `{"first_name", "shipping_address", ...}` |
| `PUT` | `/profiles/me` | Updates profile data.

 | `Authorization: Bearer <JWT>` | `{"message": "Profile updated"}` |

---

### 4️⃣ Resource Service (e.g., Order Service)

> **Note:** In this system, the "Resource Service" pattern applies independently to each domain service — Orders Service, Market Service, Trade Service, etc. Each service follows the same authz integration pattern described below.

* 
**Core Responsibility:** Holds business logic for core application resources (e.g., Orders, Invoices). Does not store user tables or roles.


* 
**Database Owned:** Domain tables (e.g., `orders`, `order_items`).



#### Supported APIs:

| Method | Endpoint | Description | Headers Required | Response |
| --- | --- | --- | --- | --- |
| `GET` | `/orders` | Lists orders for current user.

 | `Authorization: Bearer <JWT>` | `[{"id": 1, ...}]` |
| `POST` | `/orders` | Creates a new order.

 | `Authorization: Bearer <JWT>` | `{"order_id": 99, ...}` |
| `DELETE` | `/orders/{id}` | Deletes an order.

 | `Authorization: Bearer <JWT>` | `{"message": "Deleted"}` |

---

## 3. End-to-End Service Involvement in Basic Flows

### Flow 1: Signup / Account Creation

When a new user signs up with email, password, and profile info:

```
Client ──> [ IAM Service ] ──(Sync HTTP or Event)──> [ User Service ]
                  │
                  └──(Admin/Sync Call)─────────────> [ authz Service ]

```

1. 
**Client** calls `POST /auth/register` on **IAM Service** with credentials and profile details.


2. 
**IAM Service** hashes the password, creates the `users_auth` record (`user_id = "user-123"`), and generates the user ID.


3. 
**IAM Service** triggers **User Service** (`POST /profiles` or via Kafka event `UserRegistered`) to create the profile row linked to `user-123`.


4. 
**IAM Service / Admin Service** calls **`authz` Service** (`POST /v1/principals/roles`) to bind `user-123` to default roles (e.g., `Customer` or `Viewer`).



* 
**Involvement:** IAM (Primary), User Service (Profile creation), `authz` (Default role mapping).



---

### Flow 2: User Login

When an existing user logs in:

```
Client ──> [ IAM Service ] ──> (Returns JWT)

```

1. 
**Client** calls `POST /auth/login` on **IAM Service** with email and password.


2. 
**IAM Service** verifies credentials against stored hash and issues a signed JWT containing `sub: "user-123"`.



* 
**Involvement:** **IAM Service only.** (`authz`, User Service, and Resource Service have **0 involvement**).



---

### Flow 3: Fetching Profile (`GET /profiles/me`)

When a logged-in user views their profile:

```
Client ──(Bearer JWT)──> [ User Service ] ──(Local DB Lookup)──> Returns Profile

```

1. 
**Client** sends `GET /profiles/me` with `Authorization: Bearer <JWT>` to **User Service**.


2. 
**User Service** verifies the JWT signature locally in CPU memory using IAM’s Public Key (**0 network calls to IAM**).


3. 
**User Service** extracts `sub` (`user-123`) and queries its local `user_profiles` database.



* 
**Involvement:** **User Service only.** (IAM is verified locally via Public Key; `authz` and Resource Service have **0 involvement**).



---

### Flow 4: Resource Access (`POST /orders`)

When a logged-in user tries to create an order:

```
Client ──(Bearer JWT)──> [ Resource Service ] ──(gRPC IsAllowed)──> [ authz Service ]

```

1. 
**Client** calls `POST /orders` with `Authorization: Bearer <JWT>` on **Resource Service**.


2. 
**Resource Service** verifies JWT locally (0 network calls to IAM) and extracts `user_id = "user-123"`.


3. **Resource Service** makes **1 network call** to **`authz` Service**:
> 
> `IsAllowed(principal="user-123", resource="orders", action="create")` 
> 
> 


4. 
**`authz` Service** checks its rules and responds: `{"allowed": true}`.


5. 
**Resource Service** executes the business logic and returns `201 Created`.



* 
**Involvement:** **Resource Service & `authz` Service.** (IAM network calls = **0**).



---

## 4. Summary Matrix

| Basic Flow | IAM Service | `authz` Service | User Service | Resource Service | Total Network Calls per Request |
| --- | --- | --- | --- | --- | --- |
| **Signup** | Creates credentials & `user_id` 

 | Assigns default roles 

 | Stores name/address profile 

 | None | Internal events/sync calls |
| **Login** | Validates password & issues JWT 

 | None 

 | None 

 | None | 1 (Client $\rightarrow$ IAM) |
| **Get Profile (`/me`)** | Public Key used for local JWT check 

 | None | Reads profile DB by `user_id` 

 | None | 1 (Client $\rightarrow$ User Service) |
| **Create Resource (`/orders`)** | Public Key used for local JWT check 

 | Evaluates policy (`IsAllowed`) 

 | None | Executes order business logic 

 | 1 (Resource Service $\rightarrow$ `authz`) 

 |