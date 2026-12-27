# Twiggy Genie architecture

[Live app](https://sindhu-twiggy-genie.onrender.com/) · [Setup](README.md#run-locally) · [MCP contract](docs/MCP_CONNECTION.md) · [Verification](docs/RELEASE.md)

[Components](#component-architecture) · [Data model](#persistence-model) · [Discovery](#discovery-and-agent-orchestration) · [Checkout](#checkout-and-confirmation) · [Operations](#operations)

**One commerce implementation serves two clients.** Genie translates a conversation into calls to the same eight tools an external assistant can use. The server decides which dishes are eligible, what they cost and whether a confirmation is still valid. Orders are simulated.

## System context

```mermaid
flowchart LR
    Customer["Customer"] -->|Chat and cart| Web["Twiggy web app"]
    Customer -->|Conversation| Other["External MCP client"]
    Web <-->|REST and streamed chat| Service["Twiggy Genie service"]
    Other <-->|Authenticated Streamable HTTP| Service
    Service <-->|Planning when needed| Gemini["Gemini"]
    Service <-->|Account and order state| Neon[("Neon PostgreSQL")]
    ZIP["Organizer v1 archive"] -->|Startup| Service
```

The browser and external clients use bearer sessions. The web app can edit a cart directly over REST or through a chat turn. Both paths use the same account-scoped rows. An external client must use the same account's session to see that cart. A new evaluation token starts a new account.

## Component architecture

```mermaid
flowchart TD
    Browser["React workspace"] --> Guard["ASGI request guard"]
    Remote["External assistant"] --> Guard
    Guard --> Rest["Account, catalogue, cart and order routes"]
    Guard --> Chat["POST /api/chat"]
    Guard --> Transport["Authenticated /mcp"]
    Chat --> State["Claim and save turn"]
    Chat --> Agent["Genie policy and orchestrator"]
    Agent <-->|Optional proposal| Adapter["Gemini adapter"]
    Agent -->|Bearer over loopback HTTP| Guard
    Transport --> Tools["Typed MCP adapters"]
    Tools --> Commerce["Cart, checkout and order services"]
    Rest --> Commerce
    Tools --> Search["Search and menu queries"]
    Rest --> Search
    Search --> Memory["Read-only catalogue"]
    Commerce --> Memory
    Commerce --> Data[("PostgreSQL")]
    State --> Data
    Rest --> Data
```

### Browser

[React and TypeScript](frontend/src/main.tsx) keep the token, rendered turns and current preview in memory. A page reload requires a fresh login. The server retains the profile, cart and orders. [Account.tsx](frontend/src/Account.tsx) collects preferences. [Commerce.tsx](frontend/src/Commerce.tsx) renders recommendations, the cart, approval controls and order history.

### Manual discovery and explanations

Home and Genie share the same authenticated cart. [The cart router](backend/app/cart_api.py) resolves the owner before reading conversation limits. Home requests GET /api/cart/discover. The server uses the same browse function as search_restaurants, with a maximum of 100 restaurants. The client groups the already eligible results by cuisine. A restaurant selection adds restaurant_id and invokes the same filtered menu logic as get_menu. Manual browsing requires neither a provider call nor a simulated MCP trace.

POST /api/cart/items applies conversation limits when a conversation is supplied and rechecks the full proposed cart under the normal locks. GET /api/cart/facts supplies catalogue metadata for owned cart lines. Chat cards instead send an explicit selection to the agent. Identifiers travel on the wire, while the interface shows dish names. SSE result events add search criteria and menu context without changing MCP contracts. The UI combines those criteria with the profile and cart snapshot at request time. Older cards can go stale after a profile change. The write path validates current permissions again.

The fixed Home and Genie controls switch views without losing pending history. New chat clears conversational state in the client. The stored cart survives. A filtered menu describes individual options and cannot guarantee that a combined cart fits the cap or belongs to one restaurant.


[api.ts](frontend/src/api.ts) sends authenticated POST requests with Fetch and decodes server-sent events (SSE) from the response body. The UI renders tool progress, results, conflicts, previews and completion events. A missing completion event signals an interrupted stream. Focus changes and BroadcastChannel notifications trigger reconciliation with the server. A changed profile or cart version dismisses a pending preview.

### Meal periods and Hinglish

[Meal ranking](frontend/src/meals.ts) reads the browser clock with Intl.DateTimeFormat in Asia/Kolkata. Home checks the period on mount and every 30 seconds while active. A wrong device clock can affect ranking. These whole-word hints are heuristics for the best eligible dish per restaurant, not kitchen hours or ingredient claims.

| India time, end exclusive | Period | Dish-name words |
| --- | --- | --- |
| 05:00–11:00 | Breakfast | idli, dosa, paratha, vada |
| 11:00–15:00 | Lunch | thali, rice, biryani, dal |
| 15:00–18:00 | Evening snacks | chaat, roll, vada |
| 18:00–22:00 | Dinner | curry, dal, biryani, paneer |
| 22:00–05:00 | Late-night | roll, noodles, rice |

The server filters by city, open status, diet, allergens and active caps first. Within the selected cuisine, Home promotes at most two name matches within the profile budget, preserving backend order. Without a match it labels other in-budget results. With none in budget it shows no picks. Ordinary browsing can still show higher-priced dishes. No additional model call, API request or cart write is needed.

[Roman Hindi routing](backend/app/hinglish.py) runs after the input safety check. It maps whole commands to existing actions and resolves ordinal choices from prior results. Normalized discovery uses the same constraint extraction and planner. A model on this route can request only reads. Ambiguous exclusions need clarification. “Paneer ki jagah kuch aur dikhao” filters returned names for alternatives without editing the cart or asserting ingredient absence. “Isko kam spicy se replace karo” requests a validated swap. Approval still needs the matching pending reply, unexpired challenge and unchanged cart. Cancellation targets the order remembered in the conversation, subject to ownership and lifecycle checks.

[Boundary and fallback tests](frontend/tests/meals.test.mjs) cover IST transitions, midnight, quantity, empty inputs and budget limits. A separate local catalogue check exercised six cities × four diets × five periods with peanuts excluded and a ₹500 budget. Of 120 combinations, 96 had a name match and 24 used the in-budget fallback. [Chrome coverage](frontend/tests/browser-discovery.cjs) checks visible labels, card counts, Hinglish search and responsive navigation.

### Service boundaries

| Component | Responsibilities |
| --- | --- |
| [FastAPI factory](backend/app/main.py) | Load the catalogue during lifespan startup, initialize authentication and database access, and install REST routes, MCP and chat. |
| [Account routes](backend/app/accounts.py) | Create regular and evaluation identities, issue sessions and manage profiles. |
| [Chat endpoint](backend/app/chat_api.py) | Claim a turn, open an authenticated MCP session, run the agent and stream queued events. |
| [MCP transport](backend/app/mcp_http.py) and [tool adapters](backend/app/mcp_tools.py) | Check Host, Origin and bearer, expose schemas, validate arguments and dispatch to services. |
| [Catalogue](backend/app/catalog.py) and [commerce](backend/app/commerce.py) | Filter eligible dishes, estimate arrival, price carts and validate proposed mutations. |
| [Checkout](backend/app/checkout.py) and [orders](backend/app/orders.py) | Bind previews to state, consume approvals, persist snapshots and calculate lifecycle status. |

FastAPI and Pydantic give each boundary typed inputs. The official MCP Python SDK handles the stateless Streamable HTTP transport. Synchronous database and tool work runs in a thread pool on async paths. The loopback hop adds latency but exercises the same authentication and schemas as a remote client.

## Identity and isolation

- **Regular accounts** use normalized email and Argon2id password hashes. An evaluation account has a profile without email or password. Each successful `POST /api/eval/token` creates a separate identity.
- **Sessions** use opaque bearer tokens. [AuthService](backend/app/auth.py) stores SHA-256 digests and checks timestamps and revocation. Logout revokes the current token. The default regular and evaluation lifetimes are each 86,400 seconds.
- **Authorization** starts with exactly one Authorization header. The server derives the owner from the session. MCP authenticates before transport dispatch and checks the bearer again inside each tool transaction. Order lookups include the owner, even when the caller supplies an order ID.
- **Database scope** is separate from customer authorization. The deployed worker uses a limited runtime role. The application enforces customer ownership. Database keys, constraints and transactions protect structural consistency.

## Persistence model

The nine application tables below are defined in [models.py](backend/app/models.py). The diagram shows selected columns. Alembic tracks revision `0004` in a separate version table. Menu and restaurant IDs reference the loaded catalogue by their original values.

```mermaid
erDiagram
    direction LR
    USERS ||--o| PROFILES : has
    USERS ||--o{ AUTH_TOKENS : opens
    USERS ||--o| CARTS : owns
    CARTS ||--o{ CART_ITEMS : contains
    USERS ||--o{ CONVERSATIONS : starts
    USERS ||--o{ CONFIRMATIONS : authorizes
    USERS ||--o{ ORDERS : places
    ORDERS ||--o{ ORDER_ITEMS : records
    USERS {
        uuid id PK
        string account_type
        string email UK
        string password_hash
    }
    PROFILES {
        uuid user_id PK, FK
        string city
        string diet
        int budget
        timestamp updated_at
    }
    AUTH_TOKENS {
        uuid id PK
        uuid user_id FK
        bytes token_hash UK
        timestamp expires_at
        timestamp revoked_at
    }
    CARTS {
        uuid user_id PK, FK
        string restaurant_id
        bigint version
        bigint max_total
        int max_eta
    }
    CART_ITEMS {
        uuid user_id PK, FK
        string dish_id PK
        string restaurant_id FK
        int quantity
    }
    CONVERSATIONS {
        uuid id PK
        uuid user_id FK
        json context
        bytes pending
        uuid lease
        timestamp lease_until
    }
    CONFIRMATIONS {
        bytes digest PK
        uuid user_id FK
        bytes binding
        boolean extra_approval
        timestamp expires_at
        timestamp consumed_at
    }
    ORDERS {
        uuid id PK
        uuid user_id FK
        bigint cart_version
        json profile_snapshot
        bigint total
        timestamp placed_at
        timestamp cancelled_at
    }
    ORDER_ITEMS {
        uuid order_id PK, FK
        string dish_id PK
        string name
        int quantity
        int unit_price
    }
```

The composite foreign key from `cart_items(user_id, restaurant_id)` to `carts` prevents lines from spanning restaurants. Each cart line is unique by owner and dish. Orders are unique by owner and cart version. An order keeps its profile and line snapshots after the cart clears. Confirmations bind to a snapshot digest, with no direct order foreign key.

## Discovery and agent orchestration

```mermaid
sequenceDiagram
    participant UI as Web chat
    participant Agent as Genie
    participant AI as Gemini
    participant MCP as MCP server
    participant Catalog as Catalogue
    UI->>Agent: POST /api/chat
    Agent->>Agent: Authenticate and claim turn
    Agent-->>UI: Conversation event
    Agent->>MCP: Initialize with bearer
    Agent->>Agent: Normalize supported Hinglish and extract hard limits
    Agent->>MCP: List tools
    opt Needs planning
        Agent->>AI: Request and context
        AI-->>Agent: Proposed search
    end
    Agent->>Agent: Check schema and intent
    Agent-->>UI: Tool progress
    Agent->>MCP: search_restaurants
    MCP->>MCP: Apply profile and cart limits
    MCP->>Catalog: Filter and rank
    Catalog-->>MCP: Best matches
    MCP-->>Agent: Structured results
    Agent-->>UI: Cards and text via SSE
    Agent->>Agent: Save and release lease
    Agent-->>UI: Metrics and done
```

This sequence follows a successful search. Genie here includes the chat endpoint and the orchestrator. A request like “Find vegetarian meals under ₹500 without peanuts” takes the generic search path. Named foods can trigger model planning.

### What the model can decide

[Policy code](backend/app/genie_policy.py) extracts explicit limits and recognizes common commands. [Genie](backend/app/genie.py) handles direct edits, generic searches, recovery and approval replies. [Substitution rules](backend/app/substitutions.py) help resolve comparisons against the cart. Ambiguity can trigger a clarification instead of a mutation.

For other requests, the [Gemini adapter](backend/app/genie_model.py) disables automatic function execution. **External clients see eight tools. Gemini sees seven.** The model cannot select `place_order`. The orchestrator checks proposed calls against JSON Schema, user intent, active limits and duplicate-call signatures. It permits up to five planning iterations and twelve tool calls per turn. A clarification can stream only through a constrained set of question prefixes. Dish observations use selected fields and exclude untrusted restaurant descriptions.

### Conversational references and budget changes

After city validation, [simple_search](backend/app/genie_policy.py) ignores recognized location phrases and words such as “tasty” in its routing copy. The request still supplies the actual diet, allergen, spice, price and time constraints. A named dish or cuisine can still require Gemini. A diet label supplied as a nonexistent cuisine is removed when the user requested that diet. [route](backend/app/hinglish.py) resolves a bounded add command against the last Genie choices. Missing positions and ambiguous references lead to clarification. The ordinary authorization and version checks still run.

A profile budget influences ranking. A spending cap restricts the whole order. Ordinary MCP item operations combine caps by taking the stricter value. A model proposal therefore cannot raise an existing cart cap. Only a complete user command matched by [budget_command](backend/app/genie_policy.py) reaches [Agent.change_budget](backend/app/genie.py). An unspecified “limit” needs an existing money cap and no competing ETA limit. Relative or conflicting amounts need clarification.

Genie calls authenticated **view_cart** and checks the browser version when provided. With an empty cart the cap remains in the conversation until an addition binds it. With items present, [update_budget](backend/app/chat_state.py) reauthenticates the bearer and checks the owner and conversation lease. [CartService.set_order_budget](backend/app/commerce.py) runs under the existing profile lock, checks the cart version, recomputes every line and rolls back a blocked proposal. A changed cap increments the version even if the items stay identical. Reverting to a previous amount cannot revive a consumed or stale approval.

This is a server-side chat edit using the existing cart service. There is no budget-edit MCP tool. The trace shows the real cart read. A cart event supplies the committed quote to the browser. For an over-budget item edit, the rejected proposal supplies the total and cap in the existing MCP failure message. The UI retains the last valid cart. A new budget never retries a failed quantity change automatically.

### Delivery city and profile edits

[claim](backend/app/chat_state.py) reads the authenticated profile city for the current turn. After privacy checks and uncertain-write recovery, [Agent.run](backend/app/genie.py) checks [explicit destinations](backend/app/location.py) before language routing. The catalogue maps Bangalore, Bombay, Madras and New Delhi to canonical names. A clear mismatch returns Profile guidance without an invented tool trace. Unsupported names are recognized in bounded English and Roman Hindi patterns. Location language is heuristic and can miss unusual word order or mistake a regional dish name for a destination.

This precheck improves the explanation. The enforcement point remains [browse](backend/app/mcp_tools.py), which checks a supplied city against the current stored profile inside the tool transaction. [invoke](backend/app/mcp_http.py) maps a city exception to an existing failure object with an outside_city conflict. Genie displays the specific message instead of the generic item validation alert. This second check matters when the profile changes between planning and execution.

[Preferences](frontend/src/Account.tsx) clears an optional coordinate pin on a city edit. [Workspace](frontend/src/main.tsx) asks for confirmation before saving a different city with cart items. Dismissing the prompt sends no profile patch. The [profile route](backend/app/accounts.py) validates the city and address. It never deletes cart lines. Direct API clients must explicitly patch the profile themselves. [quote](backend/app/commerce.py) recalculates conflicts and suppresses incompatible ETA estimates. Checkout revalidates the current profile and refuses blocked carts. A separate browsing city would require reconciling two delivery contexts and their quotes.

### Catalogue and estimates

The server reads the restaurant and dish JSON files from the v1 ZIP into memory once per worker, preserving organizer IDs. The 120 restaurants and 3,000 dishes are small enough to scan without another indexing service. A catalogue change requires a consistent archive and worker restart.

1. The authenticated adapter applies the saved city, diet and allergens, then tightens them with applicable cart and request restrictions. Public browsing endpoints accept temporary filters for information only.
2. The search checks one dish against the full filter set. It excludes closed restaurants and enforces price, quantity, cuisine, spice, restaurant rating and time constraints when supplied.
3. It ranks within-budget results first, then higher dish rating, shorter ETA, lower total and dish ID. The best match for each restaurant survives.
4. The estimate adds preparation time to great-circle travel at 24 km/h, rounding travel minutes up. A saved delivery pin takes precedence over the city's mean restaurant coordinates. The slowest line determines cart ETA.

### Conversation state and failure handling

[Turn storage](backend/app/chat_state.py) uses short transactions around network work. A claim checks ownership, locks the conversation row and issues a 150-second lease. It clears persisted pending approval on claim. Saving requires the same owner and lease. Context and aggregate metrics are JSON. Pending approval is separately encrypted with Fernet using a session-derived key. A different login cannot resume that approval.

The agent work deadline is 110 seconds. MCP reads have a 30-second timeout and each Gemini attempt has a 25-second SDK timeout. The adapter allows up to three attempts per step for eligible transient failures before visible text streams. It honors bounded retry delays. Production has no configured fallback models.

If a mutation response is lost, Genie records uncertainty and tries to reconcile the cart or order on a later turn. An interrupted placement can be looked up by approved cart version. Never blindly replay an uncertain write. If state persistence fails, check the authenticated cart and order history before retrying.

## Checkout and confirmation

```mermaid
sequenceDiagram
    actor User
    participant UI as React
    participant Agent as Genie
    participant MCP as MCP tools
    participant DB as PostgreSQL
    User->>UI: Add a dish
    UI->>Agent: Chat turn
    Agent->>MCP: add_to_cart
    MCP->>DB: Lock and update cart
    MCP-->>Agent: New cart version
    Agent-->>UI: Cart event
    User->>UI: Review order
    UI->>Agent: Request preview
    Agent->>MCP: view_cart
    Agent->>MCP: preview_order
    MCP->>DB: Save bound digest
    MCP-->>Agent: Cart and secret ID
    Agent-->>UI: Preview and reply handle
    User->>UI: Confirm
    UI->>Agent: Yes and reply handle
    Agent->>MCP: Recheck cart
    Agent->>MCP: place_order
    MCP->>DB: Lock and check approval
    opt Total above ₹2,000
        MCP->>DB: Rotate approval
        MCP-->>Agent: Second challenge
        Agent-->>UI: New preview
        User->>UI: Approve again
        UI->>Agent: Yes and new handle
        Agent->>MCP: Recheck and place
        MCP->>DB: Verify second approval
    end
    MCP->>DB: Commit order and clear cart
    MCP-->>Agent: Simulated order
    Agent->>MCP: view_cart
    Agent-->>UI: Order and cart via SSE
```

This diagram follows a successful chat checkout. A quantity button can also call the cart REST API directly. The shared cart service locks the profile, checks a supplied version, reprices lines and validates the proposed cart before writing. A replacement changes the whole line in one transaction.

**Why keep confirmation in code?** The browser gets a reply handle. Genie holds the confirmation ID and matches the user's affirmative reply to the current preview, limits and cart version. The checkout service checks ownership, stage, expiry, consumption and a digest of the current cart and profile, including profile update time. A changed cart or profile requires a fresh preview. The default window is five minutes. The second challenge retains the original expiry.

External MCP clients receive the confirmation ID directly and must present the preview and collect consent themselves. Possession of a valid ID establishes protocol state. The server cannot observe a person's consent inside a third-party assistant.

## Order lifecycle

```mermaid
stateDiagram-v2
    [*] --> PLACED
    PLACED --> ACCEPTED
    ACCEPTED --> PREPARING
    PREPARING --> OUT_FOR_DELIVERY
    OUT_FOR_DELIVERY --> DELIVERED
    PLACED --> CANCELLED
    ACCEPTED --> CANCELLED
    CANCELLED --> [*]
    DELIVERED --> [*]
```

[Order status](backend/app/orders.py) is computed at read time. It advances at 10%, 25%, 75% and 100% of the original ETA, using a minimum duration of one minute. A recorded cancellation takes precedence. The open Orders panel polls active orders every 15 seconds. No delivery worker or push subscription is required, so a client may skip intermediate states between reads.

## Evaluation boundaries

The [repository map](README.md#repository-map) separates the live service, web client, test harness and deployment factory. [review.py](backend/evaluations/review.py) drives isolated FastAPI and authenticated MCP requests. [rubric.py](backend/evaluations/rubric.py) checks catalogue eligibility and expected outcomes independently of the model. Per-turn checks compare stream events with persisted state. Known samples, [separate developer probes](docs/INDEPENDENT.md) and browser regression tests answer different questions. A valid refusal can protect a user while a missed available recommendation still fails a discovery goal.

## Operations

```mermaid
flowchart TD
    Public["HTTPS clients"] --> Edge["Render TLS termination"]
    subgraph Render["Render Free web service"]
        Edge --> Web["Uvicorn • one worker"]
        Web --> Static["React build in frontend/dist"]
        Web --> App["FastAPI • REST, chat, MCP"]
        Secret["Private catalogue file"] -->|Decode and verify SHA-256| Archive["Temporary ZIP"]
        Archive --> App
        App -->|Loopback bearer| Web
    end
    App -->|Verified TLS and runtime role| PG[("Neon PostgreSQL")]
    App -->|Model requests| Provider["Gemini API"]
    Admin["Separate Alembic process"] -->|Migration role| PG
```

The [Render factory](deploy/render_app.py) checks the dedicated role, independent database identity, schema revision `0004` and catalogue checksum. Only the frontend build is mounted for static serving. The [migration process](docs/MIGRATIONS.md) runs separately. [Health](https://sindhu-twiggy-genie.onrender.com/health) checks catalogue liveness. [Readiness](https://sindhu-twiggy-genie.onrender.com/ready) checks database identity and revision. Neither verifies Gemini quota.

The [request guard](backend/app/limits.py) checks declared length and actual bytes, including chunked uploads, before dispatch. Each body is limited to 1 MiB. Responses stream through. Oversized requests return 413. Throttled requests return 429 with Retry-After. A lock protects up to 2,048 sliding windows. The worker allows one active chat per user, ten turns per minute per user and sixty MCP requests per minute per authenticated token. See [aggregate and public limits](deploy/RENDER.md#rc3-safeguards).

| Current choice | Consequence | Future option if load increases |
| --- | --- | --- |
| One worker and process-local counters | Restarts reset quotas. Proxy peers can be shared. Forwarded IP headers are ignored. | Use shared admission state and a trusted edge before scaling out. |
| In-memory catalogue | Simple deterministic search with one copy per worker. | Benchmark indexed search against the same eligibility and ranking tests. |
| Synchronous SQLAlchemy transactions on Neon | The pool allows three regular connections and two overflow connections per engine. | Revisit connection budgets before increasing worker count. |
| Free hosting and polling | Cold starts and shared compute can delay first responses. | Measure wake time and concurrency before changing hosting. |

These options are design considerations. The deployed service uses the [single-worker configuration](deploy/RENDER.md).
