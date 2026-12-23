import type {
  ReadingStatus,
  SortDirection,
  UserBookResponse,
  UserBookSortField,
} from "../types/api";
import {
  STATUS_LABELS,
  STATUS_OPTIONS,
  formatAuthors,
  formatEditionMeta,
  formatProgressSummary,
} from "../utils/formatters";
import { BookCover } from "./BookCover";
import { StarRating } from "./StarRating";
import { getShelfBadgeClasses } from "../utils/shelves";

export interface BookTableProps {
  books: UserBookResponse[];
  sortBy: UserBookSortField;
  sortDir: SortDirection;
  pendingRecordIds: ReadonlySet<number>;
  onSortChange: (field: UserBookSortField) => void;
  onSelectBook: (book: UserBookResponse) => void;
  onQuickStatusChange: (book: UserBookResponse, status: ReadingStatus) => void;
  onQuickRatingChange: (book: UserBookResponse, rating: number | null) => void;
  onLogSession?: (book: UserBookResponse) => void;
}

interface ColumnDef {
  field: UserBookSortField;
  label: string;
  align?: "left" | "right";
  hideClass?: string;
}

const SORTABLE_COLUMNS: ColumnDef[] = [
  { field: "title", label: "Title" },
  { field: "author", label: "Author", hideClass: "hidden md:table-cell" },
  { field: "status", label: "Status" },
  { field: "rating", label: "Rating" },
  { field: "rereads", label: "Rereads", align: "right", hideClass: "hidden lg:table-cell" },
  { field: "read_date", label: "Read Date", hideClass: "hidden xl:table-cell" },
  { field: "publish_date", label: "Published", hideClass: "hidden xl:table-cell" },
];

export function BookTable({
  books,
  sortBy,
  sortDir,
  pendingRecordIds,
  onSortChange,
  onSelectBook,
  onQuickStatusChange,
  onQuickRatingChange,
  onLogSession,
}: BookTableProps) {
  return (
    <div
      data-testid="book-sortable-table"
      className="rounded-md bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant overflow-x-auto"
    >
      <table className="w-full border-collapse text-left">
        <thead>
          <tr className="border-b border-light-outline-variant dark:border-dark-outline-variant bg-light-surface-container-low dark:bg-dark-surface-container">
            {SORTABLE_COLUMNS.map((col) => {
              const isActive = sortBy === col.field;
              const ariaSort: "ascending" | "descending" | "none" = isActive
                ? sortDir === "asc"
                  ? "ascending"
                  : "descending"
                : "none";

              return (
                <th
                  key={col.field}
                  scope="col"
                  aria-sort={ariaSort}
                  className={`px-3 xl:px-gutter-md py-gutter-sm font-label text-label-md text-light-on-surface-variant dark:text-dark-on-surface-variant whitespace-nowrap ${col.hideClass ?? ""} ${
                    col.align === "right" ? "text-right" : "text-left"
                  }`}
                >
                  <button
                    type="button"
                    onClick={() => onSortChange(col.field)}
                    className={`inline-flex items-center gap-1 hover:text-light-primary dark:hover:text-dark-primary transition-colors duration-state-change ${
                      isActive ? "text-light-primary dark:text-dark-primary font-semibold" : ""
                    }`}
                  >
                    <span>{col.label}</span>
                    <span
                      aria-hidden="true"
                      className="material-symbols-outlined text-[16px]"
                    >
                      {isActive
                        ? sortDir === "asc"
                          ? "arrow_upward"
                          : "arrow_downward"
                        : "unfold_more"}
                    </span>
                  </button>
                </th>
              );
            })}
            <th scope="col" className="px-3 xl:px-gutter-md py-gutter-sm text-right">
              <span className="sr-only">Actions</span>
            </th>
          </tr>
        </thead>

        <tbody className="divide-y divide-light-surface-container-high dark:divide-dark-outline-variant">
          {books.map((item) => {
            const editionMeta = formatEditionMeta(item.book);
            const isPending = pendingRecordIds.has(item.id);
            const progress = item.progress ?? null;
            const progressSummary =
              item.status === "reading" && progress
                ? formatProgressSummary(item.book, progress)
                : null;

            return (
              <tr
                key={item.id}
                className="hover:bg-light-surface-container-low/70 dark:hover:bg-dark-surface-container/70 transition-colors duration-state-change"
              >
                {/* Title + compact cover */}
                <td className="px-3 xl:px-gutter-md py-gutter-sm max-w-[240px] xl:max-w-xs">
                  <button
                    type="button"
                    onClick={() => onSelectBook(item)}
                    className="flex items-center gap-gutter-sm text-left group w-full focus:outline-none focus-visible:underline"
                  >
                    <BookCover
                      title={item.book.title}
                      authors={item.book.authors}
                      coverUrl={item.book.cover_url}
                      variant="compact"
                      className="w-8 h-12 rounded-sm shrink-0 group-hover:scale-[1.04] transition-transform duration-state-change"
                      imgClassName="object-cover border border-light-outline-variant dark:border-dark-outline-variant"
                    />
                    <div className="min-w-0">
                      <p className="font-headline text-title-md text-light-on-surface dark:text-dark-on-surface group-hover:text-light-primary dark:group-hover:text-dark-primary truncate">
                        {item.book.title}
                      </p>
                      <p className="md:hidden font-body text-label-md text-light-on-surface-variant dark:text-dark-on-surface-variant truncate">
                        {formatAuthors(item.book.authors)}
                      </p>
                      {editionMeta && (
                        <p className="font-mono text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums truncate">
                          {editionMeta}
                        </p>
                      )}
                      {progressSummary && (
                        <p className="font-mono text-label-sm text-light-primary dark:text-dark-primary tabular-nums truncate">
                          {progressSummary}
                        </p>
                      )}
                      {(item.lent_to || (item.shelves && item.shelves.length > 0)) && (
                        <div className="flex flex-wrap items-center gap-1 pt-0.5">
                          {item.lent_to && (
                            <span
                              title={`Lent to ${item.lent_to}${item.lent_date ? ` (${item.lent_date})` : ""}`}
                              className="inline-flex items-center gap-0.5 px-1.5 py-0.5 rounded-full bg-light-secondary-container/40 dark:bg-dark-secondary-container/45 font-label text-[11px] text-light-secondary dark:text-dark-secondary"
                            >
                              Lent · {item.lent_to}
                            </span>
                          )}
                          {(item.shelves ?? []).slice(0, 2).map((shelf) => (
                            <span
                              key={`table-shelf-${shelf.id}`}
                              className={`px-1.5 py-0.5 rounded-full border font-label text-[11px] ${getShelfBadgeClasses(shelf.color)}`}
                            >
                              {shelf.name}
                            </span>
                          ))}
                        </div>
                      )}
                    </div>
                  </button>
                </td>

                {/* Author */}
                <td className="hidden md:table-cell px-3 xl:px-gutter-md py-gutter-sm font-body text-body-md text-light-on-surface-variant dark:text-dark-on-surface-variant max-w-[160px] xl:max-w-[200px] truncate">
                  {formatAuthors(item.book.authors)}
                </td>

                {/* Inline Status */}
                <td className="px-3 xl:px-gutter-md py-gutter-sm whitespace-nowrap">
                  <select
                    aria-label={`Reading status for ${item.book.title}`}
                    value={item.status}
                    disabled={isPending}
                    title="Update reading status"
                    onChange={(event) =>
                      onQuickStatusChange(item, event.target.value as ReadingStatus)
                    }
                    className="rounded-full bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant pl-gutter-sm pr-7 py-1 font-label text-label-sm text-light-on-surface dark:text-dark-on-surface focus:border-light-primary dark:focus:border-dark-primary focus:ring-0 disabled:opacity-50"
                  >
                    {STATUS_OPTIONS.map((statusOption) => (
                      <option key={statusOption} value={statusOption}>
                        {STATUS_LABELS[statusOption]}
                      </option>
                    ))}
                  </select>
                </td>

                {/* Inline Rating */}
                <td className="px-3 xl:px-gutter-md py-gutter-sm whitespace-nowrap w-[140px] min-w-[140px]">
                  <StarRating
                    value={item.rating}
                    disabled={isPending}
                    labelPrefix={`Rating for ${item.book.title}`}
                    onChange={(nextRating) => onQuickRatingChange(item, nextRating)}
                  />
                </td>

                {/* Rereads */}
                <td className="hidden lg:table-cell px-3 xl:px-gutter-md py-gutter-sm text-right font-mono text-mono-sm text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums">
                  {item.rereads}
                </td>

                {/* Read Date */}
                <td className="hidden xl:table-cell px-3 xl:px-gutter-md py-gutter-sm font-mono text-mono-sm text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums whitespace-nowrap">
                  {item.read_date ?? "—"}
                </td>

                {/* Published */}
                <td className="hidden xl:table-cell px-3 xl:px-gutter-md py-gutter-sm font-mono text-mono-sm text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums whitespace-nowrap">
                  {item.book.publish_date ?? "—"}
                </td>

                {/* Actions */}
                <td className="px-3 xl:px-gutter-md py-gutter-sm text-right whitespace-nowrap">
                  <div className="inline-flex items-center justify-end gap-1.5">
                    {item.status === "reading" && onLogSession && (
                      <button
                        type="button"
                        onClick={() => onLogSession(item)}
                        aria-label={`Log session for ${item.book.title}`}
                        className="inline-flex items-center gap-0.5 px-gutter-sm py-1 rounded-full bg-light-surface-variant dark:bg-dark-surface-variant text-light-primary dark:text-dark-primary hover:bg-light-primary hover:text-light-on-primary dark:hover:bg-dark-primary dark:hover:text-dark-on-primary active:scale-95 font-label text-label-sm transition-all duration-state-change"
                      >
                        <span aria-hidden="true" className="material-symbols-outlined text-[14px]">
                          add
                        </span>
                        <span>Session</span>
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={() => onSelectBook(item)}
                      aria-label={`Open details for ${item.book.title}`}
                      className="inline-flex items-center gap-1 px-gutter-sm py-1 rounded-full bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant text-light-on-surface-variant dark:text-dark-on-surface-variant hover:border-light-primary dark:hover:border-dark-primary hover:text-light-primary dark:hover:text-dark-primary active:scale-95 font-label text-label-sm transition-all duration-state-change"
                    >
                      <span>Details</span>
                    </button>
                  </div>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
