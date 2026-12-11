import type { BookFormat, LiteraryForm, ReadingStatus } from "../types/api";
import { type LibraryFilters, countActiveFilters } from "../utils/filters";
import {
  CANONICAL_GENRES,
  FORMAT_LABELS,
  FORMAT_OPTIONS,
  LITERARY_FORM_LABELS,
  LITERARY_FORM_OPTIONS,
  STATUS_LABELS,
  STATUS_OPTIONS,
  formatStarValue,
} from "../utils/formatters";

export interface FilterBarProps {
  filters: LibraryFilters;
  showStatusFilter: boolean;
  hasSearchQuery: boolean;
  onChange: (next: LibraryFilters) => void;
  onClearAll: () => void;
}

const MIN_RATING_OPTIONS: readonly number[] = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10] as const;

const SELECT_CLASSES =
  "rounded-full bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant pl-gutter-md pr-7 py-1.5 font-label text-label-md text-light-on-surface dark:text-dark-on-surface focus:border-light-primary dark:focus:border-dark-primary focus:ring-0";

export function FilterBar({
  filters,
  showStatusFilter,
  hasSearchQuery,
  onChange,
  onClearAll,
}: FilterBarProps) {
  const activeCount = countActiveFilters(filters, showStatusFilter, hasSearchQuery);

  return (
    <section
      aria-label="Filter library"
      data-testid="library-filter-bar"
      className="rounded-md bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant p-gutter-sm md:p-gutter-md flex flex-wrap items-center gap-gutter-sm"
    >
      {/* Genre */}
      <div className="flex items-center">
        <label htmlFor="filter-genre" className="sr-only">
          Filter by genre
        </label>
        <select
          id="filter-genre"
          aria-label="Filter by genre"
          value={filters.genre}
          onChange={(event) => onChange({ ...filters, genre: event.target.value })}
          className={SELECT_CLASSES}
        >
          <option value="">All genres</option>
          {CANONICAL_GENRES.map((genre) => (
            <option key={genre} value={genre}>
              {genre}
            </option>
          ))}
        </select>
      </div>

      {/* Min Rating (0-5★ in 0.5★ steps -> 0-10) */}
      <div className="flex items-center">
        <label htmlFor="filter-min-rating" className="sr-only">
          Filter by minimum rating
        </label>
        <select
          id="filter-min-rating"
          aria-label="Filter by minimum rating"
          value={filters.minRating === null ? "" : String(filters.minRating)}
          onChange={(event) => {
            const raw = event.target.value;
            onChange({
              ...filters,
              minRating: raw === "" ? null : Number.parseInt(raw, 10),
            });
          }}
          className={SELECT_CLASSES}
        >
          <option value="">Any rating</option>
          {MIN_RATING_OPTIONS.map((value) => (
            <option key={value} value={String(value)}>
              {value === 10 ? "5 ★" : `${formatStarValue(value)} ★ & up`}
            </option>
          ))}
        </select>
      </div>

      {/* Author */}
      <div className="flex items-center">
        <label htmlFor="filter-author" className="sr-only">
          Filter by author
        </label>
        <input
          id="filter-author"
          type="text"
          aria-label="Filter by author"
          placeholder="Author..."
          value={filters.author}
          onChange={(event) => onChange({ ...filters, author: event.target.value })}
          className="w-36 sm:w-44 rounded-full bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant px-gutter-md py-1.5 font-body text-label-md text-light-on-surface dark:text-dark-on-surface placeholder:text-light-on-surface-variant dark:placeholder:text-dark-on-surface-variant focus:border-light-primary dark:focus:border-dark-primary focus:ring-0"
        />
      </div>

      {/* Format */}
      <div className="flex items-center">
        <label htmlFor="filter-format" className="sr-only">
          Filter by format
        </label>
        <select
          id="filter-format"
          aria-label="Filter by format"
          value={filters.format}
          onChange={(event) =>
            onChange({ ...filters, format: event.target.value as BookFormat | "" })
          }
          className={SELECT_CLASSES}
        >
          <option value="">All formats</option>
          {FORMAT_OPTIONS.map((format) => (
            <option key={format} value={format}>
              {FORMAT_LABELS[format]}
            </option>
          ))}
        </select>
      </div>

      {/* Literary Form */}
      <div className="flex items-center">
        <label htmlFor="filter-literary-form" className="sr-only">
          Filter by literary form
        </label>
        <select
          id="filter-literary-form"
          aria-label="Filter by literary form"
          value={filters.literaryForm}
          onChange={(event) =>
            onChange({
              ...filters,
              literaryForm: event.target.value as LiteraryForm | "",
            })
          }
          className={SELECT_CLASSES}
        >
          <option value="">All forms</option>
          {LITERARY_FORM_OPTIONS.map((form) => (
            <option key={form} value={form}>
              {LITERARY_FORM_LABELS[form]}
            </option>
          ))}
        </select>
      </div>

      {/* Status (Library shelf only) */}
      {showStatusFilter && (
        <div className="flex items-center">
          <label htmlFor="filter-status" className="sr-only">
            Filter by reading status
          </label>
          <select
            id="filter-status"
            aria-label="Filter by reading status"
            value={filters.status}
            onChange={(event) =>
              onChange({ ...filters, status: event.target.value as ReadingStatus | "" })
            }
            className={SELECT_CLASSES}
          >
            <option value="">All statuses</option>
            {STATUS_OPTIONS.map((statusOption) => (
              <option key={statusOption} value={statusOption}>
                {STATUS_LABELS[statusOption]}
              </option>
            ))}
          </select>
        </div>
      )}

      {/* Active filter count + Clear button */}
      {activeCount > 0 && (
        <button
          type="button"
          onClick={onClearAll}
          className="ml-auto inline-flex items-center gap-1 px-gutter-md py-1.5 rounded-full bg-light-surface-variant dark:bg-dark-surface-variant text-light-primary dark:text-dark-primary hover:bg-light-primary hover:text-light-on-primary dark:hover:bg-dark-primary dark:hover:text-dark-on-primary font-label text-label-md transition-colors duration-state-change"
        >
          <span aria-hidden="true" className="material-symbols-outlined text-[16px]">
            filter_alt_off
          </span>
          <span>Clear filters ({activeCount})</span>
        </button>
      )}
    </section>
  );
}
