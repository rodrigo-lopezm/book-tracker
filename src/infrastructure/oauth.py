from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import urlencode

import httpx

from src.core.errors import OAuthExchangeError
from src.core.models import OAuthProvider
from src.core.validators import normalize_display_name, normalize_email, validate_oauth_provider

DEFAULT_OAUTH_TIMEOUT_SECONDS = 10.0

_GITHUB_AUTHORIZE_URL = "https://github.com/login/oauth/authorize"
_GITHUB_TOKEN_URL = "https://github.com/login/oauth/access_token"
_GITHUB_USER_URL = "https://api.github.com/user"
_GITHUB_EMAILS_URL = "https://api.github.com/user/emails"

_GOOGLE_AUTHORIZE_URL = "https://accounts.google.com/o/oauth2/v2/auth"
_GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
_GOOGLE_USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"


@dataclass(frozen=True)
class OAuthProviderConfig:
    client_id: str
    client_secret: str


@dataclass(frozen=True)
class OAuthUserProfile:
    provider: OAuthProvider
    provider_user_id: str
    email: str | None = None
    email_verified: bool = False
    display_name: str | None = None


class OAuthClient:
    """OAuth 2.0 + PKCE (S256) client for GitHub and Google identity providers."""

    def __init__(
        self,
        *,
        github: OAuthProviderConfig | None = None,
        google: OAuthProviderConfig | None = None,
        timeout_seconds: float = DEFAULT_OAUTH_TIMEOUT_SECONDS,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._providers: dict[OAuthProvider, OAuthProviderConfig] = {}
        if github is not None:
            self._providers["github"] = github
        if google is not None:
            self._providers["google"] = google
        self._timeout_seconds = timeout_seconds
        self._transport = transport

    @property
    def enabled_providers(self) -> tuple[OAuthProvider, ...]:
        ordered: list[OAuthProvider] = []
        for provider in ("github", "google"):
            if provider in self._providers:
                ordered.append(provider)
        return tuple(ordered)

    def is_enabled(self, provider: str) -> bool:
        try:
            valid = validate_oauth_provider(provider)
        except ValueError:
            return False
        return valid in self._providers

    def _require_provider(self, provider: str) -> tuple[OAuthProvider, OAuthProviderConfig]:
        valid = validate_oauth_provider(provider)
        config = self._providers.get(valid)
        if config is None:
            raise OAuthExchangeError(f"OAuth provider {valid!r} is not configured.")
        return valid, config

    def build_authorization_url(
        self,
        provider: str,
        *,
        redirect_uri: str,
        state: str,
        code_challenge: str,
    ) -> str:
        valid, config = self._require_provider(provider)
        if valid == "github":
            params = {
                "client_id": config.client_id,
                "redirect_uri": redirect_uri,
                "scope": "read:user user:email",
                "state": state,
                "code_challenge": code_challenge,
                "code_challenge_method": "S256",
            }
            return f"{_GITHUB_AUTHORIZE_URL}?{urlencode(params)}"

        params = {
            "client_id": config.client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": "openid email profile",
            "state": state,
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
        }
        return f"{_GOOGLE_AUTHORIZE_URL}?{urlencode(params)}"

    def exchange_code_for_profile(
        self,
        provider: str,
        *,
        code: str,
        redirect_uri: str,
        code_verifier: str,
    ) -> OAuthUserProfile:
        valid, config = self._require_provider(provider)
        if not code or not code.strip():
            raise OAuthExchangeError("Missing OAuth authorization code.")

        try:
            with httpx.Client(
                timeout=self._timeout_seconds,
                follow_redirects=False,
                transport=self._transport,
            ) as client:
                if valid == "github":
                    return self._exchange_github(
                        client,
                        config=config,
                        code=code.strip(),
                        redirect_uri=redirect_uri,
                        code_verifier=code_verifier,
                    )
                return self._exchange_google(
                    client,
                    config=config,
                    code=code.strip(),
                    redirect_uri=redirect_uri,
                    code_verifier=code_verifier,
                )
        except OAuthExchangeError:
            raise
        except httpx.HTTPError as exc:
            raise OAuthExchangeError(f"Failed to communicate with {valid} OAuth provider.") from exc

    def _exchange_github(
        self,
        client: httpx.Client,
        *,
        config: OAuthProviderConfig,
        code: str,
        redirect_uri: str,
        code_verifier: str,
    ) -> OAuthUserProfile:
        token_response = client.post(
            _GITHUB_TOKEN_URL,
            data={
                "client_id": config.client_id,
                "client_secret": config.client_secret,
                "code": code,
                "redirect_uri": redirect_uri,
                "code_verifier": code_verifier,
            },
            headers={
                "Accept": "application/json",
                "User-Agent": "BookTracker-OAuth",
            },
        )
        if token_response.status_code != 200:
            raise OAuthExchangeError("GitHub token exchange failed.")

        token_payload = _parse_json_object(token_response, "GitHub token response")
        access_token = token_payload.get("access_token")
        if not isinstance(access_token, str) or not access_token.strip():
            raise OAuthExchangeError("GitHub token exchange did not return an access token.")

        auth_headers = {
            "Authorization": f"Bearer {access_token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "BookTracker-OAuth",
        }
        user_response = client.get(_GITHUB_USER_URL, headers=auth_headers)
        if user_response.status_code != 200:
            raise OAuthExchangeError("Failed to fetch GitHub user profile.")
        user_payload = _parse_json_object(user_response, "GitHub user profile")

        raw_id = user_payload.get("id")
        if raw_id is None or isinstance(raw_id, bool):
            raise OAuthExchangeError("GitHub user profile did not contain a valid user id.")
        provider_user_id = str(raw_id).strip()
        if not provider_user_id:
            raise OAuthExchangeError("GitHub user profile contained an empty user id.")

        raw_name = user_payload.get("name") or user_payload.get("login")
        display_name = normalize_display_name(raw_name) if isinstance(raw_name, str) else None

        verified_email = self._fetch_github_verified_email(client, auth_headers)
        return OAuthUserProfile(
            provider="github",
            provider_user_id=provider_user_id,
            email=verified_email,
            email_verified=verified_email is not None,
            display_name=display_name,
        )

    def _fetch_github_verified_email(
        self,
        client: httpx.Client,
        headers: dict[str, str],
    ) -> str | None:
        response = client.get(_GITHUB_EMAILS_URL, headers=headers)
        if response.status_code != 200:
            return None
        try:
            payload = response.json()
        except ValueError:
            return None
        if not isinstance(payload, list):
            return None

        fallback_verified: str | None = None
        for entry in payload:
            if not isinstance(entry, dict):
                continue
            if entry.get("verified") is not True:
                continue
            raw_email = entry.get("email")
            if not isinstance(raw_email, str):
                continue
            try:
                normalized = normalize_email(raw_email)
            except ValueError:
                continue
            if normalized is None:
                continue
            if entry.get("primary") is True:
                return normalized
            if fallback_verified is None:
                fallback_verified = normalized
        return fallback_verified

    def _exchange_google(
        self,
        client: httpx.Client,
        *,
        config: OAuthProviderConfig,
        code: str,
        redirect_uri: str,
        code_verifier: str,
    ) -> OAuthUserProfile:
        token_response = client.post(
            _GOOGLE_TOKEN_URL,
            data={
                "client_id": config.client_id,
                "client_secret": config.client_secret,
                "code": code,
                "redirect_uri": redirect_uri,
                "grant_type": "authorization_code",
                "code_verifier": code_verifier,
            },
            headers={"Accept": "application/json"},
        )
        if token_response.status_code != 200:
            raise OAuthExchangeError("Google token exchange failed.")

        token_payload = _parse_json_object(token_response, "Google token response")
        access_token = token_payload.get("access_token")
        if not isinstance(access_token, str) or not access_token.strip():
            raise OAuthExchangeError("Google token exchange did not return an access token.")

        userinfo_response = client.get(
            _GOOGLE_USERINFO_URL,
            headers={
                "Authorization": f"Bearer {access_token}",
                "Accept": "application/json",
            },
        )
        if userinfo_response.status_code != 200:
            raise OAuthExchangeError("Failed to fetch Google user profile.")
        userinfo = _parse_json_object(userinfo_response, "Google userinfo")

        raw_sub = userinfo.get("sub")
        if not isinstance(raw_sub, str) or not raw_sub.strip():
            raise OAuthExchangeError("Google userinfo did not contain a valid subject id.")

        raw_email = userinfo.get("email")
        email_verified = userinfo.get("email_verified") is True
        clean_email: str | None = None
        if isinstance(raw_email, str):
            try:
                clean_email = normalize_email(raw_email)
            except ValueError:
                clean_email = None
        if clean_email is None:
            email_verified = False

        raw_name = userinfo.get("name")
        display_name = normalize_display_name(raw_name) if isinstance(raw_name, str) else None

        return OAuthUserProfile(
            provider="google",
            provider_user_id=raw_sub.strip(),
            email=clean_email if email_verified else None,
            email_verified=email_verified,
            display_name=display_name,
        )


def _parse_json_object(response: httpx.Response, label: str) -> dict[str, object]:
    try:
        data = response.json()
    except ValueError as exc:
        raise OAuthExchangeError(f"{label} was not valid JSON.") from exc
    if not isinstance(data, dict):
        raise OAuthExchangeError(f"{label} was not a JSON object.")
    return data
