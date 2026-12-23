from __future__ import annotations

import hmac
import secrets
import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi.responses import RedirectResponse

from src.api.auth import (
    AuthConfig,
    build_frontend_redirect_url,
    build_oauth_callback_uri,
    clear_oauth_state_cookie,
    clear_session_cookie,
    create_oauth_state_token,
    create_session_token,
    decode_oauth_state_token,
    decode_session_token,
    generate_pkce_pair,
    hash_password,
    password_needs_rehash,
    set_oauth_state_cookie,
    set_session_cookie,
    verify_csrf_origin,
    verify_dummy_password,
    verify_password,
)
from src.api.cloud import CloudConfig
from src.api.dependencies import (
    get_auth_config,
    get_cloud_config,
    get_current_user,
    get_oauth_client,
    get_optional_current_user,
    get_repository,
    require_admin_user,
)
from src.api.schemas import (
    AuthMeResponse,
    AuthUserResponse,
    ChangePasswordRequest,
    CloudStatusResponse,
    DeleteAccountRequest,
    LocalLoginRequest,
    LocalRegisterRequest,
    OAuthLinkStartResponse,
    PatchUserProfileRequest,
    UpdateUserTierRequest,
    UserDataExportResponse,
)
from src.core.errors import (
    EmailAlreadyExistsError,
    LastAuthMethodError,
    OAuthAccountConflictError,
    OAuthExchangeError,
    UsernameAlreadyExistsError,
)
from src.core.interfaces import BookRepository
from src.core.models import OAuthProvider, User, UserDataExport
from src.core.validators import validate_oauth_provider
from src.infrastructure.oauth import OAuthClient

router = APIRouter(prefix="/api/auth", tags=["auth"])

RepositoryDep = Annotated[BookRepository, Depends(get_repository)]
AuthConfigDep = Annotated[AuthConfig, Depends(get_auth_config)]
CloudConfigDep = Annotated[CloudConfig, Depends(get_cloud_config)]
OAuthClientDep = Annotated[OAuthClient, Depends(get_oauth_client)]
OptionalUserDep = Annotated[User | None, Depends(get_optional_current_user)]
CurrentUserDep = Annotated[User, Depends(get_current_user)]
AdminUserDep = Annotated[User, Depends(require_admin_user)]


def _require_auth_enabled(auth_config: AuthConfig) -> None:
    if not auth_config.auth_enabled:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Authentication is disabled on this self-hosted instance.",
        )


def _require_local_auth_enabled(auth_config: AuthConfig) -> None:
    _require_auth_enabled(auth_config)
    if not auth_config.local_auth_enabled:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Local password authentication is not enabled on this server.",
        )


def _require_enabled_provider(
    provider: str,
    oauth_client: OAuthClient,
) -> OAuthProvider:
    try:
        valid_provider = validate_oauth_provider(provider)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Unsupported OAuth provider {provider!r}.",
        ) from exc
    if not oauth_client.is_enabled(valid_provider):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"OAuth provider {valid_provider!r} is not enabled.",
        )
    return valid_provider


def _redirect_with_error(
    auth_config: AuthConfig,
    error_code: str,
    *,
    next_path: str = "/",
) -> RedirectResponse:
    target = build_frontend_redirect_url(
        auth_config,
        next_path=next_path,
        query_params={"auth_error": error_code},
    )
    response = RedirectResponse(url=target, status_code=status.HTTP_302_FOUND)
    clear_oauth_state_cookie(response, auth_config)
    return response


@router.get("/me", response_model=AuthMeResponse)
def get_auth_me(
    repository: RepositoryDep,
    auth_config: AuthConfigDep,
    cloud_config: CloudConfigDep,
    oauth_client: OAuthClientDep,
    current_user: OptionalUserDep,
) -> AuthMeResponse:
    if not auth_config.auth_enabled:
        return AuthMeResponse(
            auth_enabled=False,
            authenticated=True,
            local_auth_enabled=False,
            allow_registration=False,
            providers=[],
            user=AuthUserResponse.from_domain(current_user) if current_user is not None else None,
            cloud=CloudStatusResponse(
                official_cloud_mode=False,
                advanced_analytics_enabled=True,
            ),
        )

    if cloud_config.official_cloud_mode:
        tracked_count = (
            repository.count_user_books(current_user.id) if current_user is not None else None
        )
        max_books = (
            cloud_config.max_books_for_user(current_user)
            if current_user is not None
            else cloud_config.free_max_books
        )
        cloud_status = CloudStatusResponse(
            official_cloud_mode=True,
            advanced_analytics_enabled=cloud_config.has_supporter_perks(current_user),
            max_tracked_books=max_books,
            tracked_books_count=tracked_count,
            supporter_url=cloud_config.supporter_url,
        )
    else:
        cloud_status = CloudStatusResponse(
            official_cloud_mode=False,
            advanced_analytics_enabled=True,
        )

    return AuthMeResponse(
        auth_enabled=True,
        authenticated=current_user is not None,
        local_auth_enabled=auth_config.local_auth_enabled,
        allow_registration=auth_config.local_auth_enabled and auth_config.allow_registration,
        providers=list(oauth_client.enabled_providers),
        user=AuthUserResponse.from_domain(current_user) if current_user is not None else None,
        cloud=cloud_status,
    )


@router.post("/register", response_model=AuthUserResponse, status_code=status.HTTP_201_CREATED)
def local_register(
    payload: LocalRegisterRequest,
    request: Request,
    response: Response,
    repository: RepositoryDep,
    auth_config: AuthConfigDep,
    cloud_config: CloudConfigDep,
) -> AuthUserResponse:
    _require_local_auth_enabled(auth_config)
    verify_csrf_origin(request, auth_config)
    if not auth_config.allow_registration:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="New account registration is currently disabled on this server.",
        )

    password_hash = hash_password(payload.password)
    # Local registration emails are self-declared (not verified by an email/OAuth provider),
    # so never grant ADMIN_EMAILS or SUPPORTER_EMAILS privileges from payload.email.
    # On self-hosted LAN instances, the very first registered account automatically becomes admin.
    tier = "free" if cloud_config.official_cloud_mode else "self_hosted"
    try:
        user = repository.create_user_with_password(
            user_id=str(uuid.uuid4()),
            username=payload.username,
            password_hash=password_hash,
            email=payload.email,
            display_name=payload.display_name,
            role=None,
            tier=tier,
            auto_promote_first_admin=not cloud_config.official_cloud_mode,
        )
    except UsernameAlreadyExistsError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="That username is already taken. Please choose another.",
        ) from exc
    except EmailAlreadyExistsError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with that email address already exists.",
        ) from exc

    session_token = create_session_token(
        auth_config,
        user_id=user.id,
        role=user.role,
        token_version=user.token_version,
    )
    set_session_cookie(response, auth_config, session_token)
    return AuthUserResponse.from_domain(user)


@router.post("/login", response_model=AuthUserResponse)
def local_login(
    payload: LocalLoginRequest,
    request: Request,
    response: Response,
    repository: RepositoryDep,
    auth_config: AuthConfigDep,
) -> AuthUserResponse:
    _require_local_auth_enabled(auth_config)
    verify_csrf_origin(request, auth_config)

    auth_record = repository.get_user_auth_record_by_identifier(payload.identifier)
    if auth_record is None or not auth_record[1]:
        verify_dummy_password(payload.password)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username/email or password.",
        )

    user, stored_hash = auth_record
    if not verify_password(payload.password, stored_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username/email or password.",
        )

    if password_needs_rehash(stored_hash):
        upgraded = repository.update_user_password(
            user.id,
            hash_password(payload.password),
            bump_token_version=False,
        )
        if upgraded is not None:
            user = upgraded

    session_token = create_session_token(
        auth_config,
        user_id=user.id,
        role=user.role,
        token_version=user.token_version,
    )
    set_session_cookie(response, auth_config, session_token)
    return AuthUserResponse.from_domain(user)


@router.post("/me/password", response_model=AuthUserResponse)
def change_local_password(
    payload: ChangePasswordRequest,
    response: Response,
    repository: RepositoryDep,
    auth_config: AuthConfigDep,
    current_user: CurrentUserDep,
) -> AuthUserResponse:
    _require_local_auth_enabled(auth_config)
    existing_hash = repository.get_user_password_hash(current_user.id)
    if existing_hash is not None:
        if not payload.current_password or not verify_password(
            payload.current_password, existing_hash
        ):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Current password is incorrect.",
            )

    updated = repository.update_user_password(
        current_user.id,
        hash_password(payload.new_password),
        bump_token_version=True,
    )
    if updated is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User account not found.",
        )

    session_token = create_session_token(
        auth_config,
        user_id=updated.id,
        role=updated.role,
        token_version=updated.token_version,
    )
    set_session_cookie(response, auth_config, session_token)
    return AuthUserResponse.from_domain(updated)


@router.patch("/me", response_model=AuthUserResponse)
def patch_auth_me(
    payload: PatchUserProfileRequest,
    repository: RepositoryDep,
    auth_config: AuthConfigDep,
    current_user: CurrentUserDep,
) -> AuthUserResponse:
    _require_auth_enabled(auth_config)
    updated = repository.update_user_profile(
        current_user.id,
        display_name=payload.display_name,
    )
    if updated is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User account not found.",
        )
    return AuthUserResponse.from_domain(updated)


@router.get("/me/export", response_model=UserDataExportResponse)
def export_auth_me_data(
    response: Response,
    repository: RepositoryDep,
    auth_config: AuthConfigDep,
    current_user: CurrentUserDep,
) -> UserDataExportResponse:
    export = repository.export_user_data(current_user.id)
    if export is None:
        if not auth_config.auth_enabled:
            export = UserDataExport(
                exported_at=datetime.now(UTC).isoformat(),
                schema_version="1.0",
                user=current_user,
                books=(),
                edition_overrides=(),
                reading_goals=(),
                shelves=(),
            )
        else:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="User account not found.",
            )
    response.headers["Content-Disposition"] = 'attachment; filename="leafline-data-export.json"'
    response.headers["Cache-Control"] = "no-store"
    return UserDataExportResponse.from_domain(export)


@router.delete("/me", status_code=status.HTTP_204_NO_CONTENT)
def delete_auth_me(
    payload: DeleteAccountRequest,
    repository: RepositoryDep,
    auth_config: AuthConfigDep,
    current_user: CurrentUserDep,
) -> Response:
    _require_auth_enabled(auth_config)
    _ = payload.confirm  # Validated as literal "DELETE" by DeleteAccountRequest.
    deleted = repository.delete_user_account(current_user.id)
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User account not found.",
        )
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    clear_session_cookie(response, auth_config)
    clear_oauth_state_cookie(response, auth_config)
    return response


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    request: Request,
    auth_config: AuthConfigDep,
) -> Response:
    verify_csrf_origin(request, auth_config)
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    clear_session_cookie(response, auth_config)
    clear_oauth_state_cookie(response, auth_config)
    return response


@router.post("/logout-all", status_code=status.HTTP_204_NO_CONTENT)
def logout_all_devices(
    repository: RepositoryDep,
    auth_config: AuthConfigDep,
    current_user: CurrentUserDep,
) -> Response:
    _require_auth_enabled(auth_config)
    repository.increment_user_token_version(current_user.id)
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    clear_session_cookie(response, auth_config)
    clear_oauth_state_cookie(response, auth_config)
    return response


@router.get("/{provider}/login")
def oauth_login_start(
    provider: str,
    request: Request,
    auth_config: AuthConfigDep,
    oauth_client: OAuthClientDep,
    next_path: Annotated[str | None, Query(alias="next")] = None,
) -> RedirectResponse:
    _require_auth_enabled(auth_config)
    valid_provider = _require_enabled_provider(provider, oauth_client)

    nonce = secrets.token_urlsafe(32)
    code_verifier, code_challenge = generate_pkce_pair()
    state_token = create_oauth_state_token(
        auth_config,
        nonce=nonce,
        provider=valid_provider,
        mode="login",
        code_verifier=code_verifier,
        next_path=next_path or "/",
    )
    callback_uri = build_oauth_callback_uri(request, auth_config, valid_provider)
    authorize_url = oauth_client.build_authorization_url(
        valid_provider,
        redirect_uri=callback_uri,
        state=nonce,
        code_challenge=code_challenge,
    )

    response = RedirectResponse(url=authorize_url, status_code=status.HTTP_302_FOUND)
    set_oauth_state_cookie(response, auth_config, state_token)
    return response


@router.post("/{provider}/link", response_model=OAuthLinkStartResponse)
def oauth_link_start(
    provider: str,
    request: Request,
    response: Response,
    auth_config: AuthConfigDep,
    oauth_client: OAuthClientDep,
    current_user: CurrentUserDep,
    next_path: Annotated[str | None, Query(alias="next")] = None,
) -> OAuthLinkStartResponse:
    _require_auth_enabled(auth_config)
    valid_provider = _require_enabled_provider(provider, oauth_client)

    nonce = secrets.token_urlsafe(32)
    code_verifier, code_challenge = generate_pkce_pair()
    state_token = create_oauth_state_token(
        auth_config,
        nonce=nonce,
        provider=valid_provider,
        mode="link",
        code_verifier=code_verifier,
        user_id=current_user.id,
        next_path=next_path or "/",
    )
    callback_uri = build_oauth_callback_uri(request, auth_config, valid_provider)
    authorize_url = oauth_client.build_authorization_url(
        valid_provider,
        redirect_uri=callback_uri,
        state=nonce,
        code_challenge=code_challenge,
    )

    set_oauth_state_cookie(response, auth_config, state_token)
    return OAuthLinkStartResponse(authorize_url=authorize_url)


@router.get("/{provider}/callback")
def oauth_callback(
    provider: str,
    request: Request,
    repository: RepositoryDep,
    auth_config: AuthConfigDep,
    cloud_config: CloudConfigDep,
    oauth_client: OAuthClientDep,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
) -> RedirectResponse:
    _require_auth_enabled(auth_config)
    valid_provider = _require_enabled_provider(provider, oauth_client)

    raw_state_cookie = request.cookies.get(auth_config.state_cookie_name)
    state_claims = (
        decode_oauth_state_token(auth_config, raw_state_cookie) if raw_state_cookie else None
    )
    next_path = state_claims.next_path if state_claims is not None else "/"

    if error:
        return _redirect_with_error(auth_config, "oauth_denied", next_path=next_path)

    if (
        state_claims is None
        or not state
        or not code
        or state_claims.provider != valid_provider
        or not hmac.compare_digest(state, state_claims.nonce)
    ):
        return _redirect_with_error(auth_config, "invalid_state", next_path=next_path)

    callback_uri = build_oauth_callback_uri(request, auth_config, valid_provider)
    try:
        profile = oauth_client.exchange_code_for_profile(
            valid_provider,
            code=code,
            redirect_uri=callback_uri,
            code_verifier=state_claims.code_verifier,
        )
    except OAuthExchangeError:
        return _redirect_with_error(auth_config, "oauth_failed", next_path=next_path)

    verified_email = profile.email if profile.email_verified else None

    if state_claims.mode == "link":
        session_cookie = request.cookies.get(auth_config.cookie_name)
        session_claims = (
            decode_session_token(auth_config, session_cookie) if session_cookie else None
        )
        session_user = (
            repository.get_user_by_id(session_claims.user_id)
            if session_claims is not None
            else None
        )
        if (
            session_claims is None
            or session_user is None
            or session_user.token_version != session_claims.token_version
            or state_claims.user_id is None
            or not hmac.compare_digest(session_claims.user_id, state_claims.user_id)
        ):
            return _redirect_with_error(auth_config, "invalid_state", next_path=next_path)

        try:
            repository.link_oauth_account(
                user_id=state_claims.user_id,
                provider=valid_provider,
                provider_user_id=profile.provider_user_id,
                provider_email=verified_email,
            )
        except OAuthAccountConflictError:
            return _redirect_with_error(
                auth_config,
                "provider_already_linked",
                next_path=next_path,
            )
        except ValueError:
            return _redirect_with_error(auth_config, "invalid_state", next_path=next_path)

        target = build_frontend_redirect_url(
            auth_config,
            next_path=next_path,
            query_params={"auth_linked": valid_provider},
        )
        response = RedirectResponse(url=target, status_code=status.HTTP_302_FOUND)
        clear_oauth_state_cookie(response, auth_config)
        return response

    is_admin = auth_config.is_admin_email(profile.email, verified=profile.email_verified)
    is_supporter = cloud_config.is_supporter_email(profile.email, verified=profile.email_verified)
    existing_user = repository.get_user_by_oauth(valid_provider, profile.provider_user_id)
    if existing_user is not None:
        account_is_admin = is_admin or any(
            auth_config.is_admin_email(account.provider_email, verified=True)
            for account in existing_user.oauth_accounts
        )
        should_sync_admin = (not existing_user.has_password) or bool(auth_config.admin_emails)
        user = repository.sync_oauth_login(
            user_id=existing_user.id,
            provider=valid_provider,
            provider_user_id=profile.provider_user_id,
            email=verified_email,
            display_name=profile.display_name,
            promote_to_admin=account_is_admin,
            sync_admin_role=should_sync_admin,
            promote_to_pro=is_supporter,
        )
    else:
        try:
            user = repository.create_user_with_oauth(
                user_id=str(uuid.uuid4()),
                email=verified_email,
                display_name=profile.display_name,
                role="admin" if is_admin else "user",
                tier="pro" if is_supporter else "free",
                provider=valid_provider,
                provider_user_id=profile.provider_user_id,
                provider_email=verified_email,
            )
        except EmailAlreadyExistsError:
            return _redirect_with_error(auth_config, "email_exists", next_path=next_path)
        except OAuthAccountConflictError:
            return _redirect_with_error(
                auth_config,
                "provider_already_linked",
                next_path=next_path,
            )

    session_token = create_session_token(
        auth_config,
        user_id=user.id,
        role=user.role,
        token_version=user.token_version,
    )
    target = build_frontend_redirect_url(auth_config, next_path=next_path)
    response = RedirectResponse(url=target, status_code=status.HTTP_302_FOUND)
    set_session_cookie(response, auth_config, session_token)
    clear_oauth_state_cookie(response, auth_config)
    return response


@router.delete("/providers/{provider}", response_model=AuthUserResponse)
def unlink_oauth_provider(
    provider: str,
    repository: RepositoryDep,
    auth_config: AuthConfigDep,
    current_user: CurrentUserDep,
) -> AuthUserResponse:
    _require_auth_enabled(auth_config)
    try:
        valid_provider = validate_oauth_provider(provider)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    try:
        updated_user = repository.unlink_oauth_account(
            user_id=current_user.id,
            provider=valid_provider,
        )
    except LastAuthMethodError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    if updated_user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"OAuth provider {valid_provider!r} is not linked to your account.",
        )
    return AuthUserResponse.from_domain(updated_user)


@router.patch("/users/{user_id}/tier", response_model=AuthUserResponse)
def update_user_tier_admin(
    user_id: str,
    payload: UpdateUserTierRequest,
    repository: RepositoryDep,
    auth_config: AuthConfigDep,
    _admin_user: AdminUserDep,
) -> AuthUserResponse:
    _require_auth_enabled(auth_config)
    updated_user = repository.update_user_tier(user_id, payload.tier)
    if updated_user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"User {user_id!r} not found.",
        )
    return AuthUserResponse.from_domain(updated_user)
