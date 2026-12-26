# Twiggy Genie architecture

```mermaid
flowchart TD
  UI[React] -->|profile, cart, orders| API[FastAPI]
  UI -->|POST chat / streamed events| Genie[Genie orchestrator]
  Genie <-->|restricted planning| Model[Gemini]
  Genie -->|user bearer| MCP[Streamable HTTP /mcp]
  Client[External assistant] -->|user bearer| MCP
  API --> S[Commerce and checkout services]
  MCP --> S
  S --> Catalog[Validated v1 archive in memory]
  S --> PG[(PostgreSQL)]
  Genie --> PG
```

## State and trust

* A User owns a UserProfile, expiring AuthTokens, a Cart with CartItems, Conversations, Confirmations and Orders with OrderItems. See [ORM mappings](backend/app/models.py) and [schema history](backend/migrations/versions). Passwords use Argon2id. Token digests identify sessions. The server derives ownership from the bearer on each protected request.
* The catalogue loads once per worker. Original IDs connect mutable database rows to immutable menu records. This avoids a second catalogue importer and requires identical archive bytes on every worker. Keep raw descriptions out of model context. Authenticated discovery filters by profile and active restrictions. Public catalogue endpoints are informational.
* The profile can carry a pin in the address suffix ` [geo:latitude,longitude]`. Travel minutes are rounded up after dividing great-circle distance by 24 km/h and converting to minutes. Add dish prep time and use the slowest line for the cart. Without a pin use a labelled city estimate based on the mean restaurant coordinates. This keeps addressless test profiles usable. Traffic, routing and street geocoding are outside the simulation.
* The server reprices edits and checks diet, allergens, opening state and hard limits. The default profile budget signals preference. Explicit caps restrict the cart. Edits use versions to detect conflicts. Replacing a dish in one transaction avoids a partially applied remove/add sequence.
* Chat keeps scoped state between requests. Deterministic rules handle recognized commands and approvals. Gemini can propose bounded steps for other requests. The orchestrator checks intent, calls the same authenticated tools as an external client and streams progress. Extra HTTP and model latency buy a common authorization path. Treat provider errors as inconclusive.
* Preview binds the owner, profile and cart to a short-lived challenge. Only an explicit matching reply can advance Genie checkout. Above ₹2,000 a second challenge replaces the first without extending its deadline. Placement consumes approval and persists a simulated order. External clients must collect human consent themselves. After a lost response look up the approved cart version before another action. Never blindly retry a write.
* Order status derives from elapsed database time when read. This avoids a background worker but clients need to refresh. Cancellation closes at preparation. Use an independent Neon test project for integration, browser and evaluation traffic.

For generic light meals, the agent discloses that the catalogue has no nutrition data and applies the supported constraints. Named dishes still go through the planner. Direct previews skip tool discovery after session initialization. The agent reads the authenticated cart, checks constraints, requests an MCP preview and checks its version and contents again before showing a challenge. A lost preview response cannot authorize an order. The customer must request another preview.

Use a valid saved pin for a destination-specific estimate. A text-only address cannot establish the destination. The UI labels the fallback as a city estimate. Even a pin gives simulated travel time, without traffic or street routing.

## Operations

Serve the static build and API on one origin using the [example proxy](deploy/Caddyfile). Keep the internal MCP loopback route available to Genie. Disable body, token and query logging. Secure and rate-limit account creation, token issuance and model traffic upstream. Monitor authenticated probes in addition to catalogue health. A healthy catalogue can coexist with unavailable database services.
