# Cloud Production Deployment Guide (Free-Tier EU Stack)

This guide deploys **Book Tracker / Leafline** to a zero-cost or low-cost **EU-hosted cloud stack** with PostgreSQL, OAuth 2.0 + PKCE authentication, optional supporter perks (`OFFICIAL_CLOUD_MODE=true`), and Spain/EU GDPR compliance.

> **Personal Self-Hosting?** If you just want to run Leafline privately on your own laptop, NAS, or home server with zero login and zero cloud quotas, use [`docs/guides/self-hosting.md`](self-hosting.md) instead.

---

## 1. Recommended Free-Tier EU Architecture

```mermaid
flowchart LR
    Browser["Reader Browser"]
    Edge["Vercel / Netlify / Cloudflare\n(React + Vite Static SPA)"]
    API["Render (Frankfurt) or Fly.io (Madrid)\n(FastAPI Docker Container)"]
    DB[("Neon or Supabase\nPostgreSQL (EU Region)")]
    OAuth["GitHub / Google\nOAuth 2.0 + PKCE"]
    Catalog["Open Library &\nGoogle Books APIs"]

    Browser -->|HTTPS| Edge
    Browser -->|"HTTPS + HttpOnly JWT Cookie"| API
    API -->|TLS + psycopg v3| DB
    Browser -.->|"User-Initiated Login"| OAuth
    API -.->|"Code Exchange"| OAuth
    API -.->|"ISBN Lookup Only (No PII)"| Catalog
```

**Why EU regions?** Placing PostgreSQL and the FastAPI container in EU regions (e.g., Frankfurt `eu-central-1` / Madrid `mad`) simplifies GDPR compliance documented in [`docs/LEGAL_GDPR.md`](../LEGAL_GDPR.md).

---

## 2. Step 1 — Provision EU PostgreSQL (Neon or Supabase)

1. Create a free PostgreSQL database in an **EU region**:
   * **Neon:** Choose `Europe (Frankfurt) — aws-eu-central-1`.
   * **Supabase:** Choose `Central EU (Frankfurt)` or `West EU (Ireland)`.
2. Copy the PostgreSQL connection string and ensure TLS is enforced (`?sslmode=require`):
   ```text
   postgresql://<user>:<password>@<eu-host>:5432/<database>?sslmode=require
   ```
3. You do **not** need to run manual SQL migrations: on first startup, `PostgresBookRepository` automatically creates and migrates `users`, `user_oauth_accounts`, `works`, `books_catalog` (with GIN full-text index), `user_books`, `reading_sessions`, and `user_book_overrides` idempotently.

---

## 3. Step 2 — Choose Your Domain & Cookie Strategy

Because session authentication uses an **`HttpOnly`, `Secure` JWT cookie** (`bt_session`), pick one of these two topologies before creating OAuth apps:

| Topology | Frontend URL | API URL | `COOKIE_SAMESITE` | `VITE_API_BASE_URL` |
| :--- | :--- | :--- | :--- | :--- |
| **A. Custom Domain (Recommended)** | `https://books.example.com` | `https://api.books.example.com` | `lax` (strongest CSRF protection) | `https://api.books.example.com` |
| **B. Split Free Subdomains** | `https://leafline.vercel.app` | `https://leafline-api.onrender.com` | `none` *(requires `COOKIE_SECURE=true`)* | `https://leafline-api.onrender.com` |

> **Tip:** Option A (same parent domain under Cloudflare DNS) lets browsers send `SameSite=Lax` cookies natively without third-party cookie blocking in Safari/Brave/Firefox! Option B works out of the box when `COOKIE_SAMESITE="none"` and `COOKIE_SECURE="true"`.

---

## 4. Step 3 — Register OAuth 2.0 Applications (GitHub and/or Google)

You must enable at least one provider when `AUTH_ENABLED="true"` (enabling both lets users link GitHub + Google to one account).

### GitHub OAuth App
1. Go to **GitHub → Settings → Developer settings → OAuth Apps → New OAuth App**.
2. Set:
   * **Homepage URL:** `<FRONTEND_URL>` (e.g., `https://books.example.com`)
   * **Authorization callback URL:** `<PUBLIC_API_URL>/api/auth/github/callback`
3. Save the **Client ID** (`GITHUB_CLIENT_ID`) and generate a **Client Secret** (`GITHUB_CLIENT_SECRET`).

### Google OAuth 2.0 Client
1. Go to **Google Cloud Console → APIs & Services → Credentials → Create OAuth client ID (Web application)**.
2. Set:
   * **Authorized JavaScript origins:** `<FRONTEND_URL>`
   * **Authorized redirect URIs:** `<PUBLIC_API_URL>/api/auth/google/callback`
3. Save `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET`.

---

## 5. Step 4 — Deploy the FastAPI Backend (Render or Fly.io)

### Option A: Render (`render.yaml`)
1. Connect your GitHub repository in **Render → New → Blueprint**; Render automatically detects [`render.yaml`](../../render.yaml) (Docker build, EU **Frankfurt** region, `/health` probe).
2. Fill in the prompted `sync: false` secrets in the Render dashboard:
   * `DATABASE_URL` — your Neon/Supabase EU PostgreSQL URL (`?sslmode=require`)
   * `USER_AGENT` — e.g., `LeaflineCloud/1.0 (contact@example.com)`
   * `FRONTEND_URL` — e.g., `https://books.example.com`
   * `PUBLIC_API_URL` — e.g., `https://api.books.example.com` (or `https://leafline-api.onrender.com`)
   * `CORS_ALLOWED_ORIGINS` — exact frontend origin (e.g., `https://books.example.com`; never `*`)
   * `COOKIE_SAMESITE` — prompted (`sync: false`): set to `lax` (same parent domain) or `none` (split domains, requires `COOKIE_SECURE=true`)
   * `ADMIN_EMAILS` — comma-separated verified operator email(s)
   * `GITHUB_CLIENT_ID` / `GITHUB_CLIENT_SECRET` and/or `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET`
   * Optional: `GOOGLE_BOOKS_API_KEY`, `SUPPORTER_EMAILS`, `CLOUD_SUPPORTER_URL`

### Option B: Fly.io (`fly.toml`)
1. Edit `app = "leafline-api"` in [`fly.toml`](../../fly.toml) to a unique app name if needed (defaults to EU **Madrid** `mad`).
2. Generate a random 64-char `JWT_SECRET` locally:
   ```bash
   python -c "import secrets; print(secrets.token_urlsafe(48))"
   ```
3. Set secrets via Fly CLI (never commit secrets to `fly.toml`):
   ```bash
   fly launch --no-deploy --copy-config
   fly secrets set \
     DATABASE_URL="postgresql://..." \
     USER_AGENT="LeaflineCloud/1.0 (contact@example.com)" \
     JWT_SECRET="<random-secret-at-least-32-chars>" \
     FRONTEND_URL="https://books.example.com" \
     PUBLIC_API_URL="https://api.books.example.com" \
     CORS_ALLOWED_ORIGINS="https://books.example.com" \
     ADMIN_EMAILS="admin@example.com" \
     GITHUB_CLIENT_ID="..." \
     GITHUB_CLIENT_SECRET="..."
   fly deploy
   ```
4. If routing traffic through **Cloudflare Proxy** in front of Render/Fly.io (2 proxies), set `TRUSTED_PROXY_HOPS="2"` so `slowapi` rate limits real client IPs accurately instead of Cloudflare edge IPs.

---

## 6. Step 5 — Deploy the Frontend SPA (Vercel, Netlify, or Cloudflare Pages)

All fonts and Material Symbols icons are bundled locally via `@fontsource/*`, so the frontend makes **zero third-party font requests**.

### Option A: Vercel (`frontend/vercel.json`)
1. Import the repository in **Vercel** and set **Root Directory** to `frontend`.
2. Vercel automatically reads [`frontend/vercel.json`](../../frontend/vercel.json) (Vite build, SPA rewrite, strict `Content-Security-Policy` with `img-src ... blob:` & `worker-src 'self'`, `Permissions-Policy: camera=(self)` for on-device barcode scanning, `/sw.js` `no-cache` headers for PWA updates, HSTS/XFO security headers, and immutable asset caching).
3. Add build environment variable:
   * `VITE_API_BASE_URL` = `https://api.books.example.com` (exact backend origin, no trailing slash)
4. Deploy!

### Option B: Netlify (`frontend/netlify.toml`)
1. Import the repository in **Netlify**, set **Base directory** to `frontend` (reads [`frontend/netlify.toml`](../../frontend/netlify.toml), including SPA fallback, `camera=(self)` + PWA CSP headers, and `/sw.js` `no-cache` headers).
2. Add environment variable `VITE_API_BASE_URL` = `https://api.books.example.com`.
3. Deploy!

### Option C: Cloudflare Pages
1. Connect the repository in **Cloudflare Pages**:
   * **Root directory:** `frontend`
   * **Build command:** `npm run build`
   * **Output directory:** `dist`
   * **Environment variable:** `VITE_API_BASE_URL=https://api.books.example.com`
2. Add matching security & PWA headers via a Cloudflare Pages `_headers` file or Transform Rules (`Permissions-Policy: camera=(self)`, CSP allowing `img-src 'self' https: data: blob:` and `worker-src 'self'`, and `Cache-Control: no-cache, no-store, must-revalidate` on `/sw.js`).
3. Attach your custom domain via Cloudflare DNS (`books.example.com` → Pages, `api.books.example.com` → Render/Fly.io).

---

## 7. Post-Deployment Verification Checklist

Before sharing the public URL, run through these checks:

1. **API Health & Auth Boot:**
   ```bash
   curl -fsS https://api.books.example.com/health
   # Expected: {"status":"ok"}

   curl -fsS https://api.books.example.com/api/auth/me
   # Expected: {"auth_enabled":true,"authenticated":false,"providers":[...],"cloud":{"official_cloud_mode":true,...}}
   ```
2. **OAuth Login & Multi-Provider Link:** Sign in with GitHub or Google, open **Account & Sign-In**, verify your profile/role/tier, link a second provider, and test unlinking.
3. **Cloud Quotas & Per-User Overrides:** Confirm Core Analytics (`/api/analytics/overview`), reading sessions, and library tracking work for free accounts, Advanced Analytics shows the voluntary supporter callout for free accounts, and edition edits show **Personal override** without affecting other accounts.
4. **GDPR Self-Service Verification:**
   * Click **Download my data (JSON)** and verify the downloaded archive contains profile, books, sessions, and overrides.
   * Test **Edit display name** (`PATCH /api/auth/me`).
   * Create a throwaway test account and verify **Delete account** (`DELETE /api/auth/me`) erases it completely and invalidates the old session cookie.
5. **Migration, Barcode Scanner & PWA Verification:**
   * Test **Import / Export** (CSV preview/import/export and JSON backup preview/restore) and confirm free-tier cloud quotas & per-user edition overrides are respected.
   * On mobile HTTPS, open **Add Book → Scan ISBN** and verify live camera barcode detection works without CSP or `Permissions-Policy` errors.
   * Confirm the Service Worker (`/sw.js`) registers cleanly and **never** caches `/api/` or `/health` responses in DevTools → Application → Cache Storage.
6. **Privacy & Headers Audit:** Open browser DevTools → Network & Application → Cookies:
   * Verify **zero** requests to `fonts.googleapis.com` or `fonts.gstatic.com`.
   * Verify **only** `bt_session` (`HttpOnly`, `Secure`) exists when signed in.
   * Complete the operator checklist in [`docs/LEGAL_GDPR.md`](../LEGAL_GDPR.md).
