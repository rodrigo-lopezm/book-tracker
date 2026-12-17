from __future__ import annotations

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from slowapi.errors import RateLimitExceeded

from src.api.auth import AuthConfig
from src.api.cloud import CloudConfig
from src.api.routes import analytics_router, auth_router, books_router, works_router
from src.api.schemas import HealthResponse
from src.api.security import (
    CORS_ALLOWED_HEADERS,
    CORS_ALLOWED_METHODS,
    ApiSecurityConfig,
    RateLimitMiddleware,
    SecurityHeadersMiddleware,
    build_lookup_rate_limiter,
    build_rate_limiter,
    rate_limit_exceeded_handler,
)
from src.core.errors import ConfigurationError
from src.infrastructure.oauth import OAuthClient


def create_app(
    security_config: ApiSecurityConfig | None = None,
    *,
    auth_config: AuthConfig | None = None,
    oauth_client: OAuthClient | None = None,
    cloud_config: CloudConfig | None = None,
) -> FastAPI:
    config = security_config if security_config is not None else ApiSecurityConfig.from_env()
    resolved_auth = auth_config if auth_config is not None else AuthConfig.from_env()
    resolved_cloud = cloud_config if cloud_config is not None else CloudConfig.from_env()
    if resolved_cloud.official_cloud_mode and not resolved_auth.auth_enabled:
        raise ConfigurationError("OFFICIAL_CLOUD_MODE=true requires AUTH_ENABLED=true.")
    resolved_oauth = (
        oauth_client
        if oauth_client is not None
        else OAuthClient(github=resolved_auth.github, google=resolved_auth.google)
    )
    limiter = build_rate_limiter(config)
    lookup_limiter = build_lookup_rate_limiter(config)

    application = FastAPI(
        title="Book Tracker API",
        version="1.0.0",
    )
    application.state.security_config = config
    application.state.auth_config = resolved_auth
    application.state.cloud_config = resolved_cloud
    application.state.oauth_client = resolved_oauth
    application.state.trust_proxy_headers = config.trust_proxy_headers
    application.state.trusted_proxy_hops = config.trusted_proxy_hops
    application.state.limiter = limiter
    application.state.lookup_limiter = lookup_limiter
    application.add_exception_handler(RateLimitExceeded, rate_limit_exceeded_handler)  # type: ignore[arg-type]

    # Middleware order (added inner -> outer):
    # 1. RateLimitMiddleware (innermost: enforces read/write rate limits via slowapi)
    # 2. SecurityHeadersMiddleware (middle: adds hardening headers to normal & 429 responses)
    # 3. CORSMiddleware (outermost: handles preflight & attaches CORS headers to all responses)
    application.add_middleware(RateLimitMiddleware)
    application.add_middleware(SecurityHeadersMiddleware)
    application.add_middleware(
        CORSMiddleware,
        allow_origins=list(config.cors_allowed_origins),
        allow_credentials=True,
        allow_methods=list(CORS_ALLOWED_METHODS),
        allow_headers=list(CORS_ALLOWED_HEADERS),
    )

    @application.get("/health", response_model=HealthResponse, tags=["health"])
    def healthcheck() -> HealthResponse:
        return HealthResponse(status="ok")

    application.include_router(auth_router)
    application.include_router(books_router)
    application.include_router(works_router)
    application.include_router(analytics_router)
    return application


load_dotenv()
app = create_app()
