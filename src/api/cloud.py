from __future__ import annotations

import os
from dataclasses import dataclass
from urllib.parse import urlsplit

from src.api.security import parse_bool_env, parse_positive_int_env
from src.core.consensus import DEFAULT_CONSENSUS_QUORUM, MIN_CONSENSUS_QUORUM
from src.core.errors import ConfigurationError
from src.core.models import User
from src.core.validators import normalize_email

DEFAULT_CLOUD_FREE_MAX_BOOKS = 500
MAX_SUPPORTER_URL_LENGTH = 2048


def _parse_email_set(raw: str | None, *, env_name: str) -> frozenset[str]:
    if not raw or not raw.strip():
        return frozenset()
    emails: set[str] = set()
    for part in raw.split(","):
        candidate = part.strip()
        if not candidate:
            continue
        try:
            normalized = normalize_email(candidate)
        except ValueError as exc:
            raise ConfigurationError(f"Invalid email {candidate!r} in {env_name}.") from exc
        if normalized is not None:
            emails.add(normalized)
    return frozenset(emails)


def _validate_supporter_url(raw: str | None) -> str | None:
    if raw is None or not raw.strip():
        return None
    cleaned = raw.strip()
    if len(cleaned) > MAX_SUPPORTER_URL_LENGTH:
        raise ConfigurationError(
            f"CLOUD_SUPPORTER_URL must be at most {MAX_SUPPORTER_URL_LENGTH} characters."
        )
    parsed = urlsplit(cleaned)
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
        raise ConfigurationError(
            f"Invalid CLOUD_SUPPORTER_URL {raw!r}. Expected an http:// or https:// URL."
        )
    return cleaned


@dataclass(frozen=True)
class CloudConfig:
    """Environment-driven cloud tiering, quota, and community consensus configuration.

    When ``official_cloud_mode`` is ``False`` (the default for all self-hosted deployments),
    every feature, analytics endpoint, and library size remains completely unrestricted.
    """

    official_cloud_mode: bool = False
    free_max_books: int = DEFAULT_CLOUD_FREE_MAX_BOOKS
    consensus_quorum: int = DEFAULT_CONSENSUS_QUORUM
    supporter_url: str | None = None
    supporter_emails: frozenset[str] = frozenset()

    def __post_init__(self) -> None:
        if (
            isinstance(self.free_max_books, bool)
            or not isinstance(self.free_max_books, int)
            or self.free_max_books <= 0
        ):
            raise ConfigurationError(
                f"CLOUD_FREE_MAX_BOOKS must be a positive integer, got {self.free_max_books!r}."
            )
        if (
            isinstance(self.consensus_quorum, bool)
            or not isinstance(self.consensus_quorum, int)
            or self.consensus_quorum < MIN_CONSENSUS_QUORUM
        ):
            raise ConfigurationError(
                f"CLOUD_CONSENSUS_QUORUM must be an integer >= {MIN_CONSENSUS_QUORUM}, "
                f"got {self.consensus_quorum!r}."
            )
        validated_url = _validate_supporter_url(self.supporter_url)
        object.__setattr__(self, "supporter_url", validated_url)

    def has_supporter_perks(self, user: User | None) -> bool:
        if not self.official_cloud_mode:
            return True
        if user is None:
            return False
        return user.tier in {"pro", "self_hosted"}

    def max_books_for_user(self, user: User | None) -> int | None:
        if self.has_supporter_perks(user):
            return None
        return self.free_max_books

    def is_supporter_email(self, email: str | None, *, verified: bool) -> bool:
        if not verified or not email:
            return False
        try:
            normalized = normalize_email(email)
        except ValueError:
            return False
        return normalized is not None and normalized in self.supporter_emails

    @classmethod
    def from_env(cls) -> CloudConfig:
        official_cloud_mode = parse_bool_env(
            os.getenv("OFFICIAL_CLOUD_MODE"),
            default=False,
            name="OFFICIAL_CLOUD_MODE",
        )
        free_max_books = parse_positive_int_env(
            os.getenv("CLOUD_FREE_MAX_BOOKS"),
            default=DEFAULT_CLOUD_FREE_MAX_BOOKS,
            name="CLOUD_FREE_MAX_BOOKS",
        )
        consensus_quorum = parse_positive_int_env(
            os.getenv("CLOUD_CONSENSUS_QUORUM"),
            default=DEFAULT_CONSENSUS_QUORUM,
            name="CLOUD_CONSENSUS_QUORUM",
        )
        supporter_url = os.getenv("CLOUD_SUPPORTER_URL")
        supporter_emails = _parse_email_set(
            os.getenv("SUPPORTER_EMAILS"),
            env_name="SUPPORTER_EMAILS",
        )
        return cls(
            official_cloud_mode=official_cloud_mode,
            free_max_books=free_max_books,
            consensus_quorum=consensus_quorum,
            supporter_url=supporter_url,
            supporter_emails=supporter_emails,
        )
