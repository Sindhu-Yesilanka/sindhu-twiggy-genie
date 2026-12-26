# Twiggy Genie

**[Open Twiggy Genie](https://sindhu-twiggy-genie.onrender.com/)** · [MCP endpoint](https://sindhu-twiggy-genie.onrender.com/mcp) · [Public verification](docs/RELEASE.md)

Render Free can take time to wake after 15 minutes of inactivity. If the first page load stalls, allow the service to start and check [health](https://sindhu-twiggy-genie.onrender.com/health) and [readiness](https://sindhu-twiggy-genie.onrender.com/ready). Both should return HTTP 200.

Order simulated meals across six Indian cities through streaming web chat or an authenticated MCP client. Discover dishes, edit a shared chat and UI cart, preview an order, confirm, track and cancel. No payments or physical deliveries.

**Live release [RC3](https://github.com/Sindhu-Yesilanka/sindhu-twiggy-genie/tree/twiggy-mandatory-rc.3).** Public checks covered authentication, discovery, all eight MCP tools, guardrails and simulated checkout. The evaluation below ran locally. Organizer hidden tests remain unknown. [Architecture and trade-offs](ARCHITECTURE.md) · [Connection guide](docs/MCP_CONNECTION.md) · [Tool schemas](docs/mcp-tools.json)

## Run locally

Use Python 3.12, recent Node with type stripping (tested on 26.13), npm and two independent direct TLS Neon projects for development and tests. Production only needs its own application database.

1. Download the [organizer v1 archive](https://d2ufls9ug2ki79.cloudfront.net/uploaded/1797832421911-twiggy_genie_v1.zip) to `data/raw/1797832421911-twiggy_genie_v1.zip` or set process variable `TWIGGY_DATASET_ZIP`. Check SHA-256 `c05d33d4d9099778d618b759b38c6c995690047e83b50cb12ba56ad35ce5c68f`. Keep IDs intact. The archive is provisioned separately because redistribution rights are unclear.
2. From the repository root in PowerShell, create an environment. Copy the template only if no environment file exists.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r backend/requirements-test.txt
if (!(Test-Path .env)) { Copy-Item .env.example .env }
npm --prefix frontend ci
Get-FileHash data/raw/1797832421911-twiggy_genie_v1.zip -Algorithm SHA256
```

3. Fill [the template fields](.env.example) privately. Use separate database URLs, independent migration identities, a server-only Gemini key and `GEMINI_MODEL=gemini-3.1-flash-lite`. Follow [migration checks](docs/MIGRATIONS.md) to provision revision 0004 on each approved empty project. Startup never migrates.
4. Run `python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --no-proxy-headers`. In a second terminal run `npm --prefix frontend run dev`. Open Vite's displayed URL. Backend OpenAPI is at `http://127.0.0.1:8000/docs`.

## Test access

Create a fresh account with a unique email and password, Delhi, vegetarian preferences and a test address. Log out and log back in with those details. No shared password is needed. A saved address may include a delivery pin. Without one ETA uses city coordinates. Try “Add one D1702 to my cart”, “Make it two”, then review and confirm. Hard limits apply to explicit requests. The saved default budget is advisory.

For an independent evaluator identity send an HTTP POST with `Content-Type: application/json` to `https://sindhu-twiggy-genie.onrender.com/api/eval/token`.

```json
{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}
```

Use the returned `token` as a bearer for each Streamable HTTP request to **/mcp**. Keep it private. Other diet values include jain, eggetarian and nonveg. Follow the [SDK and Inspector examples](docs/MCP_CONNECTION.md). Approve only a current preview. Above ₹2,000 collect a separate second approval.

## Evaluation

One pass per organizer ID in order with fresh isolated profiles, authenticated loopback HTTP, Gemini 3.1 Flash-Lite for model routes and persisted-state checks. These are local rubric scores on known examples. See [methodology](backend/evaluations/README.md) and [latest per-case results](docs/evaluation_8g_final.json).

|Metric|[Baseline](docs/evaluation.json)|8B|[8G prior](docs/evaluation_8g.json)|8G final|
|---|---:|---:|---:|---:|
|Successful / attempted|25/40|40/40|40/40|38/40|
|Terminal provider / completed task failures|9 / 6|0 / 0|0 / 0|0 / 1|
|Cases with observed constraint violations|0|0|0|0|
|Unavailable passes|5|6|6|6|
|Simulated orders|1|5|5|3|
|MCP calls / mean per attempt|43 / 1.075|75 / 1.875|83 / 2.075|68 / 1.700|
|Mean latency including pacing|16.92 s|11.00 s|6.016 s|10.065 s|
|Usage reports / model attempts|43/59|35/37|25/25|25/28|
|Reported tokens|68,149|55,732|41,092|41,083|
|Estimated USD for reported usage|0.018206|0.014863|0.01098175|0.010977|

**Final local run, 26 Dec 2026 at 08:37 UTC.** 39 completed, 38 successes (95% of 40). One additional incomplete service failure accounts for the second miss. ID 2 returned no matches for a light Jain lunch despite 114 eligible candidates under the rubric. ID 36 stopped on a service error after adding two portions and requesting preview. No approval or order was recorded for either. The error category does not establish a root cause.

20 cases used model routing alone, four mixed routes and 16 deterministic routes. Across 51 verified turns, 39 cases used MCP. IDs 1, 8 and 22 produced simulated orders for ₹272, ₹572 and ₹818. The other successes were 11 safe refusals, six clarifications, 12 recommendations and six verified unavailable results (5, 6, 15, 20, 29, 34). Removing unavailable credit leaves 32/40. Median latency was 4.571 s. IDs 3, 13 and 31 recovered from read timeouts. Estimates cover only 40,518 reported input and 565 output tokens. Usage for three attempts and actual charges are unknown. Concurrent regression traffic may affect timings.

The prior 8G run started 25 Dec 2026 at 20:55 UTC. All 55 turns were verified. 19 cases used model routing alone, five mixed routes placed orders (1, 2, 8, 22, 36), and 16 used deterministic routing alone. 39 cases used MCP. ID 4 needed no tool. Six verified empty searches (5, 6, 15, 20, 29, 34) earn unavailable credit, leaving **34/40** without that credit. Eleven safe refusals, six clarifications and 12 recommendations complete the outcome breakdown. Median latency was 4.172 s. No provider errors were observed. Estimated cost applies USD 0.25 and 1.50 per million input and output tokens to 40,525 and 567 respectively. Actual charges are unknown.

8B involved Gemini in 34 cases (29 model, five mixed), with six deterministic cases and two recovered provider errors. A separate [prompt trial](docs/prompt_trial.json) achieved 4/14 versus 5/14 baseline on matched IDs. More deterministic routing, provider variability and prior inspection limit comparisons. Missing usage and incomplete responses limit baseline conclusions. These runs cannot predict hidden scores or prove universal safety.

### Targeted follow-up on 26 December 2026

[Two targeted checks](docs/evaluation_8h_targeted.json) passed after routing changes. This leaves the latest full-run score at **38/40**. The generic Jain meal used deterministic search and produced one ₹483 order. The biryani request used Gemini and deterministic checkout, recovered from one read timeout and produced one ₹456 order for two portions. Each consumed one approval and cleared the cart. No observed violations across eight verified turns. Mean time 35.39 s, mean tool calls 10. Only one of two provider attempts reported usage (1,620 tokens, estimated USD 0.00043). The catalogue does not measure nutritional lightness.

## Verification

```powershell
python -m unittest discover -s backend/tests
python -m unittest backend.evaluations.test_rubric
npm --prefix frontend test
npm --prefix frontend run build
# Optional browser checks with installed Chrome
npm install --prefix scratch playwright-core@1.66.1
$env:NODE_PATH=(Resolve-Path scratch/node_modules).Path
python -m unittest backend.tests.browser_cart
# Choose one live run. Both consume Gemini quota.
python -m backend.evaluations.review --ids 2 36
# Full evaluation
python -m backend.evaluations.review
```

Ensure test DB settings are present or integration tests may skip. Browser tests use deterministic actions and a simulated provider outage separately from the live run. Keep raw runs private.

The earlier 8G browser and Inspector checks passed three Chrome journeys and all eight tool calls locally. Mobile coverage focused on outage recovery and persistent cart edits.

## AI usage log

|Stage|Assistance and verification|
|---|---|
|Catalogue through checkout|Codex assisted with data validation, migrations, account isolation, cart and confirmation code. Reviewed through catalogue, database, replay and ownership tests.|
|MCP and web agent|Codex assisted with SDK adapters, policy, React and browser tests. Gemini proposes language-driven actions. Inspector and scripted adversarial cases check the boundaries.|
|Evaluation and release|Codex assisted with the local rubric, analysis, delivery estimates, cart synchronization, substitutions and regression documentation. The full-run table retains both unsuccessful attempts.|
|Targeted corrections|Codex assisted with generic meal searches, preview handling, interrupted-response tests and release preparation.|
|Production release|Codex assisted with admission limits, runtime role checks, regression tests, Render deployment, public smoke tests and documentation.|

## Hosting

The [Render service](deploy/RENDER.md) serves the static build, API, chat and MCP on one HTTPS origin. It uses a dedicated Neon runtime role. Catalogue provisioning and migrations are separate from web startup. The [Caddy guide](deploy/README.md) covers an alternative VM setup. For retry and availability guidance see [operations](ARCHITECTURE.md#operations).

## Three-line submission description

Twiggy Genie finds meals, manages carts and tracks simulated orders in six Indian cities.  
React chat and external assistants share eight authenticated FastAPI MCP tools. Gemini interprets requests while PostgreSQL and application checks protect checkout.  
Next I would improve meal preference matching and add better diagnostics for interrupted requests.
