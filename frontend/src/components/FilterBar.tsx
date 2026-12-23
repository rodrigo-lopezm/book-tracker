import { useState } from "react";

import { useAnimatedPresence } from "../hooks/useAnimatedPresence";
import type { BookFormat, LiteraryForm, ReadingStatus, ShelfResponse } from "../types/api";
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
import { StarRating } from "./StarRating";

export interface FilterBarProps {
  filters: LibraryFilters;
  showStatusFilter: boolean;
  hasSearchQuery: boolean;
  shelves?: ShelfResponse[];
  onManageShelves?: () => void;
  onChange: (next: LibraryFilters) => void;
  onClearAll: () => void;
}

interface ActiveChip {
  key: string;
  label: string;
  onRemove: () => void;
}

const FIELD_LABEL_CLASSES =
  "font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant";

const CONTROL_CLASSES =
  "w-full rounded-md bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant px-gutter-sm py-1.5 font-label text-label-md text-light-on-surface dark:text-dark-on-surface focus:border-light-primary dark:focus:border-dark-primary focus:ring-0";

const SELECT_CLASSES = `${CONTROL_CLASSES} pr-8`;

function formatMinRatingBadge(minRating: number | null): string {
  if (minRating === null) {
    return "Any";
  }
  if (minRating === 10) {
    return "5 ★ only";
  }
  return `≥ ${formatStarValue(minRating)} ★`;
}

export function FilterBar({
  filters,
  showStatusFilter,
  hasSearchQuery,
  shelves = [],
  onManageShelves,
  onChange,
  onClearAll,
}: FilterBarProps) {
  const [isOpen, setIsOpen] = useState(false);
  const { rendered: panelRendered, closing: panelClosing } = useAnimatedPresence(isOpen, 110);

  const panelActiveCount = countActiveFilters(filters, showStatusFilter, false);
  const totalActiveCount = countActiveFilters(filters, showStatusFilter, hasSearchQuery);

  const activeChips: ActiveChip[] = [];
  if (filters.genre) {
    activeChips.push({
      key: "genre",
      label: filters.genre,
      onRemove: () => onChange({ ...filters, genre: "" }),
    });
  }
  if (filters.minRating !== null) {
    activeChips.push({
      key: "minRating",
      label: formatMinRatingBadge(filters.minRating),
      onRemove: () => onChange({ ...filters, minRating: null }),
    });
  }
  if (filters.author.trim()) {
    activeChips.push({
      key: "author",
      label: `Author: ${filters.author.trim()}`,
      onRemove: () => onChange({ ...filters, author: "" }),
    });
  }
  if (filters.format) {
    activeChips.push({
      key: "format",
      label: FORMAT_LABELS[filters.format],
      onRemove: () => onChange({ ...filters, format: "" }),
    });
  }
  if (filters.literaryForm) {
    activeChips.push({
      key: "literaryForm",
      label: LITERARY_FORM_LABELS[filters.literaryForm],
      onRemove: () => onChange({ ...filters, literaryForm: "" }),
    });
  }
  if (showStatusFilter && filters.status) {
    activeChips.push({
      key: "status",
      label: STATUS_LABELS[filters.status],
      onRemove: () => onChange({ ...filters, status: "" }),
    });
  }
  if (filters.shelf) {
    const matchedShelf = shelves.find((item) => item.slug === filters.shelf);
    activeChips.push({
      key: "shelf",
      label: `Shelf: ${matchedShelf ? matchedShelf.name : filters.shelf}`,
      onRemove: () => onChange({ ...filters, shelf: "" }),
    });
  }
  if (filters.lentOnly) {
    activeChips.push({
      key: "lentOnly",
      label: "Lent out",
      onRemove: () => onChange({ ...filters, lentOnly: false }),
    });
  }

  return (
    <section
      aria-label="Filter library"
      data-testid="library-filter-bar"
      className="flex flex-col gap-gutter-sm"
    >
      {/* Compact Trigger Row + Active Filter Chips */}
      <div className="flex flex-wrap items-center gap-gutter-sm">
        <button
          type="button"
          onClick={() => setIsOpen((prev) => !prev)}
          aria-expanded={isOpen}
          aria-controls="library-filters-panel"
          className={`inline-flex items-center gap-gutter-xs px-gutter-md py-1.5 rounded-full border font-label text-label-md active:scale-[0.97] transition-all duration-state-change ${
            isOpen || panelActiveCount > 0
              ? "bg-light-surface-variant dark:bg-dark-surface-variant border-light-primary dark:border-dark-primary text-light-primary dark:text-dark-primary"
              : "bg-light-surface-container-low dark:bg-dark-surface-container border-light-outline-variant dark:border-dark-outline-variant text-light-on-surface dark:text-dark-on-surface hover:border-light-primary dark:hover:border-dark-primary"
          }`}
        >
          <span aria-hidden="true" className="material-symbols-outlined text-[18px]">
            tune
          </span>
          <span>Filters</span>
          {panelActiveCount > 0 && (
            <span className="inline-flex items-center justify-center min-w-[20px] h-5 px-1.5 rounded-full bg-light-primary dark:bg-dark-primary text-light-on-primary dark:text-dark-on-primary font-mono text-[11px] tabular-nums">
              {panelActiveCount}
            </span>
          )}
          <span
            aria-hidden="true"
            className={`material-symbols-outlined text-[18px] transition-transform duration-state-change ${
              isOpen ? "rotate-180" : ""
            }`}
          >
            expand_more
          </span>
        </button>

        {activeChips.map((chip) => (
          <button
            key={chip.key}
            type="button"
            onClick={chip.onRemove}
            aria-label={`Remove filter: ${chip.label}`}
            className="inline-flex items-center gap-1 px-gutter-sm py-1 rounded-full bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant text-light-on-surface dark:text-dark-on-surface hover:border-light-primary dark:hover:border-dark-primary font-label text-label-sm transition-colors duration-state-change"
          >
            <span>{chip.label}</span>
            <span
              aria-hidden="true"
              className="material-symbols-outlined text-[14px] text-light-on-surface-variant dark:text-dark-on-surface-variant"
            >
              close
            </span>
          </button>
        ))}

        {totalActiveCount > 0 && (
          <button
            type="button"
            onClick={onClearAll}
            className="ml-auto inline-flex items-center gap-1 px-gutter-md py-1.5 rounded-full bg-light-surface-variant dark:bg-dark-surface-variant text-light-primary dark:text-dark-primary hover:bg-light-primary hover:text-light-on-primary dark:hover:bg-dark-primary dark:hover:text-dark-on-primary font-label text-label-sm transition-colors duration-state-change"
          >
            <span aria-hidden="true" className="material-symbols-outlined text-[16px]">
              filter_alt_off
            </span>
            <span>Clear filters ({totalActiveCount})</span>
          </button>
        )}
      </div>

      {/* Expandable Filter Panel */}
      {panelRendered && (
        <div
          id="library-filters-panel"
          className={`rounded-md bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant p-gutter-md grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-gutter-md ${
            panelClosing ? "animate-panel-out pointer-events-none" : "animate-panel-in"
          }`}
        >
          {/* Genre */}
          <div className="flex flex-col gap-1">
            <label htmlFor="filter-genre" className={FIELD_LABEL_CLASSES}>
              Genre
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

          {/* Author */}
          <div className="flex flex-col gap-1">
            <label htmlFor="filter-author" className={FIELD_LABEL_CLASSES}>
              Author
            </label>
            <input
              id="filter-author"
              type="text"
              aria-label="Filter by author"
              placeholder="e.g. Frank Herbert"
              value={filters.author}
              onChange={(event) => onChange({ ...filters, author: event.target.value })}
              className={`${CONTROL_CLASSES} font-body placeholder:text-light-on-surface-variant dark:placeholder:text-dark-on-surface-variant`}
            />
          </div>

          {/* Format */}
          <div className="flex flex-col gap-1">
            <label htmlFor="filter-format" className={FIELD_LABEL_CLASSES}>
              Format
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
          <div className="flex flex-col gap-1">
            <label htmlFor="filter-literary-form" className={FIELD_LABEL_CLASSES}>
              Literary Form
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
            <div className="flex flex-col gap-1">
              <label htmlFor="filter-status" className={FIELD_LABEL_CLASSES}>
                Reading Status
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

          {/* Minimum Rating (Interactive half-star picker, 0★–5★) */}
          <div className="flex flex-col gap-1">
            <div className="flex items-center justify-between gap-gutter-xs">
              <span className={FIELD_LABEL_CLASSES}>Minimum Rating</span>
              <div className="inline-flex items-center gap-1.5">
                <span
                  data-testid="min-rating-readout"
                  className={`font-mono text-[11px] tabular-nums ${
                    filters.minRating !== null
                      ? "text-accent font-medium"
                      : "text-light-on-surface-variant dark:text-dark-on-surface-variant"
                  }`}
                >
                  {formatMinRatingBadge(filters.minRating)}
                </span>
                {filters.minRating !== null && (
                  <button
                    type="button"
                    onClick={() => onChange({ ...filters, minRating: null })}
                    aria-label="Clear minimum rating filter"
                    className="font-label text-[11px] text-light-primary dark:text-dark-primary hover:underline"
                  >
                    Any
                  </button>
                )}
              </div>
            </div>
            <div className="rounded-md bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant px-gutter-sm py-1 flex items-center justify-between min-h-[38px]">
              <StarRating
                value={filters.minRating}
                onChange={(nextRating) => onChange({ ...filters, minRating: nextRating })}
                labelPrefix="Filter by minimum rating"
                size="md"
                showZeroOption
              />
            </div>
          </div>

          {/* Custom Shelf / Tag */}
          <div className="flex flex-col gap-1">
            <div className="flex items-center justify-between gap-gutter-xs">
              <label htmlFor="filter-shelf" className={FIELD_LABEL_CLASSES}>
                Custom Shelf
              </label>
              {onManageShelves && (
                <button
                  type="button"
                  onClick={onManageShelves}
                  className="font-label text-[11px] text-light-primary dark:text-dark-primary hover:underline"
                >
                  Manage shelves
                </button>
              )}
            </div>
            <select
              id="filter-shelf"
              aria-label="Filter by custom shelf"
              value={filters.shelf}
              onChange={(event) => onChange({ ...filters, shelf: event.target.value })}
              className={SELECT_CLASSES}
            >
              <option value="">All custom shelves</option>
              {shelves.map((item) => (
                <option key={item.id} value={item.slug}>
                  {item.name} ({item.book_count})
                </option>
              ))}
            </select>
          </div>

          {/* Physical Lending Toggle */}
          <div className="flex flex-col gap-1">
            <span className={FIELD_LABEL_CLASSES}>Lending</span>
            <label className="rounded-md bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant px-gutter-sm py-1.5 min-h-[38px] flex items-center gap-gutter-sm cursor-pointer">
              <input
                id="filter-lent-only"
                type="checkbox"
                checked={filters.lentOnly}
                onChange={(event) => onChange({ ...filters, lentOnly: event.target.checked })}
                className="rounded border-light-outline dark:border-dark-outline text-light-primary dark:text-dark-primary focus:ring-light-primary dark:focus:ring-dark-primary"
              />
              <span className="font-label text-label-md text-light-on-surface dark:text-dark-on-surface">
                Lent out only
              </span>
            </label>
          </div>
        </div>
      )}
    </section>
  );
}
