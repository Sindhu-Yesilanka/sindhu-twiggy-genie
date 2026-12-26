# Single-host deployment checklist

**Status** — planned, no public URL yet. Use an existing always-on Linux VM if available. Otherwise a [DigitalOcean CPU Droplet](https://docs.digitalocean.com/products/droplets/details/pricing/) running Ubuntu 24.04 with 2 GB RAM is a paid option requiring prior approval. Build React locally. Serve the static build and proxy a single loopback Uvicorn process through Caddy on one hostname. Keep PostgreSQL on Neon. This avoids cross-origin credentials and a second public service. One VM is a single point of failure.

[Render Free](https://render.com/docs/free) sleeps after 15 idle minutes, can take about a minute to wake and shares 750 free instance hours per workspace each month. Its ephemeral disk requires repeatable private dataset provisioning. This risks the first evaluator request. [Neon Free](https://neon.com/docs/introduction/plans) can suspend after five minutes and has a compute allowance. Check actual limits and wake latency. [Gemini limits](https://ai.google.dev/gemini-api/docs/rate-limits) apply per project. Check free quota before launch and monitor through 31 January 2027. Do not enable billing to resolve failures.

## Cutover after approval

1. Back up the intended database and previous build. Point DNS to the VM. Allow public TCP 80/443 and restrict SSH to administrators. Keep 8000 private. Install Python 3.12 with venv, Caddy and a dedicated unprivileged service account named twiggy. Create /srv/twiggy and /etc/twiggy. Transfer only the reviewed release files. Run `npm --prefix frontend ci` and `npm --prefix frontend run build` on the build machine. Transfer frontend/dist separately to /srv/twiggy/frontend/dist. Caddy needs read access only to the static files and traversal of their parents.
2. Privately provision the original organizer ZIP per [README](../README.md). Compare sha256sum with the published digest. Store it outside the web root at /etc/twiggy/catalog.zip, readable by twiggy only. Do not unpack into frontend/dist. From /srv/twiggy run `python3.12 -m venv .venv` and `.venv/bin/python -m pip install -r backend/requirements.txt`.
3. Select a dedicated production Neon project and direct endpoint. Use an independently verified migration identity and a separate privileged migration session. Follow [migration safeguards](../docs/MIGRATIONS.md). Run `.venv/bin/python -m alembic -c backend/alembic.ini -x target=app current` and only on the approved fresh database replace current with upgrade head. Check current returns 0004. Grant the runtime role only schema usage and necessary data access. Do not copy test credentials or migration pins into the runtime.
4. Rotate deliberately before launch. In the correct [Neon project and branch](https://neon.com/docs/security/security-overview), select the runtime role under Roles & Databases, reset its password, replace the direct connection string in every consumer and restart consumers. Verify new connections succeed and the old password fails. Existing sessions can survive rotation. Coordinate a compute restart if immediate invalidation is required. Rotate other affected roles separately. In [Google AI Studio](https://ai.google.dev/gemini-api/docs/api-key), select the intended free project, create a restricted replacement Gemini key, install it server-side, restart, test a genuine model request and revoke the old key. Disable known compromised credentials immediately. Never put credentials in Git, Vite variables, shell arguments or access logs.
5. Create a root-only mode 0600 /etc/twiggy/runtime.env using a secure editor. Set DATABASE_URL and GEMINI_API_KEY privately. Replace HOSTNAME in the following settings with the exact public DNS name. Retain the token and confirmation lifetimes from [.env.example](../.env.example). Omit unused settings.

```dotenv
GEMINI_MODEL=gemini-3.1-flash-lite
GEMINI_FALLBACK_MODELS=[]
GENIE_MCP_URL=http://127.0.0.1:8000/mcp
MCP_ALLOWED_HOSTS=["HOSTNAME","127.0.0.1:8000"]
MCP_ALLOWED_ORIGINS=[]
TWIGGY_DATASET_ZIP=/etc/twiggy/catalog.zip
```

6. Install the following as /etc/systemd/system/twiggy.service. Run `systemctl daemon-reload` then `systemctl enable --now twiggy`. Verify loopback /health and database-backed login before opening public traffic.

```ini
[Unit]
Description=Twiggy Genie
After=network-online.target
Wants=network-online.target

[Service]
User=twiggy
WorkingDirectory=/srv/twiggy
EnvironmentFile=/etc/twiggy/runtime.env
ExecStart=/srv/twiggy/.venv/bin/python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --no-proxy-headers --no-access-log
Restart=on-failure
RestartSec=5
NoNewPrivileges=true

[Install]
WantedBy=multi-user.target
```

7. Copy [Caddyfile](Caddyfile) to /etc/caddy/Caddyfile and replace the literal `{$TWIGGY_HOST}` with the real DNS name, or set TWIGGY_HOST in Caddy's service environment. Validate using `caddy validate --config /etc/caddy/Caddyfile` and enable or reload Caddy. Verify [automatic HTTPS](https://caddyserver.com/docs/automatic-https), Host and Authorization forwarding and [stream flushing](https://caddyserver.com/docs/caddyfile/directives/reverse_proxy). Keep any upstream request timeout above 110 s with margin for auth and persistence, for example 150 s. Existing application limits include a 110 s chat work deadline, 30 s MCP reads and 25 s Gemini attempts. Preserve the 1 MB body limit. Configure abuse limits for account, token and chat requests at the edge before launch. The supplied proxy does not implement rate limiting.
8. From outside the VM, test cold and warm loads, incognito signup/login, a fresh POST /api/eval/token, unauthorized /mcp returning 401 and authenticated [Inspector](../docs/MCP_CONNECTION.md) calls to all eight tools. Verify chat events stream before completion, constraints, both approval levels, cancellation and persistence after restart. Avoid automatic mutation retries. Monitor HTTPS, process restarts, authenticated availability and provider quotas through January. Roll back to the previously verified build and compatible schema if probes fail. Replace the README placeholder only after verification.
