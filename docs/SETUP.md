# Local Development Setup

Complete guide to set up Insight Orchestra for development using Docker.

---

## Prerequisites

### System Requirements

- **OS**: macOS, Linux, or Windows (WSL2)
- **CPU**: 4+ cores recommended (2 minimum)
- **RAM**: 4 GB minimum (8 GB recommended for local LLMs)
- **Disk**: 5 GB free space (model download ~2 GB)

### Required Software

1. **Docker & Docker Compose**
   ```bash
   docker --version
   docker compose version
   ```

2. **Git**
   ```bash
   git --version
   ```

---

## Fast Path: `./setup.sh`

Skip the clone step with the one-line installer — it clones into `./insight-orchestra` and hands off to `setup.sh`:

```bash
curl -fsSL https://raw.githubusercontent.com/laban254/insight-orchestra/main/install.sh | bash
```

(Inspect [`install.sh`](../install.sh) first if you'd rather not pipe a script straight into bash — it only clones the repo and execs `setup.sh`, both reversible, local operations.)

Or clone it yourself:

```bash
git clone https://github.com/laban254/insight-orchestra.git
cd insight-orchestra
./setup.sh
```

This prompts for an LLM provider (Ollama by default — local, no API key), writes `backend/.env`, runs `docker compose up -d` with the right service set, and pulls the Ollama model if needed. It's safe to re-run — it won't overwrite an existing `backend/.env` without asking first.

Non-interactive:

```bash
./setup.sh --provider ollama -y
./setup.sh --provider openai --api-key sk-... -y   # or anthropic / deepseek
```

Troubleshooting: `./setup.sh doctor` checks Docker, ports, `backend/.env`, and whether the backend/Ollama model are actually up.

### Images

`docker-compose.yml` refers to prebuilt images published to GitHub Container
Registry on each release, for `linux/amd64` and `linux/arm64`:

- `ghcr.io/laban254/insight-orchestra-backend`
- `ghcr.io/laban254/insight-orchestra-frontend`

Both default to `latest`. Pin a release with the `IO_IMAGE_TAG` variable:

```bash
IO_IMAGE_TAG=v1.0.0 docker compose up -d
```

To build from source instead — for development, or on a platform without a
published image — layer in the dev override, which swaps the pulls for local
builds:

```bash
docker compose -f docker-compose.yml -f docker-compose.dev.yml up -d --build
```

`./setup.sh --build` is a shortcut for exactly that. Expect several minutes on a
first build: the backend compiles pandas and statsmodels.

### Running it on a different machine

The defaults assume you browse from the same machine that runs Docker. If the
stack lives on a homelab box, NAS, or VPS and you open the UI from a laptop,
two settings have to point at the host's real address — the frontend calls the
backend **from your browser**, so `localhost` would resolve to the laptop:

```bash
PUBLIC_API_URL=http://192.168.1.50:8000 \
ALLOWED_ORIGINS=http://192.168.1.50:8501 \
docker compose up -d
```

- `PUBLIC_API_URL` — where the browser should reach the backend.
- `ALLOWED_ORIGINS` — the backend's CORS allowlist, which must contain the
  origin you're browsing from, or those requests are rejected.

They have to agree. Setting only the first produces requests that reach the
backend and are refused by CORS; setting only the second leaves the browser
still trying `localhost`.

The rest of this guide covers the manual, step-by-step path — useful if you want full control over each step, or are configuring for production.

---

## Manual Setup Steps

### 1. Clone Repository

```bash
git clone https://github.com/laban254/insight-orchestra.git
cd insight-orchestra
```

### 2. Configure Environment Variables

The backend reads its environment from `backend/.env`. Copy the example and edit it:

```bash
cp backend/.env.example backend/.env
```

`backend/.env.example` is the single source of truth for configuration — there is no separate root-level `.env.example`.

### 3. Choose Your LLM Mode

#### API Mode (OpenAI)

Edit `backend/.env`:

```bash
LLM_PROVIDER=openai
OPENAI_API_KEY=sk-your-key-here
OPENAI_MODEL=gpt-4o-mini
```

Start backend and frontend (no Ollama required):

```bash
docker compose up backend frontend
```

#### API Mode (DeepSeek) — cheap & fast cloud alternative

DeepSeek exposes an OpenAI-compatible API, so it runs through the same code path
as OpenAI. Get a key at https://platform.deepseek.com, then edit `backend/.env`:

```bash
LLM_PROVIDER=deepseek
DEEPSEEK_API_KEY=sk-your-key-here
DEEPSEEK_MODEL=deepseek-chat     # or deepseek-reasoner
DEEPSEEK_BASE_URL=https://api.deepseek.com
```

No Ollama required. Far faster than CPU-local models and a fraction of the cost
of GPT-4o (~$0.27 / 1M input tokens).

**What this starts:**
| Service | URL |
|---------|-----|
| Backend (FastAPI) | `http://localhost:8000` |
| Frontend (Next.js) | `http://localhost:8501` |
| API Docs (Swagger) | `http://localhost:8000/docs` |

#### Local Mode (Ollama) — Recommended

Edit `backend/.env`:

```bash
LLM_PROVIDER=ollama
OLLAMA_BASE_URL=http://ollama:11434   # Docker internal URL — do not use localhost
OLLAMA_MODEL=qwen2.5:1.5b             # Good speed/quality balance on CPU
REQUEST_TIMEOUT=600                   # 10 min — needed for first-run model loading
```

Start all services:

```bash
docker compose up -d backend frontend ollama
```

Pull the model (run once after first start):

```bash
docker compose exec ollama ollama pull qwen2.5:1.5b
```

Verify the model loaded:

```bash
docker compose exec ollama ollama list
# Should show: qwen2.5:1.5b   ...   ~1 GB
```

---

### 4. Monitoring & Logs

```bash
# View aggregated logs for all services
docker compose logs -f

# View logs for a specific service
docker compose logs -f backend
docker compose logs -f ollama
```

---

### 5. Health Checks

```bash
# Backend health
curl http://localhost:8000/health
# Response: {"status":"ok"}

# Frontend
open http://localhost:8501
```

Or run all of the above (plus Docker, port, and Ollama model checks) in one shot: `./setup.sh doctor`.

---

## Environment Variables Reference

### LLM Configuration

| Variable | Default | Description |
|----------|---------|-------------|
| `LLM_PROVIDER` | `ollama` | LLM provider: `openai`, `anthropic`, `deepseek`, or `ollama` |
| `OPENAI_API_KEY` | — | API key for OpenAI (required if using `openai`) |
| `OPENAI_MODEL` | `gpt-4o-mini` | OpenAI model to use |
| `OPENAI_MODEL_FALLBACK` | `gpt-4o` | Fallback model for OpenAI |
| `OLLAMA_BASE_URL` | `http://ollama:11434` | Ollama service URL (use `ollama` hostname inside Docker) |
| `OLLAMA_MODEL` | `qwen2.5:1.5b` | Ollama model — `qwen2.5:1.5b` balances speed/quality on CPU |
| `MAX_RETRIES` | `1` | Max retries for LLM requests |
| `REQUEST_TIMEOUT` | `600` | LLM request timeout (seconds) |

### Application Settings

| Variable | Default | Description |
|----------|---------|-------------|
| `BACKEND_HOST` | `0.0.0.0` | Backend bind address |
| `BACKEND_PORT` | `8000` | Backend port |
| `FRONTEND_PORT` | `8501` | Frontend port |
| `PUBLIC_API_URL` | `http://localhost:8000` | Backend URL used by the **browser** — must be reachable from wherever you open the UI. Pair with `ALLOWED_ORIGINS` |
| `ENVIRONMENT` | `development` | `development` or `production` |
| `DEMO_MODE` | `true` | Enable demo endpoints (disable in production) |
| `LOG_LEVEL` | `INFO` | Logging level: `DEBUG`, `INFO`, `WARNING`, `ERROR` |

### Authentication & Access Control

Off by default — set `AUTH_ENABLED=true` only if you're exposing the backend somewhere
other than your own machine and want real login/RBAC. See [API_REFERENCE.md](API_REFERENCE.md#authentication)
for the full auth API and role model.

| Variable | Default | Description |
|----------|---------|-------------|
| `AUTH_ENABLED` | `false` | Turn on login + role-based access control. Everything below is a no-op while this is `false` |
| `ADMIN_EMAIL` / `ADMIN_PASSWORD` | *(unset)* | Bootstrap the first account (role `admin`) on startup, if no users exist yet. Leave unset for an OIDC-only deployment — the first person to sign in via SSO becomes admin instead |
| `ALLOW_SIGNUP` | `false` | Self-serve sign-up (email + password). Off by default: accounts are created by an admin or via SSO. Set `true` for open registration; new accounts start as `member`. No effect while `AUTH_ENABLED=false` |
| `OIDC_REQUIRE_VERIFIED_EMAIL` | `true` | Refuse SSO logins unless the IdP asserts `email_verified=true`. Signing in with SSO to an existing password account hands it to the verified owner: the password is removed and existing sessions are revoked |
| `AUTH_SESSION_TTL_SECONDS` | `2592000` | How long a login session cookie stays valid (30 days) |
| `OIDC_ISSUER` / `OIDC_CLIENT_ID` / `OIDC_CLIENT_SECRET` / `OIDC_REDIRECT_URI` | *(unset)* | SSO via OpenID Connect. All four are required together for `/auth/oidc/login` to work; SAML is not supported |
| `API_KEY_TTL_SECONDS` | `0` | Expiry for self-service API keys created via `POST /auth/api-keys`. `0` = no expiry |
| `AUDIT_LOG_MAX_ENTRIES` | `50000` | Oldest audit log entries are dropped past this count |

#### Signing in, once it's on

1. Set `AUTH_ENABLED=true` plus `ADMIN_EMAIL`/`ADMIN_PASSWORD` in `backend/.env` and restart the backend (`docker compose up -d --force-recreate backend`, or just restart the process for a non-Docker setup) — this bootstraps one `admin` account on that first startup. Skip both if you're going OIDC-only; the first person to sign in via SSO becomes admin instead.
2. Open the app. Any page other than `/login` and a shared-session link now redirects there if you're not signed in.
3. Sign in with the admin email/password from step 1 (or click "Continue with SSO" if OIDC is configured).
4. As admin, an **Admin** link appears in the account menu (top right), leading to `/admin` — three tabs: **Users** (create a `member`/`viewer` account for everyone else, or promote/deactivate one), **API keys**, and the **audit log**.
5. Signing out (same account menu) clears the session and sends you back to `/login`; so does an expired session (`AUTH_SESSION_TTL_SECONDS`) on your next request.

### Redis Configuration

| Variable | Default | Description |
|----------|---------|-------------|
| `REDIS_URL` | `redis://localhost:6379` | Redis connection URL |
| `USE_REDIS` | `true` | Enable Redis; set `false` for in-memory fallback |
| `SESSION_TTL_SECONDS` | `3600` | Session expiration time (1 hour) |
| `DB_CONNECTION_TTL_SECONDS` | `600` | How long a `/connectors/connect` connection stays valid before you must reconnect (10 min) |
| `DATASET_TTL_SECONDS` | `2592000` | How long an unused dataset (upload, DB table, BigQuery result, demo data) is kept before the retention sweep deletes it (30 days). Sliding — reset every time the dataset is opened. `0` disables age-based reaping. |
| `RETENTION_SWEEP_INTERVAL_SECONDS` | `3600` | How often the retention sweep runs (also deletes orphaned upload files) |

### CORS

| Variable | Default | Description |
|----------|---------|-------------|
| `CORS_ORIGIN` | `http://localhost:8501` | Primary allowed CORS origin |
| `CORS_ORIGIN_ALT` | `http://localhost:8501` | Secondary CORS origin |

### File Upload

| Variable | Default | Description |
|----------|---------|-------------|
| `MAX_FILE_SIZE` | `52428800` | Maximum file size in bytes (50 MB) |
| `UPLOAD_DIR` | `backend/uploads` | Upload directory |

### Sandbox

| Variable | Default | Description |
|----------|---------|-------------|
| `SANDBOX_TIMEOUT` | `30` | Maximum execution time in seconds; the child process is killed when it expires |
| `SANDBOX_MEMORY_LIMIT_MB` | `2048` | Memory the code may allocate beyond the loaded libraries (enforced as an address-space limit). Replaces `SANDBOX_MEMORY_LIMIT`, which was never enforced |

Generated code always runs in a separate, resource-limited process (see **Security** below); there is no setting to disable that.

---

## Security

### Current Architecture

Insight Orchestra is designed as a **local-first, privacy-by-default** system:

| Measure | Implementation |
|---------|---------------|
| **Network isolation** | Runs on local machine or private network |
| **No external data leakage** | LLM credentials stay in `.env` (never committed) |
| **Sandboxed execution** | Generated code runs in a short-lived child process: import allowlist, RestrictedPython, scrubbed environment (no API keys), CPU/memory/file-size limits, kill-on-timeout. **Not** a hard security boundary: the child can still reach the network. For untrusted users, also restrict container egress and keep the default non-root container user |
| **Read-only database queries** | All connectors enforce SELECT-only |
| **SQL injection prevention** | Blocked keywords on query strings |
| **Path traversal protection** | Validates file paths against allowed directories |
| **CORS** | Configurable allowed origins |
| **Session isolation** | Per-user session storage via Redis or in-memory |
| **Data isolation** | **None between signed-in users.** Datasets, workspaces and shared sessions are visible to every signed-in user (single-team design). Do not enable `ALLOW_SIGNUP` on a server holding data that some users must not see |

### Recommended Deployment Practices

1. **Firewall**: Restrict ports 8000 and 8501 to trusted IPs
   ```bash
   sudo ufw allow from 127.0.0.1 to any port 8000
   sudo ufw allow from 192.168.1.0/24 to any port 8000
   sudo ufw allow from 192.168.1.0/24 to any port 8501
   ```

2. **Environment variables**: Store all secrets in `.env`; never commit to version control

3. **CORS**: Set explicit origins in production (not wildcard `*`)

4. **Demo mode**: Set `DEMO_MODE=false` in production to disable demo endpoints

---

## Troubleshooting

Start with `./setup.sh doctor` — it checks Docker, ports, `backend/.env`, and whether the backend/Ollama model are actually up, which covers most of what's below.

### "permission denied" reaching the Docker socket

If `./setup.sh` says Docker isn't reachable but `sudo systemctl status docker` shows the daemon running, this is why: **the daemon is up, but your user can't talk to its socket.** `/var/run/docker.sock` is owned by `root:docker` with mode `660`, so only `root` and members of the `docker` group may connect.

```bash
sudo usermod -aG docker "$USER"
newgrp docker          # applies the group to this shell only
```

Log out and back in (or reboot) so the membership applies to new sessions, then verify and re-run:

```bash
docker info >/dev/null && echo OK
./setup.sh
```

Prefer not to join the `docker` group? Membership is effectively root-equivalent. You can instead run `sudo ./setup.sh`, but be aware the containers will then create root-owned files in the project directory.

### Port 8000 already in use

```bash
# Kill process on port 8000
lsof -ti:8000 | xargs kill -9
```

### Ollama not responding

1. Check if the model is pulled:
   ```bash
   docker compose exec ollama ollama list
   # Should show qwen2.5:1.5b with ~1 GB size
   ```

2. If not listed, pull it:
   ```bash
   docker compose exec ollama ollama pull qwen2.5:1.5b
   ```

3. Verify `OLLAMA_BASE_URL` in `backend/.env` is set to `http://ollama:11434` — this is the Docker internal hostname. Using `http://localhost:11434` inside a container won't work.

### LLM read timeout

If you see `Read timed out` errors, the model is taking too long for your hardware.

**Solutions:**
1. Set `REQUEST_TIMEOUT=600` in `backend/.env` (already the recommended default)
2. For very low-spec machines (CPU-only, < 8 GB RAM): drop to `OLLAMA_MODEL=qwen2.5:0.5b` (~500 MB) — quality is noticeably lower but responses are faster

### Wrong model loaded

If the backend is using the wrong model after you change `OLLAMA_MODEL`:
```bash
# backend/.env is read when the container is created, not on restart —
# recreate it to pick up the new value
docker compose up -d --force-recreate backend
```

### Backend takes a long time to start

Expected on a first run, and on any run with a cold page cache. `uvicorn` binds
port 8000 almost immediately, but each worker then imports pandas, statsmodels
and the agent SDK before it can serve a request — a measured cold start was
**64 seconds**. Until that finishes, requests to the backend simply hang, and
`docker compose ps` reports the container as `health: starting`.

The frontend waits on the backend's healthcheck, so the whole stack looks idle
during this window. `./setup.sh` shows elapsed time while it waits.

If it's still unresponsive after a few minutes, that's no longer startup:

```bash
docker compose logs -f backend
```

### Frontend connection refused

- Ensure the backend is running: `docker compose ps`
- Check the CORS allowlist contains your frontend URL: `ALLOWED_ORIGINS=http://localhost:8501`
- Verify network: `curl -v http://localhost:8000/health`
- Frontend runs on port **8501** by default (not 3000).

If the UI loads but every request fails, and you're browsing from a *different*
machine than the one running Docker, the browser is most likely still calling
`http://localhost:8000` — which is itself, not the server. See
[Running it on a different machine](#running-it-on-a-different-machine).

### Connecting to a database on your host machine

The backend runs inside Docker, so `localhost` in a connection string means
the backend **container**, not your machine — `postgresql://user:pass@localhost:5432/db`
will fail with `Connection refused` even if Postgres is running right there
on your host. `postgres` as a hostname won't work either unless you've added
a `postgres` service to `docker-compose.yml` — this project doesn't ship one
by default, since it assumes you may already have a database running.

To reach a database on your host machine:

1. **Use `host.docker.internal` as the host**, not `localhost`:
   ```
   postgresql://user:pass@host.docker.internal:5432/db
   ```
   `docker-compose.yml` already maps this hostname for the `backend` service
   via `extra_hosts: ["host.docker.internal:host-gateway"]` — no compose
   changes needed.

2. **Make sure your host database actually accepts connections from
   containers**, not just `127.0.0.1`. For PostgreSQL:
   ```bash
   # In postgresql.conf (e.g. /etc/postgresql/14/main/postgresql.conf):
   listen_addresses = 'localhost,172.17.0.1'   # 172.17.0.1 is Docker's default bridge gateway

   # In pg_hba.conf, scope it to just the database/user/network you need:
   host    mydb    myuser    172.30.0.0/16    scram-sha-256
   ```
   The second value isn't the docker0 subnet (`172.17.0.0/16`) — it's the
   *backend container's own* network (`insight-orchestra-network`, `172.30.0.0/16`
   by default). Docker doesn't NAT the source address between bridges on the
   same host, so Postgres sees the connection arriving from the container's
   real IP, not from `172.17.0.1`. Confirm the actual subnet with:
   ```bash
   docker inspect insight-orchestra-backend-1 --format '{{json .NetworkSettings.Networks}}'
   ```
   Then restart Postgres: `sudo systemctl restart postgresql`.

3. **Same idea applies to MySQL** — bind beyond `127.0.0.1` and grant the
   user access from the container's subnet.

This only matters for a **host-installed** database. If your database
already runs in Docker on the same `insight-orchestra-network`, just use its
service name as the host instead (e.g. `postgresql://user:pass@postgres:5432/db`).

---

## Performance Tips

- **Recommended model**: `qwen2.5:1.5b` (~1 GB) — good balance of quality and speed on CPU-only machines. For higher quality on faster machines, `qwen2.5:3b` (~1.9 GB) also works.
- **Faster responses**: Increase `OLLAMA_NUM_GPU=1` in environment if an NVIDIA GPU is available
- **Faster frontend builds**: Use `npm ci` instead of `npm install`
- **Incremental testing**: `pytest tests/test_file.py -v` to avoid running full suite during development

---

## Next Steps

- [Architecture Overview](ARCHITECTURE.md)
- [Agent Pipeline Guide](AGENTS.md)
- [API Reference](API_REFERENCE.md)
- [Contributing Guide](../CONTRIBUTING.md)
