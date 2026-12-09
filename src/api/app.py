from __future__ import annotations

from fastapi import FastAPI

from src.api.routes import books_router, works_router
from src.api.schemas import HealthResponse


def create_app() -> FastAPI:
    application = FastAPI(
        title="Book Tracker API",
        version="0.1.0",
    )

    @application.get("/health", response_model=HealthResponse, tags=["health"])
    def healthcheck() -> HealthResponse:
        return HealthResponse(status="ok")

    application.include_router(books_router)
    application.include_router(works_router)
    return application


app = create_app()
