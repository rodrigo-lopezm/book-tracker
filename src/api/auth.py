from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import os
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Literal
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import jwt
from fastapi import HTTPException, Request, Response, status

from src.api.security import parse_bool_env, parse_positive_int_env
from src.core.errors import ConfigurationError
from src.core.models import OAuthProvider, UserRole
from src.core.validators import (
    normalize_email,
    validate_oauth_provider,
    validate_password,
    validate_user_role,
)
from src.infrastructure.oauth import OAuthProviderConfig

logger = logging.getLogger(__name__)

try:
    from argon2 import PasswordHasher as _Argon2PasswordHasher
    from argon2.exceptions import (
        InvalidHashError as _Argon2InvalidHashError,
    )
    from argon2.exceptions import (
        VerificationError as _Argon2VerificationError,
    )
    from argon2.exceptions import (
        VerifyMismatchError as _Argon2VerifyMismatchError,
    )

    _ARGON2_HASHER: Any = _Argon2PasswordHasher()
    _ARGON2_VERIFY_ERRORS: tuple[type[BaseException], ...] = (
        _Argon2VerifyMismatchError,
        _Argon2VerificationError,
        _Argon2InvalidHashError,
    )
except ImportError:
    _ARGON2_HASHER = None
    _ARGON2_VERIFY_ERRORS = ()

_SCRYPT_PREFIX = "$scrypt$"
_SCRYPT_N = 2**15  # 32,768 (OWASP memory-hard fallback when CFFI DLLs are blocked)
_SCRYPT_R = 8
_SCRYPT_P = 1
_SCRYPT_DKLEN = 32
_SCRYPT_MAXMEM = 64 * 1024 * 1024


def _hash_password_scrypt(password: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=_SCRYPT_N,
        r=_SCRYPT_R,
        p=_SCRYPT_P,
        maxmem=_SCRYPT_MAXMEM,
        dklen=_SCRYPT_DKLEN,
    )
    salt_b64 = base64.urlsafe_b64encode(salt).decode("ascii")
    dk_b64 = base64.urlsafe_b64encode(dk).decode("ascii")
    return f"{_SCRYPT_PREFIX}n={_SCRYPT_N}$r={_SCRYPT_R}$p={_SCRYPT_P}${salt_b64}${dk_b64}"


def _verify_password_scrypt(password: str, stored_hash: str) -> bool:
    parts = stored_hash.split("$")
    # Format: ["", "scrypt", "n=...", "r=...", "p=...", "<salt_b64>", "<dk_b64>"]
    if len(parts) != 7 or parts[1] != "scrypt":
        return False
    try:
        n_val = int(parts[2].removeprefix("n="))
        r_val = int(parts[3].removeprefix("r="))
        p_val = int(parts[4].removeprefix("p="))
        salt = base64.urlsafe_b64decode(parts[5].encode("ascii"))
        expected = base64.urlsafe_b64decode(parts[6].encode("ascii"))
        if n_val <= 1 or r_val <= 0 or p_val <= 0 or len(salt) < 8 or len(expected) < 16:
            return False
        derived = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=n_val,
            r=r_val,
            p=p_val,
            maxmem=max(_SCRYPT_MAXMEM, 256 * n_val * r_val),
            dklen=len(expected),
        )
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(derived, expected)


def hash_password(password: str) -> str:
    """Hash a validated password with Argon2id (or memory-hard scrypt if CFFI is unavailable)."""
    valid_password = validate_password(password)
    if _ARGON2_HASHER is not None:
        return str(_ARGON2_HASHER.hash(valid_password))
    return _hash_password_scrypt(valid_password)


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a plaintext password against a stored Argon2id or scrypt hash."""
    if not isinstance(password, str) or not isinstance(stored_hash, str) or not stored_hash:
        return False
    if stored_hash.startswith(_SCRYPT_PREFIX):
        return _verify_password_scrypt(password, stored_hash)
    if stored_hash.startswith("$argon2"):
        if _ARGON2_HASHER is None:
            logger.error("Cannot verify Argon2 hash because argon2-cffi is unavailable.")
            return False
        try:
            return bool(_ARGON2_HASHER.verify(stored_hash, password))
        except _ARGON2_VERIFY_ERRORS:
            return False
    return False


def password_needs_rehash(stored_hash: str) -> bool:
    """Return True if stored_hash should be transparently upgraded to current Argon2id params."""
    if _ARGON2_HASHER is None:
        return False
    if stored_hash.startswith(_SCRYPT_PREFIX):
        return True
    if stored_hash.startswith("$argon2"):
        try:
            return bool(_ARGON2_HASHER.check_needs_rehash(stored_hash))
        except _ARGON2_VERIFY_ERRORS:
            return False
    return False


_DUMMY_PASSWORD_HASH: str = hash_password("dummy-timing-equalization-password-value")


def verify_dummy_password(password: str) -> None:
    """Run constant-cost hash verification on missing accounts to mitigate timing enumeration."""
    verify_password(password, _DUMMY_PASSWORD_HASH)


JWT_ALGORITHM = "HS256"
MIN_JWT_SECRET_LENGTH = 32
_PLACEHOLDER_JWT_SECRETS: frozenset[str] = frozenset(
    {
        "replace-with-a-random-secret-at-least-32-characters-long",
        "replace-with-a-random-64-char-hex-secret",
        "change-me-to-a-random-secret-key-at-least-32-chars",
        "generate-a-real-random-secret-at-least-32-chars",
        "generate-a-random-secret-at-least-32-characters-long",
    }
)
DEFAULT_JWT_EXPIRE_MINUTES = 60 * 24 * 7  # 7 days
OAUTH_STATE_TTL_SECONDS = 600  # 10 minutes
DEFAULT_FRONTEND_URL = "http://localhost:5173"
SESSION_COOKIE_NAME = "bt_session"
OAUTH_STATE_COOKIE_NAME = "bt_oauth_state"
UNSAFE_HTTP_METHODS: frozenset[str] = frozenset({"POST", "PUT", "PATCH", "DELETE"})

OAuthFlowMode = Literal["login", "link"]
CookieSameSite = Literal["lax", "strict", "none"]


def _validate_origin_url(raw: str, *, name: str) -> str:
    cleaned = raw.strip().rstrip("/")
    parsed = urlsplit(cleaned)
    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.netloc
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.path
        or parsed.query
        or parsed.fragment
    ):
        raise ConfigurationError(
            f"Invalid {name} {raw!r}. Expected an explicit 'http(s)://host[:port]' origin."
        )
    return cleaned


def _parse_admin_emails(raw: str | None) -> frozenset[str]:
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
            raise ConfigurationError(f"Invalid email {candidate!r} in ADMIN_EMAILS.") from exc
        if normalized is not None:
            emails.add(normalized)
    return frozenset(emails)


def _parse_provider_config(
    *,
    prefix: str,
    client_id: str | None,
    client_secret: str | None,
) -> OAuthProviderConfig | None:
    clean_id = (client_id or "").strip()
    clean_secret = (client_secret or "").strip()
    if not clean_id and not clean_secret:
        return None
    if not clean_id or not clean_secret:
        raise ConfigurationError(
            f"Incomplete {prefix} OAuth configuration: both {prefix}_CLIENT_ID and "
            f"{prefix}_CLIENT_SECRET must be set together."
        )
    return OAuthProviderConfig(client_id=clean_id, client_secret=clean_secret)


@dataclass(frozen=True)
class AuthConfig:
    auth_enabled: bool = False
    local_auth_enabled: bool = False
    allow_registration: bool = True
    jwt_secret: str = ""
    jwt_expire_minutes: int = DEFAULT_JWT_EXPIRE_MINUTES
    cookie_name: str = SESSION_COOKIE_NAME
    state_cookie_name: str = OAUTH_STATE_COOKIE_NAME
    cookie_secure: bool = True
    cookie_samesite: CookieSameSite = "lax"
    frontend_url: str = DEFAULT_FRONTEND_URL
    public_api_url: str | None = None
    admin_emails: frozenset[str] = frozenset()
    github: OAuthProviderConfig | None = None
    google: OAuthProviderConfig | None = None

    def __post_init__(self) -> None:
        if (
            isinstance(self.jwt_expire_minutes, bool)
            or not isinstance(self.jwt_expire_minutes, int)
            or self.jwt_expire_minutes <= 0
        ):
            raise ConfigurationError(
                f"JWT_EXPIRE_MINUTES must be a positive integer, got {self.jwt_expire_minutes!r}."
            )

        validated_frontend = _validate_origin_url(self.frontend_url, name="FRONTEND_URL")
        object.__setattr__(self, "frontend_url", validated_frontend)

        if self.public_api_url is not None and self.public_api_url.strip():
            validated_api = _validate_origin_url(self.public_api_url, name="PUBLIC_API_URL")
            object.__setattr__(self, "public_api_url", validated_api)
        else:
            object.__setattr__(self, "public_api_url", None)

        normalized_samesite = str(self.cookie_samesite).strip().lower()
        if normalized_samesite not in {"lax", "strict", "none"}:
            raise ConfigurationError(
                f"Invalid COOKIE_SAMESITE {self.cookie_samesite!r}; expected lax, strict, or none."
            )
        object.__setattr__(self, "cookie_samesite", normalized_samesite)

        if normalized_samesite == "none" and not self.cookie_secure:
            raise ConfigurationError(
                "COOKIE_SAMESITE='none' requires COOKIE_SECURE='true' (HTTPS)."
            )

        if self.auth_enabled:
            has_oauth = self.github is not None or self.google is not None
            if normalized_samesite == "strict" and has_oauth:
                raise ConfigurationError(
                    "COOKIE_SAMESITE='strict' breaks OAuth account-linking redirects; "
                    "use 'lax' or 'none'."
                )
            cleaned_secret = self.jwt_secret.strip()
            if len(cleaned_secret) < MIN_JWT_SECRET_LENGTH:
                raise ConfigurationError(
                    f"JWT_SECRET must be at least {MIN_JWT_SECRET_LENGTH} characters when "
                    "AUTH_ENABLED=true."
                )
            lower_secret = cleaned_secret.lower()
            if lower_secret in _PLACEHOLDER_JWT_SECRETS or lower_secret.startswith("replace-with-"):
                raise ConfigurationError(
                    "JWT_SECRET must not use an example placeholder value when AUTH_ENABLED=true. "
                    "Generate a high-entropy random secret."
                )
            if not self.local_auth_enabled and not has_oauth:
                raise ConfigurationError(
                    "At least one OAuth provider (GitHub or Google) or LOCAL_AUTH_ENABLED=true "
                    "must be configured when AUTH_ENABLED=true."
                )

    @property
    def enabled_providers(self) -> tuple[OAuthProvider, ...]:
        providers: list[OAuthProvider] = []
        if self.github is not None:
            providers.append("github")
        if self.google is not None:
            providers.append("google")
        return tuple(providers)

    def is_admin_email(self, email: str | None, *, verified: bool) -> bool:
        if not verified or not email:
            return False
        try:
            normalized = normalize_email(email)
        except ValueError:
            return False
        return normalized is not None and normalized in self.admin_emails

    @classmethod
    def from_env(cls) -> AuthConfig:
        auth_enabled = parse_bool_env(
            os.getenv("AUTH_ENABLED"),
            default=False,
            name="AUTH_ENABLED",
        )
        local_auth_enabled = parse_bool_env(
            os.getenv("LOCAL_AUTH_ENABLED"),
            default=False,
            name="LOCAL_AUTH_ENABLED",
        )
        allow_registration = parse_bool_env(
            os.getenv("ALLOW_REGISTRATION"),
            default=True,
            name="ALLOW_REGISTRATION",
        )
        jwt_secret = os.getenv("JWT_SECRET", "")
        jwt_expire_minutes = parse_positive_int_env(
            os.getenv("JWT_EXPIRE_MINUTES"),
            default=DEFAULT_JWT_EXPIRE_MINUTES,
            name="JWT_EXPIRE_MINUTES",
        )
        cookie_secure = parse_bool_env(
            os.getenv("COOKIE_SECURE"),
            default=True,
            name="COOKIE_SECURE",
        )
        raw_samesite = (os.getenv("COOKIE_SAMESITE") or "lax").strip().lower()
        if raw_samesite not in {"lax", "strict", "none"}:
            raise ConfigurationError(
                f"Invalid COOKIE_SAMESITE {raw_samesite!r}; expected lax, strict, or none."
            )
        cookie_samesite: CookieSameSite = raw_samesite  # type: ignore[assignment]
        frontend_url = (os.getenv("FRONTEND_URL") or DEFAULT_FRONTEND_URL).strip()
        raw_public_api_url = os.getenv("PUBLIC_API_URL")
        public_api_url = (
            raw_public_api_url.strip()
            if raw_public_api_url and raw_public_api_url.strip()
            else None
        )
        admin_emails = _parse_admin_emails(os.getenv("ADMIN_EMAILS"))
        github = _parse_provider_config(
            prefix="GITHUB",
            client_id=os.getenv("GITHUB_CLIENT_ID"),
            client_secret=os.getenv("GITHUB_CLIENT_SECRET"),
        )
        google = _parse_provider_config(
            prefix="GOOGLE",
            client_id=os.getenv("GOOGLE_CLIENT_ID"),
            client_secret=os.getenv("GOOGLE_CLIENT_SECRET"),
        )
        return cls(
            auth_enabled=auth_enabled,
            local_auth_enabled=local_auth_enabled,
            allow_registration=allow_registration,
            jwt_secret=jwt_secret,
            jwt_expire_minutes=jwt_expire_minutes,
            cookie_secure=cookie_secure,
            cookie_samesite=cookie_samesite,
            frontend_url=frontend_url,
            public_api_url=public_api_url,
            admin_emails=admin_emails,
            github=github,
            google=google,
        )


@dataclass(frozen=True)
class SessionClaims:
    user_id: str
    role: UserRole
    token_version: int = 1


@dataclass(frozen=True)
class OAuthStateClaims:
    nonce: str
    provider: OAuthProvider
    mode: OAuthFlowMode
    code_verifier: str
    user_id: str | None
    next_path: str


def generate_pkce_pair() -> tuple[str, str]:
    """Generate a RFC 7636 PKCE (code_verifier, S256 code_challenge) pair."""
    code_verifier = secrets.token_urlsafe(64)
    digest = hashlib.sha256(code_verifier.encode("ascii")).digest()
    code_challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return code_verifier, code_challenge


def sanitize_next_path(raw: str | None) -> str:
    if not raw or not isinstance(raw, str):
        return "/"
    candidate = raw.strip()
    if (
        not candidate.startswith("/")
        or candidate.startswith("//")
        or candidate.startswith("/\\")
        or "\r" in candidate
        or "\n" in candidate
    ):
        return "/"
    parsed = urlsplit(candidate)
    if parsed.scheme or parsed.netloc:
        return "/"
    return candidate


def create_session_token(
    config: AuthConfig,
    *,
    user_id: str,
    role: UserRole,
    token_version: int = 1,
) -> str:
    if isinstance(token_version, bool) or not isinstance(token_version, int) or token_version < 1:
        raise ValueError("token_version must be a positive integer.")
    now = datetime.now(UTC)
    payload = {
        "type": "session",
        "sub": user_id,
        "role": validate_user_role(role),
        "tv": token_version,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=config.jwt_expire_minutes)).timestamp()),
    }
    return str(jwt.encode(payload, config.jwt_secret, algorithm=JWT_ALGORITHM))


def decode_session_token(config: AuthConfig, token: str) -> SessionClaims | None:
    if not token or not config.jwt_secret:
        return None
    try:
        payload = jwt.decode(
            token,
            config.jwt_secret,
            algorithms=[JWT_ALGORITHM],
            options={"require": ["sub", "exp", "iat", "type"]},
        )
    except jwt.PyJWTError:
        return None

    if payload.get("type") != "session":
        return None
    sub = payload.get("sub")
    if not isinstance(sub, str) or not sub.strip():
        return None
    raw_role = payload.get("role", "user")
    try:
        role = validate_user_role(str(raw_role))
    except ValueError:
        return None
    raw_tv = payload.get("tv", 1)
    if isinstance(raw_tv, bool) or not isinstance(raw_tv, int) or raw_tv < 1:
        return None
    return SessionClaims(user_id=sub.strip(), role=role, token_version=raw_tv)


def create_oauth_state_token(
    config: AuthConfig,
    *,
    nonce: str,
    provider: OAuthProvider,
    mode: OAuthFlowMode,
    code_verifier: str,
    user_id: str | None = None,
    next_path: str = "/",
) -> str:
    now = datetime.now(UTC)
    payload: dict[str, object] = {
        "type": "oauth_state",
        "nonce": nonce,
        "provider": validate_oauth_provider(provider),
        "mode": mode,
        "code_verifier": code_verifier,
        "next": sanitize_next_path(next_path),
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(seconds=OAUTH_STATE_TTL_SECONDS)).timestamp()),
    }
    if user_id is not None:
        payload["uid"] = user_id
    return str(jwt.encode(payload, config.jwt_secret, algorithm=JWT_ALGORITHM))


def decode_oauth_state_token(config: AuthConfig, token: str) -> OAuthStateClaims | None:
    if not token or not config.jwt_secret:
        return None
    try:
        payload = jwt.decode(
            token,
            config.jwt_secret,
            algorithms=[JWT_ALGORITHM],
            options={"require": ["type", "nonce", "provider", "mode", "code_verifier", "exp"]},
        )
    except jwt.PyJWTError:
        return None

    if payload.get("type") != "oauth_state":
        return None
    nonce = payload.get("nonce")
    raw_provider = payload.get("provider")
    mode = payload.get("mode")
    code_verifier = payload.get("code_verifier")
    uid = payload.get("uid")
    next_path = payload.get("next")

    if not isinstance(nonce, str) or not nonce.strip():
        return None
    if not isinstance(code_verifier, str) or not code_verifier.strip():
        return None
    if mode not in {"login", "link"}:
        return None
    if uid is not None and (not isinstance(uid, str) or not uid.strip()):
        return None
    try:
        provider = validate_oauth_provider(str(raw_provider))
    except ValueError:
        return None

    return OAuthStateClaims(
        nonce=nonce,
        provider=provider,
        mode=mode,
        code_verifier=code_verifier,
        user_id=uid.strip() if isinstance(uid, str) else None,
        next_path=sanitize_next_path(next_path if isinstance(next_path, str) else "/"),
    )


def set_session_cookie(response: Response, config: AuthConfig, token: str) -> None:
    response.set_cookie(
        key=config.cookie_name,
        value=token,
        httponly=True,
        secure=config.cookie_secure,
        samesite=config.cookie_samesite,
        path="/",
        max_age=config.jwt_expire_minutes * 60,
    )


def clear_session_cookie(response: Response, config: AuthConfig) -> None:
    response.delete_cookie(
        key=config.cookie_name,
        path="/",
        httponly=True,
        secure=config.cookie_secure,
        samesite=config.cookie_samesite,
    )


def set_oauth_state_cookie(response: Response, config: AuthConfig, token: str) -> None:
    response.set_cookie(
        key=config.state_cookie_name,
        value=token,
        httponly=True,
        secure=config.cookie_secure,
        samesite="lax",
        path="/api/auth",
        max_age=OAUTH_STATE_TTL_SECONDS,
    )


def clear_oauth_state_cookie(response: Response, config: AuthConfig) -> None:
    response.delete_cookie(
        key=config.state_cookie_name,
        path="/api/auth",
        httponly=True,
        secure=config.cookie_secure,
        samesite="lax",
    )


def _extract_origin_from_url(raw_url: str) -> str | None:
    parsed = urlsplit(raw_url.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return None
    return f"{parsed.scheme.lower()}://{parsed.netloc.lower()}"


def _request_origin(request: Request) -> str:
    scheme = request.url.scheme.lower()
    if bool(getattr(request.app.state, "trust_proxy_headers", False)):
        raw_protos = [
            part.strip().lower()
            for part in request.headers.get("x-forwarded-proto", "").split(",")
            if part.strip()
        ]
        if raw_protos:
            raw_hops = getattr(request.app.state, "trusted_proxy_hops", 1)
            trusted_hops = (
                raw_hops
                if isinstance(raw_hops, int) and not isinstance(raw_hops, bool) and raw_hops > 0
                else 1
            )
            forwarded_proto = (
                raw_protos[-trusted_hops] if len(raw_protos) >= trusted_hops else raw_protos[0]
            )
            if forwarded_proto in {"http", "https"}:
                scheme = forwarded_proto
    host = (request.headers.get("host") or request.url.netloc).strip().lower()
    return f"{scheme}://{host}"


def verify_csrf_origin(request: Request, auth_config: AuthConfig) -> None:
    """Enforce Origin/Referer allowlist on unsafe HTTP requests when cookie auth is enabled."""
    if not auth_config.auth_enabled:
        return
    if request.method.upper() not in UNSAFE_HTTP_METHODS:
        return

    raw_origin = request.headers.get("origin")
    candidate_origin: str | None = None
    if raw_origin is not None:
        candidate_origin = _extract_origin_from_url(raw_origin)
    else:
        raw_referer = request.headers.get("referer")
        if raw_referer is not None:
            candidate_origin = _extract_origin_from_url(raw_referer)

    if candidate_origin is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Missing or invalid Origin header for state-changing request.",
        )

    allowed: set[str] = {
        _request_origin(request),
        auth_config.frontend_url.lower(),
    }
    security_config = getattr(request.app.state, "security_config", None)
    if security_config is not None:
        for origin in getattr(security_config, "cors_allowed_origins", ()):
            allowed.add(str(origin).lower())
    if auth_config.public_api_url:
        allowed.add(auth_config.public_api_url.lower())

    if candidate_origin not in allowed:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Request origin is not allowed.",
        )


def build_oauth_callback_uri(
    request: Request,
    config: AuthConfig,
    provider: OAuthProvider,
) -> str:
    if config.public_api_url:
        return f"{config.public_api_url}/api/auth/{provider}/callback"
    base = _request_origin(request)
    return f"{base}/api/auth/{provider}/callback"


def build_frontend_redirect_url(
    config: AuthConfig,
    *,
    next_path: str = "/",
    query_params: dict[str, str] | None = None,
) -> str:
    safe_path = sanitize_next_path(next_path)
    base = f"{config.frontend_url}{safe_path}"
    if not query_params:
        return base
    parsed = urlsplit(base)
    merged_query = [*parse_qsl(parsed.query, keep_blank_values=True), *query_params.items()]
    return urlunsplit(
        (
            parsed.scheme,
            parsed.netloc,
            parsed.path,
            urlencode(merged_query),
            parsed.fragment,
        )
    )
