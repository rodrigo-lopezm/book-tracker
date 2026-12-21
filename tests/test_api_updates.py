from __future__ import annotations

import httpx
import pytest
from fastapi.testclient import TestClient

from src.api.app import create_app
from src.api.auth import AuthConfig, create_session_token
from src.api.cloud import CloudConfig
from src.api.dependencies import get_auth_config, get_repository
from src.api.security import ApiSecurityConfig
from src.api.updates import (
    APP_VERSION,
    UpdateConfig,
    UpdateService,
    is_newer_version,
    parse_semver,
)
from src.core.errors import ConfigurationError
from src.infrastructure.database import SQLiteBookRepository


def test_semver_parsing_and_comparison() -> None:
    assert parse_semver("1.1.0") == (1, 1, 0)
    assert parse_semver("v2.3.14") == (2, 3, 14)
    assert parse_semver("v1.2.0-rc.1") == (1, 2, 0)
    assert parse_semver("not-a-version") is None
    assert parse_semver(None) is None

    assert is_newer_version("1.1.0", "v1.2.0") is True
    assert is_newer_version("1.1.0", "1.1.1") is True
    assert is_newer_version("1.1.0", "v1.1.0") is False
    assert is_newer_version("1.1.0", "v1.0.9") is False
    assert is_newer_version("1.1.0", "v2.0.0-beta.1") is False


def test_update_config_validation_rejects_invalid_inputs() -> None:
    with pytest.raises(ConfigurationError, match="UPDATE_CHECK_REPO"):
        UpdateConfig(github_repo="https://evil.example/repo")
    with pytest.raises(ConfigurationError, match="UPDATE_CHECK_REPO"):
        UpdateConfig(github_repo="owner/../other")
    with pytest.raises(ConfigurationError, match="UPDATE_WEBHOOK_URL"):
        UpdateConfig(webhook_url="ftp://watchtower/v1/update")
    with pytest.raises(ConfigurationError, match="UPDATE_CHECK_TTL_SECONDS"):
        UpdateConfig(cache_ttl_seconds=0)


def test_updates_endpoint_detects_release_caches_sanitizes_url_and_handles_outages() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        assert request.url.host == "api.github.com"
        return httpx.Response(
            200,
            json={
                "tag_name": "v1.2.0",
                "html_url": "https://evil.example/phish",  # Must be sanitized!
                "published_at": "2026-12-25T10:00:00Z",
                "draft": False,
                "prerelease": False,
            },
        )

    service = UpdateService(
        UpdateConfig(enabled=True, cache_ttl_seconds=3600, force_cooldown_seconds=0),
        current_version="1.1.0",
        transport=httpx.MockTransport(handler),
    )
    app = create_app(
        security_config=ApiSecurityConfig(rate_limit_enabled=False),
        auth_config=AuthConfig(auth_enabled=False),
        cloud_config=CloudConfig(official_cloud_mode=False),
        update_service=service,
    )

    with TestClient(app) as client:
        first = client.get("/api/system/updates")
        assert first.status_code == 200
        data = first.json()
        assert data["current_version"] == "1.1.0"
        assert data["latest_version"] == "1.2.0"
        assert data["update_available"] is True
        assert data["status"] == "update_available"
        assert data["can_trigger_update"] is False
        assert (
            data["release_url"]
            == "https://github.com/rodrigo-lopezm/book-tracker/releases/tag/v1.2.0"
        )

        # Second GET hits in-memory cache -> no extra outbound call.
        second = client.get("/api/system/updates")
        assert second.status_code == 200
        assert calls == 1

        # POST /api/system/updates/check refreshes when cooldown allows.
        forced = client.post("/api/system/updates/check")
        assert forced.status_code == 200
        assert calls == 2

    # Disabled server check never calls GitHub.
    disabled_calls = 0

    def fail_if_called(request: httpx.Request) -> httpx.Response:
        nonlocal disabled_calls
        disabled_calls += 1
        return httpx.Response(500)

    disabled_service = UpdateService(
        UpdateConfig(enabled=False),
        transport=httpx.MockTransport(fail_if_called),
    )
    disabled_snap = disabled_service.check_for_updates(force=True)
    assert disabled_snap.status == "disabled"
    assert disabled_snap.check_enabled is False
    assert disabled_calls == 0

    # Network failure degrades gracefully with unavailable status.
    def timeout_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("timed out")

    offline_service = UpdateService(
        UpdateConfig(enabled=True),
        transport=httpx.MockTransport(timeout_handler),
    )
    offline_snap = offline_service.check_for_updates()
    assert offline_snap.status == "unavailable"
    assert offline_snap.update_available is False
    assert offline_snap.current_version == APP_VERSION

    # 404 (no releases yet) treats instance as up to date.
    not_found_service = UpdateService(
        UpdateConfig(enabled=True),
        transport=httpx.MockTransport(lambda _: httpx.Response(404)),
    )
    assert not_found_service.check_for_updates().status == "up_to_date"


def test_updates_apply_webhook_auth_admin_and_cloud_mode_guards() -> None:
    webhook_requests: list[httpx.Request] = []
    fail_webhook = False

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.github.com":
            return httpx.Response(
                200,
                json={
                    "tag_name": "v1.3.0",
                    "html_url": "https://github.com/rodrigo-lopezm/book-tracker/releases/tag/v1.3.0",
                },
            )
        webhook_requests.append(request)
        if fail_webhook:
            return httpx.Response(500, text="internal watchtower error")
        return httpx.Response(200, json={"ok": True})

    repo = SQLiteBookRepository(":memory:", check_same_thread=False)
    try:
        admin = repo.create_user_with_password(
            user_id="u-admin",
            username="admin_reader",
            password_hash="not-used",
            role="admin",
            auto_promote_first_admin=False,
        )
        member = repo.create_user_with_password(
            user_id="u-member",
            username="member_reader",
            password_hash="not-used",
            role="user",
            auto_promote_first_admin=False,
        )
        auth_config = AuthConfig(
            auth_enabled=True,
            local_auth_enabled=True,
            jwt_secret="test-secret-for-updates-at-least-32-chars!!",
            cookie_secure=False,
            frontend_url="http://localhost:5173",
        )
        service = UpdateService(
            UpdateConfig(
                enabled=True,
                webhook_url="http://watchtower.internal:8080/v1/update",
                webhook_token="super-secret-watchtower-token",
            ),
            current_version="1.1.0",
            transport=httpx.MockTransport(handler),
        )
        app = create_app(
            security_config=ApiSecurityConfig(
                cors_allowed_origins=("http://localhost:5173",),
                rate_limit_enabled=False,
            ),
            auth_config=auth_config,
            cloud_config=CloudConfig(official_cloud_mode=False),
            update_service=service,
        )
        app.dependency_overrides[get_repository] = lambda: repo
        app.dependency_overrides[get_auth_config] = lambda: auth_config

        admin_token = create_session_token(
            user_id=admin.id, role=admin.role, token_version=admin.token_version, config=auth_config
        )
        member_token = create_session_token(
            user_id=member.id,
            role=member.role,
            token_version=member.token_version,
            config=auth_config,
        )
        valid_origin = {"Origin": "http://localhost:5173"}

        with TestClient(app) as client:
            # Unauthenticated -> 401
            assert client.get("/api/system/updates").status_code == 401
            assert client.post("/api/system/updates/apply", headers=valid_origin).status_code == 401

            # Standard user sees update info with can_trigger_update=False and gets 403 on /apply
            client.cookies.set(auth_config.cookie_name, member_token)
            member_status = client.get("/api/system/updates").json()
            assert member_status["update_available"] is True
            assert member_status["can_trigger_update"] is False
            assert client.post("/api/system/updates/apply", headers=valid_origin).status_code == 403

            # Admin without valid Origin -> 403 CSRF
            client.cookies.set(auth_config.cookie_name, admin_token)
            assert (
                client.post(
                    "/api/system/updates/apply", headers={"Origin": "https://evil.example"}
                ).status_code
                == 403
            )

            # Admin with valid Origin -> 202 and Authorization: Bearer header sent
            admin_status = client.get("/api/system/updates").json()
            assert admin_status["can_trigger_update"] is True
            applied = client.post("/api/system/updates/apply", headers=valid_origin)
            assert applied.status_code == 202
            assert applied.json()["triggered"] is True
            assert len(webhook_requests) == 1
            assert (
                webhook_requests[0].headers["authorization"]
                == "Bearer super-secret-watchtower-token"
            )

            # Webhook failure returns 502 without leaking URL or token
            fail_webhook = True
            failed = client.post("/api/system/updates/apply", headers=valid_origin)
            assert failed.status_code == 502
            detail = failed.json()["detail"]
            assert "watchtower.internal" not in detail
            assert "super-secret-watchtower-token" not in detail

        # Cloud Mode: non-admin sees disabled status, and even admin cannot trigger /apply
        cloud_app = create_app(
            security_config=ApiSecurityConfig(
                cors_allowed_origins=("http://localhost:5173",),
                rate_limit_enabled=False,
            ),
            auth_config=auth_config,
            cloud_config=CloudConfig(official_cloud_mode=True),
            update_service=service,
        )
        cloud_app.dependency_overrides[get_repository] = lambda: repo
        cloud_app.dependency_overrides[get_auth_config] = lambda: auth_config
        with TestClient(cloud_app) as cloud_client:
            cloud_client.cookies.set(auth_config.cookie_name, member_token)
            hidden = cloud_client.get("/api/system/updates").json()
            assert hidden["check_enabled"] is False
            assert hidden["update_available"] is False

            cloud_client.cookies.set(auth_config.cookie_name, admin_token)
            assert (
                cloud_client.post("/api/system/updates/apply", headers=valid_origin).status_code
                == 403
            )
    finally:
        repo.close()


def test_updates_apply_returns_409_when_webhook_unconfigured() -> None:
    service = UpdateService(UpdateConfig(enabled=False, webhook_url=None))
    app = create_app(
        security_config=ApiSecurityConfig(rate_limit_enabled=False),
        auth_config=AuthConfig(auth_enabled=False),
        cloud_config=CloudConfig(official_cloud_mode=False),
        update_service=service,
    )
    with TestClient(app) as client:
        resp = client.post("/api/system/updates/apply")
        assert resp.status_code == 409
        assert "UPDATE_WEBHOOK_URL" in resp.json()["detail"]
