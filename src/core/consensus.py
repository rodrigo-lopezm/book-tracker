from __future__ import annotations

import statistics
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from src.core.models import Book, EditionOverride
from src.core.normalizers import normalize_genres, normalize_language
from src.core.validators import (
    validate_book_format,
    validate_duration_minutes,
    validate_literary_form,
    validate_page_count,
)

DEFAULT_CONSENSUS_QUORUM = 3
MIN_CONSENSUS_QUORUM = 2

ConsensusField = Literal[
    "format",
    "literary_form",
    "language",
    "genres",
    "page_count",
    "duration_minutes",
]

# Strictly validated structured fields allowed in community suggestions.
# Free-text fields (title, authors, publisher, publish_date, notes) and cover_url are excluded.
ALLOWED_CONSENSUS_FIELDS: tuple[ConsensusField, ...] = (
    "format",
    "literary_form",
    "language",
    "genres",
    "page_count",
    "duration_minutes",
)


@dataclass(frozen=True)
class CommunityFieldSuggestion:
    field: ConsensusField
    suggested_value: str | int | tuple[str, ...]
    support_count: int
    total_votes: int


@dataclass(frozen=True)
class CommunitySuggestions:
    quorum: int
    suggestions: tuple[CommunityFieldSuggestion, ...] = ()


def _categorical_consensus(
    values: Sequence[str],
    *,
    quorum: int,
) -> tuple[str, int, int] | None:
    total = len(values)
    if total < quorum:
        return None
    counts = Counter(values)
    top_value, top_count = counts.most_common(1)[0]
    if top_count < quorum:
        return None
    if top_count * 2 <= total:
        return None
    return top_value, top_count, total


def _median_consensus(
    values: Sequence[int],
    *,
    quorum: int,
) -> tuple[int, int, int] | None:
    total = len(values)
    if total < quorum:
        return None
    median_val = int(round(statistics.median(values)))
    tolerance = max(5, int(round(median_val * 0.05)))
    cluster_count = sum(1 for val in values if abs(val - median_val) <= tolerance)
    if cluster_count < quorum or cluster_count * 2 <= total:
        return None
    return median_val, cluster_count, total


def compute_community_suggestions(
    current_book: Book,
    overrides: Sequence[EditionOverride],
    *,
    quorum: int = DEFAULT_CONSENSUS_QUORUM,
) -> CommunitySuggestions:
    """Compute quorum-backed suggestions strictly for validated structured fields.

    Free-text fields (publisher, publish_date, title, authors, notes) and cover_url
    are intentionally ignored to prevent spam, defacement, or malicious image injection.
    """
    if isinstance(quorum, bool) or not isinstance(quorum, int) or quorum < MIN_CONSENSUS_QUORUM:
        raise ValueError(f"Consensus quorum must be an integer >= {MIN_CONSENSUS_QUORUM}.")

    deduped_by_user: dict[str, EditionOverride] = {}
    for override in overrides:
        clean_uid = override.user_id.strip() if isinstance(override.user_id, str) else ""
        if clean_uid:
            deduped_by_user[clean_uid] = override
    unique_overrides = list(deduped_by_user.values())

    if len(unique_overrides) < quorum:
        return CommunitySuggestions(quorum=quorum, suggestions=())

    suggestions: list[CommunityFieldSuggestion] = []

    # 1. Edition format
    format_votes: list[str] = []
    for ov in unique_overrides:
        if ov.format is not None:
            try:
                valid_fmt = validate_book_format(ov.format)
            except ValueError:
                valid_fmt = None
            if valid_fmt is not None:
                format_votes.append(valid_fmt)
    fmt_consensus = _categorical_consensus(format_votes, quorum=quorum)
    try:
        current_format = validate_book_format(current_book.format)
    except ValueError:
        current_format = None
    if fmt_consensus is not None and fmt_consensus[0] != current_format:
        suggestions.append(
            CommunityFieldSuggestion(
                field="format",
                suggested_value=fmt_consensus[0],
                support_count=fmt_consensus[1],
                total_votes=fmt_consensus[2],
            )
        )

    # 2. Literary form
    form_votes: list[str] = []
    for ov in unique_overrides:
        if ov.literary_form is not None:
            try:
                valid_form = validate_literary_form(ov.literary_form)
            except ValueError:
                valid_form = None
            if valid_form is not None:
                form_votes.append(valid_form)
    form_consensus = _categorical_consensus(form_votes, quorum=quorum)
    try:
        current_literary_form = validate_literary_form(current_book.literary_form)
    except ValueError:
        current_literary_form = None
    if form_consensus is not None and form_consensus[0] != current_literary_form:
        suggestions.append(
            CommunityFieldSuggestion(
                field="literary_form",
                suggested_value=form_consensus[0],
                support_count=form_consensus[1],
                total_votes=form_consensus[2],
            )
        )

    # 3. ISO language code
    language_votes: list[str] = []
    for ov in unique_overrides:
        if ov.language is not None:
            normalized_lang = normalize_language(ov.language)
            if normalized_lang is not None and len(normalized_lang) == 2:
                language_votes.append(normalized_lang)
    lang_consensus = _categorical_consensus(language_votes, quorum=quorum)
    current_lang = normalize_language(current_book.language)
    if lang_consensus is not None and lang_consensus[0] != current_lang:
        suggestions.append(
            CommunityFieldSuggestion(
                field="language",
                suggested_value=lang_consensus[0],
                support_count=lang_consensus[1],
                total_votes=lang_consensus[2],
            )
        )

    # 4. Canonical genres (exclude fallback-coerced "Other" unless explicitly submitted)
    genre_ballots: list[set[str]] = []
    for ov in unique_overrides:
        if ov.genres is not None:
            raw_lower = {g.strip().lower() for g in ov.genres if isinstance(g, str)}
            explicit_other = "other" in raw_lower
            canonical = normalize_genres(list(ov.genres), preserve_explicit_broad=True)
            filtered = [g for g in canonical if g != "Other" or explicit_other]
            if filtered:
                genre_ballots.append(set(filtered))
    if len(genre_ballots) >= quorum:
        total_genre_votes = len(genre_ballots)
        tag_counts: Counter[str] = Counter()
        for ballot in genre_ballots:
            for tag in ballot:
                tag_counts[tag] += 1
        agreed_genres = sorted(
            tag
            for tag, count in tag_counts.items()
            if count >= quorum and count * 2 > total_genre_votes
        )
        current_genres = set(
            normalize_genres(list(current_book.genres or ()), preserve_explicit_broad=True)
        )
        if agreed_genres and set(agreed_genres) != current_genres:
            min_support = min(tag_counts[tag] for tag in agreed_genres)
            suggestions.append(
                CommunityFieldSuggestion(
                    field="genres",
                    suggested_value=tuple(agreed_genres),
                    support_count=min_support,
                    total_votes=total_genre_votes,
                )
            )

    # 5. Median page count
    page_votes: list[int] = []
    for ov in unique_overrides:
        if ov.page_count is not None:
            try:
                valid_pages = validate_page_count(ov.page_count)
            except ValueError:
                valid_pages = None
            if valid_pages is not None:
                page_votes.append(valid_pages)
    page_consensus = _median_consensus(page_votes, quorum=quorum)
    if page_consensus is not None and page_consensus[0] != current_book.page_count:
        suggestions.append(
            CommunityFieldSuggestion(
                field="page_count",
                suggested_value=page_consensus[0],
                support_count=page_consensus[1],
                total_votes=page_consensus[2],
            )
        )

    # 6. Median audiobook duration
    duration_votes: list[int] = []
    for ov in unique_overrides:
        if ov.duration_minutes is not None:
            try:
                valid_duration = validate_duration_minutes(ov.duration_minutes)
            except ValueError:
                valid_duration = None
            if valid_duration is not None:
                duration_votes.append(valid_duration)
    duration_consensus = _median_consensus(duration_votes, quorum=quorum)
    if duration_consensus is not None and duration_consensus[0] != current_book.duration_minutes:
        suggestions.append(
            CommunityFieldSuggestion(
                field="duration_minutes",
                suggested_value=duration_consensus[0],
                support_count=duration_consensus[1],
                total_votes=duration_consensus[2],
            )
        )

    return CommunitySuggestions(quorum=quorum, suggestions=tuple(suggestions))
