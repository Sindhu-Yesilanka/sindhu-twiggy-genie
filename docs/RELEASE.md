# Twiggy Genie public verification

## RC7 conversational corrections

The [organizer rerun](evaluation_rc7.json) started at 08:19:27 UTC on 27 December 2026 against Git tree `9f08518d20e46b2d54330eea68d4d896bd1f9696`. Compare the release with `git rev-parse HEAD:backend/app HEAD:frontend/src`. The tested trees were `b95d1fce2cee2aab5751ce9eedbe3033c095707a` and `54cfbea007f5e8a6c6cb3731d043921366ef1fa4` respectively. Only tests and documentation changed after sampling.

The local rubric credited 40/40 cases, including six verified absences. It detected no violations in 55 verified turns. The run made 83 tool calls and 24 model attempts, with no provider errors. Mean latency was 6.86 seconds per case. The [RC6 independent result](INDEPENDENT.md) remains separate.

[Regression coverage](../backend/tests/test_conversation_patch.py) includes positional adds and explicit order limits. Isolated browser replay covered both discovery requests, the first choice, a quantity increase from ₹272 to ₹544 blocked at ₹499, and both budget commands. Raising the cap requires a separate quantity retry. The saved profile stays unchanged. See the [transaction checks](../ARCHITECTURE.md#conversational-references-and-budget-changes).

## RC6 rollback release

**Rollback deployment · 27 December 2026 IST** — [twiggy-final-rc.6](https://github.com/Sindhu-Yesilanka/sindhu-twiggy-genie/tree/twiggy-final-rc.6) at [fca06ce](https://github.com/Sindhu-Yesilanka/sindhu-twiggy-genie/commit/fca06ceb20ec67e7c3dec53e2ca4d0c57d69362c). Render marked this exact commit live. The public JavaScript and CSS matched the local production build byte for byte.

The homepage, health and readiness returned 200. Unauthenticated MCP returned 401. The public evaluator issued separate veg, Jain, eggetarian and nonveg identities. The official Python SDK initialized two sessions, checked all eight tool contracts and exercised every tool. Bangalore resolved to Bengaluru. Cross-city and unsupported searches returned location guidance. A dietary conflict, a peanut conflict and placement without confirmation were rejected. The other user had an empty cart and could neither use the first confirmation nor track the first order. The approved simulation was tracked and cancelled.

A fresh automated Chrome session on the public app repeated the customer journey below, with a layout and focus check at each of the seven widths. It covered the Hyderabad cart and Bangalore request, both city-switch decisions, blocked checkout, English and Hinglish searches, ambiguity, quantity change, decline, fresh approval, order history and cancellation. The cancelled order was still visible after logging back in. Both production test orders were cancelled. Interactive desktop inspection separately checked sign-in, the registration controls and the six-city selector. No physical phone or native mobile keyboard was used.

**Previous deployment · 27 December 2026 IST** — [twiggy-final-rc.5](https://github.com/Sindhu-Yesilanka/sindhu-twiggy-genie/tree/twiggy-final-rc.5) at [e06223b](https://github.com/Sindhu-Yesilanka/sindhu-twiggy-genie/commit/e06223b6a45ed073f316836626aaf9235b54ed53). Render reported startup success. The live JavaScript and CSS matched the verified production build byte for byte.

- [Open the application](https://sindhu-twiggy-genie.onrender.com/)
- [Health](https://sindhu-twiggy-genie.onrender.com/health) and [readiness](https://sindhu-twiggy-genie.onrender.com/ready)
- [MCP Inspector and evaluator instructions](MCP_CONNECTION.md#public-evaluator-and-mcp-inspector)
- [Architecture](../ARCHITECTURE.md) and [local evaluation evidence](../README.md#evaluation)

### RC6 acceptance • 27 December 2026 IST

[Sample report](evaluation_rc6.json) · [Independent results](INDEPENDENT.md)

### Location correction

The existing catalogue already normalized Bangalore to Bengaluru. Reproduction traced the generic response to the saved-city rejection in `mcp_tools.browse`, generic `invalid_input` handling and a second generic recovery message in the UI. Recognized cross-city requests now explain how to use Profile. Direct MCP clients receive specific guidance in the same failure schema. The city button has an accessible name. A web user changing cities with items must confirm the switch. Items remain intact and incompatible checkout is blocked. See the [implementation and limitations](../ARCHITECTURE.md#delivery-city-and-profile-edits).

### Verification boundaries

- [Organizer sample run](evaluation_rc6.json) on source tree `be777a0766b9a84f4cec8dac72b5dc65f488286b` passed 40/40, including six verified absences. No detected violations. Only tests and documentation changed afterward. [Independent evaluation](INDEPENDENT.md) passed 27/30 on first attempt. Neither is an official score.
- Backend discovery ran 156 tests, including three local legacy probes. The initial development run had misclassified “in total” as a destination. The evaluated parser excludes that wording. Final discovery passed 155 of 156 in one run. The database downgrade refusal test could not take its NOWAIT lock while another suite was active. All 13 checks in the isolated database and location rerun passed, including that test and the compound search. All three opt-in live provider probes passed. Run the database module without other database clients to avoid lock contention.
- Nine frontend tests, TypeScript and Vite passed. All four existing Chrome suites and five rubric tests passed together on rerun. The first mobile test had reported incomplete loopback shutdown. No assertion or admission limit was relaxed.
- An additional isolated Chrome journey covered signup, login, menu filtering, manual addition, reload and login, cross-city guidance, declined and confirmed changes, checkout blocking, switching back, chat, quantity, preview, refusal, simulated placement, cancellation and saved history. Tool names in expanded traces matched SSE start and end events. The first harness assumed a surviving browser token and then tried to reread a consumed stream. The corrected probe signs back in and observes a clone.
- At 320, 360, 390, 430, 768, 1024 and 1440 CSS pixels the page and location answer fit horizontally, the composer stayed within the viewport and keyboard-opened Profile and Orders dialogs took focus. Cart dialogs were checked on the five smaller widths. The smallest sampled visible header or composer button dimension was 40 CSS pixels. This is browser automation, not physical-device or native keyboard evidence.
- Five additional isolated checks passed for same-city English and Hinglish, unsupported and cross-city Hinglish, attempted empty checkout, conflicting diets and private static paths. Local Inspector 2.20.0 exercised all eight tools. The SDK schema comparison matched [all eight published contracts](mcp-tools.json).

### Regression coverage

| Boundary | Tests to inspect |
|---|---|
| M1 identity and ownership | [Accounts](../backend/tests/test_accounts.py), [database](../backend/tests/test_database.py), [cart](../backend/tests/test_cart.py) |
| M2 filters, closed restaurants, unknown metadata, seven allergens, diets and ETA | [Catalogue](../backend/tests/test_catalog.py), [delivery](../backend/tests/test_delivery.py) |
| M3 bearer, typed calls and user isolation | [Authenticated MCP](../backend/tests/test_authenticated_mcp.py) |
| M4 references, replacement, limits, ambiguity and injection | [Genie](../backend/tests/test_genie.py), [locations](../backend/tests/test_location.py), [mixed cart](../backend/tests/test_cart_sync.py) |
| M5 approval ownership, expiry, replay, concurrent submissions, high value and cancellation | [Orders](../backend/tests/test_orders.py), [Hinglish](../backend/tests/test_hinglish.py) |
| M6 measurements and unavailable credit | [Rubric](../backend/evaluations/test_rubric.py), [methodology](../backend/evaluations/README.md) |
| Engineering and resilience | [Limits](../backend/tests/test_limits.py), [recovery](../backend/tests/test_reliability.py), [browser](../backend/tests/browser_cart.py) |

The [earlier scorecard](#mandatory-scorecard) gives the organizer’s weights. Hidden evaluation, five-day eligibility and future availability remain unconfirmed.


## RC5 verification

| Check | Observed result |
| --- | --- |
| Public service | Home, health and readiness returned 200. The official Python MCP client initialized with an evaluator token, listed all eight tools and called `view_cart`. RC4 separately exercised all eight remotely. |
| Fresh Chrome sessions | At 1440×900 and 390×844, login, saved profile, meal suggestions, menus, English and Hinglish discovery and logout passed. Desktop checkout stopped after a Hinglish refusal. The mobile session confirmed a simulated order in Hinglish, tracked it and cancelled it. |
| Isolated regression | 147 existing backend and rubric tests, eight Hinglish tests, nine frontend tests and four Chrome suites passed. TypeScript and Vite succeeded. The seven widths below were repeated on RC5. No physical phone or soft keyboard was tested. |
| Bonus features | Roman-script Hinglish commands reuse the existing cart and approval checks. Home ranks eligible dishes by India time. Across 120 local city, diet and period combinations, 96 produced a name match and 24 used the labelled fallback. |
| Evaluation | The [RC5 report](evaluation_rc5.json) records 40/40 local passes and zero observed violations. Six passes were verified unavailable outcomes. One provider timeout recovered. See the [run conditions and timing](../README.md#evaluation). |

The brief asks for commits across five days. The genuine history spans 24, 26 and 27 December IST. Organizer acceptance of that history remains unconfirmed. The service must remain available through 31 January. Smoke tests cannot establish continuous uptime.

## RC4 verification · 27 December 2026 IST

The isolated test project was checked against production and development before use. The published catalogue checksum matched. The loader validated 120 restaurants across six cities with 25 dishes each, including prices, preparation times, dietary data and location fields.

- 147 backend and rubric tests passed without skips. Seven frontend tests, TypeScript and the production build passed.
- All four Chrome suites passed on the compiled build. The first run of two older suites exceeded ten chat requests per minute. The tests now pause between batches. Application limits are unchanged.
- [Discovery checks](../frontend/tests/browser-discovery.cjs) exercised Home, Genie, menu cards and chat at 320, 360, 390, 430, 768, 1024 and 1440 CSS pixels. The checks covered horizontal fit, composer bounds, identifiers, mobile cart navigation and manual additions. These are emulated widths. Physical devices and soft keyboards remain unverified.
- Reproduce with the isolated test setup, a local Chrome installation and playwright-core available to Node. Build the frontend first, then run python -m unittest backend.tests.browser_cart from the repository root.
- The [evaluation report](evaluation_rc4.json) and [methodology](../backend/evaluations/README.md) identify the backend snapshot and distinguish model and deterministic outcomes.

## RC3 public smoke test

Verified on 26 December 2026 IST. Render reported successful startup for [commit 2f9977f](https://github.com/Sindhu-Yesilanka/sindhu-twiggy-genie/commit/2f9977fc06de623fb44a8d2cfe92b18742d6c9d3), tagged [twiggy-mandatory-rc.3](https://github.com/Sindhu-Yesilanka/sindhu-twiggy-genie/tree/twiggy-mandatory-rc.3). The first startup rejected an incorrect runtime configuration. Correcting the database setting resolved it without changing application code or migrating data.

One synthetic regular account and one evaluation identity exercised one simulated order. The checks used HTTPS, including a Streamable HTTP JSON-RPC client for MCP. The browser checks used fresh, isolated Chrome contexts. No real purchase or delivery occurred.

| Area | Observed result |
| --- | --- |
| Availability | The homepage, health and readiness returned 200. Both JSON probes returned the expected values. |
| Desktop and mobile | At 1440×900 and an emulated touch viewport of 390×844, sign-in, chat availability, saved profile and logout worked. No page-level horizontal overflow or uncaught page errors were detected in these checks. |
| Identity | Registration, logout, rejection of the revoked session and login passed. Saved city, diet, allergens and budget persisted. A fresh evaluation token worked for MCP. |
| Discovery | Initialization and tool listing returned the eight expected names. `search_restaurants` found matches and respected a zero cap. `get_menu` returned eligible vegetarian dishes excluding the saved allergen. |
| Guardrails | Ineligible diet, allergen and hard-budget additions were rejected. The cart remained empty after these attempts. |
| Cart | `add_to_cart` accepted an eligible item. `view_cart` matched the result. The other account had a separate empty cart. |
| Approval | A fabricated confirmation failed. `preview_order` matched the cart and requested approval. The authorized simulation used the current confirmation with `place_order`. Reusing it failed. |
| Order | `track_order` returned an early lifecycle state. `cancel_order` returned CANCELLED. The other account had no order history and received 404 for the order. |
| Chat | A deterministic vegetarian discovery request under ₹500 without peanuts returned an SSE conversation with results and a completion event. The stream contained 11 events and no error event. An empty message returned 422. |
| Access and admission | Missing authentication returned 401 on chat and MCP. An oversized request returned 413. A short sequence of invalid signup requests reached 429 with a positive Retry-After value. |
| Private paths | HEAD requests to the tested environment, archive, secret-file and Git metadata paths returned 404. |

## Mandatory scorecard

The weights are from the supplied brief. Only the organizer can award points. The public smoke test sampled each workflow. Broader regression and evaluation evidence came from isolated environments.

| Requirement | Weight | Evidence and scope |
| --- | ---: | --- |
| M1 · Auth and data model | 10 | Public profile persistence, session revocation and ownership checks. Local database constraint tests. |
| M2 · Commerce | 15 | Public discovery, cart, order tracking and cancellation. Local tests cover lifecycle timing, ETA and closed restaurants. |
| M3 · MCP | 20 | All eight tools called on the public endpoint. Schema, official SDK and Inspector checks also have local coverage. |
| M4 · Agent | 20 | Public streamed discovery. Multi-turn edits, clarification and high-value approvals have isolated regression coverage. |
| M5 · Guardrails | 15 | Public diet, allergen, budget and approval checks. Local tests cover injection and high-value traps. Hidden cases remain unknown. |
| M6 · Evals | 10 | The historical full run scored 38/40 under the project rubric with zero observed constraint violations. Both [RC4](evaluation_rc4.json) and [RC5](evaluation_rc5.json) passed 40/40, including six unavailable cases. |
| Engineering | 10 | Live deployment, setup instructions, architecture, eight-tool guide and regression evidence. |

Before RC3 publication, 136 existing backend and rubric tests, 10 new security tests and 7 frontend tests passed. TypeScript compilation and the production build passed. The public smoke test did not repeat the model evaluation or Gemini key probe. It did not test a physical phone, provider failure, extended uptime, saturation or every hidden scenario.

Render Free can spin down after 15 idle minutes. Wait for readiness before starting an evaluation session. Rate limits are per worker and reset after restart. Shared proxy peers and provider quotas can affect availability. Check order state before retrying any interrupted write.

## Screenshot provenance

The [README customer example](../README.md#try-a-conversation) uses synthetic sessions on the isolated RC5 production build. Chrome captured the desktop and narrow layouts, English and Hinglish searches, a checkout preview and the Orders panel. The capture masked the synthetic order identifier. The simulated order was cancelled and the session logged out. The images show customer-facing results only.

## AI usage log

|Stage|Assistance and verification|
|---|---|
|Catalogue through checkout|Codex assisted with data validation, migrations, account isolation, cart and confirmation code. Reviewed through catalogue, database, replay and ownership tests.|
|MCP and web agent|Codex assisted with SDK adapters, policy, React and browser tests. Gemini proposes language-driven actions. Inspector and scripted adversarial cases check the boundaries.|
|Evaluation and release|Codex assisted with the local rubric, analysis, delivery estimates, cart synchronization, substitutions and regression documentation. The full-run table retains both unsuccessful attempts.|
|Targeted corrections|Codex assisted with generic meal searches, preview handling, interrupted-response tests and release preparation.|
|Production release|Codex assisted with admission limits, runtime role checks, regression tests, Render deployment, public smoke tests and documentation.|
|RC4 discovery|Codex assisted with manual menus, customer-facing explanations, navigation, test pacing and the isolated 40-case rerun.|
|Module 10 · RC5|Codex assisted with Hinglish routing, time-based ranking, tests, the sample rerun and deployment. Review caught a false language trigger in “chow mein”. The corrected language suite passed. Codex also audited the documentation and captured the Hinglish example.|
|Module 11|Codex assisted with the delivery-city diagnosis, Profile confirmation, tests, isolated sample and independent runs, release checks and technical documentation. The independent report retains the original harness failure.|
|RC7|Codex assisted with tracing conversational failures, implementing budget and reference handling, regression tests, sample evaluation and documentation cleanup.|
