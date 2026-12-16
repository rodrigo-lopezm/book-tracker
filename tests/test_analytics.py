from __future__ import annotations

from datetime import date

import pytest

from src.core.analytics import (
    AnalyticsEntry,
    AnalyticsSession,
    build_analytics_advanced,
    build_analytics_overview,
    parse_read_date_parts,
    validate_analytics_year,
    validate_top_n,
)


def _sample_entries() -> list[AnalyticsEntry]:
    return [
        # Two editions of Dune (work_id=1) — should count as 1 distinct work, 2 editions
        AnalyticsEntry(
            record_id=1,
            status="completed",
            rating=10,
            rereads=2,
            read_date="2025-03-14",
            work_id=1,
            work_title="Dune",
            work_authors=["Frank Herbert"],
            work_genres=["Science Fiction", "Classics"],
            work_literary_form="novel",
            book_format="paperback",
            page_count=412,
            language="en",
        ),
        AnalyticsEntry(
            record_id=2,
            status="completed",
            rating=8,
            rereads=0,
            read_date="2025-03-28",
            work_id=1,
            work_title="Dune",
            work_authors=["Frank Herbert"],
            work_genres=["Science Fiction", "Classics"],
            work_literary_form="novel",
            book_format="audiobook",
            duration_minutes=1260,
            language="en",
        ),
        # Year-only completed book in 2025 (counts in yearly total, flagged as year_only in monthly)
        AnalyticsEntry(
            record_id=3,
            status="completed",
            rating=9,
            rereads=1,
            read_date="2025",
            work_id=2,
            work_title="The Left Hand of Darkness",
            work_authors=["Ursula K. Le Guin"],
            work_genres=["Science Fiction"],
            work_literary_form="novel",
            book_format="hardcover",
            page_count=304,
            language="en",
        ),
        # Undated completed book with 0-star rating (must count as rated, NOT unrated)
        AnalyticsEntry(
            record_id=4,
            status="completed",
            rating=0,
            rereads=0,
            read_date=None,
            work_id=3,
            work_title="Forgotten Pamphlet",
            work_authors=["Anonymous"],
            work_genres=["Non-Fiction"],
            work_literary_form="essay",
            book_format="ebook",
            page_count=80,
            language="es",
        ),
        # 2024 completed book (YYYY-MM format)
        AnalyticsEntry(
            record_id=5,
            status="completed",
            rating=7,
            rereads=0,
            read_date="2024-11",
            work_id=4,
            work_title="Ficciones",
            work_authors=["Jorge Luis Borges"],
            work_genres=["Classics", "Fantasy"],
            work_literary_form="short_stories",
            book_format="paperback",
            page_count=174,
            language="es",
        ),
        # Currently reading (unrated, pages should NOT count toward completed pages_read)
        AnalyticsEntry(
            record_id=6,
            status="reading",
            rating=None,
            rereads=1,
            read_date=None,
            work_id=5,
            work_title="Dune Messiah",
            work_authors=["Frank Herbert"],
            work_genres=["Science Fiction"],
            work_literary_form="novel",
            book_format="paperback",
            page_count=256,
            language="en",
        ),
        # To read (unrated, no format/language/literary_form)
        AnalyticsEntry(
            record_id=7,
            status="to_read",
            rating=None,
            rereads=0,
            read_date=None,
            work_id=6,
            work_title="Untitled Zine",
            work_authors=["Local Writer"],
            work_genres=[],
            work_literary_form=None,
            book_format=None,
            language=None,
        ),
        # Abandoned
        AnalyticsEntry(
            record_id=8,
            status="abandoned",
            rating=2,
            rereads=0,
            read_date="2025-07-02",
            work_id=7,
            work_title="Slow Tome",
            work_authors=["Verbose Author"],
            work_genres=["History"],
            work_literary_form="non_fiction",
            book_format="hardcover",
            page_count=900,
            language="en",
        ),
    ]


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (None, (None, None)),
        ("", (None, None)),
        ("   ", (None, None)),
        ("2025", (2025, None)),
        ("2025-03", (2025, 3)),
        ("2025-03-14", (2025, 3)),
        ("2025-13-01", (2025, None)),
        ("abcd", (None, None)),
        ("999", (None, None)),
    ],
)
def test_parse_read_date_parts(raw: str | None, expected: tuple[int | None, int | None]) -> None:
    assert parse_read_date_parts(raw) == expected


@pytest.mark.parametrize("bad_year", [0, 999, 10000, -2025, True, "2025"])
def test_validate_analytics_year_rejects_invalid(bad_year: object) -> None:
    with pytest.raises(ValueError, match="year must be"):
        validate_analytics_year(bad_year)  # type: ignore[arg-type]


@pytest.mark.parametrize("bad_top_n", [0, -1, 26, True, "10"])
def test_validate_top_n_rejects_invalid(bad_top_n: object) -> None:
    with pytest.raises(ValueError, match="top_n must be"):
        validate_top_n(bad_top_n)  # type: ignore[arg-type]


def test_empty_library_overview_and_advanced() -> None:
    overview = build_analytics_overview([])
    assert overview.available_years == []
    assert overview.selected_year is None
    assert overview.kpis.total_tracked_editions == 0
    assert overview.kpis.distinct_works == 0
    assert overview.kpis.average_rating is None
    assert overview.unrated_count == 0
    assert len(overview.status_breakdown) == 4
    assert all(item.count == 0 for item in overview.status_breakdown)
    assert len(overview.rating_distribution) == 11
    assert all(item.count == 0 for item in overview.rating_distribution)
    assert overview.top_genres == []
    assert overview.top_authors == []

    advanced = build_analytics_advanced([])
    assert advanced.available_years == []
    assert advanced.monthly_pace == []
    assert advanced.yearly_pace == []
    assert advanced.undated_completed_count == 0
    assert advanced.year_only_completed_count == 0
    assert advanced.format_breakdown == []
    assert advanced.literary_form_breakdown == []
    assert advanced.language_breakdown == []
    assert advanced.reread_highlights == []
    assert advanced.genre_rating_insights == []

    # Filtering empty library to a specific year still yields 12 zero-filled monthly points
    advanced_2025 = build_analytics_advanced([], year=2025)
    assert advanced_2025.selected_year == 2025
    assert len(advanced_2025.monthly_pace) == 12
    assert advanced_2025.monthly_pace[0].month == "2025-01"
    assert advanced_2025.monthly_pace[-1].month == "2025-12"
    assert all(pt.completed_editions == 0 for pt in advanced_2025.monthly_pace)


def test_overview_all_time_deduplicates_works_and_counts_zero_star_ratings() -> None:
    overview = build_analytics_overview(_sample_entries())

    assert overview.available_years == [2025, 2024]
    assert overview.selected_year is None

    kpis = overview.kpis
    assert kpis.total_tracked_editions == 8
    assert kpis.distinct_works == 7  # Two Dune editions share work_id=1
    assert kpis.completed_editions == 5
    assert kpis.completed_works == 4  # Works 1, 2, 3, 4
    assert kpis.currently_reading == 1
    assert kpis.to_read == 1
    assert kpis.abandoned == 1
    assert kpis.total_rereads == 4  # 2 (Dune) + 1 (Left Hand) + 1 (Dune Messiah)
    assert kpis.total_reads_including_rereads == 9  # 5 completed + 4 rereads
    assert kpis.rated_count == 6  # ratings: 10, 8, 9, 0, 7, 2
    assert kpis.average_rating == round((10 + 8 + 9 + 0 + 7 + 2) / 6, 2)
    assert kpis.total_pages_read == 412 + 304 + 80 + 174  # completed only
    assert kpis.total_audio_minutes == 1260

    assert overview.unrated_count == 2  # records 6 and 7
    buckets = {b.rating: b.count for b in overview.rating_distribution}
    assert buckets[0] == 1  # 0-star is counted in bucket 0, not unrated
    assert buckets[10] == 1
    assert buckets[9] == 1
    assert buckets[8] == 1
    assert buckets[7] == 1
    assert buckets[2] == 1
    assert sum(buckets.values()) == 6

    # Top genres aggregated by distinct work (Dune counted once for Science Fiction & Classics)
    genres_by_name = {g.name: g for g in overview.top_genres}
    assert genres_by_name["Science Fiction"].work_count == 3  # works 1, 2, 5
    assert genres_by_name["Science Fiction"].completed_work_count == 2  # works 1, 2
    # Work 1 avg rating = (10+8)/2 = 9.0, Work 2 = 9.0 -> avg = 9.0
    assert genres_by_name["Science Fiction"].average_rating == 9.0
    assert genres_by_name["Classics"].work_count == 2  # works 1, 4

    # Top authors aggregated by distinct work (Frank Herbert has works 1 & 5, not 3)
    authors_by_name = {a.name: a for a in overview.top_authors}
    assert authors_by_name["Frank Herbert"].work_count == 2
    assert authors_by_name["Frank Herbert"].completed_work_count == 1
    assert authors_by_name["Frank Herbert"].average_rating == 9.0


def test_overview_year_filter_scopes_metrics_but_preserves_available_years() -> None:
    overview = build_analytics_overview(_sample_entries(), year=2025, top_n=2)

    assert overview.available_years == [2025, 2024]
    assert overview.selected_year == 2025
    # Entries dated in 2025: records 1, 2, 3 (completed), 8 (abandoned)
    assert overview.kpis.total_tracked_editions == 4
    assert overview.kpis.distinct_works == 3
    assert overview.kpis.completed_editions == 3
    assert overview.kpis.completed_works == 2
    assert overview.kpis.abandoned == 1
    assert overview.kpis.total_pages_read == 412 + 304
    assert overview.kpis.total_audio_minutes == 1260
    assert len(overview.top_genres) <= 2
    assert len(overview.top_authors) <= 2


def test_advanced_all_time_and_year_scoped_pace_and_breakdowns() -> None:
    all_time = build_analytics_advanced(_sample_entries())

    assert all_time.available_years == [2025, 2024]
    assert all_time.undated_completed_count == 1  # record 4
    assert all_time.year_only_completed_count == 1  # record 3 ("2025")
    assert [
        (pt.month, pt.completed_editions, pt.pages_read, pt.audio_minutes)
        for pt in all_time.monthly_pace
    ] == [
        ("2024-11", 1, 174, 0),
        ("2025-03", 2, 412, 1260),
    ]

    assert [
        (pt.year, pt.completed_editions, pt.completed_works, pt.pages_read)
        for pt in all_time.yearly_pace
    ] == [
        (2024, 1, 1, 174),
        (2025, 3, 2, 716),
    ]

    # Format breakdown
    formats = {f.format: f for f in all_time.format_breakdown}
    assert formats["paperback"].edition_count == 3
    assert formats["paperback"].completed_count == 2
    assert formats["paperback"].pages_read == 412 + 174
    assert formats["audiobook"].audio_minutes == 1260
    assert formats["unspecified"].edition_count == 1

    # Literary form breakdown (work-level: Dune counts once as novel)
    forms = {lf.literary_form: lf for lf in all_time.literary_form_breakdown}
    assert forms["novel"].work_count == 3  # works 1, 2, 5
    assert forms["novel"].completed_work_count == 2
    assert forms["unspecified"].work_count == 1

    # Language breakdown
    langs = {lang.language: lang for lang in all_time.language_breakdown}
    assert langs["en"].edition_count == 5
    assert langs["es"].edition_count == 2
    assert langs["unspecified"].edition_count == 1

    # Reread highlights sorted by total_rereads DESC, best_rating DESC
    assert [(r.title, r.total_rereads, r.best_rating) for r in all_time.reread_highlights] == [
        ("Dune", 2, 10),
        ("The Left Hand of Darkness", 1, 9),
        ("Dune Messiah", 1, None),
    ]

    # Genre rating insights ranked descending by average rating
    assert [
        (g.genre, g.average_rating, g.rated_work_count) for g in all_time.genre_rating_insights
    ] == [
        ("Science Fiction", 9.0, 2),
        ("Classics", 8.0, 2),
        ("Fantasy", 7.0, 1),
        ("History", 2.0, 1),
        ("Non-Fiction", 0.0, 1),
    ]

    # Year-filtered advanced returns 12 Jan-Dec buckets and retains full yearly_pace
    year_2025 = build_analytics_advanced(_sample_entries(), year=2025)
    assert len(year_2025.monthly_pace) == 12
    assert year_2025.monthly_pace[2].month == "2025-03"
    assert year_2025.monthly_pace[2].completed_editions == 2
    assert year_2025.monthly_pace[0].completed_editions == 0
    assert year_2025.undated_completed_count == 0
    assert year_2025.year_only_completed_count == 1
    assert [pt.year for pt in year_2025.yearly_pace] == [2024, 2025]


def test_hybrid_session_and_edition_attribution_avoids_double_counting() -> None:
    entries = [
        # Book 1: completed in Feb 2026, logged across Dec 2025 (100 pp) + Jan 2026 (200 pp)
        AnalyticsEntry(
            record_id=1,
            status="completed",
            read_date="2026-02-01",
            work_id=10,
            work_title="Cross-Year Novel",
            book_format="paperback",
            page_count=300,
        ),
        # Book 2: completed in 2025 with ONLY a note-only session -> must still fall back to 250 pp
        AnalyticsEntry(
            record_id=2,
            status="completed",
            read_date="2025-07-15",
            work_id=20,
            work_title="Note-Only Completed",
            book_format="hardcover",
            page_count=250,
        ),
        # Book 3: currently reading paperback with 45 pp + 30 min reading time (NOT audio time!)
        AnalyticsEntry(
            record_id=3,
            status="reading",
            read_date=None,
            work_id=30,
            work_title="Active Paperback",
            book_format="paperback",
            page_count=400,
        ),
        # Book 4: currently reading audiobook with 90 min listening logged
        AnalyticsEntry(
            record_id=4,
            status="reading",
            read_date=None,
            work_id=40,
            work_title="Active Audio",
            book_format="audiobook",
            duration_minutes=600,
        ),
        # Book 5: completed audiobook with zero sessions -> falls back to 480 min
        AnalyticsEntry(
            record_id=5,
            status="completed",
            read_date="2025-08-01",
            work_id=50,
            work_title="Legacy Audio",
            book_format="audiobook",
            duration_minutes=480,
        ),
    ]
    sessions = [
        AnalyticsSession(session_id=1, user_book_id=1, session_date="2025-12-20", pages_read=100),
        AnalyticsSession(session_id=2, user_book_id=1, session_date="2026-01-10", pages_read=200),
        # Note-only session on Book 2 (pages_read=None, duration_minutes=None)
        AnalyticsSession(session_id=3, user_book_id=2, session_date="2025-07-10"),
        # Active paperback with reading duration (must not inflate audio_minutes)
        AnalyticsSession(
            session_id=4,
            user_book_id=3,
            session_date="2026-05-01",
            pages_read=45,
            current_page=45,
            duration_minutes=30,
        ),
        # Active audiobook
        AnalyticsSession(
            session_id=5,
            user_book_id=4,
            session_date="2026-05-02",
            duration_minutes=90,
        ),
    ]

    # All time:
    # Pages = 100 + 200 (book 1 sessions, no 300 fallback) + 250 (book 2) + 45 (book 3) = 595
    # Audio = 90 (book 4 audio session) + 480 (book 5 fallback) = 570 (book 3's 30 min excluded!)
    ov_all = build_analytics_overview(entries, sessions)
    assert ov_all.available_years == [2026, 2025]
    assert ov_all.kpis.total_pages_read == 595
    assert ov_all.kpis.total_audio_minutes == 570

    # 2025: 100 (book 1 Dec session) + 250 (book 2 fallback) = 350 pages; 480 audio
    ov_2025 = build_analytics_overview(entries, sessions, year=2025)
    assert ov_2025.kpis.total_pages_read == 350
    assert ov_2025.kpis.total_audio_minutes == 480

    # 2026: 200 (book 1 Jan session) + 45 (book 3 May session) = 245 pages; 90 audio
    ov_2026 = build_analytics_overview(entries, sessions, year=2026)
    assert ov_2026.kpis.total_pages_read == 245
    assert ov_2026.kpis.total_audio_minutes == 90

    # Monthly pace attributes Book 1's pages to 2025-12 and 2026-01, while
    # Book 1 completion stays 2026-02
    adv_all = build_analytics_advanced(entries, sessions, today=date(2026, 5, 2))
    monthly_map = {pt.month: pt for pt in adv_all.monthly_pace}
    assert monthly_map["2025-12"].pages_read == 100
    assert monthly_map["2025-12"].completed_editions == 0
    assert monthly_map["2026-01"].pages_read == 200
    assert monthly_map["2026-02"].completed_editions == 1
    assert monthly_map["2026-02"].pages_read == 0
    assert monthly_map["2026-05"].pages_read == 45
    assert monthly_map["2026-05"].audio_minutes == 90

    # Yearly pace reflects hybrid totals accurately
    yearly_map = {pt.year: pt for pt in adv_all.yearly_pace}
    assert yearly_map[2025].pages_read == 350
    assert yearly_map[2026].pages_read == 245
    assert yearly_map[2026].audio_minutes == 90

    # Year-filtered format breakdown includes active session formats (even without 2026 read_date)
    adv_2026 = build_analytics_advanced(entries, sessions, year=2026, today=date(2026, 5, 2))
    fmt_2026 = {item.format: item for item in adv_2026.format_breakdown}
    assert fmt_2026["paperback"].pages_read == 245
    assert fmt_2026["paperback"].audio_minutes == 0
    assert fmt_2026["audiobook"].edition_count == 1
    assert fmt_2026["audiobook"].audio_minutes == 90
    assert (
        sum(item.pages_read for item in adv_2026.format_breakdown) == ov_2026.kpis.total_pages_read
    )
    assert (
        sum(item.audio_minutes for item in adv_2026.format_breakdown)
        == ov_2026.kpis.total_audio_minutes
    )


def test_forgiving_streaks_rolling_weeks_and_active_books() -> None:
    entries = [
        AnalyticsEntry(
            record_id=1,
            status="reading",
            work_id=1,
            work_title="Zebra Book",
            work_authors=["Author Z"],
            book_format="paperback",
            page_count=200,
        ),
        AnalyticsEntry(
            record_id=2,
            status="reading",
            work_id=2,
            work_title="Alpha Audio",
            work_authors=["Author A"],
            book_format="audiobook",
            duration_minutes=300,
        ),
        AnalyticsEntry(
            record_id=3,
            status="reading",
            work_id=3,
            work_title="Not Yet Started Reading",
            work_authors=["Author N"],
            book_format="ebook",
            page_count=150,
        ),
    ]
    # 2025 had a 4-day streak; May 2026 has a 3-day streak ending YESTERDAY
    # (2026-05-14 when today=2026-05-15)
    sessions = [
        AnalyticsSession(session_id=1, user_book_id=1, session_date="2025-01-01", pages_read=20),
        AnalyticsSession(session_id=2, user_book_id=1, session_date="2025-01-02", pages_read=20),
        AnalyticsSession(session_id=3, user_book_id=1, session_date="2025-01-03", pages_read=20),
        AnalyticsSession(session_id=4, user_book_id=1, session_date="2025-01-04", pages_read=20),
        AnalyticsSession(
            session_id=5,
            user_book_id=1,
            session_date="2026-05-12",
            pages_read=30,
            current_page=30,
            duration_minutes=25,
            current_chapter="Ch. 1",
        ),
        AnalyticsSession(
            session_id=6,
            user_book_id=1,
            session_date="2026-05-13",
            pages_read=50,
            current_page=80,
            duration_minutes=40,
            current_chapter="Ch. 3",
        ),
        AnalyticsSession(
            session_id=7,
            user_book_id=2,
            session_date="2026-05-14",
            duration_minutes=60,
            current_chapter="Part 2",
        ),
    ]

    # Forgiving streak: today is 2026-05-15, read yesterday -> current_streak=3, read_today=False
    adv_yesterday = build_analytics_advanced(entries, sessions, today=date(2026, 5, 15))
    assert adv_yesterday.available_years == [2026, 2025]
    assert adv_yesterday.session_activity.current_streak_days == 3
    assert adv_yesterday.session_activity.read_today is False
    assert adv_yesterday.session_activity.longest_streak_days == 4
    assert adv_yesterday.session_activity.active_reading_days == 7
    assert adv_yesterday.session_activity.total_sessions == 7
    assert adv_yesterday.session_activity.total_pages_logged == 160
    assert adv_yesterday.session_activity.total_minutes_logged == 125
    # Rolling 12-week window in All Time
    assert len(adv_yesterday.weekly_session_pace) == 12
    assert adv_yesterday.weekly_session_pace[-1].pages_read == 80
    assert adv_yesterday.weekly_session_pace[-1].duration_minutes == 125
    assert adv_yesterday.weekly_session_pace[-1].audio_minutes == 60

    # Active books sorted by most recent session date DESC, then title ASC
    assert [b.title for b in adv_yesterday.active_books] == [
        "Alpha Audio",
        "Zebra Book",
        "Not Yet Started Reading",
    ]
    assert adv_yesterday.active_books[0].progress is not None
    assert adv_yesterday.active_books[0].progress.progress_percent == 20.0
    assert adv_yesterday.active_books[1].progress is not None
    assert adv_yesterday.active_books[1].progress.progress_percent == 40.0
    assert adv_yesterday.active_books[2].progress is None

    # Year-filtered to 2026: current streak stays live (3), longest streak scoped to 2026 (3)
    adv_2026 = build_analytics_advanced(entries, sessions, year=2026, today=date(2026, 5, 15))
    assert adv_2026.session_activity.current_streak_days == 3
    assert adv_2026.session_activity.longest_streak_days == 3
    assert adv_2026.session_activity.active_reading_days == 3
    assert len(adv_2026.weekly_session_pace) == 1
    assert len(adv_2026.monthly_session_pace) == 12
    assert adv_2026.monthly_session_pace[4].pages_read == 80

    # Missed both yesterday and today (today=2026-05-16) -> current_streak resets to 0
    adv_broken = build_analytics_advanced(entries, sessions, today=date(2026, 5, 16))
    assert adv_broken.session_activity.current_streak_days == 0
    assert adv_broken.session_activity.read_today is False

    # Read today (today=2026-05-14) -> current_streak=3, read_today=True
    adv_today = build_analytics_advanced(entries, sessions, today=date(2026, 5, 14))
    assert adv_today.session_activity.current_streak_days == 3
    assert adv_today.session_activity.read_today is True


def test_reread_sessions_preserve_completed_fallback_and_cross_year_streak_invariant() -> None:
    entries = [
        AnalyticsEntry(
            record_id=1,
            status="completed",
            rating=10,
            rereads=1,
            read_date="2024-06-10",
            work_id=1,
            work_title="Dune",
            work_authors=["Frank Herbert"],
            work_genres=["Science Fiction"],
            work_literary_form="novel",
            book_format="paperback",
            page_count=400,
            duration_minutes=None,
            language="en",
        ),
        AnalyticsEntry(
            record_id=2,
            status="completed",
            rating=8,
            rereads=0,
            read_date="2024-07-01",
            work_id=1,
            work_title="Dune",
            work_authors=["Frank Herbert", "Brian Herbert"],
            work_genres=["Classics"],
            work_literary_form="novel",
            book_format="audiobook",
            page_count=400,  # audiobook must not contribute page_count fallback
            duration_minutes=600,
            language="en",
        ),
    ]
    # Post-completion reread session in 2026 + cross-year live streak across 2025-12-30..2026-01-02
    sessions = [
        AnalyticsSession(1, 1, "2025-12-30", pages_read=20, current_page=20, duration_minutes=15),
        AnalyticsSession(2, 1, "2025-12-31", pages_read=20, current_page=40, duration_minutes=15),
        AnalyticsSession(3, 1, "2026-01-01", pages_read=25, current_page=65, duration_minutes=20),
        AnalyticsSession(4, 1, "2026-01-02", pages_read=35, current_page=100, duration_minutes=25),
    ]

    ov_all = build_analytics_overview(entries, sessions)
    # Historical 2024 completed 400 pages MUST NOT be erased by 2025/2026 reread sessions.
    # Total pages = 400 (2024 completion) + 100 (reread sessions) = 500; audio pages ignored.
    assert ov_all.kpis.total_pages_read == 500
    assert ov_all.kpis.total_audio_minutes == 600
    # Multi-edition work unions authors and genres across editions.
    assert {g.name for g in ov_all.top_genres} == {"Science Fiction", "Classics"}
    assert {a.name for a in ov_all.top_authors} == {"Frank Herbert", "Brian Herbert"}

    # Year-filtered to 2026: live streak spanning Dec 30..Jan 2 is 4 days,
    # and longest_streak_days must maintain longest >= current invariant!
    adv_2026 = build_analytics_advanced(entries, sessions, year=2026, today=date(2026, 1, 2))
    assert adv_2026.session_activity.current_streak_days == 4
    assert (
        adv_2026.session_activity.longest_streak_days
        >= adv_2026.session_activity.current_streak_days
    )

    # Future-dated typo session does not hijack the rolling 12-week window anchor.
    future_sessions = [
        *sessions,
        AnalyticsSession(5, 1, "2035-08-01", pages_read=10, current_page=110, duration_minutes=10),
    ]
    adv_future = build_analytics_advanced(entries, future_sessions, today=date(2026, 1, 2))
    assert adv_future.weekly_session_pace[-1].period_start <= "2026-01-02"
