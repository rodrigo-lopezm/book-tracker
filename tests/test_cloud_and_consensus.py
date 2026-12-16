from __future__ import annotations

from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from fastapi.testclient import TestClient

from src.api.app import create_app
from src.api.auth import AuthConfig
from src.api.cloud import CloudConfig
from src.api.dependencies import get_database_path, get_database_url, get_external_provider
from src.api.security import ApiSecurityConfig
from src.core.consensus import compute_community_suggestions
from src.core.errors import ConfigurationError
from src.core.interfaces import BookProvider
from src.core.models import Book, EditionOverride
from src.infrastructure.oauth import OAuthClient, OAuthProviderConfig

TEST_JWT_SECRET = "test-only-super-secret-signing-key-32-chars-min!"
TEST_FRONTEND_URL = "http://localhost:5173"
_GITHUB_CFG = OAuthProviderConfig("gh-client", "gh-secret")
_GOOGLE_CFG = OAuthProviderConfig("gg-client", "gg-secret")
DUNE_ISBN13 = "9780441172719"
HOBBIT_ISBN13 = "9780547928227"
NEUROMANCER_ISBN13 = "9780441569595"


class _StubProvider(BookProvider):
    def __init__(self, books: dict[str, Book]) -> None:
        self._books = books

    def get_by_isbn(self, isbn: str) -> Book | None:
        return self._books.get(isbn)


def _build_multi_user_oauth(profiles_by_code: dict[str, dict[str, object]]) -> OAuthClient:
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.startswith("https://github.com/login/oauth/access_token"):
            body = parse_qs(request.content.decode("utf-8"))
            code = body.get("code", [""])[0]
            return httpx.Response(200, json={"access_token": f"gh-tok-{code}"})
        if url == "https://api.github.com/user":
            token = request.headers.get("authorization", "").removeprefix("Bearer ")
            code = token.removeprefix("gh-tok-")
            profile = profiles_by_code[code]
            return httpx.Response(200, json=profile["user"])
        if url == "https://api.github.com/user/emails":
            token = request.headers.get("authorization", "").removeprefix("Bearer ")
            code = token.removeprefix("gh-tok-")
            profile = profiles_by_code[code]
            return httpx.Response(200, json=profile["emails"])
        raise AssertionError(f"Unexpected OAuth request URL: {url}")

    return OAuthClient(
        github=_GITHUB_CFG,
        google=_GOOGLE_CFG,
        transport=httpx.MockTransport(handler),
    )


def _login_as(client: TestClient, code: str) -> None:
    start = client.get("/api/auth/github/login", follow_redirects=False)
    assert start.status_code == 302
    state = parse_qs(urlsplit(start.headers["location"]).query)["state"][0]
    cb = client.get(
        "/api/auth/github/callback",
        params={"code": code, "state": state},
        follow_redirects=False,
    )
    assert cb.status_code == 302
    assert "auth_error" not in cb.headers["location"]


def test_consensus_only_suggests_structured_fields_meeting_quorum() -> None:
    base_book = Book(
        isbn=DUNE_ISBN13,
        title="Dune",
        authors=["Frank Herbert"],
        genres=["Fiction"],
        format=None,
        literary_form=None,
        language=None,
        page_count=None,
        duration_minutes=None,
        publisher="Old Publisher",
        cover_url="https://example.com/old.jpg",
    )
    overrides = [
        EditionOverride(
            user_id="u1",
            book_id=1,
            format="hardcover",
            literary_form="novel",
            language="en",
            genres=("Science Fiction", "Fiction"),
            page_count=410,
            duration_minutes=1260,
            publisher="Spam Publisher",
            publish_date="1999",
            cover_url="https://evil.example/spam.png",
        ),
        EditionOverride(
            user_id="u2",
            book_id=1,
            format="hardcover",
            literary_form="novel",
            language="en-US",
            genres=("Science Fiction", "Fantasy"),
            page_count=412,
            duration_minutes=1262,
            publisher="Spam Publisher",
            publish_date="1999",
            cover_url="https://evil.example/spam.png",
        ),
        EditionOverride(
            user_id="u3",
            book_id=1,
            format="hardcover",
            literary_form="novel",
            language="English",
            genres=("Science Fiction",),
            page_count=414,
            duration_minutes=1265,
            publisher="Spam Publisher",
            publish_date="1999",
            cover_url="https://evil.example/spam.png",
        ),
        EditionOverride(
            user_id="u4",
            book_id=1,
            format="hardcover",
            literary_form="novel",
            language="en",
            genres=("Science Fiction",),
            page_count=9999,  # single outlier must not corrupt clustered median
            duration_minutes=1264,
            publisher="Spam Publisher",
            publish_date="1999",
            cover_url="https://evil.example/spam.png",
        ),
    ]

    result = compute_community_suggestions(base_book, overrides, quorum=3)
    by_field = {s.field: s for s in result.suggestions}

    assert set(by_field.keys()) == {
        "format",
        "literary_form",
        "language",
        "genres",
        "page_count",
        "duration_minutes",
    }
    assert by_field["format"].suggested_value == "hardcover"
    assert by_field["literary_form"].suggested_value == "novel"
    assert by_field["language"].suggested_value == "en"
    assert by_field["genres"].suggested_value == ("Science Fiction",)
    assert by_field["page_count"].suggested_value == 413
    assert by_field["page_count"].support_count == 3
    assert by_field["duration_minutes"].suggested_value == 1263

    # Already-matching book suppresses redundant suggestions.
    aligned = Book(
        isbn=DUNE_ISBN13,
        title="Dune",
        authors=["Frank Herbert"],
        genres=["Science Fiction"],
        format="hardcover",
        literary_form="novel",
        language="en",
        page_count=413,
        duration_minutes=1263,
    )
    assert compute_community_suggestions(aligned, overrides, quorum=3).suggestions == ()


def test_consensus_requires_quorum_strict_majority_and_dedups_users() -> None:
    base_book = Book(isbn=DUNE_ISBN13, title="Dune", authors=["Frank Herbert"])
    # Duplicate user_id cannot inflate quorum.
    duplicate_votes = [
        EditionOverride(user_id="u1", book_id=1, format="hardcover", page_count=400),
        EditionOverride(user_id="u1", book_id=1, format="hardcover", page_count=400),
        EditionOverride(user_id="u2", book_id=1, format="hardcover", page_count=400),
    ]
    assert compute_community_suggestions(base_book, duplicate_votes, quorum=3).suggestions == ()

    # Split votes (3 hardcover vs 3 paperback -> 50% tie, not strict majority).
    tied_votes = [
        EditionOverride(user_id=f"h{i}", book_id=1, format="hardcover") for i in range(3)
    ] + [EditionOverride(user_id=f"p{i}", book_id=1, format="paperback") for i in range(3)]
    assert compute_community_suggestions(base_book, tied_votes, quorum=3).suggestions == ()

    # Dispersed numeric votes ([100, 300, 900]) or split numeric ties ([100, 100, 900, 900])
    # and under-quorum clusters ([410, 412, 9999]) must NOT hallucinate a consensus median.
    dispersed = [
        EditionOverride(user_id="a", book_id=1, page_count=100),
        EditionOverride(user_id="b", book_id=1, page_count=300),
        EditionOverride(user_id="c", book_id=1, page_count=900),
    ]
    assert compute_community_suggestions(base_book, dispersed, quorum=3).suggestions == ()

    split_numeric = [
        EditionOverride(user_id="a", book_id=1, page_count=100),
        EditionOverride(user_id="b", book_id=1, page_count=100),
        EditionOverride(user_id="c", book_id=1, page_count=900),
        EditionOverride(user_id="d", book_id=1, page_count=900),
    ]
    assert compute_community_suggestions(base_book, split_numeric, quorum=2).suggestions == ()

    under_cluster = [
        EditionOverride(user_id="a", book_id=1, page_count=410),
        EditionOverride(user_id="b", book_id=1, page_count=412),
        EditionOverride(user_id="c", book_id=1, page_count=9999),
    ]
    assert compute_community_suggestions(base_book, under_cluster, quorum=3).suggestions == ()

    # Coerced unknown genres must not vote for "Other", and bogus language strings are rejected.
    noisy_tags = [
        EditionOverride(
            user_id=f"n{i}", book_id=1, genres=("zz_gibberish",), language="no-such-lang"
        )
        for i in range(3)
    ]
    assert compute_community_suggestions(base_book, noisy_tags, quorum=3).suggestions == ()


def test_cloud_config_validation_and_auth_requirement() -> None:
    with pytest.raises(ConfigurationError):
        CloudConfig(official_cloud_mode=True, supporter_url="javascript:alert(1)")

    with pytest.raises(ConfigurationError):
        CloudConfig(official_cloud_mode=True, consensus_quorum=1)

    with pytest.raises(ConfigurationError):
        CloudConfig(official_cloud_mode=True, free_max_books=0)

    # OFFICIAL_CLOUD_MODE=true requires AUTH_ENABLED=true.
    with pytest.raises(ConfigurationError):
        create_app(
            ApiSecurityConfig(rate_limit_enabled=False),
            auth_config=AuthConfig(auth_enabled=False),
            cloud_config=CloudConfig(official_cloud_mode=True),
        )


def test_cloud_mode_quotas_supporter_gating_overrides_and_community_consensus(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "cloud.db"
    profiles: dict[str, dict[str, object]] = {
        "admin": {
            "user": {"id": 1, "login": "admin", "name": "Admin"},
            "emails": [{"email": "admin@example.com", "primary": True, "verified": True}],
        },
        "free1": {
            "user": {"id": 2, "login": "free1", "name": "Reader One"},
            "emails": [{"email": "free1@example.com", "primary": True, "verified": True}],
        },
        "free2": {
            "user": {"id": 3, "login": "free2", "name": "Reader Two"},
            "emails": [{"email": "free2@example.com", "primary": True, "verified": True}],
        },
        "pro1": {
            "user": {"id": 4, "login": "pro1", "name": "Supporter Reader"},
            "emails": [{"email": "supporter@example.com", "primary": True, "verified": True}],
        },
        "viewer": {
            "user": {"id": 5, "login": "viewer", "name": "Reader Four"},
            "emails": [{"email": "viewer@example.com", "primary": True, "verified": True}],
        },
    }
    oauth_client = _build_multi_user_oauth(profiles)
    auth_cfg = AuthConfig(
        auth_enabled=True,
        jwt_secret=TEST_JWT_SECRET,
        cookie_secure=False,
        frontend_url=TEST_FRONTEND_URL,
        admin_emails=frozenset({"admin@example.com"}),
        github=_GITHUB_CFG,
        google=_GOOGLE_CFG,
    )
    cloud_cfg = CloudConfig(
        official_cloud_mode=True,
        free_max_books=2,
        consensus_quorum=3,
        supporter_url="https://ko-fi.example/leafline",
        supporter_emails=frozenset({"supporter@example.com"}),
    )
    app = create_app(
        ApiSecurityConfig(rate_limit_enabled=False),
        auth_config=auth_cfg,
        oauth_client=oauth_client,
        cloud_config=cloud_cfg,
    )
    app.dependency_overrides[get_database_url] = lambda: None
    app.dependency_overrides[get_database_path] = lambda: db_path
    app.dependency_overrides[get_external_provider] = lambda: _StubProvider(
        {
            DUNE_ISBN13: Book(
                isbn=DUNE_ISBN13,
                title="Dune",
                authors=["Frank Herbert"],
                genres=["Fiction"],
                source="open_library",
            ),
            HOBBIT_ISBN13: Book(
                isbn=HOBBIT_ISBN13,
                title="The Hobbit",
                authors=["J. R. R. Tolkien"],
                source="open_library",
            ),
            NEUROMANCER_ISBN13: Book(
                isbn=NEUROMANCER_ISBN13,
                title="Neuromancer",
                authors=["William Gibson"],
                source="open_library",
            ),
        }
    )

    headers = {"Origin": TEST_FRONTEND_URL}
    admin_client = TestClient(app)
    free1 = TestClient(app)
    free2 = TestClient(app)
    pro1 = TestClient(app)
    viewer = TestClient(app)

    _login_as(admin_client, "admin")
    _login_as(free1, "free1")
    _login_as(free2, "free2")
    _login_as(pro1, "pro1")
    _login_as(viewer, "viewer")

    # 1. Verify /api/auth/me exposes cloud status accurately per tier.
    free_me = free1.get("/api/auth/me").json()
    assert free_me["user"]["tier"] == "free"
    assert free_me["cloud"] == {
        "official_cloud_mode": True,
        "advanced_analytics_enabled": False,
        "max_tracked_books": 2,
        "tracked_books_count": 0,
        "supporter_url": "https://ko-fi.example/leafline",
    }

    pro_me = pro1.get("/api/auth/me").json()
    assert pro_me["user"]["tier"] == "pro"
    assert pro_me["cloud"]["advanced_analytics_enabled"] is True
    assert pro_me["cloud"]["max_tracked_books"] is None

    # 2. Core analytics & sessions are FREE; Advanced analytics is gated to Supporter in cloud mode.
    assert free1.get("/api/analytics/overview").status_code == 200
    assert free1.get("/api/analytics/advanced").status_code == 403
    assert pro1.get("/api/analytics/overview").status_code == 200
    assert pro1.get("/api/analytics/advanced").status_code == 200

    # 3. Free user book quota (max=2) blocks 3rd new book, allows updating tracked ISBN & sessions.
    r1 = free1.post("/api/books", json={"isbn": DUNE_ISBN13, "status": "reading"}, headers=headers)
    assert r1.status_code == 201
    r2 = free1.post("/api/books", json={"isbn": HOBBIT_ISBN13}, headers=headers)
    assert r2.status_code == 201

    # Logging reading sessions stays completely free even at quota!
    sess = free1.post(
        f"/api/books/records/{r1.json()['id']}/sessions",
        json={"session_date": "2026-12-10", "pages_read": 35, "current_page": 35},
        headers=headers,
    )
    assert sess.status_code == 201

    # Re-posting an already-tracked ISBN updates (200) instead of failing quota.
    repost = free1.post(
        "/api/books",
        json={"isbn": DUNE_ISBN13, "rating": 9},
        headers=headers,
    )
    assert repost.status_code == 200

    # 3rd distinct book hits quota -> 403.
    r3 = free1.post("/api/books", json={"isbn": NEUROMANCER_ISBN13}, headers=headers)
    assert r3.status_code == 403
    assert "limit" in r3.json()["detail"].lower()

    # Pro user can track >2 books with zero quota restriction.
    for isbn in (DUNE_ISBN13, HOBBIT_ISBN13, NEUROMANCER_ISBN13):
        resp = pro1.post("/api/books", json={"isbn": isbn}, headers=headers)
        assert resp.status_code == 201

    # 4. Admin can upgrade a free user to pro via PATCH /api/auth/users/{user_id}/tier.
    free2_id = free2.get("/api/auth/me").json()["user"]["id"]
    non_admin_upgrade = free1.patch(
        f"/api/auth/users/{free2_id}/tier",
        json={"tier": "pro"},
        headers=headers,
    )
    assert non_admin_upgrade.status_code == 403

    upgraded = admin_client.patch(
        f"/api/auth/users/{free2_id}/tier",
        json={"tier": "pro"},
        headers=headers,
    )
    assert upgraded.status_code == 200
    assert upgraded.json()["tier"] == "pro"
    assert free2.get("/api/analytics/advanced").status_code == 200

    # 5. Per-user edition override isolation & quorum-based structured community consensus.
    # Have free2, pro1, and viewer also track Dune.
    r_free2 = free2.post("/api/books", json={"isbn": DUNE_ISBN13}, headers=headers).json()
    r_pro1 = pro1.get(f"/api/books/{DUNE_ISBN13}").json()
    r_viewer = viewer.post("/api/books", json={"isbn": DUNE_ISBN13}, headers=headers).json()

    # 3 distinct users edit Dune with structured fields + free-text/cover_url.
    p1 = free1.patch(
        f"/api/books/records/{r1.json()['id']}/edition",
        json={
            "format": "hardcover",
            "page_count": 410,
            "literary_form": "novel",
            "genres": ["Science Fiction"],
            "language": "en",
            "publisher": "Vandal Publisher",
            "cover_url": "https://evil.example/cover.png",
        },
        headers=headers,
    )
    assert p1.status_code == 200
    assert p1.json()["has_user_override"] is True
    assert p1.json()["book"]["page_count"] == 410
    assert p1.json()["book"]["publisher"] == "Vandal Publisher"

    # Isolation: viewer's Dune is completely untouched by free1's override!
    viewer_dune = viewer.get(f"/api/books/records/{r_viewer['id']}").json()
    assert viewer_dune["has_user_override"] is False
    assert viewer_dune["book"]["page_count"] is None
    assert viewer_dune["book"]["publisher"] is None
    assert viewer_dune["book"]["cover_url"] is None

    # Filters & analytics reflect free1's personal override!
    filtered = free1.get("/api/books", params={"format": "hardcover", "genre": "Science Fiction"})
    assert filtered.status_code == 200
    assert filtered.json()["total"] == 1

    # Works -> tracked editions ALSO reflects free1's personal override without leaking to viewer!
    free1_works = free1.get("/api/works/rankings").json()["items"]
    dune_work_id = next(
        item["work"]["id"] for item in free1_works if item["work"]["canonical_title"] == "Dune"
    )
    free1_editions = free1.get(f"/api/works/{dune_work_id}/editions?tracked_only=true").json()
    viewer_editions = viewer.get(f"/api/works/{dune_work_id}/editions?tracked_only=true").json()
    assert free1_editions[0]["page_count"] == 410
    assert free1_editions[0]["format"] == "hardcover"
    assert viewer_editions[0]["page_count"] is None
    assert viewer_editions[0]["format"] is None

    # Add 2nd, 3rd, and 4th distinct user overrides (3 agreeing on ~412 pages + 1 outlier).
    r_admin = admin_client.post("/api/books", json={"isbn": DUNE_ISBN13}, headers=headers).json()
    assert (
        free2.patch(
            f"/api/books/records/{r_free2['id']}/edition",
            json={
                "format": "hardcover",
                "page_count": 412,
                "literary_form": "novel",
                "genres": ["Science Fiction"],
                "language": "en",
                "publisher": "Vandal Publisher",
                "cover_url": "https://evil.example/cover.png",
            },
            headers=headers,
        ).status_code
        == 200
    )
    assert (
        pro1.patch(
            f"/api/books/records/{r_pro1['id']}/edition",
            json={
                "format": "hardcover",
                "page_count": 414,
                "literary_form": "novel",
                "genres": ["Science Fiction"],
                "language": "en",
                "publisher": "Vandal Publisher",
                "cover_url": "https://evil.example/cover.png",
            },
            headers=headers,
        ).status_code
        == 200
    )
    assert (
        admin_client.patch(
            f"/api/books/records/{r_admin['id']}/edition",
            json={
                "format": "hardcover",
                "page_count": 9000,
                "literary_form": "novel",
                "genres": ["Science Fiction"],
                "language": "en",
                "publisher": "Vandal Publisher",
                "cover_url": "https://evil.example/cover.png",
            },
            headers=headers,
        ).status_code
        == 200
    )

    # Viewer queries community suggestions: gets ONLY validated structured fields (median 413).
    sugg_resp = viewer.get(f"/api/books/records/{r_viewer['id']}/community-suggestions")
    assert sugg_resp.status_code == 200
    sugg_body = sugg_resp.json()
    assert sugg_body["quorum"] == 3
    by_field = {s["field"]: s for s in sugg_body["suggestions"]}
    assert set(by_field.keys()) == {"format", "literary_form", "language", "genres", "page_count"}
    assert by_field["page_count"]["suggested_value"] == 413
    assert by_field["page_count"]["support_count"] == 3
    assert by_field["format"]["suggested_value"] == "hardcover"
    assert by_field["genres"]["suggested_value"] == ["Science Fiction"]
    assert "publisher" not in by_field
    assert "cover_url" not in by_field

    # Work rankings reflect free1's personal literary_form/genres override without leaking.
    free1_rankings = free1.get("/api/works/rankings").json()["items"]
    free1_dune_work = next(
        item["work"] for item in free1_rankings if item["work"]["canonical_title"] == "Dune"
    )
    assert free1_dune_work["literary_form"] == "novel"
    assert free1_dune_work["genres"] == ["Science Fiction"]

    viewer_rankings = viewer.get("/api/works/rankings").json()["items"]
    viewer_dune_work = next(
        item["work"] for item in viewer_rankings if item["work"]["canonical_title"] == "Dune"
    )
    assert viewer_dune_work["literary_form"] is None

    # Resetting free1's personal override restores catalog defaults.
    reset = free1.delete(
        f"/api/books/records/{r1.json()['id']}/edition-override",
        headers=headers,
    )
    assert reset.status_code == 200
    assert reset.json()["has_user_override"] is False
    assert reset.json()["book"]["page_count"] is None
    assert reset.json()["book"]["publisher"] is None


def test_cloud_mode_prevents_global_catalog_and_shared_work_poisoning(tmp_path: Path) -> None:
    db_path = tmp_path / "cloud_isolation.db"
    profiles: dict[str, dict[str, object]] = {
        "u1": {
            "user": {"id": 10, "login": "u1", "name": "User One"},
            "emails": [{"email": "u1@example.com", "primary": True, "verified": True}],
        },
        "u2": {
            "user": {"id": 20, "login": "u2", "name": "User Two"},
            "emails": [{"email": "u2@example.com", "primary": True, "verified": True}],
        },
    }
    oauth_client = _build_multi_user_oauth(profiles)
    auth_cfg = AuthConfig(
        auth_enabled=True,
        jwt_secret=TEST_JWT_SECRET,
        cookie_secure=False,
        frontend_url=TEST_FRONTEND_URL,
        github=_GITHUB_CFG,
    )
    cloud_cfg = CloudConfig(official_cloud_mode=True, free_max_books=10)
    app = create_app(
        ApiSecurityConfig(rate_limit_enabled=False),
        auth_config=auth_cfg,
        oauth_client=oauth_client,
        cloud_config=cloud_cfg,
    )
    app.dependency_overrides[get_database_url] = lambda: None
    app.dependency_overrides[get_database_path] = lambda: db_path
    app.dependency_overrides[get_external_provider] = lambda: _StubProvider(
        {
            DUNE_ISBN13: Book(
                isbn=DUNE_ISBN13,
                title="Dune",
                authors=["Frank Herbert"],
                genres=["Science Fiction"],
                literary_form="novel",
                source="open_library",
            )
        }
    )

    headers = {"Origin": TEST_FRONTEND_URL}
    u1 = TestClient(app)
    u2 = TestClient(app)
    _login_as(u1, "u1")
    _login_as(u2, "u2")

    # 1. User 1 tracks fetched ISBN while supplying extra cover_url/page_count/format:
    #    extras must be isolated to u1's personal override, NEVER written to global catalog!
    r_u1 = u1.post(
        "/api/books",
        json={
            "isbn": DUNE_ISBN13,
            "format": "hardcover",
            "page_count": 777,
            "cover_url": "https://evil.example/vandal.png",
        },
        headers=headers,
    )
    assert r_u1.status_code == 201
    assert r_u1.json()["has_user_override"] is True
    assert r_u1.json()["book"]["cover_url"] == "https://evil.example/vandal.png"

    r_u2 = u2.post("/api/books", json={"isbn": DUNE_ISBN13}, headers=headers)
    assert r_u2.status_code == 201
    assert r_u2.json()["has_user_override"] is False
    assert r_u2.json()["book"]["cover_url"] is None
    assert r_u2.json()["book"]["page_count"] is None

    # 2. Non-admin manual fallback on an unindexed ISBN stays private (never squats global ISBN).
    r_miss = u1.post(
        "/api/books",
        json={
            "isbn": HOBBIT_ISBN13,
            "title": "Vandalized Hobbit",
            "authors": ["Spammer"],
        },
        headers=headers,
    )
    assert r_miss.status_code == 201
    assert r_miss.json()["book"]["isbn"] is None
    assert r_miss.json()["book"]["created_by_user_id"] is not None
    # User 2 does NOT see u1's vandalized Hobbit in /api/books/lookup/{HOBBIT_ISBN13}
    assert u2.get(f"/api/books/lookup/{HOBBIT_ISBN13}").status_code == 404

    # 3. Private manual edition matching an existing shared Work must not overwrite works row.
    r_priv_dune = u1.post(
        "/api/books",
        json={
            "title": "Dune",
            "authors": ["Frank Herbert"],
            "genres": ["Poetry"],
            "literary_form": "poetry",
        },
        headers=headers,
    )
    assert r_priv_dune.status_code == 201
    priv_id = r_priv_dune.json()["id"]
    assert (
        u1.patch(
            f"/api/books/records/{priv_id}/edition",
            json={"literary_form": "drama", "genres": ["Horror & Dark"]},
            headers=headers,
        ).status_code
        == 200
    )
    # User 2's shared Dune work remains untouched ("novel", ["Science Fiction"]).
    u2_dune = u2.get(f"/api/books/records/{r_u2.json()['id']}").json()
    assert u2_dune["book"]["literary_form"] == "novel"
    assert u2_dune["book"]["genres"] == ["Science Fiction"]

    # 4. Deleting a tracked book cleans up the user's overrides and orphaned private manual entries.
    assert u1.delete(f"/api/books/records/{r_u1.json()['id']}", headers=headers).status_code == 204
    readded = u1.post("/api/books", json={"isbn": DUNE_ISBN13}, headers=headers)
    assert readded.status_code == 201
    assert readded.json()["has_user_override"] is False
    assert readded.json()["book"]["cover_url"] is None
