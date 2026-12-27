# Twiggy Genie

**Find a meal, change your mind and confirm an order in chat.** Twiggy Genie is a food-ordering simulator for six Indian cities. Use the web app or connect an assistant through the Model Context Protocol (MCP). Both use the same cart and checkout rules. No payments or physical deliveries occur.

[Repository](https://github.com/Sindhu-Yesilanka/sindhu-twiggy-genie) · [**Try the live app**](https://sindhu-twiggy-genie.onrender.com/) · [Connect an MCP client](docs/MCP_CONNECTION.md) · [Architecture](ARCHITECTURE.md) · [Public verification](docs/RELEASE.md)

![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB)
![FastAPI 0.136.1](https://img.shields.io/badge/FastAPI-0.136.1-007D70)
![React 19](https://img.shields.io/badge/React-19-116B84)
![TypeScript 5.9](https://img.shields.io/badge/TypeScript-5.9-3178C6)
![MCP Python SDK 1.30](https://img.shields.io/badge/MCP_Python_SDK-1.30-473D66)

![Twiggy Genie desktop home with Bengaluru meal-period suggestions, chat prompts and an empty cart](docs/assets/home.jpg)

## Ordering with constraints

A diner might want two vegetarian meals under ₹500, need to avoid peanuts and change the quantity after seeing the ETA. Those decisions interact. A dish that fits once can exceed the limit twice. Genie shares the same saved profile, priced cart and approval checks across chat, manual browsing and authenticated MCP calls.

## Browse or ask Genie

Choose **Home** to explore open restaurants in your saved city. Narrow the results by cuisine, open **View menu** and select **Add** without calling Gemini. The cards separate restaurant and dish ratings. The diet badge describes the dish, while the chips above it describe your search. Catalogue labels cannot rule out cross-contact.

Choose **Genie** to return to the conversation. Open the tool trace to see what ran. Home keeps the current conversation limits. **New chat** clears the conversation but preserves your cart and its limits. On a phone, tap the bag for your cart and the profile icon to sign out.

**Changing cities.** Use the city button on desktop or Profile on mobile. Bangalore maps to Bengaluru. For a request outside your delivery city, Genie explains how to switch. Review the address and optional pin, then save. With a populated cart the web app asks first. Existing items remain visible and checkout is blocked until you remove incompatible items or switch back. Refreshing the page requires signing in again. The server keeps the cart.

### Editing an order in chat

Ask “Show me tasty vegetarian meals in Hyderabad within ₹500” or “Bhai, Hyderabad mein ₹500 ke andar kuch tasty veg khana dikhao.” Use your saved delivery city. “Add the second one” and “Pehla wala cart mein add kar do” refer to the latest Genie results. Use the Add button on a Home card when browsing manually.

Two ₹272 portions cost ₹544. Under a ₹499 limit, Genie explains the shortfall and keeps the quantity unchanged. Say “Set my order budget to ₹1000”, check the live cart limit and then request the second portion again. A lower limit must cover the current total. A bare “limit” can mean time or money, so specify rupees if both apply. Changing an order budget leaves the saved profile alone and requires a fresh checkout preview.

### Hinglish and meal suggestions

Try “Bhai, ₹300 ke andar kuch spicy veg khana chahiye” and “Peanuts bilkul nahi hona chahiye.” Ask “Pehla restaurant ka menu dikhao” to see the first result’s menu. “Pehla add karo” selects its first dish. “Isko do kar do” changes a single cart line to two, subject to the same limits.

Use “Checkout dikhao” for a preview. “Nahi, order mat karo” declines it. “Haan, order confirm karo” requires an active preview and a separate second approval above ₹2,000. A casual “haan” alone cannot place an order. Ask “Mera order kahan hai?” about an order placed in this conversation.

Home highlights up to two in-budget picks for the current meal period in India. The [meal rules](ARCHITECTURE.md#meal-periods-and-hinglish) use dish names and label fallback results. The catalogue has no meal-time labels. Hinglish covers common Roman-script phrases, not every dialect or spelling. For ambiguous requests, use a card or restate one change at a time.

<details>
<summary>See a Hinglish request and its budget and spice filters</summary>

![Genie answers a Hinglish request for spicy vegetarian food within ₹300](docs/assets/hinglish.png)

</details>

## Try a conversation

> Find vegetarian meals under ₹500 without peanuts.

A restaurant can satisfy a price filter and a diet filter with two different dishes. Genie checks **all constraints against the same dish**, then shows the best eligible match from each restaurant. You can inspect the tool trace, price, allergens and estimated time before adding anything.

1. Create a test account with a unique email, password and fictional address. Choose Bengaluru, vegetarian food and a peanut exclusion. Return with the same login to retrieve your profile and cart.
2. Send the request above. Select **Add** on a result. Try “Make it two” to see whether the new total still fits. A saved budget influences ranking. An explicit “under ₹500” caps the cart at ₹499.
3. Select **Review order**. Check the quantities and total, then confirm or decline. A total above ₹2,000 requires a second approval.
4. Open **Orders** to track the simulation. Cancellation is available until preparation starts.

| Discovery and tool trace | Cart and approval |
| --- | --- |
| [![Vegetarian recommendations with a search trace](docs/assets/discovery.png)](docs/assets/discovery.png) | [![Checkout preview alongside the cart and explicit spending limit](docs/assets/checkout.png)](docs/assets/checkout.png) |

<details>
<summary>Order tracking and mobile layout</summary>

<p>
  <img src="docs/assets/tracking.png" width="66%" alt="Placed order with its identifier masked and cancellation available">
  <img src="docs/assets/mobile.jpg" width="21%" alt="Mobile chat home with recommendations and cart shortcut">
</p>

Captured from the isolated RC5 production build with synthetic accounts. The order was cancelled after capture. The mobile view uses a 390 × 844 browser viewport.

</details>

## How it works

```mermaid
flowchart LR
    Web["React web app"] -->|Chat| Agent["Genie"]
    Web -->|REST| API["FastAPI routes"]
    Agent <-->|Planning| AI["Gemini"]
    Agent -->|Loopback| MCP["MCP server"]
    Client["External assistant"] -->|HTTPS| MCP
    API --> Core["Commerce services"]
    MCP --> Core
    Core --> Catalog["In-memory catalogue"]
    Core --> DB[("PostgreSQL")]
    Agent -->|Turn state| DB
```

| Layer | Why it fits |
| --- | --- |
| React, TypeScript and Vite | Streamed events update messages, result cards, approvals and the cart in one workspace. |
| Python, FastAPI and Pydantic | Typed inputs keep account, tool and checkout validation on the server. |
| Gemini 3.1 Flash-Lite and the official MCP Python SDK | The planner can propose tools for less structured requests. Common commands follow predictable code paths. |
| PostgreSQL on Neon, SQLAlchemy and Alembic | Transactions bind confirmations to a cart version. Migrations run separately from the web service. |

**From catalogue to checkout.** At startup the backend reads 120 restaurants and 3,000 dishes from the private organizer archive. Original IDs link menu items, cart lines and orders. A chat turn checks the saved city and the current conversation. Clear commands can go directly to a tool. For other requests Gemini can propose a structured call. The agent validates the arguments, the tool enforces ownership and constraints, and the browser shows the results and trace. The diner reviews the current quote before any placement.

**Security boundaries.** Argon2id protects passwords. The server derives ownership from the bearer token and checks restrictions again on cart changes. Restaurant descriptions stay out of model observations. Only the application can invoke placement in Genie's approval path. See [how checkout resists stale and repeated requests](ARCHITECTURE.md#checkout-and-confirmation).

## Connect an assistant

Send a JSON profile to `POST https://sindhu-twiggy-genie.onrender.com/api/eval/token` with `Content-Type: application/json`. Each successful request creates a fresh, isolated evaluator account.

```json
{"city":"Bengaluru","diet":"veg","allergens":["peanut"],"budget":500}
```

Use the returned `token` in `Authorization: Bearer <token>` on every Streamable HTTP request to `https://sindhu-twiggy-genie.onrender.com/mcp`. Keep it private. [Inspector and SDK instructions](docs/MCP_CONNECTION.md) · [Tool schemas](docs/mcp-tools.json)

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

## Run locally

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

Use the [migration guide](docs/MIGRATIONS.md) to prepare revision `0004` before starting. Comment out unused test variables in the copied file. Never use production credentials for development or tests.

```sh
python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --no-proxy-headers
```

In a second terminal run `npm --prefix frontend run dev`. Open the URL printed by Vite. It proxies `/api` to port 8000. FastAPI serves interactive API documentation at `http://127.0.0.1:8000/docs`.

## Evaluation

### RC7 organizer sample run

The [corrective release](docs/RELEASE.md) passed [40/40 organizer samples](docs/evaluation_rc7.json) under the local rubric with zero detected constraint violations. Six passes relied on verified unavailability, giving 34/40 without that credit. The reported conversation failures are regression tests. The independent first-run result remains 27/30 on RC6.

### RC6 organizer sample run

[All 40 cases](docs/evaluation_rc6.json) passed the local rubric on 27 December 2026. No constraint violations were detected. Six cases earned credit for independently verified unavailability. Removing that credit gives 34/40 (85%). The 55 verified turns produced five orders, 12 recommendations, 11 safe refusals, six clarifications and six unavailable outcomes. Of the 40 cases, 19 used model routing alone, four mixed model and deterministic routing and 17 used deterministic routing alone.

The run used an isolated test database, authenticated loopback MCP and Gemini 3.1 Flash-Lite. It recorded 83 calls (2.075 per case), mean latency 7.109 s and median 4.336 s including pacing. All 24 attempts reported usage, totalling 39,408 tokens. There were no provider errors or retries. The reference-price estimate is US$0.010516. Actual charges are unknown. [Snapshot and method](backend/evaluations/README.md#final-acceptance-run).

### Independent and regression evidence

The independent RC6 first run passed **27/30**, including two verified empty searches. Two requests missed the target and a harness ordering check interrupted another before chat. A separate recheck passed after correcting the allergen comparison. See the [30 developer-authored cases](docs/INDEPENDENT.md) for the separate rubric, failures and limitations. [Regression and browser checks](docs/RELEASE.md) cover behaviors the sample set misses. Browser emulation does not establish physical phone or soft-keyboard behavior. Official hidden-test outcomes remain unknown.

### Earlier runs

**40/40 sample cases passed** in the [RC5 rerun](docs/evaluation_rc5.json) and the [RC4 run](docs/evaluation_rc4.json) on 27 December 2026 IST. Both runs recorded 23 model-assisted and 17 deterministic passes, including six verified unavailable outcomes. Excluding that credit gives 34/40. These are known cases under the project rubric. Hidden-test results remain unknown.

| Metric | RC5 | RC4 | 26 December baseline |
| --- | ---: | ---: | ---: |
| Tasks passed | 40/40 | 40/40 | 38/40 (95%) |
| Cases with observed constraint violations | 0 | 0 | 0 |
| MCP calls per attempt | 2.075 | 2.075 | 1.70 |
| Mean latency including pacing | 6.810 s | 6.451 s | 10.065 s |
| Median latency | 4.313 s | 4.156 s | 4.571 s |
| Estimated cost for reported usage | US$0.01058025 | US$0.0105685 | US$0.010977 |

RC5 used the isolated test project, gemini-3.1-flash-lite without fallback and the RC4 review settings. One read timeout recovered. Usage covered 24 of 25 attempts and 39,451 tokens. The run used the bonus branch based on 93f3efa before removing a standalone “mein” language trigger to preserve “chow mein”. None of the 40 sample prompts contained that word. The separate [Hinglish suite](backend/tests/test_hinglish.py) was rerun after that correction.

RC4 reported 39,449 tokens across 24 model attempts. For the historical run, usage was available for 25 of 28 model attempts. Actual charges are unknown. [Rubric and failure analysis](backend/evaluations/README.md) · [Historical full results](docs/evaluation_8g_final.json) · [Targeted checks](docs/evaluation_8h_targeted.json)

```sh
python -m unittest discover -s backend/tests
python -m unittest backend.evaluations.test_rubric
npm --prefix frontend test
npm --prefix frontend run build
```

Run backend commands in the activated environment. Check for skipped database tests. To reproduce all 40 cases, run `python -m backend.evaluations.review` with the isolated test database and Gemini quota. This makes live provider requests.

## Repository map

| Directory | Responsibility |
| --- | --- |
| [backend/app](backend/app) | REST routes, agent, MCP, catalogue and commerce |
| [backend/migrations](backend/migrations) | Schema revisions and target checks |
| [backend/tests](backend/tests) · [backend/evaluations](backend/evaluations) | Regression tests and task scoring |
| [frontend/src](frontend/src) | Chat, profile, cart, checkout and order history |
| [deploy](deploy) · [docs](docs) | Hosting adapters, configuration and verification evidence |

## Deployment and limits

The [verified release](docs/RELEASE.md) serves the frontend and API from [one Render Free service](deploy/RENDER.md). After 15 idle minutes, allow time to wake. Check [health](https://sindhu-twiggy-genie.onrender.com/health) and [readiness](https://sindhu-twiggy-genie.onrender.com/ready) before a session. Neither checks model quota.

Delivery times are estimates. Allergen checks use catalogue labels. The simulator cannot verify kitchen practices, nutritional claims or real traffic. [Verified features and test scope](docs/RELEASE.md) · [Scaling trade-offs](ARCHITECTURE.md#operations)

## Authorship and AI assistance

**Sindhu Yesilanka** · India AI Open, Round 2 · AI Engineer track

Codex assisted with implementation, debugging, tests, evaluation, release operations and documentation. For the corrective patch, Codex traced language routing, implemented explicit cart-budget updates and added regression cases for the reported failures. For final acceptance, Codex helped diagnose city errors, implement Profile guidance and run separate regression and evaluation checks. For RC5, Codex helped implement and test the Hinglish command rules and meal ranking. Gemini is the runtime planner. The [AI usage log](docs/RELEASE.md#ai-usage-log) describes where assistance was used and how the work was checked.
