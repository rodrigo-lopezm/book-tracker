from src.api.routes.analytics import router as analytics_router
from src.api.routes.auth import router as auth_router
from src.api.routes.books import router as books_router
from src.api.routes.goals import router as goals_router
from src.api.routes.shelves import router as shelves_router
from src.api.routes.system import router as system_router
from src.api.routes.works import router as works_router

__all__ = [
    "analytics_router",
    "auth_router",
    "books_router",
    "goals_router",
    "shelves_router",
    "system_router",
    "works_router",
]
