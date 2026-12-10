import { safeCoverUrl } from "../config";
import type { ReadingStatus, UserBookResponse } from "../types/api";
import {
  FORMAT_LABELS,
  LITERARY_FORM_LABELS,
  STATUS_LABELS,
  STATUS_OPTIONS,
  formatAuthors,
  formatLengthBadge,
} from "../utils/formatters";
import { StarRating } from "./StarRating";

export interface BookGridProps {
  books: UserBookResponse[];
  pendingIsbns: ReadonlySet<string>;
  onSelectBook: (book: UserBookResponse) => void;
  onQuickStatusChange: (book: UserBookResponse, status: ReadingStatus) => void;
  onQuickRatingChange: (book: UserBookResponse, rating: number | null) => void;
}

const STATUS_BADGE_CLASSES: Record<ReadingStatus, string> = {
  reading:
    "bg-light-primary dark:bg-dark-primary text-light-on-primary dark:text-dark-on-primary",
  to_read:
    "bg-light-surface-container-lowest/95 dark:bg-dark-surface-container-highest/95 text-light-on-surface dark:text-dark-on-surface border border-light-outline-variant dark:border-dark-outline-variant",
  completed:
    "bg-light-primary-container dark:bg-dark-primary-container text-light-on-primary-container dark:text-dark-on-primary-container",
  abandoned:
    "bg-light-tertiary-container dark:bg-dark-tertiary-container text-light-on-tertiary-container dark:text-dark-on-tertiary-container",
};

export function BookGrid({
  books,
  pendingIsbns,
  onSelectBook,
  onQuickStatusChange,
  onQuickRatingChange,
}: BookGridProps) {
  return (
    <div
      data-testid="book-cover-grid"
      className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-gutter-lg items-stretch"
    >
      {books.map((item) => {
        const cover = safeCoverUrl(item.book.cover_url);
        const lengthBadge = formatLengthBadge(item.book);
        const canEditInline = item.book.isbn !== null;
        const isPending = item.book.isbn !== null && pendingIsbns.has(item.book.isbn);
        const overlayParts: string[] = [];
        if (item.book.format) {
          overlayParts.push(FORMAT_LABELS[item.book.format]);
        }
        if (lengthBadge) {
          overlayParts.push(lengthBadge);
        }

        return (
          <article
            key={item.id}
            className="group min-w-0 flex flex-col rounded-md bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant overflow-hidden hover:border-light-primary dark:hover:border-dark-primary transition-colors duration-state-change ease-state-change"
          >
            {/* YouTube-style 16:9 thumbnail stage framing centered portrait 2:3 cover */}
            <button
              type="button"
              onClick={() => onSelectBook(item)}
              aria-label={`View details for ${item.book.title}`}
              className="relative aspect-video w-full bg-gradient-to-br from-light-surface-variant via-light-surface-container to-light-surface-container-high dark:from-dark-surface-container-high dark:via-dark-surface-container dark:to-dark-surface-container-lowest overflow-hidden flex items-center justify-center p-gutter-md focus:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-light-primary dark:focus-visible:ring-dark-primary"
            >
              {cover ? (
                <img
                  src={cover}
                  alt={`Cover of ${item.book.title}`}
                  loading="lazy"
                  className="h-full max-h-full aspect-[2/3] object-cover rounded-sm border border-light-outline-variant/80 dark:border-dark-outline-variant shadow-sm transition-transform duration-surface-enter ease-surface-enter group-hover:scale-[1.03]"
                />
              ) : (
                <div className="h-full aspect-[2/3] rounded-sm bg-light-surface-container-lowest dark:bg-dark-surface-container-high border border-light-outline-variant dark:border-dark-outline-variant flex flex-col items-center justify-center gap-gutter-xs px-gutter-sm text-center">
                  <span
                    aria-hidden="true"
                    className="material-symbols-outlined text-[28px] text-light-primary dark:text-dark-primary"
                  >
                    menu_book
                  </span>
                  <span className="font-headline text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant line-clamp-2">
                    {item.book.title}
                  </span>
                </div>
              )}

              {/* Top-left Status Badge */}
              <span
                className={`absolute top-gutter-sm left-gutter-sm px-gutter-sm py-0.5 rounded-full font-label text-label-sm ${STATUS_BADGE_CLASSES[item.status]}`}
              >
                {STATUS_LABELS[item.status]}
              </span>

              {/* Bottom-right Format / Length Mono Badge */}
              {overlayParts.length > 0 && (
                <span className="absolute bottom-gutter-sm right-gutter-sm px-gutter-sm py-0.5 rounded bg-light-inverse-surface/90 dark:bg-dark-surface-container-highest/95 text-light-inverse-on-surface dark:text-dark-on-surface font-mono text-mono-sm tabular-nums">
                  {overlayParts.join(" · ")}
                </span>
              )}
            </button>

            {/* Card Body */}
            <div className="min-w-0 p-gutter-md flex flex-col justify-between flex-1 gap-gutter-md">
              <div className="min-w-0 flex flex-col gap-gutter-xs">
                <button
                  type="button"
                  onClick={() => onSelectBook(item)}
                  className="text-left focus:outline-none focus-visible:underline"
                >
                  <h3 className="font-headline text-title-lg text-light-on-surface dark:text-dark-on-surface group-hover:text-light-primary dark:group-hover:text-dark-primary transition-colors duration-state-change line-clamp-2">
                    {item.book.title}
                  </h3>
                </button>
                <p className="font-body text-body-md text-light-on-surface-variant dark:text-dark-on-surface-variant truncate">
                  {formatAuthors(item.book.authors)}
                </p>

                {/* Metadata chips (literary form, genres, language, rereads) */}
                <div className="flex flex-wrap items-center gap-gutter-xs pt-gutter-xs">
                  {item.book.literary_form && (
                    <span className="px-gutter-sm py-0.5 rounded-full bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                      {LITERARY_FORM_LABELS[item.book.literary_form]}
                    </span>
                  )}
                  {(item.book.genres ?? []).slice(0, 2).map((genre) => (
                    <span
                      key={genre}
                      className="px-gutter-sm py-0.5 rounded-full bg-light-surface-variant/70 dark:bg-dark-surface-variant/70 font-label text-label-sm text-light-primary dark:text-dark-primary"
                    >
                      {genre}
                    </span>
                  ))}
                  {item.rereads > 0 && (
                    <span className="font-mono text-mono-sm text-light-secondary dark:text-dark-secondary tabular-nums">
                      ↻ {item.rereads}
                    </span>
                  )}
                </div>
              </div>

              {/* Inline Controls Footer */}
              <div className="flex flex-nowrap items-center justify-between gap-2 pt-gutter-sm border-t border-light-surface-container-high dark:border-dark-outline-variant min-w-0">
                <select
                  aria-label={`Reading status for ${item.book.title}`}
                  value={item.status}
                  disabled={!canEditInline || isPending}
                  title={
                    canEditInline
                      ? "Update reading status"
                      : "Inline updates require an ISBN (ID-based editing coming in 6.3)"
                  }
                  onChange={(event) =>
                    onQuickStatusChange(item, event.target.value as ReadingStatus)
                  }
                  className="min-w-0 flex-1 max-w-[148px] truncate rounded-full bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant pl-2.5 pr-6 py-1 font-label text-label-sm text-light-on-surface dark:text-dark-on-surface focus:border-light-primary dark:focus:border-dark-primary focus:ring-0 disabled:opacity-50"
                >
                  {STATUS_OPTIONS.map((statusOption) => (
                    <option key={statusOption} value={statusOption}>
                      {STATUS_LABELS[statusOption]}
                    </option>
                  ))}
                </select>

                <StarRating
                  value={item.rating}
                  disabled={!canEditInline || isPending}
                  labelPrefix={`Rating for ${item.book.title}`}
                  onChange={(nextRating) => onQuickRatingChange(item, nextRating)}
                />
              </div>
            </div>
          </article>
        );
      })}
    </div>
  );
}
