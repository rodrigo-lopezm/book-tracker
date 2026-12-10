import { useEffect, useState } from "react";

import { safeCoverUrl } from "../config";
import type {
  PatchUserBookRequest,
  ReadingStatus,
  UserBookResponse,
} from "../types/api";
import {
  FORMAT_LABELS,
  LITERARY_FORM_LABELS,
  SOURCE_LABELS,
  STATUS_LABELS,
  STATUS_OPTIONS,
  formatAuthors,
  formatDuration,
} from "../utils/formatters";
import { StarRating } from "./StarRating";

export interface BookDetailDrawerProps {
  book: UserBookResponse | null;
  onClose: () => void;
  onSave: (isbn: string, patch: PatchUserBookRequest) => Promise<void>;
  onDelete: (isbn: string) => Promise<void>;
}

export function BookDetailDrawer({
  book,
  onClose,
  onSave,
  onDelete,
}: BookDetailDrawerProps) {
  const [status, setStatus] = useState<ReadingStatus>("to_read");
  const [rating, setRating] = useState<number | null>(null);
  const [rereads, setRereads] = useState<string>("0");
  const [readDate, setReadDate] = useState<string>("");
  const [notes, setNotes] = useState<string>("");
  const [saving, setSaving] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [confirmingDelete, setConfirmingDelete] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  useEffect(() => {
    if (!book) {
      return;
    }
    setStatus(book.status);
    setRating(book.rating);
    setRereads(String(book.rereads));
    setReadDate(book.read_date ?? "");
    setNotes(book.notes ?? "");
    setConfirmingDelete(false);
    setFormError(null);
  }, [book]);

  useEffect(() => {
    if (!book) {
      return;
    }
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !saving && !deleting) {
        onClose();
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [book, onClose, saving, deleting]);

  if (!book) {
    return null;
  }

  const cover = safeCoverUrl(book.book.cover_url);
  const isbn = book.book.isbn;
  const canMutate = isbn !== null;

  const handleSubmit = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!isbn) {
      return;
    }

    const trimmedRereads = rereads.trim();
    if (!/^\d+$/.test(trimmedRereads)) {
      setFormError("Rereads must be 0 or a positive integer.");
      return;
    }
    const parsedRereads = Number.parseInt(trimmedRereads, 10);

    const cleanDate = readDate.trim();
    const cleanNotes = notes.trim();

    setSaving(true);
    setFormError(null);
    try {
      await onSave(isbn, {
        status,
        rating,
        rereads: parsedRereads,
        read_date: cleanDate ? cleanDate : null,
        notes: cleanNotes ? cleanNotes : null,
      });
    } catch (err) {
      setFormError(err instanceof Error ? err.message : "Could not save reading record.");
    } finally {
      setSaving(false);
    }
  };

  const handleConfirmDelete = async () => {
    if (!isbn) {
      return;
    }
    setDeleting(true);
    setFormError(null);
    try {
      await onDelete(isbn);
    } catch (err) {
      setFormError(err instanceof Error ? err.message : "Could not remove book.");
      setDeleting(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-40 flex justify-end"
      role="dialog"
      aria-modal="true"
      aria-labelledby="detail-drawer-title"
    >
      {/* Backdrop */}
      <div
        aria-hidden="true"
        onClick={() => {
          if (!saving && !deleting) {
            onClose();
          }
        }}
        className="fixed inset-0 bg-light-inverse-surface/45 dark:bg-black/65 transition-opacity duration-surface-enter"
      />

      {/* Drawer Panel */}
      <aside className="relative z-10 w-full max-w-lg h-full overflow-y-auto bg-light-surface dark:bg-dark-surface border-l border-light-outline-variant dark:border-dark-outline-variant flex flex-col">
        {/* Sticky Drawer Header */}
        <div className="sticky top-0 z-10 bg-light-surface dark:bg-dark-surface border-b border-light-outline-variant dark:border-dark-outline-variant px-gutter-lg py-gutter-md flex items-center justify-between gap-gutter-sm">
          <span className="font-label text-label-md text-light-on-surface-variant dark:text-dark-on-surface-variant">
            Edition &amp; Reading Record
          </span>
          <button
            type="button"
            onClick={onClose}
            disabled={saving || deleting}
            aria-label="Close details drawer"
            className="inline-flex items-center justify-center w-8 h-8 rounded-full bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant text-light-on-surface dark:text-dark-on-surface hover:bg-light-surface-container-high dark:hover:bg-dark-surface-container-high transition-colors duration-state-change"
          >
            <span aria-hidden="true" className="material-symbols-outlined text-[18px]">
              close
            </span>
          </button>
        </div>

        {/* Drawer Body */}
        <div className="p-gutter-lg flex flex-col gap-gutter-lg flex-1">
          {/* Hero Metadata */}
          <div className="flex gap-gutter-md items-start">
            <div className="w-24 aspect-[2/3] rounded-sm overflow-hidden bg-light-surface-container dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant shrink-0 flex items-center justify-center">
              {cover ? (
                <img
                  src={cover}
                  alt={`Cover of ${book.book.title}`}
                  className="w-full h-full object-cover"
                />
              ) : (
                <span
                  aria-hidden="true"
                  className="material-symbols-outlined text-[28px] text-light-on-surface-variant dark:text-dark-on-surface-variant"
                >
                  menu_book
                </span>
              )}
            </div>

            <div className="min-w-0 flex-1 flex flex-col gap-gutter-xs">
              <h2
                id="detail-drawer-title"
                className="font-headline text-headline-md text-light-on-surface dark:text-dark-on-surface"
              >
                {book.book.title}
              </h2>
              <p className="font-body text-body-md text-light-on-surface-variant dark:text-dark-on-surface-variant">
                {formatAuthors(book.book.authors)}
              </p>

              <div className="flex flex-wrap items-center gap-gutter-xs pt-gutter-xs">
                {book.book.literary_form && (
                  <span className="px-gutter-sm py-0.5 rounded-full bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                    {LITERARY_FORM_LABELS[book.book.literary_form]}
                  </span>
                )}
                {(book.book.genres ?? []).map((genre) => (
                  <span
                    key={genre}
                    className="px-gutter-sm py-0.5 rounded-full bg-light-surface-variant dark:bg-dark-surface-variant font-label text-label-sm text-light-primary dark:text-dark-primary"
                  >
                    {genre}
                  </span>
                ))}
              </div>
            </div>
          </div>

          {/* Edition Details Grid */}
          <dl className="grid grid-cols-2 gap-gutter-sm rounded-md bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant p-gutter-md">
            <div>
              <dt className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                ISBN
              </dt>
              <dd className="font-mono text-mono-sm text-light-on-surface dark:text-dark-on-surface tabular-nums">
                {book.book.isbn ?? "None (manual)"}
              </dd>
            </div>
            <div>
              <dt className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                Format
              </dt>
              <dd className="font-body text-body-md text-light-on-surface dark:text-dark-on-surface">
                {book.book.format ? FORMAT_LABELS[book.book.format] : "—"}
              </dd>
            </div>
            <div>
              <dt className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                Length
              </dt>
              <dd className="font-mono text-mono-sm text-light-on-surface dark:text-dark-on-surface tabular-nums">
                {book.book.duration_minutes !== null
                  ? formatDuration(book.book.duration_minutes)
                  : book.book.page_count !== null
                    ? `${book.book.page_count} pages`
                    : "—"}
              </dd>
            </div>
            <div>
              <dt className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                Published
              </dt>
              <dd className="font-mono text-mono-sm text-light-on-surface dark:text-dark-on-surface tabular-nums">
                {book.book.publish_date ?? "—"}
              </dd>
            </div>
            <div>
              <dt className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                Publisher
              </dt>
              <dd className="font-body text-body-md text-light-on-surface dark:text-dark-on-surface truncate">
                {book.book.publisher ?? "—"}
              </dd>
            </div>
            <div>
              <dt className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                Language / Source
              </dt>
              <dd className="font-body text-body-md text-light-on-surface dark:text-dark-on-surface">
                {(book.book.language ?? "—").toUpperCase()} · {SOURCE_LABELS[book.book.source]}
              </dd>
            </div>
          </dl>

          {/* ISBN-less graceful notice */}
          {!canMutate && (
            <div
              role="note"
              className="rounded-md bg-light-surface-variant/60 dark:bg-dark-surface-variant/60 border border-light-outline-variant dark:border-dark-outline-variant p-gutter-md font-body text-body-md text-light-on-surface dark:text-dark-on-surface"
            >
              This manual edition has no ISBN yet. Editing and removal for ISBN-less entries will
              be enabled once ID-based API endpoints are added in Increment 6.3.
            </div>
          )}

          {/* Reading Record Form */}
          <form onSubmit={(e) => void handleSubmit(e)} className="flex flex-col gap-gutter-md">
            <h3 className="font-headline text-title-lg text-light-on-surface dark:text-dark-on-surface">
              Your reading log
            </h3>

            {formError && (
              <div
                role="alert"
                className="rounded-md bg-light-error-container dark:bg-dark-error-container border border-light-error dark:border-dark-error px-gutter-md py-gutter-sm font-body text-body-md text-light-on-error-container dark:text-dark-on-error-container"
              >
                {formError}
              </div>
            )}

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-gutter-md">
              <div className="flex flex-col gap-gutter-xs">
                <label
                  htmlFor="drawer-status"
                  className="font-label text-label-md text-light-on-surface-variant dark:text-dark-on-surface-variant"
                >
                  Shelf status
                </label>
                <select
                  id="drawer-status"
                  value={status}
                  disabled={!canMutate || saving}
                  onChange={(event) => setStatus(event.target.value as ReadingStatus)}
                  className="w-full rounded-md bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant px-gutter-md py-gutter-sm font-body text-body-md text-light-on-surface dark:text-dark-on-surface focus:border-light-primary dark:focus:border-dark-primary focus:ring-0 disabled:opacity-50"
                >
                  {STATUS_OPTIONS.map((option) => (
                    <option key={option} value={option}>
                      {STATUS_LABELS[option]}
                    </option>
                  ))}
                </select>
              </div>

              <div className="flex flex-col gap-gutter-xs">
                <span className="font-label text-label-md text-light-on-surface-variant dark:text-dark-on-surface-variant">
                  Rating (0–5 ★)
                </span>
                <div className="flex items-center gap-gutter-sm h-[42px]">
                  <StarRating
                    value={rating}
                    size="md"
                    showZeroOption={canMutate}
                    disabled={!canMutate || saving}
                    labelPrefix="Drawer rating"
                    onChange={setRating}
                  />
                  {rating !== null && canMutate && (
                    <button
                      type="button"
                      onClick={() => setRating(null)}
                      disabled={saving}
                      className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant hover:text-light-primary dark:hover:text-dark-primary underline"
                    >
                      Clear
                    </button>
                  )}
                </div>
              </div>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-gutter-md">
              <div className="flex flex-col gap-gutter-xs">
                <label
                  htmlFor="drawer-rereads"
                  className="font-label text-label-md text-light-on-surface-variant dark:text-dark-on-surface-variant"
                >
                  Rereads
                </label>
                <input
                  id="drawer-rereads"
                  type="number"
                  min={0}
                  step={1}
                  value={rereads}
                  disabled={!canMutate || saving}
                  onChange={(event) => setRereads(event.target.value)}
                  className="w-full rounded-md bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant px-gutter-md py-gutter-sm font-mono text-mono-sm text-light-on-surface dark:text-dark-on-surface tabular-nums focus:border-light-primary dark:focus:border-dark-primary focus:ring-0 disabled:opacity-50"
                />
              </div>

              <div className="flex flex-col gap-gutter-xs">
                <label
                  htmlFor="drawer-read-date"
                  className="font-label text-label-md text-light-on-surface-variant dark:text-dark-on-surface-variant"
                >
                  Read date (YYYY-MM-DD)
                </label>
                <input
                  id="drawer-read-date"
                  type="text"
                  placeholder="2026-03-15"
                  value={readDate}
                  disabled={!canMutate || saving}
                  onChange={(event) => setReadDate(event.target.value)}
                  className="w-full rounded-md bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant px-gutter-md py-gutter-sm font-mono text-mono-sm text-light-on-surface dark:text-dark-on-surface tabular-nums focus:border-light-primary dark:focus:border-dark-primary focus:ring-0 disabled:opacity-50"
                />
              </div>
            </div>

            <div className="flex flex-col gap-gutter-xs">
              <label
                htmlFor="drawer-notes"
                className="font-label text-label-md text-light-on-surface-variant dark:text-dark-on-surface-variant"
              >
                Personal notes
              </label>
              <textarea
                id="drawer-notes"
                rows={4}
                placeholder="Favorite quotes, thoughts, or reading impressions..."
                value={notes}
                disabled={!canMutate || saving}
                onChange={(event) => setNotes(event.target.value)}
                className="w-full rounded-md bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant px-gutter-md py-gutter-sm font-body text-body-md text-light-on-surface dark:text-dark-on-surface focus:border-light-primary dark:focus:border-dark-primary focus:ring-0 disabled:opacity-50"
              />
            </div>

            {canMutate && (
              <div className="flex items-center justify-between gap-gutter-md pt-gutter-sm border-t border-light-outline-variant dark:border-dark-outline-variant">
                <button
                  type="submit"
                  disabled={saving || deleting}
                  className="inline-flex items-center gap-gutter-xs px-gutter-lg py-gutter-sm rounded-full bg-light-primary dark:bg-dark-primary text-light-on-primary dark:text-dark-on-primary hover:bg-light-primary-container dark:hover:bg-dark-primary-container dark:hover:text-dark-on-primary-container disabled:opacity-60 font-label text-label-lg transition-colors duration-state-change"
                >
                  <span aria-hidden="true" className="material-symbols-outlined text-[18px]">
                    save
                  </span>
                  <span>{saving ? "Saving..." : "Save changes"}</span>
                </button>

                {!confirmingDelete ? (
                  <button
                    type="button"
                    disabled={saving || deleting}
                    onClick={() => setConfirmingDelete(true)}
                    className="inline-flex items-center gap-gutter-xs px-gutter-md py-gutter-sm rounded-full text-light-error dark:text-dark-error hover:bg-light-error-container/60 dark:hover:bg-dark-error-container/60 font-label text-label-md transition-colors duration-state-change"
                  >
                    <span aria-hidden="true" className="material-symbols-outlined text-[18px]">
                      delete
                    </span>
                    <span>Remove</span>
                  </button>
                ) : (
                  <div className="flex items-center gap-gutter-xs">
                    <button
                      type="button"
                      disabled={deleting}
                      onClick={() => void handleConfirmDelete()}
                      className="px-gutter-md py-gutter-xs rounded-full bg-light-error dark:bg-dark-error text-light-on-error dark:text-dark-on-error font-label text-label-md disabled:opacity-60"
                    >
                      {deleting ? "Removing..." : "Confirm remove"}
                    </button>
                    <button
                      type="button"
                      disabled={deleting}
                      onClick={() => setConfirmingDelete(false)}
                      className="px-gutter-sm py-gutter-xs rounded-full bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant font-label text-label-md"
                    >
                      Cancel
                    </button>
                  </div>
                )}
              </div>
            )}
          </form>
        </div>
      </aside>
    </div>
  );
}
