from __future__ import annotations

from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from slowapi.errors import RateLimitExceeded

from src.api.auth import AuthConfig
from src.api.cloud import CloudConfig
from src.api.routes import (
    analytics_router,
    auth_router,
    books_router,
    goals_router,
    shelves_router,
    system_router,
    works_router,
)
from src.api.schemas import HealthResponse
from src.api.security import (
    CORS_ALLOWED_HEADERS,
    CORS_ALLOWED_METHODS,
    ApiSecurityConfig,
    MaxBodySizeMiddleware,
    RateLimitMiddleware,
    SecurityHeadersMiddleware,
    build_lookup_rate_limiter,
    build_rate_limiter,
    rate_limit_exceeded_handler,
)
from src.api.updates import APP_VERSION, UpdateConfig, UpdateService
from src.core.errors import ConfigurationError
from src.infrastructure.oauth import OAuthClient


def create_app(
    security_config: ApiSecurityConfig | None = None,
    *,
    auth_config: AuthConfig | None = None,
    oauth_client: OAuthClient | None = None,
    cloud_config: CloudConfig | None = None,
    update_config: UpdateConfig | None = None,
    update_service: UpdateService | None = None,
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
    resolved_update_config = update_config if update_config is not None else UpdateConfig.from_env()
    resolved_update_service = (
        update_service if update_service is not None else UpdateService(resolved_update_config)
    )
    limiter = build_rate_limiter(config)
    lookup_limiter = build_lookup_rate_limiter(config)

    application = FastAPI(
        title="Book Tracker API",
        version=APP_VERSION,
    )
    application.state.security_config = config
    application.state.auth_config = resolved_auth
    application.state.cloud_config = resolved_cloud
    application.state.oauth_client = resolved_oauth
    application.state.update_config = resolved_update_config
    application.state.update_service = resolved_update_service
    application.state.trust_proxy_headers = config.trust_proxy_headers
    application.state.trusted_proxy_hops = config.trusted_proxy_hops
    application.state.limiter = limiter
    application.state.lookup_limiter = lookup_limiter
    application.add_exception_handler(RateLimitExceeded, rate_limit_exceeded_handler)  # type: ignore[arg-type]

    # Middleware order (added inner -> outer):
    # 1. MaxBodySizeMiddleware (innermost: caps payload bytes before JSON buffering/auth)
    # 2. RateLimitMiddleware (enforces read/write rate limits via slowapi)
    # 3. SecurityHeadersMiddleware (adds hardening headers to normal, 413 & 429 responses)
    # 4. CORSMiddleware (outermost: handles preflight & attaches CORS headers to all responses)
    application.add_middleware(MaxBodySizeMiddleware)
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
    application.include_router(goals_router)
    application.include_router(shelves_router)
    application.include_router(system_router)
    return application


load_dotenv()
app = create_app()
