# Render Free rehearsal • single origin

Plan only. Use the Render dashboard after release and hosting approval. The existing [VM guide](README.md) is an alternative. No public URL has been verified.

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
* The platform terminates TLS. Chat uses SSE, 110 seconds of work, 30-second MCP reads and 25-second model attempts. The concurrency cap is a coarse backstop. It is not a per-user rate limit. Before unrestricted access, arrange edge limits on request sizes and signups, token issuance and chat traffic, verify forwarded host and Authorization, and keep secrets, query strings and bodies out of logs. The VM Caddyfile does not apply on Render. Check provider logs and resource usage. Never send the service's Gemini key to an evaluator.
* Test from an incognito window and an external MCP client. Verify first request after idle, /health and /ready, fresh POST /api/eval/token, 401 without bearer, [all eight tools](../docs/MCP_CONNECTION.md), incremental SSE, approval checks and a saved cart across restart. Ensure private paths return 404. Check real Gemini availability. Keep the service available through 31 January 2027. If cold requests or quotas fail, seek approval for always-on hosting before switching. Roll back to a reviewed compatible revision, never downgrade data automatically.

[Free limitations](https://render.com/docs/free) · [Secret files](https://render.com/docs/configure-environment-variables) · [Runtime](https://render.com/docs/native-runtimes) · [Streaming](https://render.com/articles/sse-vs-websockets-llm-streaming) · [MCP](https://render.com/articles/building-and-hosting-mcp-servers-a-complete-guide)
