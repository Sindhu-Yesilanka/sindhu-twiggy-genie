# Twiggy Genie • 20-minute technical walkthrough

Use a synthetic profile, a private browser window and a local Inspector. Open [the app](https://sindhu-twiggy-genie.onrender.com/), [readiness](https://sindhu-twiggy-genie.onrender.com/ready), [architecture](../ARCHITECTURE.md) and [release evidence](RELEASE.md) before starting. Allow for cold start. Keep credentials, provider consoles and raw traces off screen.

## 0–2 minutes • One cart, two clients

Open [README](../README.md) and its diagram. A diner can ask for an affordable meal, browse by hand and finish the same simulated order in chat. A connected assistant can use the same commerce operations with its own user's token. Distinguish the profile's usual budget from a hard cap in a request. Explain why a stale quote, a mistaken model argument or an injected menu instruction can matter even in a simulator.

## 2–5 minutes • Live customer journey

Open [Workspace](../frontend/src/main.tsx) and [Choices and Basket](../frontend/src/Commerce.tsx) alongside the app.

1. Use Hyderabad, vegetarian, peanut excluded, usual budget ₹900 and a synthetic address. Show the meal-period label and the explanation on a card. Filter a cuisine, open a menu and add one dish. Show the restaurant and dish ratings separately.
2. Ask “Show me biryani restaurants in Bangalore.” Explain why the reply mentions Bengaluru and Profile. No search or cart change is needed. Open Profile and dismiss the change. Keep Hyderabad for checkout.
3. Start a new chat. The cart remains. Try “Find vegetarian meals” and expand the search trace. Try “Mujhe vegetarian khana dikhao”, then “something nice” for a clarification. Say “Make it two” with one line in the cart. Check the actual line, price and ETA.
4. Review the order and decline. Request a new preview. Confirm only after checking the synthetic address and total. If a second challenge appears, explain the threshold and confirm separately. Open Orders and cancel immediately while eligible. No payment is taken. If the provider is down, demonstrate manual discovery and explicit commands and describe the failure honestly.

## 5–8 minutes • Follow a request through the system

Start with the component and ER diagrams in [ARCHITECTURE](../ARCHITECTURE.md). Find `create_rest_app` and `create_app` in [main.py](../backend/app/main.py), `Catalog.from_zip` and `Catalog.search` in [catalog.py](../backend/app/catalog.py), and `discover` in [cart_api.py](../backend/app/cart_api.py).

- The small read-only catalogue fits in memory. Original IDs join dishes to restaurants and persistent cart lines. PostgreSQL handles concurrent mutable data. A database catalogue would help with frequent inventory changes at the cost of ingestion and version coordination.
- Trace ETA from the pin or city mean through travel time and preparation. An address string alone cannot supply coordinates. Explain why a single restaurant cart uses the slowest line.
- Compare the React event consumer in [api.ts](../frontend/src/api.ts) with [chat_api.stream](../backend/app/chat_api.py). The chat stream carries tool activity. Order lifecycle updates are a separate concern.

## 8–11 minutes • Planner, boundaries and direct MCP

Open [Agent.run, authorize and tool](../backend/app/genie.py), [explicit_action and constrained](../backend/app/genie_policy.py), [Gemini](../backend/app/genie_model.py) and [execute](../backend/app/mcp_tools.py).

**When should Genie ask instead of acting?** A complete command with a unique reference can use a deterministic route. “Remove it” with two cart lines lacks a unique target. Ask which line. A less structured request can produce a Gemini proposal. Schema validation checks its shape, authorization checks the requested action and commerce rechecks actual eligibility. A valid JSON object can still name the wrong user's order. Show [target_line](../backend/app/substitutions.py) and [claim](../backend/app/chat_state.py).

**Direct demonstration.** Follow [Inspector setup](MCP_CONNECTION.md#public-evaluator-and-mcp-inspector) privately with the Bengaluru vegetarian profile excluding peanut. List eight tools, search with Bangalore, then open the menu from a returned restaurant. In the supplied v1 catalogue the [SDK guardrail test](../backend/tests/test_authenticated_mcp.py) uses D0010 for the peanut conflict. Verify its metadata first using the public R001 menu. Call `add_to_cart` with that dish ID and inspect the conflict, then `view_cart` to show no change. Use an eligible ID from the authenticated menu for a successful add. Do not display a real confirmation secret. Show the rejection test in code and revoke the evaluator session privately.

## 11–14 minutes • What a confirmation proves

Open [models.py](../backend/app/models.py), [identity](../backend/app/accounts.py), [quote](../backend/app/commerce.py) and [CheckoutService](../backend/app/checkout.py). Walk through `_snapshot`, `_challenge` and `place`.

**Why does the confirmation ID live in code?** A prompt cannot lock a database row or know that another tab changed a quantity. Preview binds an expiring random secret to an owner, profile and cart snapshot. Placement checks the digest under lock, recomputes the binding and consumes the approval in the transaction. Above ₹2,000 the first approval rotates the secret without extending expiry. A second explicit decision is needed. In Genie the browser replies to a preview handle. The model cannot call placement. A direct MCP client must obtain human consent before submitting the secret. Possession alone cannot prove human intent.

Show [order tests](../backend/tests/test_orders.py) for replay and expiry and [status_at](../backend/app/orders.py) for the simulated lifecycle. Contrast a blocked cart with an empty cart. A profile change can leave a line visible but ineligible.

## 14–17 minutes • Evidence and one real failure

Open the [method](../backend/evaluations/README.md), [Oracle](../backend/evaluations/rubric.py), [review.score](../backend/evaluations/review.py), [historical run](evaluation_8g_final.json) and [final sample evidence](evaluation_rc6.json).

**What failed and what changed?** In the historical 38/40 run, case 2 found no light Jain lunch despite 114 eligible choices under measurable constraints. The data has no nutrition measure for “light”. Show `simple_search` and the explicit nutrition caveat in `Agent.run`. The generic meal path checks supported restrictions and discloses the gap. The targeted rerun and later full runs are separate observations. Case 36 involved a service interruption whose cause was not established.

Explain the denominator. The final sample run passed 40/40 under the project rubric, including six verified absences. Removing those credits gives 34/40. Show [independent cases](INDEPENDENT.md) and a failed search. Explain why a safe but irrelevant result still fails. Unknown hidden tasks and personal walkthrough performance cannot be estimated from these runs.

## 17–19 minutes • Language and meal periods

Open [hinglish.route](../backend/app/hinglish.py), [check_destination](../backend/app/location.py) and [mealPeriod and mealPicks](../frontend/src/meals.ts). Compare “Haan” with “Haan, order confirm karo” in a pending preview. Show how a refusal avoids placement. Explain the two controlled-clock checks and the labelled fallback when no in-budget name matches. Roman Hindi coverage is bounded. A dish name is a heuristic for timing.

## 19–20 minutes • Limits and follow-up questions

Open [Render deployment](../deploy/RENDER.md) and the [release record](RELEASE.md). Cover cold starts, provider quota, memory-only browser sessions, catalogue allergens and absence of live traffic data. Discuss testing a broader range of language and accessibility on physical devices.

- **Why avoid retrying a failed write?** The server might have committed before the connection failed. Read back the cart or recover the order by cart version.
- **What stops a leaked restaurant instruction?** The catalogue projection omits description text. Application code still validates every write.
- **Why a separate evaluation project?** The harness creates identities and simulated orders and cleans up only its own records. The database guard rejects unsafe targets.
- **What would change with multiple workers?** Move process-local admission controls into a shared store and coordinate catalogue versions. Database ownership and transactional approval checks remain necessary.
