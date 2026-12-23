from __future__ import annotations

import calendar
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Literal

from src.core.models import (
    BookFormat,
    LiteraryForm,
    ReadingGoal,
    ReadingProgress,
    ReadingStatus,
    compute_reading_progress,
)
from src.core.validators import validate_goal_year

ANALYTICS_STATUS_ORDER: tuple[ReadingStatus, ...] = (
    "completed",
    "reading",
    "to_read",
    "abandoned",
)
DEFAULT_TOP_N = 10
MAX_TOP_N = 25
MIN_ANALYTICS_YEAR = 1000
MAX_ANALYTICS_YEAR = 9999
ROLLING_WEEK_WINDOW = 12


@dataclass(frozen=True)
class AnalyticsEntry:
    """Lean per-user tracked edition + canonical work metadata for analytics."""

    record_id: int
    status: ReadingStatus
    rating: int | None = None
    rereads: int = 0
    read_date: str | None = None
    work_id: int | None = None
    work_title: str = ""
    work_authors: list[str] = field(default_factory=list)
    work_genres: list[str] = field(default_factory=list)
    work_literary_form: LiteraryForm | None = None
    book_format: BookFormat | None = None
    page_count: int | None = None
    duration_minutes: int | None = None
    language: str | None = None


@dataclass(frozen=True)
class AnalyticsSession:
    """Lean per-user reading session row for analytics aggregations."""

    session_id: int
    user_book_id: int
    session_date: str  # YYYY-MM-DD
    pages_read: int | None = None
    current_page: int | None = None
    duration_minutes: int | None = None
    current_chapter: str | None = None


@dataclass(frozen=True)
class AnalyticsKpis:
    total_tracked_editions: int
    distinct_works: int
    completed_editions: int
    completed_works: int
    currently_reading: int
    to_read: int
    abandoned: int
    total_rereads: int
    total_reads_including_rereads: int
    rated_count: int
    average_rating: float | None
    total_pages_read: int
    total_audio_minutes: int


@dataclass(frozen=True)
class StatusCount:
    status: ReadingStatus
    count: int


@dataclass(frozen=True)
class RatingBucket:
    rating: int
    count: int


@dataclass(frozen=True)
class RankedEntityStat:
    name: str
    work_count: int
    completed_work_count: int
    average_rating: float | None


@dataclass(frozen=True)
class AnalyticsOverview:
    available_years: list[int]
    selected_year: int | None
    kpis: AnalyticsKpis
    status_breakdown: list[StatusCount]
    rating_distribution: list[RatingBucket]
    unrated_count: int
    top_genres: list[RankedEntityStat]
    top_authors: list[RankedEntityStat]


@dataclass(frozen=True)
class MonthlyPacePoint:
    month: str  # YYYY-MM
    completed_editions: int
    pages_read: int
    audio_minutes: int


@dataclass(frozen=True)
class YearlyPacePoint:
    year: int
    completed_editions: int
    completed_works: int
    pages_read: int
    audio_minutes: int
    average_rating: float | None


@dataclass(frozen=True)
class FormatStat:
    format: str
    edition_count: int
    completed_count: int
    average_rating: float | None
    pages_read: int
    audio_minutes: int


@dataclass(frozen=True)
class LiteraryFormStat:
    literary_form: str
    work_count: int
    completed_work_count: int
    average_rating: float | None


@dataclass(frozen=True)
class LanguageStat:
    language: str
    edition_count: int
    completed_count: int


@dataclass(frozen=True)
class RereadHighlight:
    work_id: int | None
    title: str
    authors: list[str]
    total_rereads: int
    best_rating: int | None


@dataclass(frozen=True)
class GenreRatingInsight:
    genre: str
    work_count: int
    rated_work_count: int
    average_rating: float


@dataclass(frozen=True)
class SessionPacePoint:
    period: str  # ISO week YYYY-Www or month YYYY-MM
    period_start: str  # YYYY-MM-DD (Monday of ISO week or 1st of month)
    sessions_count: int
    pages_read: int
    duration_minutes: int
    audio_minutes: int


@dataclass(frozen=True)
class ReadingStreakStats:
    current_streak_days: int
    read_today: bool
    longest_streak_days: int
    active_reading_days: int
    total_sessions: int
    total_pages_logged: int
    total_minutes_logged: int
    average_pages_per_active_day: float | None
    last_session_date: str | None


def _empty_streak_stats() -> ReadingStreakStats:
    return ReadingStreakStats(
        current_streak_days=0,
        read_today=False,
        longest_streak_days=0,
        active_reading_days=0,
        total_sessions=0,
        total_pages_logged=0,
        total_minutes_logged=0,
        average_pages_per_active_day=None,
        last_session_date=None,
    )


@dataclass(frozen=True)
class ActiveBookProgress:
    record_id: int
    title: str
    authors: list[str]
    book_format: BookFormat | None
    page_count: int | None
    duration_minutes: int | None
    progress: ReadingProgress | None


@dataclass(frozen=True)
class AnalyticsAdvanced:
    available_years: list[int]
    selected_year: int | None
    monthly_pace: list[MonthlyPacePoint]
    undated_completed_count: int
    year_only_completed_count: int
    yearly_pace: list[YearlyPacePoint]
    format_breakdown: list[FormatStat]
    literary_form_breakdown: list[LiteraryFormStat]
    language_breakdown: list[LanguageStat]
    reread_highlights: list[RereadHighlight]
    genre_rating_insights: list[GenreRatingInsight]
    session_activity: ReadingStreakStats = field(default_factory=_empty_streak_stats)
    weekly_session_pace: list[SessionPacePoint] = field(default_factory=list)
    monthly_session_pace: list[SessionPacePoint] = field(default_factory=list)
    active_books: list[ActiveBookProgress] = field(default_factory=list)


@dataclass
class _WorkGroup:
    work_id: int | None
    title: str
    authors: list[str]
    genres: list[str]
    literary_form: LiteraryForm | None
    completed: bool
    ratings: list[int]
    total_rereads: int

    @property
    def average_rating(self) -> float | None:
        if not self.ratings:
            return None
        return sum(self.ratings) / len(self.ratings)

    @property
    def best_rating(self) -> int | None:
        return max(self.ratings) if self.ratings else None


def validate_analytics_year(year: int | None) -> int | None:
    if year is None:
        return None
    if (
        isinstance(year, bool)
        or not isinstance(year, int)
        or not (MIN_ANALYTICS_YEAR <= year <= MAX_ANALYTICS_YEAR)
    ):
        raise ValueError(
            f"year must be an integer between {MIN_ANALYTICS_YEAR} and {MAX_ANALYTICS_YEAR}."
        )
    return year


def validate_top_n(top_n: int) -> int:
    if isinstance(top_n, bool) or not isinstance(top_n, int) or not (1 <= top_n <= MAX_TOP_N):
        raise ValueError(f"top_n must be an integer between 1 and {MAX_TOP_N}.")
    return top_n


def parse_read_date_parts(read_date: str | None) -> tuple[int | None, int | None]:
    """Extract (year, month) from YYYY, YYYY-MM, or YYYY-MM-DD read_date strings."""
    if not read_date:
        return None, None
    cleaned = read_date.strip()
    if len(cleaned) < 4 or not cleaned[:4].isascii() or not cleaned[:4].isdigit():
        return None, None
    year = int(cleaned[:4])
    if not (MIN_ANALYTICS_YEAR <= year <= MAX_ANALYTICS_YEAR):
        return None, None
    if (
        len(cleaned) >= 7
        and cleaned[4] == "-"
        and cleaned[5:7].isascii()
        and cleaned[5:7].isdigit()
    ):
        month = int(cleaned[5:7])
        if 1 <= month <= 12:
            return year, month
    return year, None


def _round_avg(values: Sequence[float | int]) -> float | None:
    if not values:
        return None
    return round(sum(values) / len(values), 2)


def _work_group_key(entry: AnalyticsEntry) -> tuple[str, int]:
    if entry.work_id is not None:
        return ("work", entry.work_id)
    return ("record", entry.record_id)


def _group_by_work(entries: Sequence[AnalyticsEntry]) -> list[_WorkGroup]:
    groups: dict[tuple[str, int], _WorkGroup] = {}
    for entry in entries:
        key = _work_group_key(entry)
        group = groups.get(key)
        if group is None:
            group = _WorkGroup(
                work_id=entry.work_id,
                title=entry.work_title,
                authors=[a for a in entry.work_authors if a],
                genres=[g for g in entry.work_genres if g],
                literary_form=entry.work_literary_form,
                completed=entry.status == "completed",
                ratings=[entry.rating] if entry.rating is not None else [],
                total_rereads=entry.rereads,
            )
            groups[key] = group
        else:
            if not group.title and entry.work_title:
                group.title = entry.work_title
            if entry.work_authors:
                existing_authors = {a.casefold() for a in group.authors}
                for author in entry.work_authors:
                    if author and author.casefold() not in existing_authors:
                        group.authors.append(author)
                        existing_authors.add(author.casefold())
            if entry.work_genres:
                existing_genres = {g.casefold() for g in group.genres}
                for genre in entry.work_genres:
                    if genre and genre.casefold() not in existing_genres:
                        group.genres.append(genre)
                        existing_genres.add(genre.casefold())
            if group.literary_form is None and entry.work_literary_form is not None:
                group.literary_form = entry.work_literary_form
            if entry.status == "completed":
                group.completed = True
            if entry.rating is not None:
                group.ratings.append(entry.rating)
            group.total_rereads += entry.rereads
    return list(groups.values())


def _parse_iso_date(raw_date: str | None) -> date | None:
    if not raw_date:
        return None
    cleaned = raw_date.strip()
    if len(cleaned) != 10:
        return None
    try:
        parsed = date.fromisoformat(cleaned)
    except ValueError:
        return None
    if not (MIN_ANALYTICS_YEAR <= parsed.year <= MAX_ANALYTICS_YEAR):
        return None
    return parsed


def _is_audio_entry(entry: AnalyticsEntry) -> bool:
    return entry.book_format == "audiobook" or (
        entry.book_format is None and entry.duration_minutes is not None
    )


def _session_belongs_to_completed_read(session_date: date, read_date: str | None) -> bool:
    """Return True if a session occurred on/before the completion read_date (not a later reread)."""
    if not read_date:
        return True
    full_read = _parse_iso_date(read_date)
    if full_read is not None:
        return session_date <= full_read
    read_year, read_month = parse_read_date_parts(read_date)
    if read_year is None:
        return True
    if read_month is not None:
        return (session_date.year, session_date.month) <= (read_year, read_month)
    return session_date.year <= read_year


def _prepare_valid_sessions(
    entries_by_id: dict[int, AnalyticsEntry],
    sessions: Sequence[AnalyticsSession],
) -> tuple[list[tuple[AnalyticsSession, date, AnalyticsEntry]], set[int], set[int]]:
    """Pair valid sessions with parsed dates & parent entries, plus hybrid fallback sets."""
    parsed_sessions: list[tuple[AnalyticsSession, date, AnalyticsEntry]] = []
    books_with_page_sessions: set[int] = set()
    books_with_audio_sessions: set[int] = set()

    for session in sessions:
        entry = entries_by_id.get(session.user_book_id)
        if entry is None:
            continue
        parsed_date = _parse_iso_date(session.session_date)
        if parsed_date is None:
            continue
        parsed_sessions.append((session, parsed_date, entry))
        if (
            session.pages_read is not None
            and session.pages_read > 0
            and _session_belongs_to_completed_read(parsed_date, entry.read_date)
        ):
            books_with_page_sessions.add(session.user_book_id)
        if (
            session.duration_minutes is not None
            and session.duration_minutes > 0
            and _is_audio_entry(entry)
            and _session_belongs_to_completed_read(parsed_date, entry.read_date)
        ):
            books_with_audio_sessions.add(session.user_book_id)

    return parsed_sessions, books_with_page_sessions, books_with_audio_sessions


def _extract_available_years(
    entries: Sequence[AnalyticsEntry],
    parsed_sessions: Sequence[tuple[AnalyticsSession, date, AnalyticsEntry]] = (),
) -> list[int]:
    years: set[int] = set()
    for entry in entries:
        parsed_year, _ = parse_read_date_parts(entry.read_date)
        if parsed_year is not None:
            years.add(parsed_year)
    for _, session_date, _ in parsed_sessions:
        years.add(session_date.year)
    return sorted(years, reverse=True)


def _filter_entries_by_year(
    entries: Sequence[AnalyticsEntry],
    year: int | None,
) -> list[AnalyticsEntry]:
    if year is None:
        return list(entries)
    return [entry for entry in entries if parse_read_date_parts(entry.read_date)[0] == year]


def _build_ranked_entities(
    work_groups: Sequence[_WorkGroup],
    *,
    extractor: str,
    top_n: int,
) -> list[RankedEntityStat]:
    work_counts: dict[str, int] = defaultdict(int)
    completed_counts: dict[str, int] = defaultdict(int)
    ratings_by_entity: dict[str, list[float]] = defaultdict(list)

    for group in work_groups:
        raw_values = group.genres if extractor == "genres" else group.authors
        # Deduplicate names within a single work defensively
        seen_in_work: set[str] = set()
        for raw in raw_values:
            name = raw.strip()
            if not name or name in seen_in_work:
                continue
            seen_in_work.add(name)
            work_counts[name] += 1
            if group.completed:
                completed_counts[name] += 1
            if group.average_rating is not None:
                ratings_by_entity[name].append(group.average_rating)

    stats = [
        RankedEntityStat(
            name=name,
            work_count=count,
            completed_work_count=completed_counts[name],
            average_rating=_round_avg(ratings_by_entity[name]),
        )
        for name, count in work_counts.items()
    ]
    stats.sort(key=lambda item: (-item.work_count, -item.completed_work_count, item.name.lower()))
    return stats[:top_n]


def _longest_consecutive_days(sorted_dates: Sequence[date]) -> int:
    if not sorted_dates:
        return 0
    longest = 1
    current = 1
    for idx in range(1, len(sorted_dates)):
        if (sorted_dates[idx] - sorted_dates[idx - 1]).days == 1:
            current += 1
            if current > longest:
                longest = current
        else:
            current = 1
    return longest


def _build_session_activity(
    all_sessions: Sequence[tuple[AnalyticsSession, date, AnalyticsEntry]],
    scoped_sessions: Sequence[tuple[AnalyticsSession, date, AnalyticsEntry]],
    *,
    ref_today: date,
) -> ReadingStreakStats:
    all_dates = {d for _, d, _ in all_sessions}
    read_today = ref_today in all_dates
    yesterday = ref_today - timedelta(days=1)

    current_streak = 0
    if read_today:
        cursor = ref_today
        while cursor in all_dates:
            current_streak += 1
            cursor -= timedelta(days=1)
    elif yesterday in all_dates:
        cursor = yesterday
        while cursor in all_dates:
            current_streak += 1
            cursor -= timedelta(days=1)

    scoped_dates = sorted({d for _, d, _ in scoped_sessions})
    active_days = len(scoped_dates)
    longest_streak = _longest_consecutive_days(scoped_dates)
    if current_streak > longest_streak and any(d in scoped_dates for d in (ref_today, yesterday)):
        longest_streak = current_streak
    total_pages = sum(
        session.pages_read
        for session, _, _ in scoped_sessions
        if session.pages_read is not None and session.pages_read > 0
    )
    total_minutes = sum(
        session.duration_minutes
        for session, _, _ in scoped_sessions
        if session.duration_minutes is not None and session.duration_minutes > 0
    )
    avg_pages_per_active_day = (
        round(total_pages / active_days, 1) if active_days > 0 and total_pages > 0 else None
    )

    return ReadingStreakStats(
        current_streak_days=current_streak,
        read_today=read_today,
        longest_streak_days=longest_streak,
        active_reading_days=active_days,
        total_sessions=len(scoped_sessions),
        total_pages_logged=total_pages,
        total_minutes_logged=total_minutes,
        average_pages_per_active_day=avg_pages_per_active_day,
        last_session_date=scoped_dates[-1].isoformat() if scoped_dates else None,
    )


def _build_weekly_session_pace(
    scoped_sessions: Sequence[tuple[AnalyticsSession, date, AnalyticsEntry]],
    *,
    selected_year: int | None,
    ref_today: date,
) -> list[SessionPacePoint]:
    if not scoped_sessions:
        return []

    # Keyed by Monday date of the ISO week so sorting & rolling windows are exact
    week_buckets: dict[date, list[int]] = defaultdict(lambda: [0, 0, 0, 0])
    for session, session_date, entry in scoped_sessions:
        iso_year, iso_week, _ = session_date.isocalendar()
        week_start = date.fromisocalendar(iso_year, iso_week, 1)
        bucket = week_buckets[week_start]
        bucket[0] += 1
        if session.pages_read is not None and session.pages_read > 0:
            bucket[1] += session.pages_read
        if session.duration_minutes is not None and session.duration_minutes > 0:
            bucket[2] += session.duration_minutes
            if _is_audio_entry(entry):
                bucket[3] += session.duration_minutes

    if selected_year is None:
        # Rolling 12-week window anchored to today's ISO week if recent activity exists,
        # otherwise anchored to the latest non-future session's ISO week so future typos never
        # hide current reading activity while historical libraries stay visible.
        today_iso = ref_today.isocalendar()
        today_monday = date.fromisocalendar(today_iso.year, today_iso.week, 1)
        non_future_mondays = [m for m in week_buckets if m <= today_monday]
        latest_monday = max(non_future_mondays) if non_future_mondays else today_monday
        earliest_window_start = today_monday - timedelta(weeks=ROLLING_WEEK_WINDOW - 1)
        anchor_monday = today_monday if latest_monday >= earliest_window_start else latest_monday
        window_mondays = [
            anchor_monday - timedelta(weeks=offset)
            for offset in range(ROLLING_WEEK_WINDOW - 1, -1, -1)
        ]
        result: list[SessionPacePoint] = []
        for monday in window_mondays:
            iso = monday.isocalendar()
            vals = week_buckets.get(monday, [0, 0, 0, 0])
            result.append(
                SessionPacePoint(
                    period=f"{iso.year:04d}-W{iso.week:02d}",
                    period_start=monday.isoformat(),
                    sessions_count=vals[0],
                    pages_read=vals[1],
                    duration_minutes=vals[2],
                    audio_minutes=vals[3],
                )
            )
        return result

    # Year-filtered view: chronological active ISO weeks within the selected year
    result = []
    for monday in sorted(week_buckets):
        iso = monday.isocalendar()
        vals = week_buckets[monday]
        result.append(
            SessionPacePoint(
                period=f"{iso.year:04d}-W{iso.week:02d}",
                period_start=monday.isoformat(),
                sessions_count=vals[0],
                pages_read=vals[1],
                duration_minutes=vals[2],
                audio_minutes=vals[3],
            )
        )
    return result


def _build_monthly_session_pace(
    scoped_sessions: Sequence[tuple[AnalyticsSession, date, AnalyticsEntry]],
    *,
    selected_year: int | None,
) -> list[SessionPacePoint]:
    if not scoped_sessions:
        return []

    month_buckets: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0, 0])
    for session, session_date, entry in scoped_sessions:
        key = f"{session_date.year:04d}-{session_date.month:02d}"
        bucket = month_buckets[key]
        bucket[0] += 1
        if session.pages_read is not None and session.pages_read > 0:
            bucket[1] += session.pages_read
        if session.duration_minutes is not None and session.duration_minutes > 0:
            bucket[2] += session.duration_minutes
            if _is_audio_entry(entry):
                bucket[3] += session.duration_minutes

    if selected_year is not None:
        return [
            SessionPacePoint(
                period=f"{selected_year:04d}-{month_num:02d}",
                period_start=f"{selected_year:04d}-{month_num:02d}-01",
                sessions_count=month_buckets[f"{selected_year:04d}-{month_num:02d}"][0],
                pages_read=month_buckets[f"{selected_year:04d}-{month_num:02d}"][1],
                duration_minutes=month_buckets[f"{selected_year:04d}-{month_num:02d}"][2],
                audio_minutes=month_buckets[f"{selected_year:04d}-{month_num:02d}"][3],
            )
            for month_num in range(1, 13)
        ]

    return [
        SessionPacePoint(
            period=month_key,
            period_start=f"{month_key}-01",
            sessions_count=vals[0],
            pages_read=vals[1],
            duration_minutes=vals[2],
            audio_minutes=vals[3],
        )
        for month_key, vals in sorted(month_buckets.items())
    ]


def _build_active_books(
    entries: Sequence[AnalyticsEntry],
    all_sessions: Sequence[tuple[AnalyticsSession, date, AnalyticsEntry]],
) -> list[ActiveBookProgress]:
    sessions_by_book: dict[int, list[tuple[AnalyticsSession, date]]] = defaultdict(list)
    for session, session_date, entry in all_sessions:
        if entry.status == "reading":
            sessions_by_book[session.user_book_id].append((session, session_date))

    active_books: list[ActiveBookProgress] = []
    for entry in entries:
        if entry.status != "reading":
            continue
        book_sessions = sessions_by_book.get(entry.record_id, [])
        if book_sessions:
            book_sessions.sort(key=lambda item: (item[1], item[0].session_id), reverse=True)
            total_pages = sum(
                s.pages_read
                for s, _ in book_sessions
                if s.pages_read is not None and s.pages_read > 0
            )
            total_minutes = sum(
                s.duration_minutes
                for s, _ in book_sessions
                if s.duration_minutes is not None and s.duration_minutes > 0
            )
            latest_page = next(
                (s.current_page for s, _ in book_sessions if s.current_page is not None),
                None,
            )
            latest_chapter = next(
                (s.current_chapter for s, _ in book_sessions if s.current_chapter),
                None,
            )
            last_session_date = book_sessions[0][1].isoformat()
            progress = compute_reading_progress(
                session_count=len(book_sessions),
                total_pages_logged=total_pages,
                total_minutes_logged=total_minutes,
                latest_page=latest_page,
                latest_chapter=latest_chapter,
                last_session_date=last_session_date,
                book_format=entry.book_format,
                page_count=entry.page_count,
                duration_minutes=entry.duration_minutes,
            )
        else:
            progress = None

        active_books.append(
            ActiveBookProgress(
                record_id=entry.record_id,
                title=entry.work_title,
                authors=[a for a in entry.work_authors if a],
                book_format=entry.book_format,
                page_count=entry.page_count,
                duration_minutes=entry.duration_minutes,
                progress=progress,
            )
        )

    # Sort most recently active first, then by title alphabetically
    active_books.sort(key=lambda item: item.title.lower())
    active_books.sort(
        key=lambda item: (
            item.progress.last_session_date
            if item.progress is not None and item.progress.last_session_date is not None
            else ""
        ),
        reverse=True,
    )
    return active_books


def build_analytics_overview(
    entries: Sequence[AnalyticsEntry],
    sessions: Sequence[AnalyticsSession] = (),
    *,
    year: int | None = None,
    top_n: int = DEFAULT_TOP_N,
) -> AnalyticsOverview:
    valid_year = validate_analytics_year(year)
    valid_top_n = validate_top_n(top_n)

    entries_by_id = {entry.record_id: entry for entry in entries}
    parsed_sessions, books_with_page_sessions, books_with_audio_sessions = _prepare_valid_sessions(
        entries_by_id, sessions
    )
    scoped_sessions = [
        item for item in parsed_sessions if valid_year is None or item[1].year == valid_year
    ]

    available_years = _extract_available_years(entries, parsed_sessions)
    scoped = _filter_entries_by_year(entries, valid_year)
    work_groups = _group_by_work(scoped)

    status_counts: dict[ReadingStatus, int] = {s: 0 for s in ANALYTICS_STATUS_ORDER}
    rating_counts: dict[int, int] = {bucket: 0 for bucket in range(11)}
    ratings: list[int] = []
    unrated_count = 0
    total_rereads = 0
    total_pages_read = 0
    total_audio_minutes = 0

    for entry in scoped:
        status_counts[entry.status] += 1
        total_rereads += entry.rereads
        if entry.rating is None:
            unrated_count += 1
        else:
            ratings.append(entry.rating)
            if 0 <= entry.rating <= 10:
                rating_counts[entry.rating] += 1
        if entry.status == "completed":
            if (
                entry.record_id not in books_with_page_sessions
                and entry.book_format != "audiobook"
                and entry.page_count is not None
                and entry.page_count > 0
            ):
                total_pages_read += entry.page_count
            if (
                entry.record_id not in books_with_audio_sessions
                and _is_audio_entry(entry)
                and entry.duration_minutes is not None
                and entry.duration_minutes > 0
            ):
                total_audio_minutes += entry.duration_minutes

    # Add session-attributed pages and audio minutes (no double-counting)
    for session, _, entry in scoped_sessions:
        if session.pages_read is not None and session.pages_read > 0:
            total_pages_read += session.pages_read
        if (
            session.duration_minutes is not None
            and session.duration_minutes > 0
            and _is_audio_entry(entry)
        ):
            total_audio_minutes += session.duration_minutes

    completed_editions = status_counts["completed"]
    completed_works = sum(1 for group in work_groups if group.completed)

    kpis = AnalyticsKpis(
        total_tracked_editions=len(scoped),
        distinct_works=len(work_groups),
        completed_editions=completed_editions,
        completed_works=completed_works,
        currently_reading=status_counts["reading"],
        to_read=status_counts["to_read"],
        abandoned=status_counts["abandoned"],
        total_rereads=total_rereads,
        total_reads_including_rereads=completed_editions + total_rereads,
        rated_count=len(ratings),
        average_rating=_round_avg(ratings),
        total_pages_read=total_pages_read,
        total_audio_minutes=total_audio_minutes,
    )

    return AnalyticsOverview(
        available_years=available_years,
        selected_year=valid_year,
        kpis=kpis,
        status_breakdown=[
            StatusCount(status=status_name, count=status_counts[status_name])
            for status_name in ANALYTICS_STATUS_ORDER
        ],
        rating_distribution=[
            RatingBucket(rating=bucket, count=rating_counts[bucket]) for bucket in range(11)
        ],
        unrated_count=unrated_count,
        top_genres=_build_ranked_entities(work_groups, extractor="genres", top_n=valid_top_n),
        top_authors=_build_ranked_entities(work_groups, extractor="authors", top_n=valid_top_n),
    )


def build_analytics_advanced(
    entries: Sequence[AnalyticsEntry],
    sessions: Sequence[AnalyticsSession] = (),
    *,
    year: int | None = None,
    top_n: int = DEFAULT_TOP_N,
    today: date | None = None,
) -> AnalyticsAdvanced:
    valid_year = validate_analytics_year(year)
    valid_top_n = validate_top_n(top_n)
    ref_today = today or datetime.now(UTC).date()

    entries_by_id = {entry.record_id: entry for entry in entries}
    parsed_sessions, books_with_page_sessions, books_with_audio_sessions = _prepare_valid_sessions(
        entries_by_id, sessions
    )
    scoped_sessions = [
        item for item in parsed_sessions if valid_year is None or item[1].year == valid_year
    ]

    available_years = _extract_available_years(entries, parsed_sessions)
    scoped = _filter_entries_by_year(entries, valid_year)
    work_groups = _group_by_work(scoped)

    # 1. Monthly pace (completed editions by read_date + hybrid pages/audio by session_date)
    monthly_totals: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0])
    undated_completed_count = 0
    year_only_completed_count = 0

    for entry in scoped:
        if entry.status != "completed":
            continue
        parsed_year, parsed_month = parse_read_date_parts(entry.read_date)
        if parsed_year is None:
            undated_completed_count += 1
        elif parsed_month is None:
            year_only_completed_count += 1
        else:
            key = f"{parsed_year:04d}-{parsed_month:02d}"
            bucket = monthly_totals[key]
            bucket[0] += 1
            if (
                entry.record_id not in books_with_page_sessions
                and entry.book_format != "audiobook"
                and entry.page_count is not None
                and entry.page_count > 0
            ):
                bucket[1] += entry.page_count
            if (
                entry.record_id not in books_with_audio_sessions
                and _is_audio_entry(entry)
                and entry.duration_minutes is not None
                and entry.duration_minutes > 0
            ):
                bucket[2] += entry.duration_minutes

    for session, session_date, entry in scoped_sessions:
        key = f"{session_date.year:04d}-{session_date.month:02d}"
        if session.pages_read is not None and session.pages_read > 0:
            monthly_totals[key][1] += session.pages_read
        if (
            session.duration_minutes is not None
            and session.duration_minutes > 0
            and _is_audio_entry(entry)
        ):
            monthly_totals[key][2] += session.duration_minutes

    if valid_year is not None:
        monthly_pace = [
            MonthlyPacePoint(
                month=f"{valid_year:04d}-{month_num:02d}",
                completed_editions=monthly_totals[f"{valid_year:04d}-{month_num:02d}"][0],
                pages_read=monthly_totals[f"{valid_year:04d}-{month_num:02d}"][1],
                audio_minutes=monthly_totals[f"{valid_year:04d}-{month_num:02d}"][2],
            )
            for month_num in range(1, 13)
        ]
    else:
        monthly_pace = [
            MonthlyPacePoint(
                month=month_key,
                completed_editions=vals[0],
                pages_read=vals[1],
                audio_minutes=vals[2],
            )
            for month_key, vals in sorted(monthly_totals.items())
        ]

    # 2. Yearly pace (always across all dated completed entries & sessions so
    # multi-year trend stays visible)
    yearly_editions: dict[int, int] = defaultdict(int)
    yearly_works: dict[int, set[tuple[str, int]]] = defaultdict(set)
    yearly_pages: dict[int, int] = defaultdict(int)
    yearly_audio: dict[int, int] = defaultdict(int)
    yearly_ratings: dict[int, list[int]] = defaultdict(list)

    for entry in entries:
        if entry.status != "completed":
            continue
        parsed_year, _ = parse_read_date_parts(entry.read_date)
        if parsed_year is None:
            continue
        yearly_editions[parsed_year] += 1
        yearly_works[parsed_year].add(_work_group_key(entry))
        if (
            entry.record_id not in books_with_page_sessions
            and entry.book_format != "audiobook"
            and entry.page_count is not None
            and entry.page_count > 0
        ):
            yearly_pages[parsed_year] += entry.page_count
        if (
            entry.record_id not in books_with_audio_sessions
            and _is_audio_entry(entry)
            and entry.duration_minutes is not None
            and entry.duration_minutes > 0
        ):
            yearly_audio[parsed_year] += entry.duration_minutes
        if entry.rating is not None:
            yearly_ratings[parsed_year].append(entry.rating)

    for session, session_date, entry in parsed_sessions:
        yr = session_date.year
        if session.pages_read is not None and session.pages_read > 0:
            yearly_pages[yr] += session.pages_read
        if (
            session.duration_minutes is not None
            and session.duration_minutes > 0
            and _is_audio_entry(entry)
        ):
            yearly_audio[yr] += session.duration_minutes

    yearly_keys = sorted(set(yearly_editions) | set(yearly_pages) | set(yearly_audio))
    yearly_pace = [
        YearlyPacePoint(
            year=yr,
            completed_editions=yearly_editions[yr],
            completed_works=len(yearly_works[yr]),
            pages_read=yearly_pages[yr],
            audio_minutes=yearly_audio[yr],
            average_rating=_round_avg(yearly_ratings[yr]),
        )
        for yr in yearly_keys
    ]

    # 3. Format breakdown (edition-level, including formats active via sessions in selected_year)
    format_record_ids: dict[str, set[int]] = defaultdict(set)
    format_completed: dict[str, int] = defaultdict(int)
    format_ratings: dict[str, list[int]] = defaultdict(list)
    format_pages: dict[str, int] = defaultdict(int)
    format_audio: dict[str, int] = defaultdict(int)

    for entry in scoped:
        fmt = entry.book_format or "unspecified"
        format_record_ids[fmt].add(entry.record_id)
        if entry.rating is not None:
            format_ratings[fmt].append(entry.rating)
        if entry.status == "completed":
            format_completed[fmt] += 1
            if (
                entry.record_id not in books_with_page_sessions
                and entry.book_format != "audiobook"
                and entry.page_count is not None
                and entry.page_count > 0
            ):
                format_pages[fmt] += entry.page_count
            if (
                entry.record_id not in books_with_audio_sessions
                and _is_audio_entry(entry)
                and entry.duration_minutes is not None
                and entry.duration_minutes > 0
            ):
                format_audio[fmt] += entry.duration_minutes

    for session, _, entry in scoped_sessions:
        fmt = entry.book_format or "unspecified"
        format_record_ids[fmt].add(entry.record_id)
        if session.pages_read is not None and session.pages_read > 0:
            format_pages[fmt] += session.pages_read
        if (
            session.duration_minutes is not None
            and session.duration_minutes > 0
            and _is_audio_entry(entry)
        ):
            format_audio[fmt] += session.duration_minutes

    format_breakdown = [
        FormatStat(
            format=fmt,
            edition_count=len(record_ids),
            completed_count=format_completed[fmt],
            average_rating=_round_avg(format_ratings[fmt]),
            pages_read=format_pages[fmt],
            audio_minutes=format_audio[fmt],
        )
        for fmt, record_ids in format_record_ids.items()
    ]
    format_breakdown.sort(key=lambda item: (-item.edition_count, item.format))

    # 4. Literary form breakdown (work-level)
    form_works: dict[str, int] = defaultdict(int)
    form_completed_works: dict[str, int] = defaultdict(int)
    form_ratings: dict[str, list[float]] = defaultdict(list)

    for group in work_groups:
        lf = group.literary_form or "unspecified"
        form_works[lf] += 1
        if group.completed:
            form_completed_works[lf] += 1
        if group.average_rating is not None:
            form_ratings[lf].append(group.average_rating)

    literary_form_breakdown = [
        LiteraryFormStat(
            literary_form=lf,
            work_count=count,
            completed_work_count=form_completed_works[lf],
            average_rating=_round_avg(form_ratings[lf]),
        )
        for lf, count in form_works.items()
    ]
    literary_form_breakdown.sort(key=lambda item: (-item.work_count, item.literary_form))

    # 5. Language breakdown (edition-level)
    lang_editions: dict[str, int] = defaultdict(int)
    lang_completed: dict[str, int] = defaultdict(int)

    for entry in scoped:
        lang = (entry.language or "").strip().lower() or "unspecified"
        lang_editions[lang] += 1
        if entry.status == "completed":
            lang_completed[lang] += 1

    language_breakdown = [
        LanguageStat(
            language=lang,
            edition_count=count,
            completed_count=lang_completed[lang],
        )
        for lang, count in lang_editions.items()
    ]
    language_breakdown.sort(key=lambda item: (-item.edition_count, item.language))

    # 6. Reread highlights (distinct works with total_rereads > 0)
    reread_highlights = [
        RereadHighlight(
            work_id=group.work_id,
            title=group.title,
            authors=list(group.authors),
            total_rereads=group.total_rereads,
            best_rating=group.best_rating,
        )
        for group in work_groups
        if group.total_rereads > 0
    ]
    reread_highlights.sort(
        key=lambda item: (
            -item.total_rereads,
            item.best_rating is None,
            -(item.best_rating or 0),
            item.title.lower(),
        )
    )
    reread_highlights = reread_highlights[:valid_top_n]

    # 7. Genre rating insights (genres with at least 1 rated distinct work, ranked by avg rating)
    genre_work_counts: dict[str, int] = defaultdict(int)
    genre_ratings: dict[str, list[float]] = defaultdict(list)

    for group in work_groups:
        seen_in_work: set[str] = set()
        for raw_genre in group.genres:
            genre = raw_genre.strip()
            if not genre or genre in seen_in_work:
                continue
            seen_in_work.add(genre)
            genre_work_counts[genre] += 1
            if group.average_rating is not None:
                genre_ratings[genre].append(group.average_rating)

    genre_rating_insights: list[GenreRatingInsight] = []
    for genre, rating_values in genre_ratings.items():
        avg = _round_avg(rating_values)
        if avg is None:
            continue
        genre_rating_insights.append(
            GenreRatingInsight(
                genre=genre,
                work_count=genre_work_counts[genre],
                rated_work_count=len(rating_values),
                average_rating=avg,
            )
        )
    genre_rating_insights.sort(
        key=lambda item: (-item.average_rating, -item.rated_work_count, item.genre.lower())
    )
    genre_rating_insights = genre_rating_insights[:valid_top_n]

    # 8. Session-sourced streaks, weekly/monthly pace, and active books progress
    session_activity = _build_session_activity(
        parsed_sessions, scoped_sessions, ref_today=ref_today
    )
    weekly_session_pace = _build_weekly_session_pace(
        scoped_sessions, selected_year=valid_year, ref_today=ref_today
    )
    monthly_session_pace = _build_monthly_session_pace(scoped_sessions, selected_year=valid_year)
    active_books = _build_active_books(entries, parsed_sessions)

    return AnalyticsAdvanced(
        available_years=available_years,
        selected_year=valid_year,
        monthly_pace=monthly_pace,
        undated_completed_count=undated_completed_count,
        year_only_completed_count=year_only_completed_count,
        yearly_pace=yearly_pace,
        format_breakdown=format_breakdown,
        literary_form_breakdown=literary_form_breakdown,
        language_breakdown=language_breakdown,
        reread_highlights=reread_highlights,
        genre_rating_insights=genre_rating_insights,
        session_activity=session_activity,
        weekly_session_pace=weekly_session_pace,
        monthly_session_pace=monthly_session_pace,
        active_books=active_books,
    )


GoalMetricName = Literal["books", "pages", "listening_minutes"]
GoalPaceStatus = Literal["completed", "ahead", "on_track", "behind", "not_started", "missed"]


@dataclass(frozen=True)
class GoalMetricProgress:
    metric: GoalMetricName
    target: int
    actual: int
    remaining: int
    percent_complete: float
    bar_percent: float
    pace_status: GoalPaceStatus
    expected_to_date: float | None = None
    pace_delta: float | None = None
    needed_per_day: float | None = None
    needed_per_week: float | None = None


@dataclass(frozen=True)
class AnnualGoalProgress:
    year: int
    has_goal: bool
    goal: ReadingGoal | None
    actual_books: int
    actual_pages: int
    actual_listening_minutes: int
    days_elapsed: int
    days_in_year: int
    days_remaining: int
    books: GoalMetricProgress | None = None
    pages: GoalMetricProgress | None = None
    listening_minutes: GoalMetricProgress | None = None


def _compute_metric_progress(
    metric: GoalMetricName,
    *,
    target: int,
    actual: int,
    year: int,
    ref_today: date,
    days_in_year: int,
    day_of_year: int,
) -> GoalMetricProgress:
    remaining = max(0, target - actual)
    percent_complete = round((actual / target) * 100.0, 1)
    bar_percent = round(min(100.0, percent_complete), 1)

    if actual >= target:
        if year == ref_today.year:
            raw_expected = target * (day_of_year / days_in_year)
            expected_to_date = round(raw_expected, 1)
            pace_delta = round(actual - raw_expected, 1)
            return GoalMetricProgress(
                metric=metric,
                target=target,
                actual=actual,
                remaining=0,
                percent_complete=percent_complete,
                bar_percent=100.0,
                pace_status="completed",
                expected_to_date=expected_to_date,
                pace_delta=pace_delta,
                needed_per_day=0.0,
                needed_per_week=0.0,
            )
        return GoalMetricProgress(
            metric=metric,
            target=target,
            actual=actual,
            remaining=0,
            percent_complete=percent_complete,
            bar_percent=100.0,
            pace_status="completed",
        )

    if year < ref_today.year:
        return GoalMetricProgress(
            metric=metric,
            target=target,
            actual=actual,
            remaining=remaining,
            percent_complete=percent_complete,
            bar_percent=bar_percent,
            pace_status="missed",
        )

    if year > ref_today.year:
        return GoalMetricProgress(
            metric=metric,
            target=target,
            actual=actual,
            remaining=remaining,
            percent_complete=percent_complete,
            bar_percent=bar_percent,
            pace_status="not_started",
        )

    raw_expected = target * (day_of_year / days_in_year)
    expected_to_date = round(raw_expected, 1)
    pace_delta = round(actual - raw_expected, 1)
    margin = max(0.5, 0.05 * target)
    if actual >= raw_expected + margin:
        pace_status: GoalPaceStatus = "ahead"
    elif actual + margin < raw_expected:
        pace_status = "behind"
    else:
        pace_status = "on_track"

    remaining_days_inclusive = max(1, (days_in_year - day_of_year) + 1)
    needed_per_day = round(remaining / remaining_days_inclusive, 2)
    needed_per_week = round(remaining / max(1.0, remaining_days_inclusive / 7.0), 2)
    return GoalMetricProgress(
        metric=metric,
        target=target,
        actual=actual,
        remaining=remaining,
        percent_complete=percent_complete,
        bar_percent=bar_percent,
        pace_status=pace_status,
        expected_to_date=expected_to_date,
        pace_delta=pace_delta,
        needed_per_day=needed_per_day,
        needed_per_week=needed_per_week,
    )


def compute_goal_progress(
    entries: Sequence[AnalyticsEntry],
    sessions: Sequence[AnalyticsSession] = (),
    *,
    year: int,
    goal: ReadingGoal | None = None,
    today: date | None = None,
) -> AnnualGoalProgress:
    valid_year = validate_goal_year(year)
    ref_today = today or datetime.now(UTC).date()
    days_in_year = 366 if calendar.isleap(valid_year) else 365
    if valid_year < ref_today.year:
        day_of_year = days_in_year
        days_remaining = 0
    elif valid_year > ref_today.year:
        day_of_year = 0
        days_remaining = days_in_year
    else:
        day_of_year = ref_today.timetuple().tm_yday
        days_remaining = max(0, days_in_year - day_of_year)

    overview = build_analytics_overview(entries, sessions, year=valid_year)
    actual_books = overview.kpis.completed_works
    actual_pages = overview.kpis.total_pages_read
    actual_listening_minutes = overview.kpis.total_audio_minutes

    books_progress: GoalMetricProgress | None = None
    pages_progress: GoalMetricProgress | None = None
    listening_progress: GoalMetricProgress | None = None

    if goal is not None:
        if goal.target_books is not None:
            books_progress = _compute_metric_progress(
                "books",
                target=goal.target_books,
                actual=actual_books,
                year=valid_year,
                ref_today=ref_today,
                days_in_year=days_in_year,
                day_of_year=day_of_year,
            )
        if goal.target_pages is not None:
            pages_progress = _compute_metric_progress(
                "pages",
                target=goal.target_pages,
                actual=actual_pages,
                year=valid_year,
                ref_today=ref_today,
                days_in_year=days_in_year,
                day_of_year=day_of_year,
            )
        if goal.target_listening_minutes is not None:
            listening_progress = _compute_metric_progress(
                "listening_minutes",
                target=goal.target_listening_minutes,
                actual=actual_listening_minutes,
                year=valid_year,
                ref_today=ref_today,
                days_in_year=days_in_year,
                day_of_year=day_of_year,
            )

    has_goal = goal is not None and any(
        value is not None
        for value in (goal.target_books, goal.target_pages, goal.target_listening_minutes)
    )
    return AnnualGoalProgress(
        year=valid_year,
        has_goal=has_goal,
        goal=goal if has_goal else None,
        actual_books=actual_books,
        actual_pages=actual_pages,
        actual_listening_minutes=actual_listening_minutes,
        days_elapsed=day_of_year,
        days_in_year=days_in_year,
        days_remaining=days_remaining,
        books=books_progress,
        pages=pages_progress,
        listening_minutes=listening_progress,
    )


def compute_goals_progress(
    entries: Sequence[AnalyticsEntry],
    sessions: Sequence[AnalyticsSession] = (),
    goals: Sequence[ReadingGoal] = (),
    *,
    today: date | None = None,
) -> list[AnnualGoalProgress]:
    return [
        compute_goal_progress(entries, sessions, year=goal.year, goal=goal, today=today)
        for goal in sorted(goals, key=lambda item: item.year, reverse=True)
    ]
