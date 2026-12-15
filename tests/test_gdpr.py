from __future__ import annotations

import sqlite3
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx
from fastapi.testclient import TestClient

from src.api.app import create_app
from src.api.auth import AuthConfig
from src.api.cloud import CloudConfig
from src.api.dependencies import get_database_path, get_database_url, get_external_provider
from src.api.security import ApiSecurityConfig
from src.core.interfaces import BookProvider
from src.core.models import Book
from src.infrastructure.oauth import OAuthClient, OAuthProviderConfig

TEST_JWT_SECRET = "test-only-super-secret-signing-key-32-chars-min!"
TEST_FRONTEND_URL = "http://localhost:5173"
_GITHUB_CFG = OAuthProviderConfig("gh-client", "gh-secret")
DUNE_ISBN13 = "9780441172719"


class _StubProvider(BookProvider):
    def __init__(self, books: dict[str, Book]) -> None:
        self._books = books

    def get_by_isbn(self, isbn: str) -> Book | None:
        return self._books.get(isbn)


def _build_oauth(profiles_by_code: dict[str, dict[str, object]]) -> OAuthClient:
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.startswith("https://github.com/login/oauth/access_token"):
            body = parse_qs(request.content.decode("utf-8"))
            code = body.get("code", [""])[0]
            return httpx.Response(200, json={"access_token": f"tok-{code}"})
        if url == "https://api.github.com/user":
            token = request.headers.get("authorization", "").removeprefix("Bearer ")
            code = token.removeprefix("tok-")
            return httpx.Response(200, json=profiles_by_code[code]["user"])
        if url == "https://api.github.com/user/emails":
            token = request.headers.get("authorization", "").removeprefix("Bearer ")
            code = token.removeprefix("tok-")
            return httpx.Response(200, json=profiles_by_code[code]["emails"])
        raise AssertionError(f"Unexpected OAuth request URL: {url}")

    return OAuthClient(github=_GITHUB_CFG, transport=httpx.MockTransport(handler))


def _login(client: TestClient, code: str) -> None:
    start = client.get("/api/auth/github/login", follow_redirects=False)
    state = parse_qs(urlsplit(start.headers["location"]).query)["state"][0]
    cb = client.get(
        "/api/auth/github/callback",
        params={"code": code, "state": state},
        follow_redirects=False,
    )
    assert cb.status_code == 302
    assert "auth_error" not in cb.headers["location"]


def test_gdpr_rectification_export_and_complete_cascade_erasure(tmp_path: Path) -> None:
    db_path = tmp_path / "gdpr.db"
    oauth = _build_oauth(
        {
            "alice": {
                "user": {"id": 101, "login": "alice", "name": "Alice Original"},
                "emails": [{"email": "alice@example.com", "primary": True, "verified": True}],
            },
            "bob": {
                "user": {"id": 202, "login": "bob", "name": "Bob Reader"},
                "emails": [{"email": "bob@example.com", "primary": True, "verified": True}],
            },
        }
    )
    app = create_app(
        ApiSecurityConfig(rate_limit_enabled=False),
        auth_config=AuthConfig(
            auth_enabled=True,
            jwt_secret=TEST_JWT_SECRET,
            cookie_secure=False,
            frontend_url=TEST_FRONTEND_URL,
            github=_GITHUB_CFG,
        ),
        oauth_client=oauth,
        cloud_config=CloudConfig(official_cloud_mode=True),
    )
    app.dependency_overrides[get_database_url] = lambda: None
    app.dependency_overrides[get_database_path] = lambda: db_path
    app.dependency_overrides[get_external_provider] = lambda: _StubProvider(
        {
            DUNE_ISBN13: Book(
                isbn=DUNE_ISBN13,
                title="Dune",
                authors=["Frank Herbert"],
                source="open_library",
            )
        }
    )

    headers = {"Origin": TEST_FRONTEND_URL}
    alice = TestClient(app)
    bob = TestClient(app)
    _login(alice, "alice")
    _login(bob, "bob")

    alice_id = alice.get("/api/auth/me").json()["user"]["id"]

    # 1. Art. 16 Rectification: update display_name (CSRF protected).
    no_origin = alice.patch("/api/auth/me", json={"display_name": "Alice Updated"})
    assert no_origin.status_code == 403

    rectified = alice.patch(
        "/api/auth/me",
        json={"display_name": "  Alice   Rectified  "},
        headers=headers,
    )
    assert rectified.status_code == 200
    assert rectified.json()["display_name"] == "Alice Rectified"

    # Populate Alice's archive: shared ISBN book + override + session + private ISBN-less manual.
    shared_rec = alice.post(
        "/api/books",
        json={"isbn": DUNE_ISBN13, "status": "reading", "notes": "Private Dune note"},
        headers=headers,
    ).json()
    bob.post("/api/books", json={"isbn": DUNE_ISBN13}, headers=headers)

    assert (
        alice.patch(
            f"/api/books/records/{shared_rec['id']}/edition",
            json={"page_count": 412},
            headers=headers,
        ).status_code
        == 200
    )
    assert (
        alice.post(
            f"/api/books/records/{shared_rec['id']}/sessions",
            json={"session_date": "2026-12-10", "pages_read": 25, "notes": "Chapter 1"},
            headers=headers,
        ).status_code
        == 201
    )
    manual_rec = alice.post(
        "/api/books",
        json={"title": "Alice Private Manuscript", "authors": ["Alice"]},
        headers=headers,
    )
    assert manual_rec.status_code == 201

    # 2. Art. 15 / 20 Access & Data Portability Export.
    export_resp = alice.get("/api/auth/me/export")
    assert export_resp.status_code == 200
    assert "attachment" in export_resp.headers.get("content-disposition", "")
    assert export_resp.headers.get("cache-control") == "no-store"
    export_data = export_resp.json()
    assert export_data["schema_version"] == "1.0"
    assert export_data["profile"]["id"] == alice_id
    assert export_data["profile"]["display_name"] == "Alice Rectified"
    assert "password_hash" not in export_data["profile"]
    assert len(export_data["books"]) == 2
    dune_export = next(
        b for b in export_data["books"] if b["record"]["book"]["isbn"] == DUNE_ISBN13
    )
    assert len(dune_export["sessions"]) == 1
    assert dune_export["sessions"][0]["pages_read"] == 25
    assert len(export_data["edition_overrides"]) == 1
    assert export_data["edition_overrides"][0]["page_count"] == 412

    # 3. Art. 17 Right to Erasure requires explicit confirmation {"confirm": "DELETE"}.
    bad_confirm = alice.request(
        "DELETE",
        "/api/auth/me",
        json={"confirm": "yes"},
        headers=headers,
    )
    assert bad_confirm.status_code == 422

    # Capture Alice's JWT cookie before deletion to verify old tokens stop working too.
    old_session_cookie = alice.cookies.get("bt_session")
    assert old_session_cookie

    erased = alice.request(
        "DELETE",
        "/api/auth/me",
        json={"confirm": "DELETE"},
        headers=headers,
    )
    assert erased.status_code == 204
    assert alice.get("/api/auth/me").json()["authenticated"] is False

    # Replaying old JWT cookie after erasure MUST return 401.
    replay = TestClient(app)
    replay.cookies.set("bt_session", old_session_cookie)
    assert replay.get("/api/books").status_code == 401

    # Verify DB state directly: zero traces of Alice, private manual book gone, Bob's Dune intact!
    conn = sqlite3.connect(db_path)
    try:
        assert conn.execute("SELECT COUNT(*) FROM users WHERE id = ?", (alice_id,)).fetchone() == (
            0,
        )
        assert conn.execute(
            "SELECT COUNT(*) FROM user_oauth_accounts WHERE user_id = ?", (alice_id,)
        ).fetchone() == (0,)
        assert conn.execute(
            "SELECT COUNT(*) FROM user_books WHERE user_id = ?", (alice_id,)
        ).fetchone() == (0,)
        assert conn.execute(
            "SELECT COUNT(*) FROM user_book_overrides WHERE user_id = ?", (alice_id,)
        ).fetchone() == (0,)
        assert conn.execute("SELECT COUNT(*) FROM reading_sessions").fetchone() == (0,)
        assert conn.execute(
            "SELECT COUNT(*) FROM books_catalog WHERE title = 'Alice Private Manuscript'"
        ).fetchone() == (0,)
        assert conn.execute(
            "SELECT COUNT(*) FROM works WHERE canonical_title = 'Alice Private Manuscript'"
        ).fetchone() == (0,)
        assert conn.execute(
            "SELECT COUNT(*) FROM books_catalog WHERE isbn = ?", (DUNE_ISBN13,)
        ).fetchone() == (1,)
    finally:
        conn.close()

    # Bob's tracked Dune remains completely untouched.
    assert bob.get("/api/books").json()["total"] == 1


def test_self_hosted_export_works_even_on_empty_library_and_export_is_rate_limited(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "self_hosted_export.db"
    app = create_app(
        ApiSecurityConfig(rate_limit_enabled=True, rate_limit_write="2/minute"),
        auth_config=AuthConfig(auth_enabled=False),
    )
    app.dependency_overrides[get_database_url] = lambda: None
    app.dependency_overrides[get_database_path] = lambda: db_path

    client = TestClient(app)
    first = client.get("/api/auth/me/export")
    assert first.status_code == 200
    assert first.json()["profile"]["id"] == "local"
    assert first.json()["books"] == []

    second = client.get("/api/auth/me/export")
    assert second.status_code == 200

    # 3rd export within 1 minute hits strict write-tier rate limit.
    third = client.get("/api/auth/me/export")
    assert third.status_code == 429

    # Self-hosted mode keeps account deletion disabled (404).
    del_resp = client.request("DELETE", "/api/auth/me", json={"confirm": "DELETE"})
    assert del_resp.status_code == 404
