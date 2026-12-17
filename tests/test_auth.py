from __future__ import annotations

import sqlite3
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from fastapi.testclient import TestClient

from src.api.app import create_app
from src.api.auth import (
    AuthConfig,
    _hash_password_scrypt,
    create_oauth_state_token,
    create_session_token,
    decode_oauth_state_token,
    decode_session_token,
    generate_pkce_pair,
    hash_password,
    password_needs_rehash,
    sanitize_next_path,
    verify_dummy_password,
    verify_password,
)
from src.api.dependencies import get_database_path, get_database_url
from src.api.security import ApiSecurityConfig
from src.core.errors import (
    ConfigurationError,
    EmailAlreadyExistsError,
    LastAuthMethodError,
    OAuthAccountConflictError,
    OAuthExchangeError,
)
from src.core.models import Book
from src.infrastructure.database import SQLiteBookRepository
from src.infrastructure.oauth import OAuthClient, OAuthProviderConfig

TEST_JWT_SECRET = "test-only-super-secret-signing-key-32-chars-min!"
TEST_FRONTEND_URL = "http://localhost:5173"
_DEFAULT_GITHUB_CONFIG = OAuthProviderConfig("gh-client", "gh-secret")
_DEFAULT_GOOGLE_CONFIG = OAuthProviderConfig("gg-client", "gg-secret")


def _make_auth_config(
    *,
    auth_enabled: bool = True,
    local_auth_enabled: bool = False,
    allow_registration: bool = True,
    admin_emails: frozenset[str] = frozenset(),
    github: OAuthProviderConfig | None = _DEFAULT_GITHUB_CONFIG,
    google: OAuthProviderConfig | None = _DEFAULT_GOOGLE_CONFIG,
) -> AuthConfig:
    return AuthConfig(
        auth_enabled=auth_enabled,
        local_auth_enabled=local_auth_enabled,
        allow_registration=allow_registration,
        jwt_secret=TEST_JWT_SECRET if auth_enabled else "",
        cookie_secure=False,
        frontend_url=TEST_FRONTEND_URL,
        admin_emails=admin_emails,
        github=github,
        google=google,
    )


def _build_mock_oauth_client(
    *,
    github_profile: dict[str, object] | None = None,
    github_emails: list[dict[str, object]] | None = None,
    google_userinfo: dict[str, object] | None = None,
    fail_token: bool = False,
) -> OAuthClient:
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url == "https://github.com/login/oauth/access_token":
            if fail_token:
                return httpx.Response(502, json={"error": "bad_gateway"})
            return httpx.Response(200, json={"access_token": "gh-access-token"})
        if url == "https://api.github.com/user":
            payload = github_profile or {"id": 1001, "login": "octoreader", "name": "Ada Reader"}
            return httpx.Response(200, json=payload)
        if url == "https://api.github.com/user/emails":
            emails = (
                github_emails
                if github_emails is not None
                else [
                    {"email": "unverified@example.com", "primary": False, "verified": False},
                    {"email": "ada@example.com", "primary": True, "verified": True},
                ]
            )
            return httpx.Response(200, json=emails)
        if url == "https://oauth2.googleapis.com/token":
            if fail_token:
                return httpx.Response(500, json={"error": "server_error"})
            return httpx.Response(200, json={"access_token": "gg-access-token"})
        if url == "https://openidconnect.googleapis.com/v1/userinfo":
            payload = google_userinfo or {
                "sub": "google-sub-2002",
                "email": "ada@example.com",
                "email_verified": True,
                "name": "Ada Google",
            }
            return httpx.Response(200, json=payload)
        return httpx.Response(404, json={"error": "not_found"})

    return OAuthClient(
        github=OAuthProviderConfig("gh-client", "gh-secret"),
        google=OAuthProviderConfig("gg-client", "gg-secret"),
        transport=httpx.MockTransport(handler),
    )


def _create_auth_test_client(
    tmp_path: Path,
    *,
    auth_config: AuthConfig | None = None,
    oauth_client: OAuthClient | None = None,
    security_config: ApiSecurityConfig | None = None,
) -> tuple[TestClient, Path]:
    db_path = tmp_path / "auth_test.db"
    cfg = auth_config if auth_config is not None else _make_auth_config()
    sec = (
        security_config
        if security_config is not None
        else ApiSecurityConfig(rate_limit_enabled=False)
    )
    app = create_app(security_config=sec, auth_config=cfg, oauth_client=oauth_client)
    app.dependency_overrides[get_database_url] = lambda: None
    app.dependency_overrides[get_database_path] = lambda: db_path
    return TestClient(app), db_path


def _perform_oauth_login(
    client: TestClient,
    provider: str,
    *,
    code: str = "valid-auth-code",
) -> httpx.Response:
    start = client.get(f"/api/auth/{provider}/login", follow_redirects=False)
    assert start.status_code == 302
    location = start.headers["location"]
    parsed = urlsplit(location)
    query = parse_qs(parsed.query)
    assert query["code_challenge_method"] == ["S256"]
    assert query["code_challenge"][0]
    state = query["state"][0]
    return client.get(
        f"/api/auth/{provider}/callback",
        params={"code": code, "state": state},
        follow_redirects=False,
    )


def test_auth_config_validation(monkeypatch: pytest.MonkeyPatch) -> None:
    default_cfg = AuthConfig()
    assert default_cfg.auth_enabled is False

    with pytest.raises(ConfigurationError, match="JWT_SECRET"):
        AuthConfig(
            auth_enabled=True,
            jwt_secret="too-short",
            github=OAuthProviderConfig("id", "secret"),
        )

    with pytest.raises(ConfigurationError, match="At least one OAuth provider"):
        AuthConfig(auth_enabled=True, jwt_secret=TEST_JWT_SECRET)

    monkeypatch.setenv("GITHUB_CLIENT_ID", "only-id")
    monkeypatch.delenv("GITHUB_CLIENT_SECRET", raising=False)
    monkeypatch.delenv("AUTH_ENABLED", raising=False)
    with pytest.raises(ConfigurationError, match="Incomplete GITHUB OAuth"):
        AuthConfig.from_env()

    with pytest.raises(ConfigurationError, match="COOKIE_SECURE"):
        AuthConfig(cookie_samesite="none", cookie_secure=False)

    with pytest.raises(ConfigurationError, match="strict"):
        AuthConfig(
            auth_enabled=True,
            jwt_secret=TEST_JWT_SECRET,
            cookie_samesite="strict",
            github=OAuthProviderConfig("id", "secret"),
        )

    monkeypatch.delenv("GITHUB_CLIENT_ID", raising=False)
    monkeypatch.setenv("COOKIE_SAMESITE", "none")
    monkeypatch.setenv("COOKIE_SECURE", "true")
    cfg_none = AuthConfig.from_env()
    assert cfg_none.cookie_samesite == "none"

    monkeypatch.setenv("COOKIE_SAMESITE", "invalid")
    with pytest.raises(ConfigurationError, match="COOKIE_SAMESITE"):
        AuthConfig.from_env()

    # Local-password-only mode requires no OAuth providers and permits COOKIE_SAMESITE='strict'.
    local_only = AuthConfig(
        auth_enabled=True,
        local_auth_enabled=True,
        allow_registration=False,
        jwt_secret=TEST_JWT_SECRET,
        cookie_secure=False,
        cookie_samesite="strict",
    )
    assert local_only.local_auth_enabled is True
    assert local_only.allow_registration is False
    assert local_only.enabled_providers == ()
    assert local_only.cookie_samesite == "strict"

    monkeypatch.setenv("AUTH_ENABLED", "true")
    monkeypatch.setenv("LOCAL_AUTH_ENABLED", "true")
    monkeypatch.setenv("ALLOW_REGISTRATION", "false")
    monkeypatch.setenv("JWT_SECRET", TEST_JWT_SECRET)
    monkeypatch.setenv("COOKIE_SAMESITE", "strict")
    monkeypatch.setenv("COOKIE_SECURE", "false")
    env_local = AuthConfig.from_env()
    assert env_local.local_auth_enabled is True
    assert env_local.allow_registration is False
    assert env_local.cookie_samesite == "strict"


def test_pkce_jwt_state_and_next_path_helpers() -> None:
    cfg = _make_auth_config(admin_emails=frozenset({"admin@example.com"}))
    assert cfg.is_admin_email("ADMIN@example.com", verified=True) is True
    assert cfg.is_admin_email("ADMIN@example.com", verified=False) is False

    verifier, challenge = generate_pkce_pair()
    assert len(verifier) >= 43
    assert challenge != verifier

    session_token = create_session_token(cfg, user_id="u-1", role="admin")
    claims = decode_session_token(cfg, session_token)
    assert claims is not None
    assert claims.user_id == "u-1"
    assert claims.role == "admin"
    assert decode_oauth_state_token(cfg, session_token) is None

    state_token = create_oauth_state_token(
        cfg,
        nonce="nonce-123",
        provider="github",
        mode="link",
        code_verifier=verifier,
        user_id="u-1",
        next_path="/library",
    )
    state_claims = decode_oauth_state_token(cfg, state_token)
    assert state_claims is not None
    assert state_claims.nonce == "nonce-123"
    assert state_claims.mode == "link"
    assert state_claims.user_id == "u-1"
    assert state_claims.next_path == "/library"
    assert decode_session_token(cfg, state_token) is None

    assert sanitize_next_path("/books?status=reading") == "/books?status=reading"
    assert sanitize_next_path("//evil.example/phish") == "/"
    assert sanitize_next_path("https://evil.example") == "/"
    assert sanitize_next_path("/\\evil.example") == "/"


def test_sqlite_legacy_users_migration_and_oauth_cascade(tmp_path: Path) -> None:
    db_path = tmp_path / "legacy.db"
    conn = sqlite3.connect(db_path)
    conn.executescript(
        """
        CREATE TABLE users (
            id TEXT PRIMARY KEY,
            email TEXT UNIQUE,
            password_hash TEXT,
            tier TEXT NOT NULL DEFAULT 'self_hosted' CHECK (tier IN ('free', 'pro', 'self_hosted')),
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        INSERT INTO users (id, email, tier) VALUES ('legacy-user', 'legacy@example.com', 'free');
        """
    )
    conn.commit()
    conn.close()

    with SQLiteBookRepository(db_path) as repo:
        migrated = repo.get_user_by_id("legacy-user")
        assert migrated is not None
        assert migrated.role == "user"
        assert migrated.display_name is None
        assert migrated.username is None
        assert migrated.token_version == 1

        # Verify v3 schema migration added username column and unique lower-case index.
        user_cols = {
            str(r["name"]) for r in repo._connection.execute("PRAGMA table_info(users)").fetchall()
        }
        assert "username" in user_cols
        user_indexes = {
            str(r["name"]) for r in repo._connection.execute("PRAGMA index_list(users)").fetchall()
        }
        assert "idx_users_username_lower" in user_indexes

        created = repo.create_user_with_oauth(
            user_id="user-1",
            email="reader@example.com",
            display_name="Reader One",
            role="user",
            tier="free",
            provider="github",
            provider_user_id="gh-1",
            provider_email="reader@example.com",
        )
        assert len(created.oauth_accounts) == 1
        assert created.oauth_accounts[0].provider == "github"

        with pytest.raises(EmailAlreadyExistsError):
            repo.create_user_with_oauth(
                user_id="user-2",
                email="READER@example.com",
                display_name="Duplicate Email",
                provider="google",
                provider_user_id="gg-2",
                provider_email="reader@example.com",
            )

        with pytest.raises(LastAuthMethodError):
            repo.unlink_oauth_account(user_id="user-1", provider="github")

        linked = repo.link_oauth_account(
            user_id="user-1",
            provider="google",
            provider_user_id="gg-1",
            provider_email="reader@example.com",
        )
        assert {a.provider for a in linked.oauth_accounts} == {"github", "google"}

        with pytest.raises(OAuthAccountConflictError):
            repo.link_oauth_account(
                user_id="legacy-user",
                provider="google",
                provider_user_id="gg-1",
            )

        unlinked = repo.unlink_oauth_account(user_id="user-1", provider="google")
        assert unlinked is not None
        assert [a.provider for a in unlinked.oauth_accounts] == ["github"]

        # Verify ON DELETE CASCADE removes user_oauth_accounts when deleting user.
        repo._connection.execute("DELETE FROM users WHERE id = ?", ("user-1",))
        repo._connection.commit()
        leftover = repo._connection.execute(
            "SELECT COUNT(*) AS cnt FROM user_oauth_accounts WHERE user_id = ?",
            ("user-1",),
        ).fetchone()
        assert leftover is not None
        assert int(leftover["cnt"]) == 0


def test_oauth_client_github_private_email_and_google_unverified() -> None:
    oauth = _build_mock_oauth_client(
        github_profile={"id": 42, "login": "private-dev", "name": None, "email": None},
        github_emails=[
            {"email": "spoof@example.com", "primary": True, "verified": False},
            {"email": "verified@example.com", "primary": False, "verified": True},
        ],
        google_userinfo={
            "sub": "g-99",
            "email": "unverified@example.com",
            "email_verified": False,
            "name": "Unverified User",
        },
    )
    gh = oauth.exchange_code_for_profile(
        "github",
        code="abc",
        redirect_uri="http://localhost:8000/api/auth/github/callback",
        code_verifier="verifier",
    )
    assert gh.provider == "github"
    assert gh.provider_user_id == "42"
    assert gh.email == "verified@example.com"
    assert gh.email_verified is True
    assert gh.display_name == "private-dev"

    gg = oauth.exchange_code_for_profile(
        "google",
        code="xyz",
        redirect_uri="http://localhost:8000/api/auth/google/callback",
        code_verifier="verifier",
    )
    assert gg.provider == "google"
    assert gg.provider_user_id == "g-99"
    assert gg.email is None
    assert gg.email_verified is False

    failing = _build_mock_oauth_client(fail_token=True)
    with pytest.raises(OAuthExchangeError):
        failing.exchange_code_for_profile(
            "github",
            code="abc",
            redirect_uri="http://localhost:8000/api/auth/github/callback",
            code_verifier="verifier",
        )


def test_oauth_end_to_end_login_anti_takeover_explicit_link_and_unlink(tmp_path: Path) -> None:
    oauth_client = _build_mock_oauth_client()
    client, _ = _create_auth_test_client(tmp_path, oauth_client=oauth_client)

    me_before = client.get("/api/auth/me")
    assert me_before.status_code == 200
    assert me_before.json() == {
        "auth_enabled": True,
        "authenticated": False,
        "local_auth_enabled": False,
        "allow_registration": False,
        "providers": ["github", "google"],
        "user": None,
        "cloud": {
            "official_cloud_mode": False,
            "advanced_analytics_enabled": True,
            "max_tracked_books": None,
            "tracked_books_count": None,
            "supporter_url": None,
        },
    }

    assert client.get("/api/books").status_code == 401
    assert client.get("/api/works").status_code == 401
    assert client.get("/api/analytics/overview").status_code == 401

    # 1. Sign in with GitHub -> creates user + sets session cookie.
    cb = _perform_oauth_login(client, "github")
    assert cb.status_code == 302
    assert cb.headers["location"] == f"{TEST_FRONTEND_URL}/"
    assert "bt_session=" in cb.headers.get("set-cookie", "")

    me_after = client.get("/api/auth/me")
    assert me_after.status_code == 200
    body = me_after.json()
    assert body["authenticated"] is True
    assert body["user"]["email"] == "ada@example.com"
    assert body["user"]["role"] == "user"
    assert [a["provider"] for a in body["user"]["oauth_accounts"]] == ["github"]
    first_user_id = body["user"]["id"]

    # 2. Fresh unauthenticated client attempting Google login with the SAME email is rejected
    #    (anti-account-takeover; no silent auto-merge).
    fresh_client = TestClient(client.app)
    conflict_cb = _perform_oauth_login(fresh_client, "google")
    assert conflict_cb.status_code == 302
    assert "auth_error=email_exists" in conflict_cb.headers["location"]
    assert fresh_client.get("/api/auth/me").json()["authenticated"] is False

    # 3. Signed-in user explicitly links Google via CSRF-protected POST /api/auth/google/link.
    #    GET is rejected (405) and POST without valid Origin is blocked (403).
    assert client.get("/api/auth/google/link", follow_redirects=False).status_code == 405
    assert client.post("/api/auth/google/link").status_code == 403
    link_start = client.post(
        "/api/auth/google/link",
        headers={"Origin": TEST_FRONTEND_URL},
    )
    assert link_start.status_code == 200
    authorize_url = link_start.json()["authorize_url"]
    assert authorize_url.startswith("https://accounts.google.com/")
    link_state = parse_qs(urlsplit(authorize_url).query)["state"][0]
    link_cb = client.get(
        "/api/auth/google/callback",
        params={"code": "link-code", "state": link_state},
        follow_redirects=False,
    )
    assert link_cb.status_code == 302
    assert "auth_linked=google" in link_cb.headers["location"]

    linked_me = client.get("/api/auth/me").json()
    assert {a["provider"] for a in linked_me["user"]["oauth_accounts"]} == {"github", "google"}

    # 4. Now fresh client signing in with Google resolves to the SAME linked user.
    gg_login = _perform_oauth_login(fresh_client, "google")
    assert gg_login.status_code == 302
    assert fresh_client.get("/api/auth/me").json()["user"]["id"] == first_user_id

    # 5. Unlinking Google succeeds, but unlinking last provider (GitHub) returns 400.
    unlink_gg = client.delete(
        "/api/auth/providers/google",
        headers={"Origin": TEST_FRONTEND_URL},
    )
    assert unlink_gg.status_code == 200
    assert [a["provider"] for a in unlink_gg.json()["oauth_accounts"]] == ["github"]

    unlink_last = client.delete(
        "/api/auth/providers/github",
        headers={"Origin": TEST_FRONTEND_URL},
    )
    assert unlink_last.status_code == 400

    # 6. Logout clears session cookie.
    logout_resp = client.post("/api/auth/logout", headers={"Origin": TEST_FRONTEND_URL})
    assert logout_resp.status_code == 204
    assert client.get("/api/auth/me").json()["authenticated"] is False
    assert client.get("/api/books").status_code == 401


def test_csrf_origin_guard_multi_user_isolation_and_admin_gating(tmp_path: Path) -> None:
    admin_oauth = _build_mock_oauth_client(
        github_profile={"id": 10, "login": "admin", "name": "Admin"},
        github_emails=[{"email": "boss@example.com", "primary": True, "verified": True}],
        google_userinfo={
            "sub": "regular-sub",
            "email": "member@example.com",
            "email_verified": True,
            "name": "Regular Member",
        },
    )
    cfg = _make_auth_config(admin_emails=frozenset({"boss@example.com"}))
    admin_client, db_path = _create_auth_test_client(
        tmp_path,
        auth_config=cfg,
        oauth_client=admin_oauth,
    )
    member_client = TestClient(admin_client.app)

    _perform_oauth_login(admin_client, "github")
    _perform_oauth_login(member_client, "google")

    assert admin_client.get("/api/auth/me").json()["user"]["role"] == "admin"
    assert member_client.get("/api/auth/me").json()["user"]["role"] == "user"

    # Missing or evil Origin header is blocked on unsafe methods when AUTH_ENABLED=true.
    missing_origin = member_client.post(
        "/api/books",
        json={"title": "Dune", "authors": ["Herbert"]},
    )
    assert missing_origin.status_code == 403
    evil_origin = member_client.post(
        "/api/books",
        json={"title": "Dune", "authors": ["Herbert"]},
        headers={"Origin": "https://evil.example"},
    )
    assert evil_origin.status_code == 403

    # Allowed Origin succeeds and isolates user libraries.
    created = member_client.post(
        "/api/books",
        json={"title": "Dune", "authors": ["Frank Herbert"]},
        headers={"Origin": TEST_FRONTEND_URL},
    )
    assert created.status_code == 201
    assert member_client.get("/api/books").json()["total"] == 1
    assert admin_client.get("/api/books").json()["total"] == 0

    # Seed two works and verify admin-only gating on merge_works and link_edition_work.
    with SQLiteBookRepository(db_path) as repo:
        repo.save_book(Book(isbn="9780451524935", title="1984", authors=["George Orwell"]))
        repo.save_book(Book(isbn="9780441172719", title="Dune", authors=["Frank Herbert"]))
        works = repo.list_works()
        w1, w2 = works[0].id, works[1].id

    assert (
        member_client.post(
            "/api/works/merge",
            json={"source_work_id": w1, "target_work_id": w2},
            headers={"Origin": TEST_FRONTEND_URL},
        ).status_code
        == 403
    )
    assert (
        member_client.put(
            "/api/books/9780451524935/work",
            json={"work_id": w2},
            headers={"Origin": TEST_FRONTEND_URL},
        ).status_code
        == 403
    )

    assert (
        admin_client.put(
            "/api/books/9780451524935/work",
            json={"work_id": w2},
            headers={"Origin": TEST_FRONTEND_URL},
        ).status_code
        == 200
    )


def test_oauth_routes_use_strict_write_rate_limit_and_self_hosted_default(tmp_path: Path) -> None:
    # 1. Write-tier rate limiting applies to /api/auth/{provider}/login.
    limited_client, _ = _create_auth_test_client(
        tmp_path,
        oauth_client=_build_mock_oauth_client(),
        security_config=ApiSecurityConfig(
            rate_limit_enabled=True,
            rate_limit_default="100/minute",
            rate_limit_write="2/minute",
        ),
    )
    assert limited_client.get("/api/auth/github/login", follow_redirects=False).status_code == 302
    assert limited_client.get("/api/auth/github/login", follow_redirects=False).status_code == 302
    assert limited_client.get("/api/auth/github/login", follow_redirects=False).status_code == 429

    # 1b. Mixed-case provider path cannot bypass strict write-tier rate limit.
    assert limited_client.get("/api/auth/GITHUB/login", follow_redirects=False).status_code == 429

    # 2. Default self-hosted mode (AUTH_ENABLED=false): no login required and OAuth routes 404.
    local_client, _ = _create_auth_test_client(
        tmp_path,
        auth_config=_make_auth_config(auth_enabled=False, github=None, google=None),
    )
    me = local_client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.json()["auth_enabled"] is False
    assert me.json()["user"]["role"] == "admin"
    assert local_client.get("/api/auth/github/login").status_code == 404
    assert local_client.get("/api/books").status_code == 200

    # 3. Missing, tampered, or mismatched OAuth state cookies redirect to ?auth_error=invalid_state.
    auth_client, _ = _create_auth_test_client(tmp_path, oauth_client=_build_mock_oauth_client())
    missing_state = auth_client.get(
        "/api/auth/github/callback",
        params={"code": "gh-code", "state": "bogus"},
        follow_redirects=False,
    )
    assert missing_state.status_code == 302
    assert "auth_error=invalid_state" in missing_state.headers["location"]

    auth_client.cookies.set("bt_oauth_state", "not-a-valid-jwt")
    tampered_state = auth_client.get(
        "/api/auth/github/callback",
        params={"code": "gh-code", "state": "bogus"},
        follow_redirects=False,
    )
    assert tampered_state.status_code == 302
    assert "auth_error=invalid_state" in tampered_state.headers["location"]

    # 4. Public .env.example placeholder JWT_SECRET is rejected when AUTH_ENABLED=true.
    with pytest.raises(ConfigurationError, match="placeholder"):
        AuthConfig(
            auth_enabled=True,
            jwt_secret="replace-with-a-random-secret-at-least-32-characters-long",
            github=_DEFAULT_GITHUB_CONFIG,
        )

    # 5. build_frontend_redirect_url places query params before any URL #fragment.
    from src.api.auth import build_frontend_redirect_url

    redirect_url = build_frontend_redirect_url(
        _make_auth_config(),
        next_path="/#analytics",
        query_params={"auth_error": "invalid_state"},
    )
    assert redirect_url == f"{TEST_FRONTEND_URL}/?auth_error=invalid_state#analytics"

    # 6. Blank user_id on admin tier PATCH returns 404 (not 500).
    admin_client, _ = _create_auth_test_client(
        tmp_path,
        oauth_client=_build_mock_oauth_client(),
        auth_config=_make_auth_config(admin_emails=frozenset({"ada@example.com"})),
    )
    start = admin_client.get("/api/auth/github/login", follow_redirects=False)
    state_nonce = parse_qs(urlsplit(start.headers["location"]).query)["state"][0]
    admin_client.get(
        "/api/auth/github/callback",
        params={"code": "ok", "state": state_nonce},
        follow_redirects=False,
    )
    blank_tier = admin_client.patch(
        "/api/auth/users/%20/tier",
        json={"tier": "pro"},
        headers={"Origin": TEST_FRONTEND_URL},
    )
    assert blank_tier.status_code == 404


def test_admin_emails_auto_demotion_and_logout_all_token_version_revocation(
    tmp_path: Path,
) -> None:
    oauth = _build_mock_oauth_client(
        github_profile={"id": 500, "login": "boss", "name": "Boss"},
        github_emails=[{"email": "boss@example.com", "primary": True, "verified": True}],
        google_userinfo={
            "sub": "boss-google",
            "email": "boss.alt@example.com",
            "email_verified": True,
            "name": "Boss Google",
        },
    )
    # Step 1: Login with boss@example.com in ADMIN_EMAILS -> promoted to admin.
    client_a, db_path = _create_auth_test_client(
        tmp_path,
        oauth_client=oauth,
        auth_config=_make_auth_config(admin_emails=frozenset({"boss@example.com"})),
    )
    _perform_oauth_login(client_a, "github")
    assert client_a.get("/api/auth/me").json()["user"]["role"] == "admin"

    # Link secondary Google email while still admin.
    link_start = client_a.post("/api/auth/google/link", headers={"Origin": TEST_FRONTEND_URL})
    assert link_start.status_code == 200
    link_state = parse_qs(urlsplit(link_start.json()["authorize_url"]).query)["state"][0]
    client_a.get(
        "/api/auth/google/callback",
        params={"code": "gg-link", "state": link_state},
        follow_redirects=False,
    )

    # Second device (client_b) logs in via secondary Google email -> retains admin because
    # linked GitHub email is still in ADMIN_EMAILS.
    client_b = TestClient(client_a.app)
    _perform_oauth_login(client_b, "google")
    assert client_b.get("/api/auth/me").json()["user"]["role"] == "admin"
    assert client_b.get("/api/books").status_code == 200

    # Step 2: Calling POST /api/auth/logout-all from client_a bumps token_version and
    # immediately revokes BOTH client_a and client_b!
    revoke = client_a.post("/api/auth/logout-all", headers={"Origin": TEST_FRONTEND_URL})
    assert revoke.status_code == 204
    assert client_a.get("/api/auth/me").json()["authenticated"] is False
    assert client_b.get("/api/auth/me").json()["authenticated"] is False
    assert client_b.get("/api/books").status_code == 401

    # Re-login issues a fresh JWT matching incremented token_version=2.
    _perform_oauth_login(client_a, "github")
    assert client_a.get("/api/auth/me").json()["authenticated"] is True
    assert client_a.get("/api/books").status_code == 200

    # Step 3: Remove boss@example.com from ADMIN_EMAILS -> re-login auto-demotes to 'user'.
    app_demoted = create_app(
        security_config=ApiSecurityConfig(rate_limit_enabled=False),
        auth_config=_make_auth_config(admin_emails=frozenset()),
        oauth_client=oauth,
    )
    app_demoted.dependency_overrides[get_database_url] = lambda: None
    app_demoted.dependency_overrides[get_database_path] = lambda: db_path
    demoted_client = TestClient(app_demoted)
    _perform_oauth_login(demoted_client, "github")
    assert demoted_client.get("/api/auth/me").json()["user"]["role"] == "user"


def test_password_hashing_verification_and_scrypt_compat() -> None:
    digest = hash_password("lan-library-secret-42")
    assert digest.startswith("$argon2") or digest.startswith("$scrypt$")
    assert verify_password("lan-library-secret-42", digest) is True
    assert verify_password("wrong-password-99", digest) is False
    assert verify_password("lan-library-secret-42", "not-a-valid-hash") is False
    assert verify_password("lan-library-secret-42", "") is False

    scrypt_digest = _hash_password_scrypt("fallback-scrypt-pass")
    assert scrypt_digest.startswith("$scrypt$")
    assert verify_password("fallback-scrypt-pass", scrypt_digest) is True
    assert verify_password("different-pass", scrypt_digest) is False
    assert verify_password("fallback-scrypt-pass", "$scrypt$bad$format") is False

    # Dummy timing-equalization helper must not raise.
    verify_dummy_password("any-candidate-password")

    # When argon2-cffi is available, scrypt hashes flag for transparent upgrade;
    # otherwise password_needs_rehash returns False cleanly.
    from src.api import auth as auth_module

    if auth_module._ARGON2_HASHER is not None:
        assert password_needs_rehash(scrypt_digest) is True
        assert password_needs_rehash(digest) is False
    else:
        assert password_needs_rehash(scrypt_digest) is False


def test_local_lan_password_auth_lifecycle_household_lock_and_hybrid_oauth(
    tmp_path: Path,
) -> None:
    headers = {"Origin": TEST_FRONTEND_URL}
    cfg = _make_auth_config(
        auth_enabled=True,
        local_auth_enabled=True,
        allow_registration=True,
        admin_emails=frozenset({"boss@example.com"}),
        github=None,
        google=None,
    )
    client_1, db_path = _create_auth_test_client(tmp_path, auth_config=cfg)

    me_initial = client_1.get("/api/auth/me").json()
    assert me_initial["auth_enabled"] is True
    assert me_initial["authenticated"] is False
    assert me_initial["local_auth_enabled"] is True
    assert me_initial["allow_registration"] is True
    assert me_initial["providers"] == []

    # CSRF Origin check is enforced on local register/login.
    assert (
        client_1.post(
            "/api/auth/register",
            json={"username": "rodrigo", "password": "strong-password-1"},
        ).status_code
        == 403
    )

    # 1. First registered local account on a self-hosted LAN automatically becomes admin.
    reg_1 = client_1.post(
        "/api/auth/register",
        json={
            "username": "Rodrigo",
            "password": "strong-password-1",
            "display_name": "Rodrigo",
            "email": "rodrigo@lan.local",
        },
        headers=headers,
    )
    assert reg_1.status_code == 201
    user_1 = reg_1.json()
    assert user_1["username"] == "rodrigo"
    assert user_1["email"] == "rodrigo@lan.local"
    assert user_1["role"] == "admin"
    assert user_1["tier"] == "self_hosted"
    assert user_1["has_password"] is True
    assert "bt_session=" in reg_1.headers.get("set-cookie", "")

    # Duplicate username (case-insensitive) and duplicate email return 409.
    client_dup = TestClient(client_1.app)
    assert (
        client_dup.post(
            "/api/auth/register",
            json={"username": "RODRIGO", "password": "another-password-1"},
            headers=headers,
        ).status_code
        == 409
    )
    assert (
        client_dup.post(
            "/api/auth/register",
            json={
                "username": "other_reader",
                "password": "another-password-1",
                "email": "RODRIGO@lan.local",
            },
            headers=headers,
        ).status_code
        == 409
    )

    # 2. Second registered account becomes regular 'user' even if claiming ADMIN_EMAILS!
    client_2 = TestClient(client_1.app)
    reg_2 = client_2.post(
        "/api/auth/register",
        json={
            "username": "housemate",
            "password": "housemate-password-2",
            "email": "boss@example.com",
        },
        headers=headers,
    )
    assert reg_2.status_code == 201
    assert reg_2.json()["role"] == "user"
    assert reg_2.json()["username"] == "housemate"

    # Libraries are strictly isolated between local LAN accounts.
    assert (
        client_1.post(
            "/api/books",
            json={"title": "Rodrigo's Book", "authors": ["Author A"]},
            headers=headers,
        ).status_code
        == 201
    )
    assert client_1.get("/api/books").json()["total"] == 1
    assert client_2.get("/api/books").json()["total"] == 0

    # 3. Sign in by username (case-insensitive) and by email; reject invalid credentials.
    device_b = TestClient(client_1.app)
    assert (
        device_b.post(
            "/api/auth/login",
            json={"identifier": "rodrigo", "password": "wrong-password-1"},
            headers=headers,
        ).status_code
        == 401
    )
    assert (
        device_b.post(
            "/api/auth/login",
            json={"identifier": "nobody", "password": "strong-password-1"},
            headers=headers,
        ).status_code
        == 401
    )
    login_username = device_b.post(
        "/api/auth/login",
        json={"identifier": "RODRIGO", "password": "strong-password-1"},
        headers=headers,
    )
    assert login_username.status_code == 200
    assert login_username.json()["username"] == "rodrigo"
    assert device_b.get("/api/books").json()["total"] == 1

    device_c = TestClient(client_1.app)
    login_email = device_c.post(
        "/api/auth/login",
        json={"identifier": "RODRIGO@LAN.LOCAL", "password": "strong-password-1"},
        headers=headers,
    )
    assert login_email.status_code == 200
    assert login_email.json()["id"] == user_1["id"]

    # 4. Change password: wrong current password -> 400; valid change keeps client_1 signed in
    #    and immediately revokes device_b & device_c via incremented token_version.
    assert (
        client_1.post(
            "/api/auth/me/password",
            json={"current_password": "wrong-password", "new_password": "new-strong-password-9"},
            headers=headers,
        ).status_code
        == 400
    )
    pw_change = client_1.post(
        "/api/auth/me/password",
        json={"current_password": "strong-password-1", "new_password": "new-strong-password-9"},
        headers=headers,
    )
    assert pw_change.status_code == 200
    assert client_1.get("/api/auth/me").json()["authenticated"] is True
    assert client_1.get("/api/books").status_code == 200
    assert device_b.get("/api/auth/me").json()["authenticated"] is False
    assert device_b.get("/api/books").status_code == 401
    assert device_c.get("/api/books").status_code == 401

    # Old password fails; new password succeeds.
    assert (
        device_b.post(
            "/api/auth/login",
            json={"identifier": "rodrigo", "password": "strong-password-1"},
            headers=headers,
        ).status_code
        == 401
    )
    assert (
        device_b.post(
            "/api/auth/login",
            json={"identifier": "rodrigo", "password": "new-strong-password-9"},
            headers=headers,
        ).status_code
        == 200
    )

    # 5. Household lock (ALLOW_REGISTRATION=false): hides registration & returns 403 on register,
    #    while existing accounts can still log in.
    locked_app = create_app(
        security_config=ApiSecurityConfig(rate_limit_enabled=False),
        auth_config=_make_auth_config(
            auth_enabled=True,
            local_auth_enabled=True,
            allow_registration=False,
            github=None,
            google=None,
        ),
    )
    locked_app.dependency_overrides[get_database_url] = lambda: None
    locked_app.dependency_overrides[get_database_path] = lambda: db_path
    locked_client = TestClient(locked_app)
    locked_me = locked_client.get("/api/auth/me").json()
    assert locked_me["local_auth_enabled"] is True
    assert locked_me["allow_registration"] is False
    assert (
        locked_client.post(
            "/api/auth/register",
            json={"username": "intruder", "password": "intruder-password-1"},
            headers=headers,
        ).status_code
        == 403
    )
    assert (
        locked_client.post(
            "/api/auth/login",
            json={"identifier": "housemate", "password": "housemate-password-2"},
            headers=headers,
        ).status_code
        == 200
    )

    # 6. Hybrid mode (OAuth + local passwords): OAuth user sets a local password (no current
    #    password required) and can then unlink their only OAuth provider cleanly.
    hybrid_db = tmp_path / "hybrid.db"
    hybrid_oauth = _build_mock_oauth_client()
    hybrid_app = create_app(
        security_config=ApiSecurityConfig(rate_limit_enabled=False),
        auth_config=_make_auth_config(
            auth_enabled=True,
            local_auth_enabled=True,
            allow_registration=True,
        ),
        oauth_client=hybrid_oauth,
    )
    hybrid_app.dependency_overrides[get_database_url] = lambda: None
    hybrid_app.dependency_overrides[get_database_path] = lambda: hybrid_db
    hybrid_client = TestClient(hybrid_app)

    _perform_oauth_login(hybrid_client, "github")
    assert hybrid_client.get("/api/auth/me").json()["user"]["has_password"] is False
    assert hybrid_client.delete("/api/auth/providers/github", headers=headers).status_code == 400

    set_pw = hybrid_client.post(
        "/api/auth/me/password",
        json={"new_password": "hybrid-backup-pass-1"},
        headers=headers,
    )
    assert set_pw.status_code == 200
    assert set_pw.json()["has_password"] is True

    # Now unlinking the sole OAuth provider succeeds because local password remains!
    unlinked = hybrid_client.delete("/api/auth/providers/github", headers=headers)
    assert unlinked.status_code == 200
    assert unlinked.json()["oauth_accounts"] == []

    # And the user can log back in using their email + newly set local password!
    relogin_client = TestClient(hybrid_app)
    relogin = relogin_client.post(
        "/api/auth/login",
        json={"identifier": "ada@example.com", "password": "hybrid-backup-pass-1"},
        headers=headers,
    )
    assert relogin.status_code == 200
    assert relogin.json()["email"] == "ada@example.com"
