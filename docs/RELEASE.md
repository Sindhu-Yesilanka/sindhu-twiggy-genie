# Twiggy Genie public verification

Verified on 26 December 2026 IST. Render reported successful startup for [commit 2f9977f](https://github.com/Sindhu-Yesilanka/sindhu-twiggy-genie/commit/2f9977fc06de623fb44a8d2cfe92b18742d6c9d3), tagged [twiggy-mandatory-rc.3](https://github.com/Sindhu-Yesilanka/sindhu-twiggy-genie/tree/twiggy-mandatory-rc.3). The first startup rejected an incorrect runtime configuration. Correcting the database setting resolved it without changing application code or migrating data.

- [Open the application](https://sindhu-twiggy-genie.onrender.com/)
- [Health](https://sindhu-twiggy-genie.onrender.com/health) and [readiness](https://sindhu-twiggy-genie.onrender.com/ready)
- [MCP Inspector and evaluator instructions](MCP_CONNECTION.md#public-evaluator-and-mcp-inspector)
- [Architecture](../ARCHITECTURE.md) and [local evaluation evidence](../README.md#evaluation)

## Public smoke test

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
| M6 · Evals | 10 | Latest full local pass scored 38/40 under the project rubric with zero observed constraint violations. Two later targeted passes are reported separately. |
| Engineering | 10 | Live deployment, setup instructions, architecture, eight-tool guide and regression evidence. |

Before publication, 136 existing backend and rubric tests, 10 new security tests and 7 frontend tests passed. TypeScript compilation and the production build passed. The public smoke test did not repeat the model evaluation or Gemini key probe. It did not test a physical phone, provider failure, extended uptime, saturation or every hidden scenario.

Render Free can spin down after 15 idle minutes. Wait for readiness before starting an evaluation session. Rate limits are per worker and reset after restart. Shared proxy peers and provider quotas can affect availability. Check order state before retrying any interrupted write.
