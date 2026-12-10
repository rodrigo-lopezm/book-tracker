import { safeCoverUrl } from "../config";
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
} from "../utils/formatters";
import { StarRating } from "./StarRating";

export interface BookTableProps {
  books: UserBookResponse[];
  sortBy: UserBookSortField;
  sortDir: SortDirection;
  pendingIsbns: ReadonlySet<string>;
  onSortChange: (field: UserBookSortField) => void;
  onSelectBook: (book: UserBookResponse) => void;
  onQuickStatusChange: (book: UserBookResponse, status: ReadingStatus) => void;
  onQuickRatingChange: (book: UserBookResponse, rating: number | null) => void;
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
  pendingIsbns,
  onSortChange,
  onSelectBook,
  onQuickStatusChange,
  onQuickRatingChange,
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
                  className={`px-gutter-md py-gutter-sm font-label text-label-md text-light-on-surface-variant dark:text-dark-on-surface-variant whitespace-nowrap ${col.hideClass ?? ""} ${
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
            <th scope="col" className="px-gutter-md py-gutter-sm text-right">
              <span className="sr-only">Actions</span>
            </th>
          </tr>
        </thead>

        <tbody className="divide-y divide-light-surface-container-high dark:divide-dark-outline-variant">
          {books.map((item) => {
            const cover = safeCoverUrl(item.book.cover_url);
            const editionMeta = formatEditionMeta(item.book);
            const canEditInline = item.book.isbn !== null;
            const isPending = item.book.isbn !== null && pendingIsbns.has(item.book.isbn);

            return (
              <tr
                key={item.id}
                className="hover:bg-light-surface-container-low/70 dark:hover:bg-dark-surface-container/70 transition-colors duration-state-change"
              >
                {/* Title + compact cover */}
                <td className="px-gutter-md py-gutter-sm max-w-xs">
                  <button
                    type="button"
                    onClick={() => onSelectBook(item)}
                    className="flex items-center gap-gutter-sm text-left group w-full focus:outline-none focus-visible:underline"
                  >
                    <div className="w-8 h-12 rounded-sm overflow-hidden bg-light-surface-container dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant shrink-0 flex items-center justify-center">
                      {cover ? (
                        <img
                          src={cover}
                          alt={`Cover of ${item.book.title}`}
                          loading="lazy"
                          className="w-full h-full object-cover"
                        />
                      ) : (
                        <span
                          aria-hidden="true"
                          className="material-symbols-outlined text-[16px] text-light-on-surface-variant dark:text-dark-on-surface-variant"
                        >
                          book_2
                        </span>
                      )}
                    </div>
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
                    </div>
                  </button>
                </td>

                {/* Author */}
                <td className="hidden md:table-cell px-gutter-md py-gutter-sm font-body text-body-md text-light-on-surface-variant dark:text-dark-on-surface-variant max-w-[200px] truncate">
                  {formatAuthors(item.book.authors)}
                </td>

                {/* Inline Status */}
                <td className="px-gutter-md py-gutter-sm whitespace-nowrap">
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
                <td className="px-gutter-md py-gutter-sm whitespace-nowrap w-[140px] min-w-[140px]">
                  <StarRating
                    value={item.rating}
                    disabled={!canEditInline || isPending}
                    labelPrefix={`Rating for ${item.book.title}`}
                    onChange={(nextRating) => onQuickRatingChange(item, nextRating)}
                  />
                </td>

                {/* Rereads */}
                <td className="hidden lg:table-cell px-gutter-md py-gutter-sm text-right font-mono text-mono-sm text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums">
                  {item.rereads}
                </td>

                {/* Read Date */}
                <td className="hidden xl:table-cell px-gutter-md py-gutter-sm font-mono text-mono-sm text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums whitespace-nowrap">
                  {item.read_date ?? "—"}
                </td>

                {/* Published */}
                <td className="hidden xl:table-cell px-gutter-md py-gutter-sm font-mono text-mono-sm text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums whitespace-nowrap">
                  {item.book.publish_date ?? "—"}
                </td>

                {/* Open Details */}
                <td className="px-gutter-md py-gutter-sm text-right whitespace-nowrap">
                  <button
                    type="button"
                    onClick={() => onSelectBook(item)}
                    aria-label={`Open details for ${item.book.title}`}
                    className="inline-flex items-center gap-1 px-gutter-sm py-1 rounded-full bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant text-light-on-surface-variant dark:text-dark-on-surface-variant hover:border-light-primary dark:hover:border-dark-primary hover:text-light-primary dark:hover:text-dark-primary font-label text-label-sm transition-colors duration-state-change"
                  >
                    <span>Details</span>
                  </button>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
