import type {
  BookFormat,
  BookResponse,
  CatalogSource,
  LiteraryForm,
  ReadingStatus,
  UserBookSortField,
} from "../types/api";

export const STATUS_OPTIONS: readonly ReadingStatus[] = [
  "reading",
  "to_read",
  "completed",
  "abandoned",
] as const;

export const STATUS_LABELS: Record<ReadingStatus, string> = {
  reading: "Currently Reading",
  to_read: "Up Next",
  completed: "Completed",
  abandoned: "Abandoned",
};

export const FORMAT_OPTIONS: readonly BookFormat[] = [
  "paperback",
  "hardcover",
  "ebook",
  "audiobook",
  "other",
] as const;

export const FORMAT_LABELS: Record<BookFormat, string> = {
  paperback: "Paperback",
  hardcover: "Hardcover",
  ebook: "E-book",
  audiobook: "Audiobook",
  other: "Other",
};

export const LITERARY_FORM_OPTIONS: readonly LiteraryForm[] = [
  "novel",
  "short_stories",
  "poetry",
  "essay",
  "drama",
  "graphic_novel",
  "biography",
  "non_fiction",
  "other",
] as const;

export const LITERARY_FORM_LABELS: Record<LiteraryForm, string> = {
  novel: "Novel",
  short_stories: "Short Stories",
  poetry: "Poetry",
  essay: "Essay",
  drama: "Drama",
  graphic_novel: "Graphic Novel",
  biography: "Biography",
  non_fiction: "Non-Fiction",
  other: "Other",
};

/** Canonical genre buckets matching src/core/normalizers.py. */
export const CANONICAL_GENRES: readonly string[] = [
  "Classics",
  "Fantasy",
  "Fiction",
  "Finance & Business",
  "History & Biography",
  "Horror & Dark",
  "Mystery & Thriller",
  "Non-Fiction",
  "Romance",
  "Science Fiction",
  "Technology",
  "Young Adult",
  "Other",
] as const;

export const SOURCE_LABELS: Record<CatalogSource, string> = {
  open_library: "Open Library",
  google_books: "Google Books",
  manual: "Manual entry",
};

export const SORT_FIELD_LABELS: Record<UserBookSortField, string> = {
  title: "Title",
  author: "Author",
  rating: "Rating",
  status: "Status",
  read_date: "Read Date",
  publish_date: "Published",
  rereads: "Rereads",
  created_at: "Date Added",
};

export function formatDuration(minutes: number): string {
  const hours = Math.floor(minutes / 60);
  const mins = minutes % 60;
  if (hours > 0 && mins > 0) {
    return `${hours}h ${mins}m`;
  }
  if (hours > 0) {
    return `${hours}h`;
  }
  return `${mins}m`;
}

export function formatLengthBadge(book: BookResponse): string | null {
  if (book.duration_minutes !== null) {
    return formatDuration(book.duration_minutes);
  }
  if (book.page_count !== null) {
    return `${book.page_count} pp.`;
  }
  return null;
}

export function formatEditionMeta(book: BookResponse): string {
  const parts: string[] = [];
  if (book.format) {
    parts.push(FORMAT_LABELS[book.format]);
  }
  const length = formatLengthBadge(book);
  if (length) {
    parts.push(length);
  }
  if (book.language) {
    parts.push(book.language.toUpperCase());
  }
  return parts.join(" · ");
}

export function formatAuthors(authors: string[]): string {
  return authors.length > 0 ? authors.join(", ") : "Unknown author";
}

/** Format a 0–10 half-star integer rating on the 0–5 star scale (e.g. 9 -> "4.5", 10 -> "5", 0 -> "0"). */
export function formatStarValue(rating: number): string {
  return rating % 2 === 0 ? String(rating / 2) : (rating / 2).toFixed(1);
}

/** Format a 0–10 half-star integer rating as "<stars>/5" (e.g. "4.5/5", "5/5", "0/5"). */
export function formatRatingOutOfFive(rating: number): string {
  return `${formatStarValue(rating)}/5`;
}

/** Format an average 0–10 rating on the 0–5 star scale (e.g. 9.0 -> "4.5", 9.5 -> "4.75", 10.0 -> "5.0"). */
export function formatAverageStars(averageRating: number): string {
  return (averageRating / 2).toFixed(2).replace(/0$/, "");
}

export function formatProgressSummary(
  book: Pick<BookResponse, "format" | "page_count" | "duration_minutes">,
  progress: {
    session_count: number;
    latest_page: number | null;
    latest_chapter: string | null;
    total_pages_logged: number;
    total_minutes_logged: number;
    progress_percent: number | null;
  },
): string {
  const parts: string[] = [];
  if (book.format === "audiobook") {
    if (progress.total_minutes_logged > 0) {
      parts.push(
        book.duration_minutes !== null
          ? `${formatDuration(progress.total_minutes_logged)} / ${formatDuration(book.duration_minutes)}`
          : formatDuration(progress.total_minutes_logged),
      );
    }
  } else if (progress.latest_page !== null) {
    parts.push(
      book.page_count !== null
        ? `p. ${progress.latest_page} / ${book.page_count}`
        : `p. ${progress.latest_page}`,
    );
  } else if (progress.total_pages_logged > 0) {
    parts.push(
      book.page_count !== null
        ? `${progress.total_pages_logged} / ${book.page_count} pp.`
        : `${progress.total_pages_logged} pp. logged`,
    );
  } else if (progress.total_minutes_logged > 0) {
    parts.push(formatDuration(progress.total_minutes_logged));
  }

  if (progress.progress_percent !== null) {
    parts.push(`${Math.round(progress.progress_percent)}%`);
  } else if (parts.length === 0 && progress.latest_chapter) {
    parts.push(progress.latest_chapter);
  } else if (parts.length === 0) {
    parts.push(
      `${progress.session_count} ${progress.session_count === 1 ? "session" : "sessions"}`,
    );
  }

  return parts.join(" · ");
}

const SHORT_MONTHS = [
  "Jan",
  "Feb",
  "Mar",
  "Apr",
  "May",
  "Jun",
  "Jul",
  "Aug",
  "Sep",
  "Oct",
  "Nov",
  "Dec",
];

/** Formats an ISO YYYY-MM-DD session date as a readable editorial date (e.g., "Dec 13, 2026"). */
export function formatSessionDate(isoDate: string | null | undefined): string {
  if (!isoDate) {
    return "—";
  }
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(isoDate.trim());
  if (!match) {
    return isoDate;
  }
  const year = Number(match[1]);
  const monthIndex = Number(match[2]) - 1;
  const day = Number(match[3]);
  const monthLabel = SHORT_MONTHS[monthIndex];
  if (!monthLabel || day < 1 || day > 31) {
    return isoDate;
  }
  return `${monthLabel} ${day}, ${year}`;
}
