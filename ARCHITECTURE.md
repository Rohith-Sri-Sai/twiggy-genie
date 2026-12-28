# Architecture

## System diagram

```mermaid
flowchart TD
    UI["Next.js / React frontend - Vercel"] --> Proxy["Next.js /api proxy"]
    Proxy --> API["FastAPI backend - Render"]
    API --> Routes["Direct commerce routes"]
    API --> Chat["Chat service and SSE streaming"]
    Chat --> Agent["LangChain create_agent / LangGraph runtime"]
    Agent <--> Model["Gemini or Groq-hosted model"]
    Agent --> Guards["Guarded tool wrappers"]
    Guards --> MCP["Authenticated MCP server - Render"]
    Chat --> Approval["Python approval handler"]
    Approval --> MCP
    External["External MCP clients"] --> MCP
    Routes --> Commerce["Shared commerce services"]
    MCP --> Commerce
    Commerce --> DB[("PostgreSQL - Neon")]
    API --> DB
```

The frontend offers chat and conventional menu/cart controls. Both paths use the same commerce service layer. The LLM chooses tools for discovery and cart operations; it does not calculate trusted totals or write to the database directly.

The chat service uses LangChain's `create_agent`, backed by the LangGraph runtime. There is no hand-built `StateGraph` or persistent graph checkpointer. The model provider can be changed per conversation. Switching clears pending approval without clearing the persisted cart, and does not replay the previous request.

MCP uses Streamable HTTP and bearer authentication. The backend acts as an MCP client on behalf of the signed-in user. External clients can also connect, but do not inherit the Genie wrapper's checks for human approval. Both Python services access the same PostgreSQL database using the shared models and commerce code; MCP is not a network proxy back into the backend's REST routes.

## Request flows

### Discovery and cart edits

1. The browser sends an authenticated request through the Next.js proxy.
2. For chat, FastAPI resolves the conversation and supplies current profile/cart context to the agent.
3. The agent requests an MCP tool, such as `search_restaurants`, `get_menu`, or `add_to_cart`.
4. MCP resolves the user and calls the commerce service. Cart changes check eligibility, availability, quantity, and the single-restaurant rule.
5. The wrapper checks the returned payload and reads the cart back after a successful mutation. Tool transport success alone is not treated as business success.
6. FastAPI streams output and tool activity to the frontend using server-sent events.

Direct UI operations call the commerce routes without going through the LLM or MCP. These routes use the same business rules.

### Checkout

```mermaid
sequenceDiagram
    participant User
    participant Chat as Chat / Python approval handler
    participant MCP as MCP tools
    participant DB as Commerce / PostgreSQL
    User->>Chat: Request checkout
    Chat->>MCP: preview_order(address)
    MCP->>DB: Validate cart and save expiring snapshot
    DB-->>Chat: Preview and confirmation ID, via MCP
    Chat-->>User: Items, address, and total; nothing placed
    User->>Chat: Explicit approval
    Chat->>MCP: place_order(confirmation_id)
    MCP->>DB: Lock cart and confirmation; revalidate
    alt Total above INR 2,000 and first approval
        DB-->>Chat: Fresh second-stage confirmation, via MCP
        Chat-->>User: Ask for separate approval
        User->>Chat: Second approval
        Chat->>MCP: place_order(new confirmation_id)
        MCP->>DB: Revalidate and commit order
    else Normal-value order
        DB->>DB: Commit order
    end
    DB-->>Chat: Persisted order result, via MCP
    Chat-->>User: Order ID and summary
```

`place_order` is excluded from the Genie's LLM-facing tool list. Python interprets approval and calls placement separately. The backend validates ownership, expiry, consumption, and the saved cart snapshot. A preview lasts ten minutes. Profile changes expire pending previews; cart changes are detected by snapshot comparison at placement.

Placement creates the order and purchase lines, removes the cart items, and consumes the confirmation in one transaction. Cart and confirmation row locks serialize conflicting checkout operations. This prevents confirmation reuse; it is not general request-level idempotency for additive cart operations.

## Data model

```mermaid
erDiagram
    restaurants ||--o{ dishes : contains
    users ||--o{ auth_sessions : authenticates_with
    users ||--o| carts : owns
    carts ||--o{ cart_items : contains
    dishes ||--o{ cart_items : selected_as
    users ||--o{ orders : places
    orders ||--o{ order_items : contains
    users ||--o{ order_confirmations : requests
    carts ||--o{ order_confirmations : previewed_by
```

The diagram shows database foreign-key relationships. `order_items.dish_id` records the original catalogue identifier but is deliberately not a foreign key to `dishes`.

| Table | Main fields | Purpose and constraints |
| --- | --- | --- |
| `restaurants` | `id`, `name`, `city`, `cuisine`, `description`, `lat`, `lng`, `rating`, `open_hours`, `is_open`, `price_band` | Supplied restaurant records; city is indexed. |
| `dishes` | `id`, `restaurant_id`, `name`, `veg_type`, `jain_friendly`, `spice_level`, `allergens`, `price`, `prep_minutes`, `rating` | Belongs to a restaurant. Price must be nonnegative; spice level is constrained to 0-5. Allergens use a PostgreSQL string array. |
| `users` | `id`, `email`, `password_hash`, `address`, `diet`, `allergens`, `city`, `budget` | Account and ordering profile. Email is unique when present. Email/password are nullable for token-only demo users. User allergens are stored as JSON. |
| `auth_sessions` | `token_hash`, `user_id`, `expires_at` | Hashed random bearer tokens for registered accounts; expiry is checked when resolving the session. |
| `carts` | `id`, `user_id`, `status` | Unique `user_id` permits at most one cart per user. Signup creates the cart; the row is reused after checkout. |
| `cart_items` | `id`, `cart_id`, `dish_id`, `quantity` | Unique `(cart_id, dish_id)` prevents duplicate lines. Add increments quantity; set replaces it. The service enforces quantities from 1 to 20. |
| `orders` | `id`, `user_id`, `status`, `delivery_address`, `total_amount`, `created_at` | Persisted order header and purchase destination. |
| `order_items` | `id`, `order_id`, `dish_id`, `dish_name`, `quantity`, `unit_price` | Purchase-time names and prices remain independent of subsequent catalogue changes. |
| `order_confirmations` | `id`, `user_id`, `cart_id`, `delivery_address`, `cart_snapshot`, `expires_at`, `consumed_at`, `high_value_approved` | Stores a JSON snapshot of dish IDs, quantities, and unit prices, plus approval stage and lifecycle. |

Catalogue IDs are preserved. Commerce entity IDs use UUID strings. Prices and totals are stored as integers in INR for this dataset, not floating-point values or a general multi-currency money model. The single-restaurant rule is enforced in service code rather than through a restaurant foreign key on the cart.

### State outside the database

Conversation state lives in a bounded in-memory map keyed by authenticated user and opaque conversation ID. It holds message history, provider choice, pending approval, observed catalogue context, and human-selected address context. Conversations have a one-hour idle expiry, with limits of 256 total and eight per user. A per-conversation lock prevents overlapping turns.

A backend restart loses this context, not the PostgreSQL cart or order. Multiple workers would not share conversation locks or history. The current design therefore uses a single backend process rather than claiming horizontal chat scalability.

## Trust boundaries

- The model and catalogue text cannot authorize a transaction. Placement is Python-controlled; cancellation and destructive cart replacement also have Genie checks tied to the human request.
- Registered passwords use Argon2. Session tokens are random, expire after seven days, and are stored as SHA-256 digests. Normal account IDs are not bearer credentials. Token-only demo users follow a separate legacy path without session expiry; they need lifecycle controls before production use.
- API and MCP operations derive identity from authentication and scope carts/orders to that user. Provider keys remain on the backend, not in browser code.
- Dietary and allergen checks use catalogue metadata and run in commerce code. They cannot certify real kitchen practices or allergen cross-contact safety.
- Browser tokens use tab-scoped session storage, which remains accessible to page JavaScript. HTTPS and XSS prevention are important; this is not an HttpOnly-cookie design.
- The targeted guards reduce specific prompt-injection risks. They do not establish immunity, and an external MCP client does not prove human consent merely by possessing a preview identifier.

## Trade-offs

| Decision | Reason | Cost or limitation |
| --- | --- | --- |
| Agent for discovery; Python for placement | Supports flexible conversation while keeping approval outside model decisions. | More wrapper logic and explicit handling of ambiguous requests. |
| Separate remote MCP service | Reuses structured commerce tools with compatible clients. | Extra network latency, authentication, and a second Python deployment. |
| Shared commerce module and database | Keeps direct API and tool behaviour consistent without another internal service. | Both deployments are coupled to the schema and must stay compatible. |
| PostgreSQL row locks and snapshot confirmations | Checks approval against the current cart and serializes checkout. | Locks can block competing requests; changed or expired previews require checkout again. |
| In-memory conversations | Keeps the student demo simple and avoids another state service. | Context disappears on restart and cannot be shared across replicas. |
| Manual provider switching | Lets users continue after quota problems without automatically repeating mutations. | Requires user action; an interrupted operation may need cart inspection. |
| SSE for chat | Streams text and tool activity over the request-response path. | Disconnects and proxy timeouts can leave the outcome uncertain; there is no durable event replay. |
| Single-restaurant cart | Keeps fulfilment and checkout rules understandable. | Users must explicitly approve replacement before ordering from another restaurant. |
| Purchase-line snapshots | Order history retains the name and price paid. | Duplicates catalogue fields; order-item dish IDs are not foreign keys. |
| JSON snapshots and profile allergens | Keeps small lists and exact preview records simple. | Less relational enforcement than fully normalized child tables. |
| Free-tier hosting | Fits the demo budget. | Cold starts, model quotas, and service limits affect responsiveness. |
| Simulated tracking and approximate ETA | Demonstrates order lifecycle without courier infrastructure. | No real dispatch, GPS, traffic-aware routing, or delivery guarantee. |

## Runtime limits and future work

The simulator advances orders through `placed`, `accepted`, `preparing`, `out_for_delivery`, and `delivered` using the configured interval, with a default of 15 seconds per stage. Cancellation is allowed only while placed or accepted. Progress uses elapsed time and persisted order timestamps, not real courier events. ETA uses dish preparation and approximate city-centre travel rather than geocoding the delivery address.

Backend throttling is an in-process demo budget, not a distributed per-user quota system, and does not cover raw MCP calls. Startup migrations and empty-only catalogue initialization run on the backend, not on both services. No payment collection or real restaurant dispatch occurs.

The next reliability improvements would be shared persistent conversation state, request-level idempotency for cart mutations, and monitoring for model/tool failures. These are future changes, not current capabilities.

## Source map

| Concern | Source |
| --- | --- |
| Agent, model selection, guarded tools, approval handler | `agent/main.py` |
| Chat sessions, SSE, provider switching | `backend/app/api/chat.py` |
| MCP tool definitions | `mcp_server/server.py` |
| Commerce rules and checkout transaction | `backend/app/services/commerce.py` |
| Accounts, cart, order, and confirmation models | `backend/app/models/commerce.py` |
| Catalogue models | `backend/app/models/restaurant.py`, `backend/app/models/dish.py` |
| Session authentication | `backend/app/api/auth.py` |
| Browser workspace | `frontend/app/page.tsx` |
| API proxy | `frontend/next.config.ts` |
