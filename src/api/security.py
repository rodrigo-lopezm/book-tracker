from __future__ import annotations

import os
from dataclasses import dataclass
from urllib.parse import urlsplit

from limits import parse_many
from slowapi import Limiter
from slowapi.errors import RateLimitExceeded
from slowapi.wrappers import LimitGroup
from starlette.datastructures import MutableHeaders
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from src.core.errors import ConfigurationError

DEFAULT_CORS_ALLOWED_ORIGINS: tuple[str, ...] = (
    "http://localhost:3000",
    "http://localhost:5173",
)
DEFAULT_RATE_LIMIT_READ = "120/minute"
DEFAULT_RATE_LIMIT_WRITE = "30/minute"
DEFAULT_TRUSTED_PROXY_HOPS = 1
DEFAULT_MAX_BODY_BYTES = 1 * 1024 * 1024  # 1 MiB for standard API endpoints
IMPORT_MAX_BODY_BYTES = 20 * 1024 * 1024  # 20 MiB for CSV/JSON migration endpoints
IMPORT_BODY_PATH_PREFIX = "/api/books/import/"

CORS_ALLOWED_METHODS: tuple[str, ...] = ("GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS")
CORS_ALLOWED_HEADERS: tuple[str, ...] = ("Accept", "Authorization", "Content-Type")

SECURITY_HEADERS: tuple[tuple[str, str], ...] = (
    ("X-Content-Type-Options", "nosniff"),
    ("X-Frame-Options", "DENY"),
    ("Referrer-Policy", "no-referrer"),
)
API_SECURITY_HEADERS: tuple[tuple[str, str], ...] = (
    ("Cache-Control", "no-store"),
    ("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'"),
)


def parse_bool_env(raw: str | None, *, default: bool, name: str) -> bool:
    if raw is None or not raw.strip():
        return default
    normalized = raw.strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    raise ConfigurationError(f"{name} must be a boolean value (true/false), got {raw!r}.")


def parse_positive_int_env(raw: str | None, *, default: int, name: str) -> int:
    if raw is None or not raw.strip():
        return default
    try:
        value = int(raw.strip())
    except ValueError as exc:
        raise ConfigurationError(f"{name} must be a positive integer, got {raw!r}.") from exc
    if value <= 0:
        raise ConfigurationError(f"{name} must be a positive integer, got {raw!r}.")
    return value


def parse_cors_origins(raw: str | None) -> tuple[str, ...]:
    if raw is None:
        return DEFAULT_CORS_ALLOWED_ORIGINS

    origins: list[str] = []
    for item in raw.split(","):
        cleaned = item.strip().rstrip("/")
        if not cleaned:
            continue
        if cleaned == "*" or "*" in cleaned:
            raise ConfigurationError(
                "Wildcard '*' is not allowed in CORS_ALLOWED_ORIGINS when credentials are enabled."
            )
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
                f"Invalid CORS origin {cleaned!r}. Expected an explicit 'http(s)://host[:port]' "
                "origin without credentials, path, query, or wildcard."
            )
        if cleaned not in origins:
            origins.append(cleaned)
    return tuple(origins)


def validate_rate_limit_spec(raw: str | None, *, default: str, name: str) -> str:
    value = default if raw is None or not raw.strip() else raw.strip()
    try:
        parsed = parse_many(value)
    except Exception as exc:
        raise ConfigurationError(f"Invalid {name} rate limit specification {value!r}.") from exc
    if not parsed:
        raise ConfigurationError(f"Invalid {name} rate limit specification {value!r}.")
    return value


@dataclass(frozen=True)
class ApiSecurityConfig:
    cors_allowed_origins: tuple[str, ...] = DEFAULT_CORS_ALLOWED_ORIGINS
    rate_limit_enabled: bool = True
    rate_limit_default: str = DEFAULT_RATE_LIMIT_READ
    rate_limit_write: str = DEFAULT_RATE_LIMIT_WRITE
    trust_proxy_headers: bool = False
    trusted_proxy_hops: int = DEFAULT_TRUSTED_PROXY_HOPS

    def __post_init__(self) -> None:
        validated_origins = (
            parse_cors_origins(",".join(self.cors_allowed_origins))
            if self.cors_allowed_origins
            else ()
        )
        object.__setattr__(self, "cors_allowed_origins", validated_origins)
        object.__setattr__(
            self,
            "rate_limit_default",
            validate_rate_limit_spec(
                self.rate_limit_default,
                default=DEFAULT_RATE_LIMIT_READ,
                name="RATE_LIMIT_DEFAULT",
            ),
        )
        object.__setattr__(
            self,
            "rate_limit_write",
            validate_rate_limit_spec(
                self.rate_limit_write,
                default=DEFAULT_RATE_LIMIT_WRITE,
                name="RATE_LIMIT_WRITE",
            ),
        )
        if (
            isinstance(self.trusted_proxy_hops, bool)
            or not isinstance(self.trusted_proxy_hops, int)
            or self.trusted_proxy_hops <= 0
        ):
            raise ConfigurationError(
                f"TRUSTED_PROXY_HOPS must be a positive integer, got {self.trusted_proxy_hops!r}."
            )

    @classmethod
    def from_env(cls) -> ApiSecurityConfig:
        return cls(
            cors_allowed_origins=parse_cors_origins(os.getenv("CORS_ALLOWED_ORIGINS")),
            rate_limit_enabled=parse_bool_env(
                os.getenv("RATE_LIMIT_ENABLED"),
                default=True,
                name="RATE_LIMIT_ENABLED",
            ),
            rate_limit_default=validate_rate_limit_spec(
                os.getenv("RATE_LIMIT_DEFAULT"),
                default=DEFAULT_RATE_LIMIT_READ,
                name="RATE_LIMIT_DEFAULT",
            ),
            rate_limit_write=validate_rate_limit_spec(
                os.getenv("RATE_LIMIT_WRITE"),
                default=DEFAULT_RATE_LIMIT_WRITE,
                name="RATE_LIMIT_WRITE",
            ),
            trust_proxy_headers=parse_bool_env(
                os.getenv("TRUST_PROXY_HEADERS"),
                default=False,
                name="TRUST_PROXY_HEADERS",
            ),
            trusted_proxy_hops=parse_positive_int_env(
                os.getenv("TRUSTED_PROXY_HOPS"),
                default=DEFAULT_TRUSTED_PROXY_HOPS,
                name="TRUSTED_PROXY_HOPS",
            ),
        )


def get_client_ip(request: Request) -> str:
    """Extract client IP safely.

    Ignores X-Forwarded-For unless TRUST_PROXY_HEADERS=true is explicitly enabled.
    When enabled, selects the rightmost trusted hop (controlled by TRUSTED_PROXY_HOPS)
    so attackers cannot bypass rate limits by prepending spoofed left-side entries.
    """
    trust_proxy = bool(getattr(request.app.state, "trust_proxy_headers", False))
    if trust_proxy:
        forwarded_for = request.headers.get("x-forwarded-for", "")
        hops = [hop.strip() for hop in forwarded_for.split(",") if hop.strip()]
        if hops:
            raw_hops = getattr(request.app.state, "trusted_proxy_hops", DEFAULT_TRUSTED_PROXY_HOPS)
            trusted_hops = (
                raw_hops
                if isinstance(raw_hops, int) and not isinstance(raw_hops, bool) and raw_hops > 0
                else DEFAULT_TRUSTED_PROXY_HOPS
            )
            return hops[-trusted_hops] if len(hops) >= trusted_hops else hops[0]

    if request.client and request.client.host:
        return request.client.host
    return "127.0.0.1"


RATE_LIMIT_EXEMPT_PATHS: frozenset[str] = frozenset({"/health"})
STRICT_GET_PATH_PREFIXES: tuple[str, ...] = (
    "/api/books/lookup/",
    "/api/books/export/csv",
    "/api/auth/github/",
    "/api/auth/google/",
    "/api/auth/me/export",
)


def build_rate_limiter(config: ApiSecurityConfig) -> Limiter:
    limiter = Limiter(
        key_func=get_client_ip,
        headers_enabled=True,
        enabled=config.rate_limit_enabled,
        key_style="url",
    )
    # Explicitly enforce our config flag regardless of any local .env RATELIMIT_* settings.
    limiter.enabled = config.rate_limit_enabled
    limiter._default_limits = [
        LimitGroup(
            config.rate_limit_default,
            get_client_ip,
            scope="api_read",
            per_method=False,
            methods=["GET", "HEAD"],
            error_message=None,
            exempt_when=None,
            cost=1,
            override_defaults=False,
        ),
        LimitGroup(
            config.rate_limit_write,
            get_client_ip,
            scope="api_write",
            per_method=False,
            methods=["POST", "PUT", "PATCH", "DELETE"],
            error_message=None,
            exempt_when=None,
            cost=1,
            override_defaults=False,
        ),
    ]
    return limiter


def build_lookup_rate_limiter(config: ApiSecurityConfig) -> Limiter:
    limiter = Limiter(
        key_func=get_client_ip,
        headers_enabled=True,
        enabled=config.rate_limit_enabled,
        key_style="url",
    )
    limiter.enabled = config.rate_limit_enabled
    limiter._default_limits = [
        LimitGroup(
            config.rate_limit_write,
            get_client_ip,
            scope="api_lookup",
            per_method=False,
            methods=["GET", "HEAD"],
            error_message=None,
            exempt_when=None,
            cost=1,
            override_defaults=False,
        ),
    ]
    return limiter


def rate_limit_exceeded_handler(
    request: Request,
    exc: RateLimitExceeded,
    *,
    limiter: Limiter | None = None,
) -> Response:
    response = JSONResponse(
        {"detail": f"Rate limit exceeded: {exc.detail}"},
        status_code=429,
    )
    active_limiter: Limiter | None = limiter or getattr(request.app.state, "limiter", None)
    view_rate_limit = getattr(request.state, "view_rate_limit", None)
    if active_limiter is not None and view_rate_limit is not None:
        response = active_limiter._inject_headers(response, view_rate_limit)
    return response


class RateLimitMiddleware:
    """ASGI rate-limiting middleware backed by slowapi.Limiter.

    Works cleanly with FastAPI 0.135+ included routers (where slowapi's built-in
    _find_route_handler fails to traverse _IncludedRouter entries) and injects
    X-RateLimit-* headers directly on http.response.start.
    """

    def __init__(
        self,
        app: ASGIApp,
        *,
        exempt_paths: frozenset[str] = RATE_LIMIT_EXEMPT_PATHS,
        strict_get_prefixes: tuple[str, ...] = STRICT_GET_PATH_PREFIXES,
    ) -> None:
        self.app = app
        self._exempt_paths = exempt_paths
        self._strict_get_prefixes = strict_get_prefixes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        app = scope.get("app")
        default_limiter: Limiter | None = getattr(getattr(app, "state", None), "limiter", None)
        if default_limiter is None or not default_limiter.enabled:
            await self.app(scope, receive, send)
            return

        method = str(scope.get("method", "")).upper()
        path = str(scope.get("path", ""))
        if method == "OPTIONS" or path in self._exempt_paths:
            await self.app(scope, receive, send)
            return

        active_limiter = default_limiter
        path_lower = path.lower()
        if method in {"GET", "HEAD"} and any(
            path_lower.startswith(prefix) for prefix in self._strict_get_prefixes
        ):
            lookup_limiter: Limiter | None = getattr(
                getattr(app, "state", None), "lookup_limiter", None
            )
            if lookup_limiter is not None and lookup_limiter.enabled:
                active_limiter = lookup_limiter

        request = Request(scope, receive=receive, send=send)
        try:
            active_limiter._check_request_limit(request, None, True)
        except RateLimitExceeded as exc:
            error_response = rate_limit_exceeded_handler(request, exc, limiter=active_limiter)
            await error_response(scope, receive, send)
            return

        view_rate_limit = getattr(request.state, "view_rate_limit", None)

        async def send_with_rate_limit_headers(message: Message) -> None:
            if message["type"] == "http.response.start" and view_rate_limit is not None:
                headers = MutableHeaders(scope=message)
                active_limiter._inject_asgi_headers(headers, view_rate_limit)
            await send(message)

        await self.app(scope, receive, send_with_rate_limit_headers)


class SecurityHeadersMiddleware:
    """Native ASGI middleware adding baseline hardening headers to all HTTP responses."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        is_api_path = str(scope.get("path", "")).lower().startswith("/api/")

        async def send_with_security_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                for header_name, header_value in SECURITY_HEADERS:
                    headers.setdefault(header_name, header_value)
                if is_api_path:
                    for header_name, header_value in API_SECURITY_HEADERS:
                        headers.setdefault(header_name, header_value)
            await send(message)

        await self.app(scope, receive, send_with_security_headers)


class _BodyTooLargeError(Exception):
    """Internal sentinel raised when an incoming HTTP body exceeds configured limits."""


class MaxBodySizeMiddleware:
    """Native ASGI middleware capping HTTP request body bytes before JSON parsing/buffering."""

    def __init__(
        self,
        app: ASGIApp,
        *,
        default_max_bytes: int = DEFAULT_MAX_BODY_BYTES,
        import_max_bytes: int = IMPORT_MAX_BODY_BYTES,
    ) -> None:
        self.app = app
        self._default_max_bytes = default_max_bytes
        self._import_max_bytes = import_max_bytes

    def _limit_for_path(self, path: str) -> int:
        if path.lower().startswith(IMPORT_BODY_PATH_PREFIX):
            return self._import_max_bytes
        return self._default_max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        method = str(scope.get("method", "")).upper()
        if method in {"GET", "HEAD", "OPTIONS"}:
            await self.app(scope, receive, send)
            return

        path = str(scope.get("path", ""))
        max_bytes = self._limit_for_path(path)

        for header_name, header_value in scope.get("headers") or ():
            if header_name.lower() == b"content-length":
                try:
                    declared_length = int(header_value.decode("ascii").strip())
                except (UnicodeDecodeError, ValueError):
                    declared_length = -1
                if declared_length > max_bytes:
                    response = JSONResponse(
                        {
                            "detail": (
                                f"Request body exceeds maximum allowed size of "
                                f"{max_bytes // (1024 * 1024)} MiB."
                            )
                        },
                        status_code=413,
                    )
                    await response(scope, receive, send)
                    return
                break

        received_bytes = 0
        response_started = False

        async def limited_receive() -> Message:
            nonlocal received_bytes
            message = await receive()
            if message["type"] == "http.request":
                body_chunk = message.get("body", b"")
                received_bytes += len(body_chunk)
                if received_bytes > max_bytes:
                    raise _BodyTooLargeError()
            return message

        async def tracking_send(message: Message) -> None:
            nonlocal response_started
            if message["type"] == "http.response.start":
                response_started = True
            await send(message)

        try:
            await self.app(scope, limited_receive, tracking_send)
        except _BodyTooLargeError:
            if not response_started:
                response = JSONResponse(
                    {
                        "detail": (
                            f"Request body exceeds maximum allowed size of "
                            f"{max_bytes // (1024 * 1024)} MiB."
                        )
                    },
                    status_code=413,
                )
                await response(scope, receive, send)
