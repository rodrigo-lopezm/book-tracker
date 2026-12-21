# Legal Notice, Privacy Policy, Cookie Policy & GDPR Compliance (Spain / EU)

> **Scope & Status:** This document governs the official hosted cloud deployment of **Book Tracker / Leafline** (`OFFICIAL_CLOUD_MODE=true`) under **Regulation (EU) 2016/679 (GDPR)**, **Spain's Organic Law 3/2018 (LOPDGDD)**, **Law 34/2002 (LSSI-CE)**, and the **EU ePrivacy Directive (2002/58/EC)**.
>
> **Self-Hosted Instances:** When you run Book Tracker privately on your own hardware (`AUTH_ENABLED=false`, `OFFICIAL_CLOUD_MODE=false`), all reading data stays on your own machine/SQLite or PostgreSQL database and **no operator outside your household processes your data**. If you host a multi-user instance for third parties, you act as the Data Controller for that instance and must fill in the operator placeholders below.

---

## 1. Legal Notice (*Aviso Legal* — Spanish LSSI-CE)

> **Non-Commercial / Hobby Public Instances (No NIF Required):** Under **LSSI-CE Art. 1 & Art. 10**, publishing a formal *Aviso Legal* containing a Tax ID (**NIF/CIF**) and street address applies strictly to services conducting an **economic activity** (paid subscriptions, feature-gated paywalls, ads, or commercial resale). If you run a **strictly free, non-commercial personal or hobby instance** with zero ads and zero paid/gated perks, omit the NIF and street address and provide a clear **GDPR privacy contact email** (Section 2) so users can exercise their data rights. *(Consult a qualified Spanish legal advisor before enabling paid or feature-gated tiers.)*

In accordance with Article 10 of Law 34/2002 of 11 July on Information Society Services and Electronic Commerce (LSSI-CE) *(applicable when operating as an economic activity)*:

* **Service Name:** Leafline (Book Tracker)
* **Data Controller / Operator:** `[OPERATOR_FULL_NAME_OR_ENTITY]`
* **Tax / ID Number (NIF/CIF):** `[OPERATOR_NIF_OR_EXEMPT_NOTICE]` *(required only if conducting economic activity under LSSI-CE Art. 10)*
* **Jurisdiction / Address:** `[OPERATOR_CITY_PROVINCE], Spain`
* **Privacy & Legal Contact Email:** `[PRIVACY_CONTACT_EMAIL]`
* **Source Repository:** `[PUBLIC_REPOSITORY_URL]`
* **Nature of Service:** Independent, open-source, non-commercial personal reading archive software offered free of charge, with optional voluntary supporter contributions to offset cloud hosting costs.

---

## 2. Privacy Policy (*Política de Privacidad* — GDPR & LOPDGDD)

### 2.1 Categories of Personal Data Collected
We follow strict **data minimization (GDPR Art. 5(1)(c))** and collect only what is strictly necessary to provide your personal reading archive:

| Data Category | Exact Stored Fields | Source | Purpose |
| :--- | :--- | :--- | :--- |
| **Account Identity** | Internal random UUID (`users.id`), optional verified email (`users.email`), optional username (`users.username`), optional display name (`users.display_name`), optional salted Argon2id password hash (`users.password_hash`, **only** when `LOCAL_AUTH_ENABLED=true` on self-hosted/LAN instances), role (`user`/`admin`), tier (`free`/`pro`/`self_hosted`), `token_version` | OAuth 2.0 provider (GitHub or Google), local registration (if enabled), or user rectification | Authenticate sessions, isolate your private library, revoke sessions across devices, and apply voluntary supporter perks |
| **Linked OAuth Identities** | Provider name (`github`/`google`), opaque provider user ID (`provider_user_id`), optional verified `provider_email`, link timestamp | OAuth 2.0 callback | Allow sign-in and explicit multi-provider account linking without storing passwords |
| **Personal Reading Records** | Tracked book references, shelf status, 0–10 rating, reread count, personal notes, `read_date` (`user_books`) | User input or user-initiated CSV/JSON import | Core reading tracker functionality |
| **Reading Sessions** | Session date, pages read, current page, duration, chapter, session notes (`reading_sessions`) | User input or JSON backup restore | Reading progress bars, streaks, and pace analytics |
| **Personal Edition Overrides** | Per-user metadata edits on shared editions (`user_book_overrides`) | User input or JSON backup restore | Isolate your custom edition metadata without modifying other users' libraries |
| **Transient Security Metadata** | Client IP address (in-memory rate-limiting counters via `slowapi`, never persisted to the database) | Incoming HTTP request | Anti-abuse and DoS protection |

**What we do NOT collect or store:**
* **Zero passwords in Official Cloud Mode** (hosted cloud uses OAuth 2.0 + PKCE `S256` exclusively; self-hosted LAN deployments that explicitly opt into `LOCAL_AUTH_ENABLED=true` hash local passwords with Argon2id or OWASP memory-hard `scrypt` fallback).
* **Zero camera frames or barcode photos:** Optional browser ISBN barcode scanning and photo barcode decoding run 100% on-device in your browser; neither video frames nor photos are ever transmitted to any server.
* **Zero advertising profiles, tracking pixels, behavioral telemetry, or third-party analytics.**
* **Zero third-party font CDN requests:** All web fonts and icons (`Bitter`, `Instrument Sans`, `Source Code Pro`, `Material Symbols`) are bundled locally via `@fontsource/*` so your browser never pings Google Fonts.
* **No personal data sent to book lookup APIs or release checks:** External ISBN lookups to Open Library or Google Books transmit only the ISBN and the application's configured `USER_AGENT`—and optional cached server-side GitHub release checks (`UPDATE_CHECK_ENABLED`) transmit only the generic `BookTracker/<version>` header, never your user ID, email, or reading notes.

### 2.2 Legal Basis for Processing (GDPR Art. 6)
* **Contract / Service Performance (`Art. 6(1)(b)`):** Storing your account, linked OAuth providers, reading library, reading sessions, and edition overrides to provide the reading tracker you requested.
* **Legitimate Interest (`Art. 6(1)(f)`):** Transient IP-based rate limiting (`slowapi`), CSRF `Origin`/`Referer` enforcement, and minimal server error logs to protect service security and prevent abuse.
* **Legal Obligation (`Art. 6(1)(c)`):** Complying with applicable Spanish/EU legal obligations when required.

### 2.3 Sub-Processors, EU Residency & International Transfers
Before enabling the official hosted cloud (`OFFICIAL_CLOUD_MODE=true`), configure EU regions for every infrastructure sub-processor:

| Sub-Processor | Role | Preferred Region | Safeguards |
| :--- | :--- | :--- | :--- |
| **PostgreSQL Host** (e.g., Supabase / Neon) | Primary relational database | EU (Frankfurt `eu-central-1` / Ireland `eu-west-1`) | EU residency + DPA |
| **Backend API Host** (e.g., Render / Fly.io) | FastAPI application container | EU (Frankfurt `fra` / Madrid `mad`) | EU residency + DPA |
| **Frontend / Edge Host** (e.g., Vercel / Netlify / Cloudflare) | Static SPA assets + TLS termination | EU edge network | EU-US DPF / SCCs + DPA |
| **GitHub OAuth / Google OAuth** | User-initiated sign-in only | Global (chosen by user) | User-initiated OAuth 2.0 + PKCE (`S256`); EU-US DPF / SCCs |
| **Open Library / Google Books** | Book metadata by ISBN only | Public catalog APIs | No user PII transmitted |

### 2.4 Data Retention
* **Active Accounts:** Personal data is retained only while your account remains active.
* **Deleted Accounts:** Deleting your account immediately and permanently erases your `users` row, cascading automatically (`ON DELETE CASCADE`) across `user_oauth_accounts`, `user_books`, `reading_sessions`, and `user_book_overrides`, and permanently deleting any private ISBN-less manual books created exclusively by you. Shared ISBN catalog records remain anonymized (`created_by_user_id = NULL`).
* **Database Backups:** Automated infrastructure backups expire and rotate within `[BACKUP_RETENTION_DAYS, e.g., 7–30]` days.
* **Session Cookies:** Short-lived OAuth PKCE state cookies expire in **10 minutes**; session cookies expire in **7 days** (configurable via `JWT_EXPIRE_MINUTES`), immediately on sign-out, or immediately across all devices via **Sign out all devices** (`POST /api/auth/logout-all`, which increments your account's `token_version`).

### 2.5 Your GDPR & ARCO-POL Rights (Self-Service Endpoints)
Under GDPR Articles 15–22 and LOPDGDD Articles 12–18, you have the right to **Access, Rectification, Erasure ("Right to be Forgotten"), Restriction, Objection, and Data Portability**:

| Right | Self-Service Action in Leafline | API Endpoint |
| :--- | :--- | :--- |
| **Access & Portability** (Art. 15, Art. 20) | **Account & Sign-In** (or **Privacy & Data**) → **Download my data (JSON)**; or **Import / Export** → **Export CSV** / **Restore JSON** | `GET /api/auth/me/export`, `GET /api/books/export/csv`, `POST /api/books/import/json` |
| **Rectification** (Art. 16) | **Account & Sign-In** → Edit **Display name**, or edit any book/session directly | `PATCH /api/auth/me` |
| **Erasure** (Art. 17) | **Account & Sign-In** → **Delete account & all data** (type `DELETE` to confirm) | `DELETE /api/auth/me` |
| **Disconnect Provider** | **Account & Sign-In** → **Unlink** (when ≥ 2 providers are linked) | `DELETE /api/auth/providers/{provider}` |
| **Restriction / Objection / Complaint** | Email `[PRIVACY_CONTACT_EMAIL]` (response within 1 month), or lodge a complaint with the **Agencia Española de Protección de Datos (AEPD)** at `https://www.aepd.es`. | — |

---

## 3. Cookie & Local Storage Policy (ePrivacy Directive & LSSI-CE Art. 22.2)

**Leafline uses strictly necessary technical storage only.** We do **not** set any advertising, analytics, cross-site tracking, or marketing cookies.

| Name | Type | Purpose | Duration | Exempt under LSSI-CE Art. 22.2? |
| :--- | :--- | :--- | :--- | :--- |
| `bt_session` | `HttpOnly`, `Secure`, `SameSite=Lax` *(or `SameSite=None` for split-domain cloud)* cookie | Signed stateless JWT identifying your active login session (only when `AUTH_ENABLED=true`) | 7 days (or sign-out) | **Yes** — strictly necessary for user-requested authentication |
| `bt_oauth_state` | `HttpOnly`, `Secure`, `SameSite=Lax` *(or `SameSite=None` for split-domain cloud)* cookie | Signed PKCE + CSRF nonce protecting OAuth sign-in/link redirects | 10 minutes (cleared on callback) | **Yes** — strictly necessary for OAuth security |
| `book-tracker-theme` | Browser `localStorage` | Remembers Daylight / Nightstand dark-mode preference locally | Persistent (local only) | **Yes** — user-selected UI preference |
| `book-tracker-view-mode` | Browser `localStorage` | Remembers Cover Grid vs. Table view preference locally | Persistent (local only) | **Yes** — user-selected UI preference |
| `leafline-isbn-scan-queue` | Browser `localStorage` | Temporarily holds ISBNs scanned via Bulk Scan Queue until you review/save them (cleared automatically on sign-out or account deletion) | Until cleared or signed out (local only) | **Yes** — strictly necessary for user-initiated bulk barcode capture |
| `leafline-isbn-scan-queue-dismissed` | Browser `localStorage` | Remembers whether you dismissed the pending-scans reminder banner (reset on new scan, sign-out, or account deletion) | Until reset or signed out (local only) | **Yes** — user-selected UI preference |
| `leafline-update-notifications` | Browser `localStorage` | Remembers whether in-app update notifications are toggled on or off | Persistent (local only) | **Yes** — user-selected UI preference |
| `leafline-dismissed-update-version` | Browser `localStorage` | Remembers which release banner version you dismissed so it does not reappear | Persistent (local only) | **Yes** — user-selected UI preference |
| `leafline-shell-v1.1.0` | Browser `CacheStorage` (PWA Service Worker `sw.js`) | Caches static app shell assets (`/`, `/index.html`, `/manifest.webmanifest`, icons, `/assets/*`) for fast PWA launch; `/api/`, `/health`, and `/sw.js` are **never** cached | Replaced automatically on app upgrade | **Yes** — strictly necessary static asset caching (zero user/API data stored) |

> **Consent Banner Rule:** Because Leafline uses **only strictly necessary cookies** (zero non-essential or third-party tracking cookies), a blocking cookie-consent wall is not required under LSSI-CE Art. 22.2 / AEPD guidelines; instead, this transparent notice is linked from the Sign-In screen, desktop sidebar, mobile footer, and Account modal. **If any non-essential cookie (e.g., analytics or third-party embed) is ever added in the future**, a blocking opt-in cookie banner with **no pre-checked boxes** and an equally prominent **Reject all** button MUST be deployed before enabling it.

---

## 4. Terms & Conditions and Voluntary Supporter Policy

1. **Acceptable Use:** Use the hosted service lawfully for personal reading tracking. Do not attempt automated scraping, abuse ISBN lookup quotas, bypass rate limits, inject malicious URLs, or disrupt other readers.
2. **Indie Uptime & "As-Is" Disclaimer:** The official hosted instance is maintained as an independent project on modest cloud infrastructure. While we take reasonable care with backups and security, the service is provided **"as is"** without commercial uptime SLAs or warranties. Always export periodic JSON backups (`GET /api/auth/me/export`) if you want an offline copy of your reading history.
3. **Free Forever Core & Voluntary Supporter Perks:**
   * Full library tracking, reading sessions, progress bars, works, filters, search, Core Analytics (`/api/analytics/overview`), and data export/erasure are **free for all accounts**.
   * Voluntary supporter contributions help pay for server and database hosting. In appreciation, supporters receive extra hosted perks (unlimited cloud book storage and Advanced Reading Insights on the hosted instance). Contributions are **voluntary support**, not a commercial subscription contract with guaranteed SLAs.
   * **Self-Hosting Freedom:** You can always deploy the open-source codebase yourself (`OFFICIAL_CLOUD_MODE=false`) with zero limits and full access to every feature at no cost.
4. **Community Consensus Safeguard:** On the hosted cloud (`OFFICIAL_CLOUD_MODE=true`), your edition edits are isolated in your personal overrides (`user_book_overrides`). Aggregate, anonymous quorum-based suggestions may surface only for strictly validated structured fields (`format`, `literary_form`, ISO `language`, canonical `genres`, and median `page_count`/`duration_minutes`)—never your notes, ratings, reading dates, publisher text, or cover URLs.
5. **Licensing & Third-Party Metadata Notice:** Book Tracker / Leafline is open-source software licensed under the **GNU Affero General Public License v3.0 (AGPL-3.0-or-later)** (see [`LICENSE`](../LICENSE)). Under AGPLv3 Section 13, anyone operating a modified version as a network service must provide users with access to the corresponding source code under AGPLv3. Book metadata and covers fetched via Open Library and Google Books remain subject to those providers' respective terms and licenses.

---

## 5. Pre-Launch Operator Checklist (Before Public Cloud Launch)

- [ ] Replace all `[PLACEHOLDER]` markers in Sections 1, 2.4, 2.5, and 4 with real operator details (kept out of public template commits if publishing a personal fork, or hosted at your deployment's legal page).
- [ ] Verify PostgreSQL, API, and edge hosts are provisioned in **EU regions** with signed Data Processing Agreements (DPAs).
- [ ] Verify `AUTH_ENABLED="true"`, `OFFICIAL_CLOUD_MODE="true"`, `COOKIE_SECURE="true"`, `TRUST_PROXY_HEADERS="true"`, and strict explicit `CORS_ALLOWED_ORIGINS` (HTTPS only, never `*`).
- [ ] Confirm `GET /api/auth/me/export`, `PATCH /api/auth/me`, and `DELETE /api/auth/me` work end-to-end against production PostgreSQL.
- [ ] Verify zero third-party fonts, trackers, or non-essential cookies appear in browser DevTools → Network & Application → Cookies.
