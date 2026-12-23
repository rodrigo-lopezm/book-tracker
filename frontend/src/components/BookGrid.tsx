import type { ReadingStatus, UserBookResponse } from "../types/api";
import {
  FORMAT_LABELS,
  LITERARY_FORM_LABELS,
  STATUS_LABELS,
  STATUS_OPTIONS,
  formatAuthors,
  formatLengthBadge,
  formatProgressSummary,
} from "../utils/formatters";
import { BookCover } from "./BookCover";
import { StarRating } from "./StarRating";
import { getShelfBadgeClasses, getShelfDotClasses } from "../utils/shelves";

export interface BookGridProps {
  books: UserBookResponse[];
  pendingRecordIds: ReadonlySet<number>;
  onSelectBook: (book: UserBookResponse) => void;
  onQuickStatusChange: (book: UserBookResponse, status: ReadingStatus) => void;
  onQuickRatingChange: (book: UserBookResponse, rating: number | null) => void;
  onLogSession?: (book: UserBookResponse) => void;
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
  pendingRecordIds,
  onSelectBook,
  onQuickStatusChange,
  onQuickRatingChange,
  onLogSession,
}: BookGridProps) {
  return (
    <div
      data-testid="book-cover-grid"
      className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-gutter-lg items-stretch"
    >
      {books.map((item) => {
        const lengthBadge = formatLengthBadge(item.book);
        const isPending = pendingRecordIds.has(item.id);
        const overlayParts: string[] = [];
        if (item.book.format) {
          overlayParts.push(FORMAT_LABELS[item.book.format]);
        }
        if (lengthBadge) {
          overlayParts.push(lengthBadge);
        }
        const progress = item.progress ?? null;
        const progressSummary = progress ? formatProgressSummary(item.book, progress) : null;

        return (
          <article
            key={item.id}
            className="group min-w-0 flex flex-col rounded-md bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant overflow-hidden hover:border-light-primary dark:hover:border-dark-primary hover:-translate-y-0.5 hover:shadow-md transition-all duration-state-change ease-state-change"
          >
            {/* YouTube-style 16:9 thumbnail stage framing centered portrait 2:3 cover */}
            <button
              type="button"
              onClick={() => onSelectBook(item)}
              aria-label={`View details for ${item.book.title}`}
              className="relative aspect-video w-full bg-gradient-to-br from-light-surface-variant via-light-surface-container to-light-surface-container-high dark:from-dark-surface-container-high dark:via-dark-surface-container dark:to-dark-surface-container-lowest overflow-hidden flex items-center justify-center p-gutter-md focus:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-light-primary dark:focus-visible:ring-dark-primary"
            >
              <BookCover
                title={item.book.title}
                authors={item.book.authors}
                coverUrl={item.book.cover_url}
                variant="card"
                className="h-full max-h-full aspect-[2/3] rounded-sm shadow-sm transition-transform duration-surface-enter ease-surface-enter group-hover:scale-[1.03]"
                imgClassName="object-cover border border-light-outline-variant/80 dark:border-dark-outline-variant"
              />

              {/* Top-left Status Badge */}
              <span
                className={`absolute top-gutter-sm left-gutter-sm px-gutter-sm py-0.5 rounded-full font-label text-label-sm ${STATUS_BADGE_CLASSES[item.status]}`}
              >
                {STATUS_LABELS[item.status]}
              </span>

              {/* Top-right Lent Badge */}
              {item.lent_to && (
                <span
                  title={`Lent to ${item.lent_to}${item.lent_date ? ` (${item.lent_date})` : ""}`}
                  className="absolute top-gutter-sm right-gutter-sm inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-light-secondary-container/90 dark:bg-dark-secondary-container/90 text-light-on-secondary-container dark:text-dark-on-secondary-container font-label text-label-sm max-w-[140px] truncate"
                >
                  <span aria-hidden="true" className="material-symbols-outlined text-[13px] shrink-0">
                    outbound
                  </span>
                  <span className="truncate">Lent</span>
                </span>
              )}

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
                  {(item.shelves ?? []).slice(0, 2).map((shelf) => (
                    <span
                      key={`shelf-${shelf.id}`}
                      className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full border font-label text-label-sm ${getShelfBadgeClasses(shelf.color)}`}
                    >
                      <span
                        aria-hidden="true"
                        className={`w-1.5 h-1.5 rounded-full ${getShelfDotClasses(shelf.color)}`}
                      />
                      <span>{shelf.name}</span>
                    </span>
                  ))}
                  {item.rereads > 0 && (
                    <span className="font-mono text-mono-sm text-light-secondary dark:text-dark-secondary tabular-nums">
                      ↻ {item.rereads}
                    </span>
                  )}
                </div>

                {/* Compact Reading Progress & Quick "+ Session" Shortcut */}
                {item.status === "reading" && (
                  <div className="mt-gutter-xs pt-gutter-xs flex flex-col gap-1.5">
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums truncate">
                        {progressSummary ?? "No sessions yet"}
                      </span>
                      {onLogSession && (
                        <button
                          type="button"
                          onClick={(event) => {
                            event.stopPropagation();
                            onLogSession(item);
                          }}
                          aria-label={`Log session for ${item.book.title}`}
                          className="shrink-0 inline-flex items-center gap-0.5 px-2 py-0.5 rounded-full bg-light-surface-variant dark:bg-dark-surface-variant text-light-primary dark:text-dark-primary hover:bg-light-primary hover:text-light-on-primary dark:hover:bg-dark-primary dark:hover:text-dark-on-primary active:scale-95 font-label text-label-sm transition-all duration-state-change"
                        >
                          <span aria-hidden="true" className="material-symbols-outlined text-[14px]">
                            add
                          </span>
                          <span>Session</span>
                        </button>
                      )}
                    </div>
                    {progress && progress.progress_percent !== null && (
                      <div
                        role="progressbar"
                        aria-label={`Reading progress for ${item.book.title}`}
                        aria-valuenow={Math.round(progress.progress_percent)}
                        aria-valuemin={0}
                        aria-valuemax={100}
                        className="h-1.5 w-full rounded-full bg-light-surface-container-high dark:bg-dark-surface-container-high overflow-hidden"
                      >
                        <div
                          className="h-full rounded-full bg-light-primary dark:bg-dark-primary transition-all duration-progress-fill ease-progress-fill"
                          style={{
                            width: `${Math.min(100, Math.max(0, progress.progress_percent))}%`,
                          }}
                        />
                      </div>
                    )}
                  </div>
                )}
              </div>

              {/* Inline Controls Footer */}
              <div className="flex flex-nowrap items-center justify-between gap-2 pt-gutter-sm border-t border-light-surface-container-high dark:border-dark-outline-variant min-w-0">
                <select
                  aria-label={`Reading status for ${item.book.title}`}
                  value={item.status}
                  disabled={isPending}
                  title="Update reading status"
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
                  disabled={isPending}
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
