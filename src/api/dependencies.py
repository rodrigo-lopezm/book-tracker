from __future__ import annotations

import logging
import os
from collections.abc import Iterator
from contextlib import ExitStack
from pathlib import Path
from typing import Annotated

from dotenv import load_dotenv
from fastapi import Depends, HTTPException, Request, status

from src.api.auth import (
    AuthConfig,
    decode_session_token,
    verify_csrf_origin,
)
from src.api.cloud import CloudConfig
from src.api.updates import UpdateConfig, UpdateService
from src.core.errors import ConfigurationError
from src.core.interfaces import BookProvider, BookRepository
from src.core.models import User
from src.core.providers import FallbackBookProvider
from src.infrastructure.database import DEFAULT_DATABASE_PATH
from src.infrastructure.factory import create_repository, resolve_database_url_from_env
from src.infrastructure.google_books import GoogleBooksClient
from src.infrastructure.oauth import OAuthClient
from src.infrastructure.open_library import OpenLibraryClient

logger = logging.getLogger(__name__)

DEFAULT_LOCAL_USER_ID = "local"


def get_database_url() -> str | None:
    return resolve_database_url_from_env()


def get_database_path() -> Path:
    configured = os.getenv("BOOK_TRACKER_DB_PATH")
    return Path(configured) if configured else DEFAULT_DATABASE_PATH


def get_repository(
    database_url: Annotated[str | None, Depends(get_database_url)],
    database_path: Annotated[Path, Depends(get_database_path)],
) -> Iterator[BookRepository]:
    repository = create_repository(
        database_url,
        fallback_sqlite_path=database_path,
        sqlite_check_same_thread=False,
    )
    try:
        yield repository
    finally:
        repository.close()


def get_external_provider() -> Iterator[BookProvider]:
    load_dotenv()
    with ExitStack() as stack:
        providers: list[BookProvider] = []
        try:
            providers.append(stack.enter_context(OpenLibraryClient()))
        except ConfigurationError as exc:
            logger.warning("Open Library disabled for API lookups: %s", exc)
        providers.append(stack.enter_context(GoogleBooksClient()))
        yield FallbackBookProvider(providers)


def get_auth_config(request: Request) -> AuthConfig:
    configured = getattr(request.app.state, "auth_config", None)
    if isinstance(configured, AuthConfig):
        return configured
    return AuthConfig()


def get_cloud_config(request: Request) -> CloudConfig:
    configured = getattr(request.app.state, "cloud_config", None)
    if isinstance(configured, CloudConfig):
        return configured
    return CloudConfig()


def get_oauth_client(request: Request) -> OAuthClient:
    configured = getattr(request.app.state, "oauth_client", None)
    if isinstance(configured, OAuthClient):
        return configured
    auth_config = get_auth_config(request)
    return OAuthClient(github=auth_config.github, google=auth_config.google)


def get_update_service(request: Request) -> UpdateService:
    configured = getattr(request.app.state, "update_service", None)
    if isinstance(configured, UpdateService):
        return configured
    return UpdateService(UpdateConfig())


def _local_self_hosted_user() -> User:
    return User(
        id=DEFAULT_LOCAL_USER_ID,
        email=None,
        display_name="Local Library",
        role="admin",
        tier="self_hosted",
        created_at=None,
        oauth_accounts=(),
        has_password=False,
    )


def get_optional_current_user(
    request: Request,
    repository: Annotated[BookRepository, Depends(get_repository)],
    auth_config: Annotated[AuthConfig, Depends(get_auth_config)],
) -> User | None:
    if not auth_config.auth_enabled:
        return _local_self_hosted_user()

    token = request.cookies.get(auth_config.cookie_name)
    if not token:
        return None

    claims = decode_session_token(auth_config, token)
    if claims is None:
        return None

    user = repository.get_user_by_id(claims.user_id)
    if user is None or user.token_version != claims.token_version:
        return None
    return user


def get_current_user(
    request: Request,
    repository: Annotated[BookRepository, Depends(get_repository)],
    auth_config: Annotated[AuthConfig, Depends(get_auth_config)],
) -> User:
    if not auth_config.auth_enabled:
        return _local_self_hosted_user()

    verify_csrf_origin(request, auth_config)

    token = request.cookies.get(auth_config.cookie_name)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
        )

    claims = decode_session_token(auth_config, token)
    if claims is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired session.",
        )

    user = repository.get_user_by_id(claims.user_id)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session user no longer exists.",
        )
    if user.token_version != claims.token_version:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session has been revoked. Please sign in again.",
        )
    return user


def get_current_user_id(
    current_user: Annotated[User, Depends(get_current_user)],
) -> str:
    return current_user.id


def require_admin_user(
    current_user: Annotated[User, Depends(get_current_user)],
) -> User:
    if current_user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Administrator privileges are required for this action.",
        )
    return current_user


def require_advanced_analytics_user_id(
    user_id: Annotated[str, Depends(get_current_user_id)],
    repository: Annotated[BookRepository, Depends(get_repository)],
    cloud_config: Annotated[CloudConfig, Depends(get_cloud_config)],
) -> str:
    if not cloud_config.official_cloud_mode:
        return user_id

    user = repository.get_user_by_id(user_id)
    if not cloud_config.has_supporter_perks(user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                "Advanced analytics is a voluntary Supporter perk on the official hosted "
                "cloud instance. Core analytics, sessions, and self-hosted instances remain "
                "completely free."
            ),
        )
    return user_id
