from __future__ import annotations

import logging
import os
import re
import threading
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal
from urllib.parse import quote, urlsplit

import httpx

from src.api.security import parse_bool_env, parse_positive_int_env
from src.core.errors import ConfigurationError

logger = logging.getLogger(__name__)

APP_VERSION = "1.1.0"
DEFAULT_UPDATE_REPO = "rodrigo-lopezm/book-tracker"
DEFAULT_UPDATE_TTL_SECONDS = 6 * 60 * 60  # 6 hours
NEGATIVE_CACHE_TTL_SECONDS = 5 * 60  # 5 minutes when GitHub is unreachable
DEFAULT_FORCE_COOLDOWN_SECONDS = 30
GITHUB_API_TIMEOUT_SECONDS = 4.0
UPDATE_WEBHOOK_TIMEOUT_SECONDS = 10.0

_GITHUB_REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
_SEMVER_RE = re.compile(r"^[vV]?(\d+)\.(\d+)\.(\d+)(?:[-+].*)?$")

UpdateCheckStatus = Literal["up_to_date", "update_available", "disabled", "unavailable"]


def parse_semver(raw: str | None) -> tuple[int, int, int] | None:
    """Parse a standard ``MAJOR.MINOR.PATCH`` version (optional leading ``v``)."""
    if not isinstance(raw, str):
        return None
    cleaned = raw.strip()
    if not cleaned:
        return None
    match = _SEMVER_RE.match(cleaned)
    if not match:
        return None
    return int(match.group(1)), int(match.group(2)), int(match.group(3))


def is_prerelease_version(raw: str | None) -> bool:
    """Return True if a semver string carries a ``-prerelease`` suffix."""
    if not isinstance(raw, str):
        return False
    cleaned = raw.strip()
    if not cleaned:
        return False
    core = cleaned.split("+", 1)[0]
    return "-" in core


def is_newer_version(current: str, latest: str) -> bool:
    """Return True when ``latest`` is strictly greater than ``current`` (stable semver)."""
    if is_prerelease_version(latest):
        return False
    current_tuple = parse_semver(current)
    latest_tuple = parse_semver(latest)
    if current_tuple is None or latest_tuple is None:
        return False
    return latest_tuple > current_tuple


def _validate_github_repo(raw: str | None) -> str:
    cleaned = (raw or DEFAULT_UPDATE_REPO).strip()
    if not _GITHUB_REPO_RE.match(cleaned) or ".." in cleaned:
        raise ConfigurationError(
            f"UPDATE_CHECK_REPO must be formatted as 'owner/repo', got {cleaned!r}."
        )
    return cleaned


def _validate_webhook_url(raw: str | None) -> str | None:
    if raw is None or not raw.strip():
        return None
    cleaned = raw.strip()
    parsed = urlsplit(cleaned)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc or not parsed.hostname:
        raise ConfigurationError(
            "UPDATE_WEBHOOK_URL must be a valid 'http://' or 'https://' URL with a host."
        )
    return cleaned


def _safe_release_url(repo: str, tag_name: str, candidate_url: object) -> str:
    prefix = f"https://github.com/{repo}/releases/"
    if isinstance(candidate_url, str) and candidate_url.strip().startswith(prefix):
        return candidate_url.strip()
    return f"https://github.com/{repo}/releases/tag/{quote(tag_name, safe='.-_')}"


@dataclass(frozen=True)
class UpdateConfig:
    enabled: bool = True
    github_repo: str = DEFAULT_UPDATE_REPO
    cache_ttl_seconds: int = DEFAULT_UPDATE_TTL_SECONDS
    force_cooldown_seconds: int = DEFAULT_FORCE_COOLDOWN_SECONDS
    webhook_url: str | None = None
    webhook_token: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "github_repo", _validate_github_repo(self.github_repo))
        object.__setattr__(self, "webhook_url", _validate_webhook_url(self.webhook_url))
        clean_token = self.webhook_token.strip() if isinstance(self.webhook_token, str) else None
        object.__setattr__(self, "webhook_token", clean_token or None)
        if (
            isinstance(self.cache_ttl_seconds, bool)
            or not isinstance(self.cache_ttl_seconds, int)
            or self.cache_ttl_seconds <= 0
        ):
            raise ConfigurationError(
                "UPDATE_CHECK_TTL_SECONDS must be a positive integer, "
                f"got {self.cache_ttl_seconds!r}."
            )
        if (
            isinstance(self.force_cooldown_seconds, bool)
            or not isinstance(self.force_cooldown_seconds, int)
            or self.force_cooldown_seconds < 0
        ):
            raise ConfigurationError("force_cooldown_seconds must be a non-negative integer.")

    @classmethod
    def from_env(cls) -> UpdateConfig:
        return cls(
            enabled=parse_bool_env(
                os.getenv("UPDATE_CHECK_ENABLED"),
                default=True,
                name="UPDATE_CHECK_ENABLED",
            ),
            github_repo=_validate_github_repo(os.getenv("UPDATE_CHECK_REPO")),
            cache_ttl_seconds=parse_positive_int_env(
                os.getenv("UPDATE_CHECK_TTL_SECONDS"),
                default=DEFAULT_UPDATE_TTL_SECONDS,
                name="UPDATE_CHECK_TTL_SECONDS",
            ),
            webhook_url=os.getenv("UPDATE_WEBHOOK_URL"),
            webhook_token=os.getenv("UPDATE_WEBHOOK_TOKEN"),
        )


@dataclass(frozen=True)
class UpdateCheckSnapshot:
    current_version: str
    latest_version: str | None
    update_available: bool
    check_enabled: bool
    status: UpdateCheckStatus
    release_url: str | None = None
    published_at: str | None = None
    checked_at: str | None = None
    error_message: str | None = None


class UpdateService:
    """Cached, fail-silent GitHub Releases update checker and optional webhook trigger."""

    def __init__(
        self,
        config: UpdateConfig,
        *,
        current_version: str = APP_VERSION,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.config = config
        self.current_version = current_version
        self._transport = transport
        self._lock = threading.Lock()
        self._cached_snapshot: UpdateCheckSnapshot | None = None
        self._cached_at_monotonic: float = 0.0
        self._cached_ttl: float = 0.0

    def _disabled_snapshot(self) -> UpdateCheckSnapshot:
        return UpdateCheckSnapshot(
            current_version=self.current_version,
            latest_version=None,
            update_available=False,
            check_enabled=False,
            status="disabled",
        )

    def check_for_updates(self, *, force: bool = False) -> UpdateCheckSnapshot:
        if not self.config.enabled:
            return self._disabled_snapshot()

        now = time.monotonic()
        with self._lock:
            if self._cached_snapshot is not None:
                elapsed = now - self._cached_at_monotonic
                if not force and elapsed < self._cached_ttl:
                    return self._cached_snapshot
                if force and elapsed < self.config.force_cooldown_seconds:
                    return self._cached_snapshot

        snapshot, ttl = self._fetch_latest_release()
        with self._lock:
            self._cached_snapshot = snapshot
            self._cached_at_monotonic = time.monotonic()
            self._cached_ttl = ttl
        return snapshot

    def _fetch_latest_release(self) -> tuple[UpdateCheckSnapshot, float]:
        url = f"https://api.github.com/repos/{self.config.github_repo}/releases/latest"
        headers = {
            "Accept": "application/vnd.github+json",
            "User-Agent": f"BookTracker/{self.current_version}",
        }
        checked_at = datetime.now(UTC).isoformat()

        try:
            with httpx.Client(
                timeout=GITHUB_API_TIMEOUT_SECONDS,
                follow_redirects=False,
                transport=self._transport,
            ) as client:
                response = client.get(url, headers=headers)
        except httpx.HTTPError as exc:
            logger.debug("Update check could not reach GitHub Releases: %s", exc)
            return (
                UpdateCheckSnapshot(
                    current_version=self.current_version,
                    latest_version=None,
                    update_available=False,
                    check_enabled=True,
                    status="unavailable",
                    checked_at=checked_at,
                    error_message="Could not reach GitHub Releases right now.",
                ),
                NEGATIVE_CACHE_TTL_SECONDS,
            )

        if response.status_code == 404:
            return (
                UpdateCheckSnapshot(
                    current_version=self.current_version,
                    latest_version=self.current_version,
                    update_available=False,
                    check_enabled=True,
                    status="up_to_date",
                    checked_at=checked_at,
                ),
                float(self.config.cache_ttl_seconds),
            )

        if response.status_code != 200:
            logger.debug("Update check received HTTP %s from GitHub.", response.status_code)
            return (
                UpdateCheckSnapshot(
                    current_version=self.current_version,
                    latest_version=None,
                    update_available=False,
                    check_enabled=True,
                    status="unavailable",
                    checked_at=checked_at,
                    error_message="GitHub Releases check is temporarily unavailable.",
                ),
                NEGATIVE_CACHE_TTL_SECONDS,
            )

        try:
            payload = response.json()
        except ValueError:
            return (
                UpdateCheckSnapshot(
                    current_version=self.current_version,
                    latest_version=None,
                    update_available=False,
                    check_enabled=True,
                    status="unavailable",
                    checked_at=checked_at,
                    error_message="Received an unreadable release response.",
                ),
                NEGATIVE_CACHE_TTL_SECONDS,
            )

        if not isinstance(payload, dict) or payload.get("draft") or payload.get("prerelease"):
            return (
                UpdateCheckSnapshot(
                    current_version=self.current_version,
                    latest_version=self.current_version,
                    update_available=False,
                    check_enabled=True,
                    status="up_to_date",
                    checked_at=checked_at,
                ),
                float(self.config.cache_ttl_seconds),
            )

        raw_tag = payload.get("tag_name")
        if not isinstance(raw_tag, str) or not raw_tag.strip():
            return (
                UpdateCheckSnapshot(
                    current_version=self.current_version,
                    latest_version=None,
                    update_available=False,
                    check_enabled=True,
                    status="unavailable",
                    checked_at=checked_at,
                    error_message="Latest release is missing a version tag.",
                ),
                NEGATIVE_CACHE_TTL_SECONDS,
            )

        clean_tag = raw_tag.strip()
        normalized_latest = clean_tag.lstrip("vV")
        newer = is_newer_version(self.current_version, clean_tag)
        release_url = _safe_release_url(
            self.config.github_repo,
            clean_tag,
            payload.get("html_url"),
        )
        raw_published = payload.get("published_at")
        published_at = (
            raw_published.strip()
            if isinstance(raw_published, str) and raw_published.strip()
            else None
        )

        return (
            UpdateCheckSnapshot(
                current_version=self.current_version,
                latest_version=normalized_latest,
                update_available=newer,
                check_enabled=True,
                status="update_available" if newer else "up_to_date",
                release_url=release_url,
                published_at=published_at,
                checked_at=checked_at,
            ),
            float(self.config.cache_ttl_seconds),
        )

    def trigger_update_webhook(self) -> tuple[bool, str]:
        """Trigger the operator-configured update webhook (e.g., Watchtower or Portainer)."""
        if not self.config.webhook_url:
            return False, "No update webhook is configured on this server."

        headers = {"User-Agent": f"BookTracker/{self.current_version}"}
        if self.config.webhook_token:
            headers["Authorization"] = f"Bearer {self.config.webhook_token}"

        try:
            with httpx.Client(
                timeout=UPDATE_WEBHOOK_TIMEOUT_SECONDS,
                follow_redirects=False,
                transport=self._transport,
            ) as client:
                response = client.post(self.config.webhook_url, headers=headers)
        except httpx.HTTPError:
            logger.warning("Configured update webhook could not be reached.")
            return False, "Could not reach the configured update webhook."

        if 200 <= response.status_code < 300:
            return (
                True,
                "Update triggered. Your server containers should pull the new image and "
                "restart shortly—reload the page once it is back online.",
            )

        logger.warning("Configured update webhook returned HTTP %s.", response.status_code)
        return (
            False,
            f"Update webhook rejected the request (HTTP {response.status_code}).",
        )
