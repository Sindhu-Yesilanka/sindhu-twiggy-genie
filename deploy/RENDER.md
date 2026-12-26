# Render Free deployment • single origin

[Twiggy Genie](https://sindhu-twiggy-genie.onrender.com/) runs the [RC3 application](https://github.com/Sindhu-Yesilanka/sindhu-twiggy-genie/tree/twiggy-mandatory-rc.3). See the [verification record](../docs/RELEASE.md) for the public checks. The [VM guide](README.md) is an alternative.

## Prepare privately

* Use a new production Neon project separate from development and test. Select its branch and database in Neon. In its SQL editor run the read-only identity query in [MIGRATIONS.md](../docs/MIGRATIONS.md). Independently confirm the project, tenant, database and role. Enter the three identity fields as APP_MIGRATION_IDENTITY in a separate protected environment. Never derive the pin from the candidate URL. Use the direct TLS URL, without pooler or unsupported query options. Keep the migration role out of the web service.
* In a clean release directory without .env, use an isolated migration shell with only the approved production migration URL as DATABASE_URL and that identity pin. Run `python -m alembic -c backend/alembic.ini -x target=app current`. Stop on mismatch or unexpected data. After backup, target review and explicit migration approval only, use `python -m alembic -c backend/alembic.ini -x target=app upgrade head` on the approved empty database. Repeat current and confirm exactly 0004. Never run Alembic on startup. Give a separate runtime role schema usage, required table privileges and read access to public.alembic_version. The service checks identity and revision without migrating.
* Obtain the official ZIP privately per [README](../README.md). Prepare the plaintext Render secret file locally in PowerShell. Base64 is reversible. Never publish, log or commit it.

```powershell
$zip = (Resolve-Path 'data/raw/1797832421911-twiggy_genie_v1.zip').Path
if ((Get-FileHash -LiteralPath $zip).Hash -ne 'c05d33d4d9099778d618b759b38c6c995690047e83b50cb12ba56ad35ce5c68f') { throw 'Wrong dataset' }
[IO.File]::WriteAllText((Join-Path (Split-Path $zip) 'catalog.b64'), [Convert]::ToBase64String([IO.File]::ReadAllBytes($zip)))
```

## Service settings

Select New → Web Service, the approved repository and main branch, repository root, Python 3, Free, one process, region near Neon. Disable auto-deploy and preview environments. Verify the chosen revision before each manual deployment. Use these commands in the dashboard.

**Build**

```sh
python -m pip install -r backend/requirements.txt && npm --prefix frontend ci --include=dev && npm --prefix frontend run build
```

**Start**

```sh
python -m uvicorn deploy.render_app:create --factory --host 0.0.0.0 --port "$PORT" --workers 1 --no-proxy-headers --no-access-log --limit-concurrency 24
```

* Pin PYTHON_VERSION=3.12.10 and NODE_VERSION=26.13.0. Set GEMINI_MODEL=gemini-3.1-flash-lite, GEMINI_FALLBACK_MODELS=[] and the three token/confirmation lifetimes in [.env.example](../.env.example). Set rotated GEMINI_API_KEY, runtime DATABASE_URL and independently verified APP_MIGRATION_IDENTITY privately. Do not import the local .env. Omit test settings and VITE_ credentials.
* Under Environment → Secret Files supply catalog.b64 (116,484 ASCII bytes) before starting. The factory reads /etc/secrets/catalog.b64, checks the decoded SHA-256 and recreates a private temporary ZIP at each boot. Only frontend/dist is statically mounted. Never put the ZIP under public or dist. If secret files are unavailable or the organizer prohibits transfer to a host, stop. Use an approved private host with a mounted ZIP instead.
* Render supplies PORT and RENDER_EXTERNAL_HOSTNAME. The factory binds Genie to HTTP loopback on that port and allows that loopback Host plus the exact Render hostname for MCP. Only the matching HTTPS origin is allowed when an Origin is present. Use the default Render hostname, not a custom alias. The client uses relative /api paths. Do not add wildcard CORS.
* Configure /health for platform liveness. Startup blocks on missing settings, bad ZIP, unreachable or mismatched database and wrong schema. Probe /ready separately for database identity and revision. Avoid constant database polling that exhausts free compute. Neither probe checks Gemini quota.
* The platform terminates TLS. Chat uses SSE, 110 seconds of work, 30-second MCP reads and 25-second model attempts. Keep one worker, concurrency 24 and `--no-proxy-headers`. Verify Host and Authorization forwarding. Keep secrets, query strings and bodies out of logs. The VM Caddyfile does not apply on Render. Check provider logs and resource usage. Never send the service's Gemini key to an evaluator.
* Test from an incognito window and an external MCP client. Verify first request after idle, /health and /ready, fresh POST /api/eval/token, 401 without bearer, [all eight tools](../docs/MCP_CONNECTION.md), incremental SSE, approval checks and a saved cart across restart. Ensure private paths return 404. Check real Gemini availability. Keep the service available through 31 January 2027. If cold requests or quotas fail, seek approval for always-on hosting before switching. Roll back to a reviewed compatible revision, never downgrade data automatically.

[Free limitations](https://render.com/docs/free) · [Secret files](https://render.com/docs/configure-environment-variables) · [Runtime](https://render.com/docs/native-runtimes) · [Streaming](https://render.com/articles/sse-vs-websockets-llm-streaming) · [MCP](https://render.com/articles/building-and-hosting-mcp-servers-a-complete-guide)

## RC3 candidate safeguards

Use the same ten variables and commands above. Inspect linked environment groups before deployment.
The adapter requires a direct Neon URL for `twiggy_runtime`, the independent production pin and
no local `.env`. It rejects known test, development, owner and alternate key variables even when
empty. These checks cannot identify the source of a masked Gemini key or detect every alias.

The application counts requests in sliding windows. Counts include unsuccessful attempts at the
public routes and protocol traffic such as MCP initialization. Chat and token-specific MCP rules
apply after authentication. Limits are per minute unless marked otherwise.

| Route | Individual allowance | Process allowance |
| --- | --- | --- |
| POST /api/eval/token | 40 per peer and 60 per 10 minutes | 80 and 120 per 10 minutes |
| POST /api/auth/signup | 5 per peer | 20 |
| POST /api/auth/login | 10 per peer | 60 |
| /api/chat | 10 per user and one active turn across conversations | 60 |
| /mcp | 60 per authenticated bearer | 600 |

Wait at least the number of seconds in `Retry-After` on 429. A busy turn suggests checking
again after two seconds. Recheck order and cart state before retrying writes. Reduce the
request on 413. The guard checks declared size and accumulates at most 1 MiB of request
payload before dispatch, including chunked transfers. It passes response events and disconnects
through. Health and readiness have no rate quota but still share server resources.

### Why allow 40 evaluation requests?

The brief describes 15 hidden ordering tasks and requires fresh profiles. The published local
evaluation uses 40 profiles. Five per minute would throttle an uninterrupted evaluator run.
The offline capacity test compresses 40 profiles, 51 verified turns and 68 tool calls into a
minute, allowing four additional protocol requests per turn. It checks admission only. The
organizer's timing, shared traffic and provider quotas remain unknown.

### What changes on restart or under attack?

The peer is the socket address. Forwarded headers cannot choose another bucket with the supplied
start command. Render may distribute one user across proxy peers or share a peer between users.
Process limits contain some distributed traffic but can also be exhausted by unrelated clients.
Only token digests are used as MCP keys. A lock protects up to 2,048 windows, with expired
entries reclaimed at capacity. New keys fail closed when full. The worker releases chat slots
on response completion or failure. Existing database conversation leases still apply.

All windows reset on restart, including Free idle spin-down. Multiple workers multiply quotas.
Counters cannot prevent slow uploads, repeated account creation over days, bandwidth exhaustion,
or abuse of routes outside this table. Use a trusted edge and shared counters if stronger
protection is needed. Any future proxy must prevent direct origin bypass and preserve MCP and SSE.

### Verification

Run `python -m unittest backend.tests.test_limits` offline. The ten checks cover burst and
sustained caps, retry timing, peer spoofing, window pressure, probe access, chunked and declared
sizes, MCP isolation, chat cleanup, workload capacity and Render configuration. The scripted
chat integration test in `backend.tests.test_genie` requires the isolated test project and
checks both same-conversation and separate-conversation contention during a live SSE response.
Never exercise account creation or checkout against production without separate permission.
