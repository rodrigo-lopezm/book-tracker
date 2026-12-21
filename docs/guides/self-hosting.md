# Self-Hosting Guide (`Docker Compose` & Offline Polish)

Book Tracker (**Leafline**) is designed to run privately on a personal computer, Raspberry Pi, or home server/NAS with full ownership of your data. Self-hosted instances run without accounts, tracking scripts, or cloud quotas, and bundle all typography and icon fonts locally inside the Vite build so the UI works offline or over a local network without contacting Google Fonts CDNs.

---

## 1. Requirements

- **Recommended (Docker):** Docker Engine + Docker Compose v2 (`docker compose`)
- **Bare-metal alternative:** Python 3.11+, [`uv`](https://docs.astral.sh/uv/), and Node.js 22 LTS (see [README.md](../../README.md))

---

## 2. Quick Start with Docker Compose (SQLite Default)

1. **Clone the repository, prepare `./data`, and create `.env`:**

   ```bash
   git clone https://github.com/rodrigo-lopezm/book-tracker.git
   cd book-tracker
   mkdir -p data
   cp .env.example .env
   ```

   > **Linux / NAS permissions:** Creating `data/` before running `docker compose up` ensures the directory is owned by your user (matching UID `1000` inside the non-root `api` container). If Docker created `data/` as `root` on an earlier run, fix ownership with `sudo chown -R 1000:1000 data`.

2. **Configure `USER_AGENT` in `.env`:**

   Open Library requests a descriptive `User-Agent` contact header (`BookTracker/1.0 (your-email@example.com)`). Replace the placeholder in `.env`:

   ```env
   USER_AGENT="BookTracker/1.0 (your-email@example.com)"
   # Optional fallback when Open Library misses an edition:
   # GOOGLE_BOOKS_API_KEY=""
   ```

   > **Note:** If `USER_AGENT` is left unconfigured, the API still starts and supports Google Books (when enabled) and manual book creation; only Open Library ISBN lookups are skipped.

3. **Start the stack:**

   ```bash
   docker compose up -d --build
   ```

   This builds two non-root containers:
   - `api`: FastAPI + `uvicorn` on internal port `8000`, persisting SQLite data to `./data/books.db` via the `./data:/app/data` bind mount.
   - `web`: Multi-stage React/Vite static bundle served by unprivileged Nginx on `http://localhost:8080` (override with `BOOK_TRACKER_PORT` in `.env`), reverse-proxying `/api/*` and `/health` to `http://api:8000` over the internal Docker network.

   **Using prebuilt multi-arch images (`amd64` + `arm64` / Raspberry Pi):** Once a version tag (such as `v1.1.0`) has been published to GitHub Container Registry (`ghcr.io`), you can skip local building with [`docker-compose.ghcr.yml`](../../docker-compose.ghcr.yml):

   ```bash
   docker compose -f docker-compose.yml -f docker-compose.ghcr.yml pull
   docker compose -f docker-compose.yml -f docker-compose.ghcr.yml up -d --no-build
   ```

   Pin a specific version by setting `BOOK_TRACKER_TAG=1.1.0` in `.env` (defaults to `latest`).

4. **Verify health:**

   Open `http://localhost:8080` in your browser, or run:

   ```bash
   curl -fsS http://localhost:8080/health
   # Expected: {"status":"ok"}
   ```

---

## 3. Architecture Notes: Offline Assets & Same-Origin Routing

- **Zero external font CDN calls:** `Bitter`, `Instrument Sans`, `Source Code Pro`, and `Material Symbols Outlined Variable` are bundled as local WOFF2 assets via `@fontsource/*` during `npm run build`. No requests are sent to `fonts.googleapis.com` or `fonts.gstatic.com`.
- **Same-origin API proxy (`VITE_API_BASE_URL=/`):** The Dockerized frontend builds with `VITE_API_BASE_URL=/`, causing API requests to target relative `/api/...` and `/health` paths on the same origin as the page. Accessing your library from a LAN IP (`http://192.168.1.50:8080`) or Tailscale hostname works immediately without adding extra origins to `CORS_ALLOWED_ORIGINS`.
- **Book covers:** Metadata lookups cache cover URLs (`cover_url`) returned by providers or edited by you. When completely offline or when an external cover fails to load, `BookCover` renders a local clothbound SVG/CSS placeholder.
- **Installable PWA & Mobile Barcode Scanner:** Leafline ships a web app manifest (`/manifest.webmanifest`), custom Leafline PNG icons, and a minimal static-shell-only service worker (`/sw.js` — `/api/*` and `/health` are always network-only so reading data is never served stale).
  - **HTTPS / `localhost` vs. plain HTTP LAN:** Browsers allow live camera barcode scanning (`getUserMedia`) and PWA installation strictly on **`https://`** or **`http://localhost`**. On plain-HTTP LAN addresses (`http://192.168.x.x:8080`), Leafline automatically falls back to **barcode photo capture** (take/select a photo of the book's barcode — decoded 100% locally in your browser without uploading the photo). For live camera + PWA install on your phone, front Leafline with HTTPS (e.g., Tailscale Serve, Caddy, or Nginx with TLS).

---

## 4. LAN Access & Reverse Proxy (`TRUST_PROXY_HEADERS`)

If you expose Book Tracker behind Nginx, Caddy, Traefik, or Cloudflare:

1. Proxy traffic to the `web` container (`127.0.0.1:8080`).
2. Keep `api` port `8000` unpublished unless you explicitly need direct API access.
3. By default, `TRUST_PROXY_HEADERS="false"` causes rate limiting (`slowapi`) to treat the Nginx container IP as the client IP (`120/minute` reads, `30/minute` writes/lookups), which is sufficient for single-household self-hosting.
4. If multiple household devices or external users share the instance and you want per-client IP rate limiting, set in `.env`:

   ```env
   TRUST_PROXY_HEADERS="true"
   # Set to 1 if only the built-in web Nginx sits in front of api,
   # or 2 if an outer proxy (Caddy/Traefik/Cloudflare) sits in front of web:
   TRUSTED_PROXY_HOPS="1"
   ```

5. **Outer proxy limits & camera header:** The built-in `web` Nginx already allows up to `20m` uploads on `/api/` (for large CSV/JSON imports), `180s` upstream timeouts, and emits `Permissions-Policy: camera=(self)`. If you place an outer reverse proxy (Nginx, Caddy, Traefik) in front of `web`, ensure it allows at least `20m` request bodies on `/api/` and does **not** override `Permissions-Policy` back to `camera=()`.

---

## 5. Switching to PostgreSQL (`--profile postgres`)

SQLite (`./data/books.db`) is the recommended default for personal self-hosting. If you prefer PostgreSQL 16 in Docker:

1. Update `.env` with strong credentials and point `DATABASE_URL` at the `postgres` service hostname:

   ```env
   POSTGRES_DB="book_tracker"
   POSTGRES_USER="booktracker"
   POSTGRES_PASSWORD="change-me-to-a-strong-password"
   DATABASE_URL="postgresql://booktracker:change-me-to-a-strong-password@postgres:5432/book_tracker"
   ```

2. Start Compose with the `postgres` profile enabled:

   ```bash
   docker compose --profile postgres up -d --build
   ```

PostgreSQL data is persisted in the named `postgres_data` Docker volume, and `PostgresBookRepository` initializes tables, indexes, and `tsvector` GIN search indexes automatically on first request.

> **Using an External / Cloud-Hosted PostgreSQL Database (Neon, Supabase, Aiven, or Remote VPS):** You do not need `--profile postgres` if you prefer hosting your database in the cloud while running Leafline locally. Simply set `DATABASE_URL="postgresql://user:pass@your-cloud-db-host:5432/book_tracker?sslmode=require"` in `.env` and start the standard 2-container stack (`docker compose up -d`). Leafline automatically initializes its PostgreSQL schema on first connection.

---

## 6. Backups & Updates

### In-App CSV Migration & Full JSON Backup Restore

From the Library header (**Import / Export**), you can:
- **Import CSV:** Migrate libraries directly from **Goodreads**, **StoryGraph**, **Leafline**, or generic CSVs with a dry-run preview, duplicate handling, and optional batched ISBN metadata enrichment.
- **Export CSV:** Download a formula-safe, Goodreads-superset CSV of your tracked library (`GET /api/books/export/csv`).
- **Export & Restore JSON:** Download a complete portable JSON backup (books, reading sessions, ratings, notes, and overrides) and restore it idempotently onto a fresh SQLite or PostgreSQL server via the **Restore JSON** tab (`POST /api/books/import/json`).

### SQLite Backup (WAL-safe)

Because SQLite runs in WAL mode, always use SQLite's online backup command (or stop the `api` container first) so `-wal` and `-shm` changes are included:

```bash
# Option A: online backup while running (requires sqlite3 CLI on host)
sqlite3 data/books.db ".backup 'data/books-backup-$(date +%F).db'"

# Option B: cold copy
docker compose stop api
cp data/books.db "books-backup-$(date +%F).db"
docker compose start api
```

### PostgreSQL Backup

```bash
docker compose exec -T postgres pg_dump -U "${POSTGRES_USER:-booktracker}" "${POSTGRES_DB:-book_tracker}" > "book_tracker-$(date +%F).sql"
```

### Updating to a New Version

```bash
# If building from source:
git pull --ff-only
docker compose up -d --build

# If using prebuilt GHCR images:
docker compose -f docker-compose.yml -f docker-compose.ghcr.yml pull
docker compose -f docker-compose.yml -f docker-compose.ghcr.yml up -d --no-build
```

### Update Notifications & Optional One-Click Updates

Leafline checks GitHub Releases periodically (cached in memory for 6 hours, sending zero personal data) and shows a subtle, toggleable **"Update available"** banner when a newer release or PWA build is ready:

- **Toggle in the UI:** Open **Updates** in the sidebar footer (or click **Turn off** in the banner) to disable or re-enable in-app update notifications at any time.
- **Air-gapped / strictly offline hosts:** Set `UPDATE_CHECK_ENABLED="false"` in `.env` so the server never contacts `api.github.com`.
- **One-click PWA reload:** After updating your containers, open tabs automatically detect the refreshed Service Worker and show an **"Update now"** button to reload cleanly.
- **Optional one-click container updates (Watchtower / Portainer):** Non-root containers deliberately do **not** mount `/var/run/docker.sock`. If you want an **"Update server now"** button directly inside the **Updates** dialog, run a separate updater such as [Watchtower](https://containrrr.dev/watchtower/http-api-mode/) with `--http-api-update` (or a Portainer webhook) on your internal Docker network and set in `.env`:

  ```env
  UPDATE_WEBHOOK_URL="http://watchtower:8080/v1/update"
  UPDATE_WEBHOOK_TOKEN="your-random-watchtower-token"
  ```

  When `AUTH_ENABLED="true"`, only `admin` accounts can trigger the webhook; in `OFFICIAL_CLOUD_MODE="true"`, it is permanently disabled.

---

## 7. Optional Multi-User Authentication (`AUTH_ENABLED`)

Book Tracker supports **three** authentication modes so you can pick the right balance for your home network:

1. **No Login (Default — `AUTH_ENABLED="false"`):** Zero sign-in screens; everyone accessing the app shares one unrestricted local library.
2. **Local LAN Passwords (`AUTH_ENABLED="true"` + `LOCAL_AUTH_ENABLED="true"`):** Best for households or shared LANs without a public domain or internet OAuth apps. Each person signs in with their own **username + password** (hashed with **Argon2id**, or memory-hard `scrypt` fallback if native CFFI DLLs are unavailable on Windows bare-metal) and keeps a completely separate reading shelf.
   - The **first account registered** automatically becomes `admin`.
   - Once everyone in your household has created an account, set `ALLOW_REGISTRATION="false"` and restart `api` to lock new signups.
   - **Plain HTTP LANs (`http://192.168.x.x:8080`):** Set `COOKIE_SECURE="false"` when serving without HTTPS (browsers drop `Secure` cookies on plain HTTP). Keep `COOKIE_SECURE="true"` whenever behind HTTPS.

   ```env
   AUTH_ENABLED="true"
   LOCAL_AUTH_ENABLED="true"
   ALLOW_REGISTRATION="true"        # Change to "false" once household members have registered
   JWT_SECRET="generate-a-real-random-secret-at-least-32-chars"
   COOKIE_SECURE="false"            # Set "true" when accessed over HTTPS
   ```

3. **OAuth 2.0 (`GITHUB_*` / `GOOGLE_*`) — Alone or Combined with Local Passwords:** Configure a unique random `JWT_SECRET` (at least 32 characters — `.env.example` placeholder strings are rejected at startup) and add GitHub and/or Google OAuth 2.0 credentials (see [`.env.example`](../../.env.example)):

```env
AUTH_ENABLED="true"
LOCAL_AUTH_ENABLED="false"       # Or "true" to offer both local passwords and OAuth
JWT_SECRET="generate-a-real-random-secret-at-least-32-chars"
COOKIE_SECURE="true"             # Set to "false" ONLY for local http:// development/LAN
FRONTEND_URL="https://books.example.com"
PUBLIC_API_URL="https://books.example.com"   # Recommended behind an outer TLS proxy
TRUST_PROXY_HEADERS="true"       # Required when an outer proxy terminates HTTPS
TRUSTED_PROXY_HOPS="2"           # 1 = built-in web Nginx only; 2 = outer TLS proxy + web Nginx
ADMIN_EMAILS="you@example.com"
GITHUB_CLIENT_ID="..."
GITHUB_CLIENT_SECRET="..."
```

Generate a random secret locally with `python -c "import secrets; print(secrets.token_urlsafe(48))"`. Register the OAuth callback URL as `<PUBLIC_API_URL>/api/auth/github/callback` (and/or `/api/auth/google/callback`). Once signed in, users can manage their local password, link/unlink OAuth providers, or click **Sign out all devices** from **Account & Sign-In** in the sidebar.
