from abc import ABC, abstractmethod
from collections.abc import Mapping, Sequence
from types import TracebackType
from typing import Any, Final, Literal, Protocol, Self

from src.core.analytics import AnalyticsEntry, AnalyticsSession
from src.core.models import (
    Book,
    BookQuote,
    EditionOverride,
    ReadingGoal,
    ReadingSession,
    Shelf,
    User,
    UserBook,
    UserDataExport,
    Work,
    WorkRanking,
)

DEFAULT_PAGE_LIMIT = 20
MAX_PAGE_LIMIT = 100

UserBookSortField = Literal[
    "title",
    "author",
    "rating",
    "status",
    "read_date",
    "publish_date",
    "rereads",
    "created_at",
]
SortDirection = Literal["asc", "desc"]


class _UnsetType:
    """Sentinel type distinguishing omitted PATCH fields from explicit None."""


UNSET: Final[_UnsetType] = _UnsetType()


class BookProvider(ABC):
    @abstractmethod
    def get_by_isbn(self, isbn: str) -> Book | None:
        pass


class BookRepository(Protocol):
    def close(self) -> None: ...

    def __enter__(self) -> Self: ...

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None: ...

    def get_book_by_id(self, book_id: int) -> Book | None: ...

    def get_book_by_isbn(self, isbn: str) -> Book | None: ...

    def save_book(self, book: Book) -> int: ...

    def search_by_title(self, query: str) -> list[Book]: ...

    def get_work_by_id(self, work_id: int) -> Work | None: ...

    def get_work_for_isbn(self, isbn: str) -> Work | None: ...

    def list_works(self) -> list[Work]: ...

    def query_works(
        self,
        *,
        q: str | None = None,
        user_id: str | None = None,
        limit: int = DEFAULT_PAGE_LIMIT,
        offset: int = 0,
    ) -> tuple[list[Work], int]: ...

    def get_work_editions(
        self,
        work_id: int,
        *,
        user_id: str | None = None,
        tracked_only: bool = False,
    ) -> list[Book]: ...

    def link_edition_to_work(self, isbn: str, target_work_id: int) -> None: ...

    def merge_works(self, source_work_id: int, target_work_id: int) -> Work: ...

    def add_user_book(
        self,
        user_id: str,
        book_id: int,
        status: str = "to_read",
        rating: int | None = None,
        rereads: int = 0,
        notes: str | None = None,
        read_date: str | None = None,
        lent_to: str | None = None,
        lent_date: str | None = None,
    ) -> int: ...

    def save_user_book(
        self,
        user_id: str,
        book_id: int,
        status: str = "to_read",
        rating: int | None = None,
        rereads: int = 0,
        notes: str | None = None,
        read_date: str | None = None,
        lent_to: str | None = None,
        lent_date: str | None = None,
    ) -> int: ...

    def get_user_book_by_id(self, user_id: str, record_id: int) -> UserBook | None: ...

    def get_user_book_by_isbn(self, user_id: str, isbn: str) -> UserBook | None: ...

    def list_user_books(self, user_id: str) -> list[UserBook]: ...

    def update_user_book(
        self,
        user_id: str,
        isbn: str,
        *,
        status: str = "to_read",
        rating: int | None = None,
        rereads: int = 0,
        notes: str | None = None,
        read_date: str | None = None,
        lent_to: str | None = None,
        lent_date: str | None = None,
    ) -> UserBook | None: ...

    def update_user_book_by_id(
        self,
        user_id: str,
        record_id: int,
        *,
        status: str = "to_read",
        rating: int | None = None,
        rereads: int = 0,
        notes: str | None = None,
        read_date: str | None = None,
        lent_to: str | None = None,
        lent_date: str | None = None,
    ) -> UserBook | None: ...

    def patch_user_book(
        self,
        user_id: str,
        isbn: str,
        *,
        status: str | _UnsetType = UNSET,
        rating: int | None | _UnsetType = UNSET,
        rereads: int | _UnsetType = UNSET,
        notes: str | None | _UnsetType = UNSET,
        read_date: str | None | _UnsetType = UNSET,
        lent_to: str | None | _UnsetType = UNSET,
        lent_date: str | None | _UnsetType = UNSET,
    ) -> UserBook | None: ...

    def patch_user_book_by_id(
        self,
        user_id: str,
        record_id: int,
        *,
        status: str | _UnsetType = UNSET,
        rating: int | None | _UnsetType = UNSET,
        rereads: int | _UnsetType = UNSET,
        notes: str | None | _UnsetType = UNSET,
        read_date: str | None | _UnsetType = UNSET,
        lent_to: str | None | _UnsetType = UNSET,
        lent_date: str | None | _UnsetType = UNSET,
    ) -> UserBook | None: ...

    def patch_book_edition_by_record_id(
        self,
        user_id: str,
        record_id: int,
        *,
        book_format: str | None | _UnsetType = UNSET,
        language: str | None | _UnsetType = UNSET,
        page_count: int | None | _UnsetType = UNSET,
        duration_minutes: int | None | _UnsetType = UNSET,
        publisher: str | None | _UnsetType = UNSET,
        publish_date: str | None | _UnsetType = UNSET,
        cover_url: str | None | _UnsetType = UNSET,
        literary_form: str | None | _UnsetType = UNSET,
        genres: list[str] | None | _UnsetType = UNSET,
        isolate_user_override: bool = False,
    ) -> UserBook | None: ...

    def delete_user_book_override_by_record_id(
        self,
        user_id: str,
        record_id: int,
    ) -> UserBook | None: ...

    def get_edition_consensus_inputs(
        self,
        user_id: str,
        record_id: int,
    ) -> tuple[Book, list[EditionOverride]] | None: ...

    def count_user_books(self, user_id: str) -> int: ...

    def delete_user_book(self, user_id: str, isbn: str) -> bool: ...

    def delete_user_book_by_id(self, user_id: str, record_id: int) -> bool: ...

    def query_user_books(
        self,
        user_id: str,
        *,
        q: str | None = None,
        title: str | None = None,
        author: str | None = None,
        genre: str | None = None,
        status: str | None = None,
        min_rating: int | None = None,
        language: str | None = None,
        literary_form: str | None = None,
        book_format: str | None = None,
        shelf: str | None = None,
        lent: bool | None = None,
        sort_by: str = "title",
        sort_dir: str = "asc",
        limit: int = DEFAULT_PAGE_LIMIT,
        offset: int = 0,
    ) -> tuple[list[UserBook], int]: ...

    def list_user_work_rankings(self, user_id: str) -> list[WorkRanking]: ...

    def query_user_work_rankings(
        self,
        user_id: str,
        *,
        limit: int = DEFAULT_PAGE_LIMIT,
        offset: int = 0,
    ) -> tuple[list[WorkRanking], int]: ...

    def list_user_analytics_entries(self, user_id: str) -> list[AnalyticsEntry]: ...

    def list_user_analytics_sessions(self, user_id: str) -> list[AnalyticsSession]: ...

    def add_reading_session(
        self,
        user_id: str,
        record_id: int,
        *,
        session_date: str,
        pages_read: int | None = None,
        current_page: int | None = None,
        duration_minutes: int | None = None,
        current_chapter: str | None = None,
        notes: str | None = None,
    ) -> tuple[ReadingSession, UserBook] | None: ...

    def add_reading_sessions_bulk(
        self,
        user_id: str,
        record_id: int,
        sessions: Sequence[Mapping[str, Any]],
        *,
        promote_to_read: bool = False,
    ) -> int: ...

    def list_reading_sessions(
        self,
        user_id: str,
        record_id: int,
    ) -> tuple[list[ReadingSession], UserBook] | None: ...

    def delete_reading_session(
        self,
        user_id: str,
        record_id: int,
        session_id: int,
    ) -> bool: ...

    def list_reading_goals(self, user_id: str) -> list[ReadingGoal]: ...

    def get_reading_goal(self, user_id: str, year: int) -> ReadingGoal | None: ...

    def upsert_reading_goal(
        self,
        user_id: str,
        year: int,
        *,
        target_books: int | None = None,
        target_pages: int | None = None,
        target_listening_minutes: int | None = None,
    ) -> ReadingGoal | None: ...

    def delete_reading_goal(self, user_id: str, year: int) -> bool: ...

    def list_shelves(self, user_id: str) -> list[Shelf]: ...

    def create_shelf(
        self,
        user_id: str,
        *,
        name: str,
        color: str | None = None,
    ) -> Shelf: ...

    def update_shelf(
        self,
        user_id: str,
        shelf_id: int,
        *,
        name: str | _UnsetType = UNSET,
        color: str | None | _UnsetType = UNSET,
    ) -> Shelf | None: ...

    def delete_shelf(self, user_id: str, shelf_id: int) -> bool: ...

    def set_user_book_shelves(
        self,
        user_id: str,
        record_id: int,
        shelf_ids: Sequence[int],
    ) -> UserBook | None: ...

    def list_book_quotes(
        self,
        user_id: str,
        record_id: int,
    ) -> list[BookQuote] | None: ...

    def add_book_quote(
        self,
        user_id: str,
        record_id: int,
        *,
        quote_text: str,
        page_number: int | None = None,
        chapter: str | None = None,
        note: str | None = None,
    ) -> BookQuote | None: ...

    def add_book_quotes_bulk(
        self,
        user_id: str,
        record_id: int,
        quotes: Sequence[Mapping[str, Any]],
    ) -> int: ...

    def delete_book_quote(
        self,
        user_id: str,
        record_id: int,
        quote_id: int,
    ) -> bool: ...

    def get_user_by_id(self, user_id: str) -> User | None: ...

    def get_user_by_email(self, email: str) -> User | None: ...

    def get_user_by_username(self, username: str) -> User | None: ...

    def get_user_auth_record_by_identifier(
        self, identifier: str
    ) -> tuple[User, str | None] | None: ...

    def get_user_password_hash(self, user_id: str) -> str | None: ...

    def get_user_by_oauth(self, provider: str, provider_user_id: str) -> User | None: ...

    def create_user_with_password(
        self,
        *,
        user_id: str,
        username: str,
        password_hash: str,
        email: str | None = None,
        display_name: str | None = None,
        role: str | None = None,
        tier: str = "self_hosted",
        auto_promote_first_admin: bool = True,
    ) -> User: ...

    def update_user_password(
        self,
        user_id: str,
        password_hash: str,
        *,
        bump_token_version: bool = True,
    ) -> User | None: ...

    def create_user_with_oauth(
        self,
        *,
        user_id: str,
        email: str | None,
        display_name: str | None,
        role: str = "user",
        tier: str = "free",
        provider: str,
        provider_user_id: str,
        provider_email: str | None = None,
    ) -> User: ...

    def sync_oauth_login(
        self,
        *,
        user_id: str,
        provider: str,
        provider_user_id: str,
        email: str | None = None,
        display_name: str | None = None,
        promote_to_admin: bool = False,
        sync_admin_role: bool = False,
        promote_to_pro: bool = False,
    ) -> User: ...

    def link_oauth_account(
        self,
        *,
        user_id: str,
        provider: str,
        provider_user_id: str,
        provider_email: str | None = None,
    ) -> User: ...

    def unlink_oauth_account(
        self,
        *,
        user_id: str,
        provider: str,
    ) -> User | None: ...

    def update_user_role(self, user_id: str, role: str) -> User | None: ...

    def update_user_tier(self, user_id: str, tier: str) -> User | None: ...

    def increment_user_token_version(self, user_id: str) -> User | None: ...

    def update_user_profile(
        self,
        user_id: str,
        *,
        display_name: str | None,
    ) -> User | None: ...

    def export_user_data(self, user_id: str) -> UserDataExport | None: ...

    def delete_user_account(self, user_id: str) -> bool: ...
