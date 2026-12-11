from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field

from src.core.models import BookFormat, LiteraryForm, ReadingStatus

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
            if not group.authors and entry.work_authors:
                group.authors = [a for a in entry.work_authors if a]
            if not group.genres and entry.work_genres:
                group.genres = [g for g in entry.work_genres if g]
            if group.literary_form is None and entry.work_literary_form is not None:
                group.literary_form = entry.work_literary_form
            if entry.status == "completed":
                group.completed = True
            if entry.rating is not None:
                group.ratings.append(entry.rating)
            group.total_rereads += entry.rereads
    return list(groups.values())


def _extract_available_years(entries: Sequence[AnalyticsEntry]) -> list[int]:
    years: set[int] = set()
    for entry in entries:
        parsed_year, _ = parse_read_date_parts(entry.read_date)
        if parsed_year is not None:
            years.add(parsed_year)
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


def build_analytics_overview(
    entries: Sequence[AnalyticsEntry],
    *,
    year: int | None = None,
    top_n: int = DEFAULT_TOP_N,
) -> AnalyticsOverview:
    valid_year = validate_analytics_year(year)
    valid_top_n = validate_top_n(top_n)

    available_years = _extract_available_years(entries)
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
            if entry.page_count is not None:
                total_pages_read += entry.page_count
            if entry.duration_minutes is not None:
                total_audio_minutes += entry.duration_minutes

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
    *,
    year: int | None = None,
    top_n: int = DEFAULT_TOP_N,
) -> AnalyticsAdvanced:
    valid_year = validate_analytics_year(year)
    valid_top_n = validate_top_n(top_n)

    available_years = _extract_available_years(entries)
    scoped = _filter_entries_by_year(entries, valid_year)
    work_groups = _group_by_work(scoped)

    # 1. Monthly pace (scoped completed entries with YYYY-MM / YYYY-MM-DD)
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
            if entry.page_count is not None:
                bucket[1] += entry.page_count
            if entry.duration_minutes is not None:
                bucket[2] += entry.duration_minutes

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

    # 2. Yearly pace (always across all dated completed entries so multi-year trend stays visible)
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
        if entry.page_count is not None:
            yearly_pages[parsed_year] += entry.page_count
        if entry.duration_minutes is not None:
            yearly_audio[parsed_year] += entry.duration_minutes
        if entry.rating is not None:
            yearly_ratings[parsed_year].append(entry.rating)

    yearly_pace = [
        YearlyPacePoint(
            year=yr,
            completed_editions=yearly_editions[yr],
            completed_works=len(yearly_works[yr]),
            pages_read=yearly_pages[yr],
            audio_minutes=yearly_audio[yr],
            average_rating=_round_avg(yearly_ratings[yr]),
        )
        for yr in sorted(yearly_editions)
    ]

    # 3. Format breakdown (edition-level)
    format_editions: dict[str, int] = defaultdict(int)
    format_completed: dict[str, int] = defaultdict(int)
    format_ratings: dict[str, list[int]] = defaultdict(list)
    format_pages: dict[str, int] = defaultdict(int)
    format_audio: dict[str, int] = defaultdict(int)

    for entry in scoped:
        fmt = entry.book_format or "unspecified"
        format_editions[fmt] += 1
        if entry.rating is not None:
            format_ratings[fmt].append(entry.rating)
        if entry.status == "completed":
            format_completed[fmt] += 1
            if entry.page_count is not None:
                format_pages[fmt] += entry.page_count
            if entry.duration_minutes is not None:
                format_audio[fmt] += entry.duration_minutes

    format_breakdown = [
        FormatStat(
            format=fmt,
            edition_count=count,
            completed_count=format_completed[fmt],
            average_rating=_round_avg(format_ratings[fmt]),
            pages_read=format_pages[fmt],
            audio_minutes=format_audio[fmt],
        )
        for fmt, count in format_editions.items()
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
    )
