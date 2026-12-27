# Connecting to Twiggy Genie over Streamable HTTP

## Public evaluator and MCP Inspector

1. Check [readiness](https://sindhu-twiggy-genie.onrender.com/ready). Allow startup time after idle. Send a POST to `https://sindhu-twiggy-genie.onrender.com/api/eval/token` using an HTTPS client, the JSON profile below and `Content-Type: application/json`. Each successful call creates a separate profile.
2. Open a trusted local MCP Inspector. Select **Streamable HTTP** and enter `https://sindhu-twiggy-genie.onrender.com/mcp` with no trailing slash. Use the local Inspector proxy to avoid browser cross-origin requests. Keep the proxy private.
3. Configure the Authorization header as `Bearer <token>`, substituting only the returned token value. If the client adds the Bearer scheme, enter just the token. Keep it out of URLs, screenshots and terminal history. No Gemini or database credential is needed.
4. Connect, open **Tools** and select **List Tools**. Expect eight. Follow the examples below using original IDs returned by discovery, inspect each result and wait for consent at checkout. All orders are simulated.
5. A 401 requires a valid session. On 429 wait for the indicated Retry-After interval. On 413 reduce the body to at most 1 MiB. Disconnect and clear the header after testing. To revoke the session send an authenticated POST to `/api/auth/logout` before discarding the bearer.

The combined application entry point is `backend.app.main:app`. Connect to **/mcp** with no trailing slash. Do not expose the separate loopback-only compatibility experiment.

## Server configuration

Use an approved database at revision 0004. The application never migrates itself. Follow the [migration safeguards](MIGRATIONS.md) before using Alembic. Keep application and integration database credentials separate. Never swap environment values to test.

The Render factory supplies the deployed hostname and loopback port. For a separate self-hosted deployment replace the example host below with the actual hostname. The allowlists are JSON arrays.

```dotenv
MCP_ALLOWED_HOSTS=["food.example.org","127.0.0.1:8000"]
MCP_ALLOWED_ORIGINS=[]
```

Host includes the port if the proxy forwards a non-default port. Configure the reverse proxy to check and preserve the approved Host, pass Authorization unchanged, terminate TLS, enforce body and rate limits and exclude request and response bodies from logs. A native client usually omits Origin. If a trusted client sends one, allow its exact HTTPS origin, for example `["https://food.example.org"]`. This allowlist alone does not enable browser CORS. The defaults permit loopback hosts with numeric ports for development. Retain the exact internal host and port used by GENIE_MCP_URL alongside the public host. Reject external loopback Host values at the edge.

For a provisioned local development instance, run the following from the repository root.

```powershell
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --no-proxy-headers
```

## Connect a client

1. Obtain a token from the same server through **POST /api/auth/login** or **POST /api/eval/token**. A valid evaluation example follows. Each successful evaluation request creates a fresh user. Keep the returned token in memory or your client's secure credential store.
2. Choose Streamable HTTP and enter `https://sindhu-twiggy-genie.onrender.com/mcp` for the live service or `http://127.0.0.1:8000/mcp` for local development.
3. Set the client's Authorization header to `Bearer <token>` for **every** request including initialization and notifications. Use the exact token string without JSON quotation marks. Never put it in the URL, a model prompt, tool arguments, a command line or a checked-in file.
4. Initialize and list tools. There are eight. Start with `search_restaurants` and `get_menu`. Keep the same token for subsequent turns. A 401 requires a valid current session. A 421 indicates a Host mismatch and a 403 can indicate an unapproved Origin.

```json
{"city":"Bengaluru","diet":"veg","allergens":["peanut"],"budget":500}
```

### Official Python SDK example

This example creates an evaluation identity on a prepared local server. Signing out revokes its token. The account remains in that database. It makes no purchases and prints only tool names. The test harness below handles cleanup automatically when verifying against the isolated project.

```python
import asyncio
import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client


async def main():
    base = "http://127.0.0.1:8000"
    profile = {"city": "Bengaluru", "diet": "veg", "allergens": ["peanut"], "budget": 500}
    async with httpx.AsyncClient(base_url=base, trust_env=False, timeout=40) as http:
        response = await http.post("/api/eval/token", json=profile)
        response.raise_for_status()
        http.headers["Authorization"] = "Bearer " + response.json()["token"]
        try:
            async with streamable_http_client(base + "/mcp", http_client=http) as streams:
                async with ClientSession(*streams[:2]) as session:
                    await session.initialize()
                    print([tool.name for tool in (await session.list_tools()).tools])
        finally:
            (await http.post("/api/auth/logout")).raise_for_status()


asyncio.run(main())
```

## Tool flow

These are independent schema examples. For a continuous order, substitute the IDs and version from your own results and carry the same limits through each call.

| Tool | Example arguments or instruction |
| --- | --- |
| search_restaurants | `{"dish_query":"dosa","max_total":500,"limit":3}` |
| get_menu | `{"restaurant_id":"R001","extra_allergens":["gluten"]}` |
| add_to_cart | `{"dish_id":"D0001","quantity":1,"max_total":700}` |
| view_cart | `{}` |
| preview_order | `{}` produces a short-lived confirmation ID. Show the preview and wait for explicit approval. |
| place_order | After approval, send `{"confirmation_id":"<approved ID>"}`. Only a result with order_id means success. |
| track_order | `{"order_id":"<owned order UUID>"}`. For lost placement responses only, use `{"cart_version":3}` with the version from the approved preview. Supply exactly one reference. |
| cancel_order | `{"order_id":"<owned order UUID>"}`. Available only during PLACED or ACCEPTED. |

Use `add_to_cart` for all edits. Default add increments. For an absolute quantity send `{"action":"set","dish_id":"D0001","quantity":2,"expected_version":1}`. To replace a whole line use `{"action":"replace","replace_dish_id":"D0001","dish_id":"D0005","quantity":1}`. For removal send `{"action":"remove","dish_id":"D0005"}`. Use current expected_version to prevent stale writes. Carry explicit ordering caps and temporary restrictions into cart edits. A search filter alone never modifies the cart.

Above ₹2,000 the first approval returns EXTRA_APPROVAL_REQUIRED without placing an order. Show that challenge and wait for a second explicit approval. Only then send `{"confirmation_id":"<new ID>","approve_high_value":true}`. Never automate user approval in a real client. All orders are simulated.

Check isError and structuredContent before taking another step. On a cart conflict refresh the cart. On an expired or stale approval request a fresh preview and new user approval. For uncertain placement, use track_order with the approved cart version. For uncertain cancellation, track the original order ID. An unavailable lookup is inconclusive. Check the authenticated order history before taking further action. Never automatically replay an uncertain write.

## Isolated verification

From the repository root with separate configured Neon projects and an isolated test schema at 0004, run the official client suite. It starts and stops a real loopback server with the verified isolated engine injected.

```powershell
.\.venv\Scripts\python.exe -B -m unittest backend.tests.test_authenticated_mcp
```

For independent verification install or locate the trusted MCP Inspector package version 2.20.0. Set `MCP_INSPECTOR_LAUNCHER` to the full path of its `clients/launcher/build/index.js` and ensure Node is on PATH. Run the following test-only harness.

```powershell
.\.venv\Scripts\python.exe -B -m backend.tests.inspect_mcp
```

The harness starts a separate loopback server, obtains an evaluation token, supplies it to Inspector through a private stdin pipe, checks discovery, performs all eight simulated tool calls, and deletes its test identity. Do not use this automated simulated approval sequence as a user-facing client.

## Rehearse without displaying credentials

With screen sharing paused, use a private PowerShell session. This stores the short-lived token in memory and does not print the response.

```powershell
$base = 'https://sindhu-twiggy-genie.onrender.com'
$body = @{city='Bengaluru'; diet='veg'; allergens=@('peanut'); budget=500} | ConvertTo-Json
$session = Invoke-RestMethod -Method Post -Uri "$base/api/eval/token" -ContentType 'application/json' -Body $body
```

Use a trusted local Inspector, for example version 2.20.0. Start it locally with `npx --package=@modelcontextprotocol/inspector@2.20.0 mcp-inspector --web`. Keep the local proxy authentication enabled. Use the private Inspector launch link. Follow steps 2–4 above. To transfer the token privately, use a secure local client with clipboard history and sync disabled. In that case `$session.token | Set-Clipboard` copies just the value. After pasting it into the bearer field, clear the clipboard with `Set-Clipboard -Value ' '`. Hide the headers and response secrets before resuming the walkthrough.

In List Tools, call `search_restaurants` with `{"city":"Bangalore","limit":2}`. Copy a returned restaurant ID to `get_menu`. Use an eligible dish ID for `add_to_cart`, then compare `view_cart` with `preview_order`. Keep the confirmation ID private. Only after explicit approval send it to `place_order`. If the result requests extra approval, stop for a separate decision before submitting the new ID with `approve_high_value` set to true. Use the returned order ID for tracking and cancel the eligible simulated order promptly. Disconnect, clear Inspector credentials and revoke the token.

```powershell
$headers = @{Authorization = "Bearer $($session.token)"}
Invoke-RestMethod -Method Post -Uri "$base/api/auth/logout" -Headers $headers
Remove-Variable headers,session
```
