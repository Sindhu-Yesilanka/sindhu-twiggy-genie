# Twiggy Genie

**[Open the live app](https://sindhu-twiggy-genie.onrender.com/) · [Connect an MCP client](docs/MCP_CONNECTION.md) · [Architecture](ARCHITECTURE.md) · [Evaluation](#evaluation) · [Local setup](#run-locally)**

**Remote MCP** · `https://sindhu-twiggy-genie.onrender.com/mcp` · Streamable HTTP with a per-user bearer token

Twiggy Genie is an AI food-ordering simulator for six Indian cities. Browse menus, ask Genie in English or Hinglish, or connect a compatible MCP client. All three paths share one account’s cart, restrictions and checkout rules. No payments or deliveries occur.

**RC7** · [40/40 organizer samples](docs/evaluation_rc7.json) under the local rubric, including six verified unavailable outcomes. Zero detected constraint violations. [MCP Inspector](#connect-an-assistant) discovered all eight tools remotely.

React · TypeScript · Python · FastAPI · Gemini · MCP · Neon PostgreSQL · Render

![Twiggy Genie home showing meal suggestions, restaurant browsing and the cart](docs/assets/home.jpg)

## Try a conversation

1. Register with a unique email, a password of at least eight characters and a fictional address. Choose Hyderabad, vegetarian food, a peanut exclusion and a default budget. Use the same credentials to sign back in. There is no shared test password.
2. On **Home**, filter by cuisine, open **View menu** and choose **Add**. Switch to **Genie** to edit the same cart. On narrow screens, tap the bag to see it.
3. Try the examples below individually in the indicated context. Inspect the matched dishes, applied filters and expandable tool trace.
4. Choose **Review order**, check the total and explicitly confirm or decline. Open **Orders** to track the simulation or cancel before preparation starts.

| Customer request | What to check |
|---|---|
| “Show tasty vegetarian meals in Hyderabad within 500 rupees” or “Bhai, Hyderabad mein ₹500 ke andar kuch tasty veg khana dikhao.” | Both searches use the saved peanut exclusion and the same inclusive ceiling. |
| “Peanuts bilkul nahi hona chahiye.” | The restriction applies to eligible dishes. |
| “Pehla wala cart mein add kar do.” | The first displayed choice supplies the dish reference. |
| “Isko do kar do.” | With one cart line, two ₹272 portions cost ₹544. A ₹499 limit blocks the edit and leaves the cart unchanged. |
| “Increase my current order budget to ₹1000.” | The cart limit changes. Retry the quantity edit separately. |
| “Checkout dikhao” then “Haan, order confirm karo.” | Review the preview first. Reply to that preview only if you approve. |

| Discovery and tool trace | Cart and confirmation |
|---|---|
| ![Search results and tool trace](docs/assets/discovery.png) | ![Cart and checkout preview](docs/assets/checkout.png) |

<details>
<summary>Hinglish and mobile screenshots</summary>

![Hinglish discovery with spice and price filters](docs/assets/hinglish.png)

<img src="docs/assets/mobile.jpg" width="300" alt="Mobile ordering layout">

[Capture details](docs/RELEASE.md#screenshot-provenance) · Screenshots use synthetic accounts and illustrate the interface. They predate RC7.

</details>

## What customers can control

- **Discovery.** City, cuisine, restaurant rating and ETA narrow the search. Price, diet, allergens and spice must match the same dish. Cards distinguish restaurant and dish ratings and show catalogue evidence for the recommendation.
- **Conversation.** English and common Roman-script Hinglish commands refer to recent choices. Genie can change quantities, suggest substitutions and ask for clarification when a reference is ambiguous. Streaming replies expose the operations behind each result.
- **Budget and delivery.** A saved budget guides ranking. An explicit “under ₹500” sets a strict ₹499 order limit. Changing the temporary cap leaves the profile intact. Switching cities requires confirmation with a populated cart, and an incompatible cart cannot check out.
- **Continuity.** Profiles, carts and simulated orders persist across logins. A new chat preserves the cart and its limits. Manual browsing works without a model call.

## Competition requirements

India AI Open Round 2 weights the project and AI technical walkthrough equally at 50% each. Core and bonus points together are capped at 100. **Marks below are available maxima, not awarded scores.** The organizer’s 15 hidden ordering tasks include allergen, budget and injected-text traps. Their results are unknown.

Status describes feature coverage. See [Evaluation](#evaluation) for test results.

- ✅ **Implemented** — required functionality exists.
- ⚠️ **Partially implemented** — some required functionality is missing.
- ❌ **Not implemented** — functionality is absent.

| Category | Maximum | Status | Implementation and evidence |
|---|---:|:---:|---|
| M1 · Authentication and data model | 10 | ✅ | [Registration and login](backend/app/accounts.py), address, diet, allergens and default budget. [Persistent carts and orders](ARCHITECTURE.md#persistence-model) belong to individual accounts. |
| M2 · Commerce API | 15 | ✅ | [Organizer catalogue](backend/app/catalog.py), filtered search, menus, cart edits and [simulated checkout](backend/app/commerce.py). ETA combines preparation and distance-based travel. Closed restaurants cannot take orders. Tracking and cancellation follow the lifecycle below. |
| M3 · MCP server | 20 | ✅ | [Eight typed input and output contracts](docs/mcp-tools.json), remote bearer authentication, evaluator tokens, confirmation-protected placement and Inspector discovery. |
| M4 · Genie agent quality | 20 | ✅ | [Shared MCP tools](backend/app/genie.py), natural-language discovery, contextual selection, quantity changes, substitutions, clarification, live cart, [checkout preview and explicit approval](ARCHITECTURE.md#checkout-and-confirmation). |
| M5 · Backend guardrails | 15 | ✅ | [Server checks](#security-and-guardrails) enforce ownership, diet, allergens, limits and one-use approvals. Untrusted descriptions are excluded from planning. |
| M6 · Evaluations | 10 | ✅ | [Reproducible runner](backend/evaluations/review.py) scores all 40 sample intents and records calls, latency, usage and violations. |
| Engineering and deployment | 10 | ✅ | [Public source](https://github.com/Sindhu-Yesilanka/sindhu-twiggy-genie), [deployment](deploy/RENDER.md), README, [design](ARCHITECTURE.md), [configuration](.env.example), [tests](backend/tests) and [AI disclosure](#authorship-and-ai-assistance). |
| **Core total** | **100** | | |
| Bonus opportunity | Up to 30 | | Feature coverage below. |

The simulator advances through `PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED`. Cancellation is available in the first two states.

| Optional category | Status | Coverage |
|---|:---:|---|
| Good to have | ✅ | Streaming replies and readable tool traces let diners inspect execution. |
| Good to have | ❌ | No inferred preferences from past orders or automatic order-status updates pushed into chat. Tracking is available on request. |
| Bonus · Hinglish | ✅ | [Conversational ordering](backend/tests/test_hinglish.py) includes discovery, edits and approval in common Roman-script phrases. |
| Bonus · Time of day | ✅ | [Home](frontend/src/meals.ts) suggests up to two in-budget picks for the current Indian Standard Time meal period. Dish-name heuristics and labelled fallbacks cover missing meal tags. |
| Other bonus options | ❌ | No weather integration, voice input/output or shared-link group orders. |

## Evaluation

[RC7 application source](https://github.com/Sindhu-Yesilanka/sindhu-twiggy-genie/tree/eea3bcba440f4d88f72ccc7bb6313f6142bfa09a) · [Recorded results](docs/evaluation_rc7.json) · [Source identifiers](docs/RELEASE.md#rc7-conversational-corrections) · [Method and rubric](backend/evaluations/README.md)

| Metric | Final result |
|---|---:|
| Organizer sample intents | 40 |
| Successful intents | 40/40 |
| Task success rate | 100% |
| Detected constraint violations | 0 |
| Without six verified-unavailability credits | 34/40 (85%) |
| Mean MCP calls per task | 2.075 (83 total) |
| Mean / median latency per task | 6.8622 s / 4.656 s |
| Estimated model cost for the run | US$0.01054125 |
| Reported tokens | 39,425 (38,877 input, 548 output) |
| [Independent developer-authored evaluation](docs/INDEPENDENT.md) · RC6 only | 27/30 (90%) |

The local rubric checks the requested outcome, including justified refusals, clarifications and verified absence of eligible food. Five cases placed simulated orders. Latency covers whole tasks across 55 verified turns. All 24 model attempts reported usage. Actual billing is unknown.

**Regression limits.** Across multiple runs, 165 distinct backend tests passed at least once. The final targeted 54-test run recorded **four errors and two failures** across four tests. Two cleanup operations lost database connectivity and two responses lacked expected search or cart events. The two failed assertions received HTTP 503 instead of 200 during evaluator token issuance and order cancellation. The missing events remain unexplained. The six reported conversational cases passed in the deployed RC7 browser replay.

## Connect an assistant

**Production endpoint** · `https://sindhu-twiggy-genie.onrender.com/mcp`

### Verified MCP Inspector integration

In the developer’s manual remote check, **MCP Inspector v2.21.0** initialized an authenticated Streamable HTTP session, listed all eight tools and executed `search_restaurants`. It returned **19 Hyderabad restaurant matches**. The returned dishes satisfied the vegetarian and ₹500 constraints, and none listed peanut as an allergen. Zero violations were observed in that search. Availability can change.

The remote Inspector check covered discovery. [Local Inspector v2.20.0 and official Python SDK checks](docs/RELEASE.md) separately exercised all eight tools. A complete remote Inspector checkout and Claude or Codex client compatibility are unverified.

### Obtain a test token

Send `POST https://sindhu-twiggy-genie.onrender.com/api/eval/token` with `Content-Type: application/json`. Each success creates a fresh isolated evaluator account and returns `{"token":"<token>"}`. This account is separate from a browser signup.

```powershell
$base = "https://sindhu-twiggy-genie.onrender.com"
$body = '{"city":"Hyderabad","diet":"veg","allergens":["peanut"],"budget":500}'
$session = Invoke-RestMethod -Method Post -Uri "$base/api/eval/token" -ContentType "application/json" -Body $body
```

| [Profile field](backend/app/account_schemas.py) | Accepted values |
|---|---|
| `city` (required) | Bengaluru, Chennai, Delhi, Hyderabad, Mumbai or Pune. Bangalore maps to Bengaluru. |
| `diet` (required) | `veg`, `jain`, `eggetarian`, `nonveg` |
| `allergens` | Array of catalogue labels. Canonical values are `dairy`, `gluten`, `soy`, `peanut`, `tree_nut`, `egg`, `shellfish`. Defaults to `[]`. |
| `budget` | Integer rupees from 0 through 2,147,483,647. Defaults to 500. Use `max_total` for a hard spending limit. |

1. Start a trusted local Inspector with `npx --package=@modelcontextprotocol/inspector@2.21.0 mcp-inspector --web`. Use its private launch link and local proxy.
2. Select **Streamable HTTP**, enter the production endpoint without a trailing slash and set `Authorization: Bearer <token>` using the private `$session.token` value. In a Bearer-only field enter just the value. The server uses pre-issued tokens without automatic OAuth dynamic client registration.
3. Choose **Connect → Tools → List Tools**. Run `search_restaurants` with `{"city":"Hyderabad","requested_diet":"veg","allergens":["peanut"],"max_total":500,"limit":20}`. Use returned IDs for subsequent calls.
4. Disconnect, clear the header and revoke the session with an authenticated `POST /api/auth/logout`. See [connection and cleanup instructions](docs/MCP_CONNECTION.md).

| Tool | Purpose |
| --- | --- |
| `search_restaurants` | Find open restaurants with a dish matching the user's constraints. |
| `get_menu` | List eligible dishes and estimates for one restaurant. |
| `add_to_cart` | Add, set a quantity, remove or replace a line. |
| `view_cart` | Reprice the cart and identify conflicts. |
| `preview_order` | Issue a short-lived confirmation for the current cart. |
| `place_order` | Redeem an approved preview or request extra approval. |
| `track_order` | Read an owned order or recover an uncertain placement. |
| `cancel_order` | Cancel an owned order before preparation. |

## Architecture

```mermaid
flowchart TD
    UI["React + TypeScript"] <-->|REST and streaming chat| API["FastAPI on Render"]
    API -->|Chat| Agent["Genie orchestration"]
    Agent <-->|Optional planning| Model["Gemini"]
    Agent -->|Loopback bearer| MCP["Authenticated Streamable HTTP /mcp"]
    Client["External MCP client"] -->|Bearer| MCP
    API -->|Manual ordering| Service["Shared search and commerce services"]
    Agent -->|Explicit budget edit| Service
    MCP -->|Eight typed tools| Service
    Service --> Catalog["Organizer catalogue in memory"]
    Service --> Rules["Deterministic eligibility and checkout checks"]
    Rules --> Orders["Simulated order lifecycle"]
    Orders --> DB[("Neon PostgreSQL")]
    Service --> DB
    API -->|Profiles and conversation state| DB
```

Genie resolves supported commands from conversation state and calls only the tools required for the action. For less structured requests Gemini proposes typed arguments. The orchestrator validates them and uses structured results to update the cart or explain a rejection. Eligible transient model errors allow up to three attempts per step. If a write response is lost, Genie checks existing state before retrying an uncertain operation.

| Technology | Role and rationale |
|---|---|
| React, TypeScript, Vite | Typed stream events keep chat, results, checkout and responsive cart views consistent. Vite builds the browser bundle. |
| Python 3.12, FastAPI, Pydantic | One backend validates requests and streams responses while sharing domain logic with MCP. |
| Gemini 3.1 Flash-Lite, official Python MCP SDK | Model planning handles flexible phrasing. Typed MCP contracts let external clients use the same services. |
| PostgreSQL on Neon, SQLAlchemy, Alembic | Transaction locks protect cart versions and approvals. Explicit migrations separate schema changes from web startup. |
| Render | One service hosts the application, API and MCP endpoint, keeping browser calls on the same origin. |
| Python unittest, HTTPX, Playwright with Chrome, Node test runner | Isolated service tests, API checks, browser journeys and frontend stream tests exercise different failure modes. |

[Architecture details](ARCHITECTURE.md) cover data models, sequence diagrams, security boundaries and engineering trade-offs.

## Security and guardrails

- **Identity.** Argon2id protects passwords. The server derives account ownership from bearer sessions and scopes cart, confirmation and order lookups to the caller. Keep keys server-side and tokens out of URLs, logs and screenshots.
- **Requests.** Typed inputs and [request limits](backend/app/limits.py) reject malformed or oversized requests. The body limit is 1 MiB. Process-local throttles protect signup, login and evaluator token creation. Respect `Retry-After` on HTTP 429.
- **Commerce.** Backend code checks the delivery city, opening status, diet, allergens and total against active limits. A model-generated item edit cannot relax a cart cap. Explicit budget updates revalidate populated carts and invalidate stale approvals. With an empty cart, the cap remains in chat until an item is added.
- **Untrusted text.** Restaurant descriptions are excluded from model observations. Gemini can propose actions but cannot call placement directly or override server validation.
- **Consent.** [Checkout](ARCHITECTURE.md#checkout-and-confirmation) validates an expiring confirmation ID against the owner, profile and cart snapshot under lock. Consumed or stale IDs cannot be replayed. Above ₹2,000 the first approval issues a replacement ID for a second explicit decision. External assistants must obtain genuine human consent before submitting each approval. A valid token alone cannot establish intent.

## Run locally

```sh
git clone https://github.com/Sindhu-Yesilanka/sindhu-twiggy-genie.git
cd sindhu-twiggy-genie
```

From the repository root, use Python 3.12, Node.js 26 with npm, a direct Neon development database and a server-side Gemini key for model routes. Integration tests and evaluation need a separate Neon test project. Obtain the v1 ZIP privately from the organizer and place it at `data/raw/1797832421911-twiggy_genie_v1.zip`. Check its [expected SHA-256](deploy/RENDER.md#prepare-privately).

**Windows PowerShell**

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
if (!(Test-Path .env)) { Copy-Item .env.example .env }
Get-FileHash data/raw/1797832421911-twiggy_genie_v1.zip -Algorithm SHA256
```

**Linux Bash**

```bash
python3.12 -m venv .venv
source .venv/bin/activate
test -e .env || cp .env.example .env
sha256sum data/raw/1797832421911-twiggy_genie_v1.zip
```

**Both platforms**

```sh
python -m pip install -r backend/requirements-test.txt
npm --prefix frontend ci --include=dev
```

Edit the ignored root `.env` privately. [The template](.env.example) includes token lifetimes and loopback defaults.

| Setting | Local value |
| --- | --- |
| `DATABASE_URL` | `<direct development URL>` |
| `TEST_DATABASE_URL` | `<separate direct test URL>` for integration tests |
| `APP_MIGRATION_IDENTITY`, `TEST_MIGRATION_IDENTITY` | Independently verified `<project>/<tenant>/<database>` for each migration target |
| `GEMINI_API_KEY`, `GEMINI_MODEL` | `<server-only key>` and `gemini-3.1-flash-lite` |
| `GENIE_MCP_URL` | `http://127.0.0.1:8000/mcp` |

Follow the [migration safeguards](docs/MIGRATIONS.md) to confirm both project identities. Never use production credentials. On approved fresh databases only, prepare revision `0004` with the isolated test target first.

```sh
python -m alembic -c backend/alembic.ini -x target=test upgrade head
python -m alembic -c backend/alembic.ini -x target=app upgrade head
```

Start the API. It reads 120 restaurants and 3,000 dishes from the private archive at startup, preserving organizer IDs. Keep the archive and credentials out of Git.

```sh
python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --no-proxy-headers
```

In a second terminal run `npm --prefix frontend run dev`. Open the URL printed by Vite. It proxies `/api` to port 8000. FastAPI serves interactive API documentation at `http://127.0.0.1:8000/docs`.

### Automated tests and evaluation

Run from the repository root with the Python environment active. Check for skipped integration tests. The final command runs all 40 organizer cases against the isolated test project and consumes Gemini quota.

```sh
python -m unittest discover -s backend/tests
python -m unittest backend.evaluations.test_rubric
npm --prefix frontend test
npm --prefix frontend run build
python -m backend.evaluations.review
```

## Repository map

| Directory | Responsibility |
| --- | --- |
| [backend/app](backend/app) | REST routes, agent, MCP, catalogue and commerce |
| [backend/migrations](backend/migrations) | Schema revisions and target checks |
| [backend/tests](backend/tests) · [backend/evaluations](backend/evaluations) | Regression tests and task scoring |
| [frontend/src](frontend/src) | Chat, profile, cart, checkout and order history |
| [deploy](deploy) · [docs](docs) | Hosting adapters, configuration and verification evidence |

## Known limitations

- Backend regression verification remains incomplete. The [targeted run](#evaluation) recorded intermittent HTTP 503 responses from `POST /api/eval/token` and order cancellation, database connection errors and missing response events.

- Render Free can take time to wake after idle periods. [Health](https://sindhu-twiggy-genie.onrender.com/health) and [readiness](https://sindhu-twiggy-genie.onrender.com/ready) do not measure Gemini availability or quota.
- Hinglish coverage varies by spelling and phrase. Telugu is unsupported. Meal timing is heuristic, and catalogue allergen labels cannot rule out cross-contact.
- Browser checks cover desktop and emulated narrow layouts. Physical devices and native mobile keyboards were not verified.

## Authorship and AI assistance

**Sindhu Yesilanka** · India AI Open Round 2 · AI Engineer track

Codex assisted with implementation, debugging, regression tests, evaluation, deployment checks and documentation. Gemini provides runtime planning. The [AI usage log](docs/RELEASE.md#ai-usage-log) records how the work was checked.

The competition asks the author to confirm personally that the repository is public, includes README.md and ARCHITECTURE.md, and that they built the project and understand every line. This declaration is made through the submission form.
