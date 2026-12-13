import { useEffect, useState } from "react";

import type {
  BookFormat,
  LiteraryForm,
  PatchBookEditionRequest,
  PatchUserBookRequest,
  ReadingStatus,
  UserBookResponse,
} from "../types/api";
import {
  CANONICAL_GENRES,
  FORMAT_LABELS,
  FORMAT_OPTIONS,
  LITERARY_FORM_LABELS,
  LITERARY_FORM_OPTIONS,
  SOURCE_LABELS,
  STATUS_LABELS,
  STATUS_OPTIONS,
  formatAuthors,
  formatDuration,
} from "../utils/formatters";
import { isValidHttpUrl } from "../utils/isbn";
import { BookCover } from "./BookCover";
import { StarRating } from "./StarRating";

export interface BookDetailDrawerProps {
  book: UserBookResponse | null;
  onClose: () => void;
  onSave: (recordId: number, patch: PatchUserBookRequest) => Promise<void>;
  onSaveEdition?: (recordId: number, patch: PatchBookEditionRequest) => Promise<void>;
  onDelete: (recordId: number) => Promise<void>;
}

const EDITION_INPUT_CLASSES =
  "w-full rounded-md bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant px-gutter-sm py-1.5 font-body text-body-md text-light-on-surface dark:text-dark-on-surface focus:border-light-primary dark:focus:border-dark-primary focus:ring-0 disabled:opacity-50";

export function BookDetailDrawer({
  book,
  onClose,
  onSave,
  onSaveEdition,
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

  // Edition attributes & cover URL editing state
  const [editingEdition, setEditingEdition] = useState(false);
  const [editionFormat, setEditionFormat] = useState<BookFormat | "">("");
  const [editionLanguage, setEditionLanguage] = useState("");
  const [editionPageCount, setEditionPageCount] = useState("");
  const [editionDurationMinutes, setEditionDurationMinutes] = useState("");
  const [editionPublisher, setEditionPublisher] = useState("");
  const [editionPublishDate, setEditionPublishDate] = useState("");
  const [editionLiteraryForm, setEditionLiteraryForm] = useState<LiteraryForm | "">("");
  const [editionGenres, setEditionGenres] = useState<string[]>([]);
  const [editionCoverUrl, setEditionCoverUrl] = useState("");
  const [savingEdition, setSavingEdition] = useState(false);
  const [editionError, setEditionError] = useState<string | null>(null);

  const resetEditionFields = (target: UserBookResponse) => {
    setEditionFormat(target.book.format ?? "");
    setEditionLanguage(target.book.language ?? "");
    setEditionPageCount(target.book.page_count !== null ? String(target.book.page_count) : "");
    setEditionDurationMinutes(
      target.book.duration_minutes !== null ? String(target.book.duration_minutes) : "",
    );
    setEditionPublisher(target.book.publisher ?? "");
    setEditionPublishDate(target.book.publish_date ?? "");
    setEditionLiteraryForm(target.book.literary_form ?? "");
    setEditionGenres(target.book.genres ?? []);
    setEditionCoverUrl(target.book.cover_url ?? "");
    setEditionError(null);
  };

  useEffect(() => {
    if (!book) {
      return;
    }
    setStatus(book.status);
    setRating(book.rating);
    setRereads(String(book.rereads));
    setReadDate(book.read_date ?? "");
    setNotes(book.notes ?? "");
    setSaving(false);
    setDeleting(false);
    setConfirmingDelete(false);
    setFormError(null);
    setEditingEdition(false);
    setSavingEdition(false);
    resetEditionFields(book);
  }, [book]);

  useEffect(() => {
    if (!book) {
      return;
    }
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !saving && !savingEdition && !deleting) {
        onClose();
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [book, onClose, saving, savingEdition, deleting]);

  if (!book) {
    return null;
  }

  const recordId = book.id;
  const isBusy = saving || savingEdition || deleting;
  const showPagesInput = editionFormat !== "audiobook";
  const showDurationInput = editionFormat === "" || editionFormat === "audiobook";

  const toggleEditionGenre = (genre: string) => {
    setEditionGenres((prev) =>
      prev.includes(genre) ? prev.filter((item) => item !== genre) : [...prev, genre],
    );
  };

  const handleSaveEdition = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!onSaveEdition) {
      return;
    }

    let parsedPages: number | null = null;
    if (showPagesInput) {
      const trimmedPages = editionPageCount.trim();
      if (trimmedPages !== "") {
        if (!/^[1-9]\d*$/.test(trimmedPages)) {
          setEditionError("Page count must be a positive integer.");
          return;
        }
        parsedPages = Number.parseInt(trimmedPages, 10);
      }
    }

    let parsedDuration: number | null = null;
    if (showDurationInput) {
      const trimmedDuration = editionDurationMinutes.trim();
      if (trimmedDuration !== "") {
        if (!/^[1-9]\d*$/.test(trimmedDuration)) {
          setEditionError("Audio duration (minutes) must be a positive integer.");
          return;
        }
        parsedDuration = Number.parseInt(trimmedDuration, 10);
      }
    }

    const trimmedCover = editionCoverUrl.trim();
    if (trimmedCover && !isValidHttpUrl(trimmedCover)) {
      setEditionError("Cover URL must start with http:// or https://.");
      return;
    }

    const trimmedLanguage = editionLanguage.trim();
    const trimmedPublisher = editionPublisher.trim();
    const trimmedPublishDate = editionPublishDate.trim();

    setSavingEdition(true);
    setEditionError(null);
    try {
      await onSaveEdition(recordId, {
        format: editionFormat || null,
        language: trimmedLanguage || null,
        page_count: parsedPages,
        duration_minutes: parsedDuration,
        publisher: trimmedPublisher || null,
        publish_date: trimmedPublishDate || null,
        literary_form: editionLiteraryForm || null,
        genres: editionGenres.length > 0 ? editionGenres : null,
        cover_url: trimmedCover || null,
      });
      setEditingEdition(false);
    } catch (err) {
      setEditionError(err instanceof Error ? err.message : "Could not save edition details.");
    } finally {
      setSavingEdition(false);
    }
  };

  const handleSubmit = async (event: React.FormEvent) => {
    event.preventDefault();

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
      await onSave(recordId, {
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
    setDeleting(true);
    setFormError(null);
    try {
      await onDelete(recordId);
    } catch (err) {
      setFormError(err instanceof Error ? err.message : "Could not remove book.");
    } finally {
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
          if (!isBusy) {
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
            disabled={isBusy}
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
            <BookCover
              title={book.book.title}
              authors={book.book.authors}
              coverUrl={book.book.cover_url}
              variant="drawer"
              loading="eager"
              className="w-24 aspect-[2/3] rounded-sm shrink-0"
              imgClassName="object-cover border border-light-outline-variant dark:border-dark-outline-variant"
            />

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

          {/* Edition Details Card (View or Inline Edit) */}
          <div className="rounded-md bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant p-gutter-md flex flex-col gap-gutter-md">
            <div className="flex items-center justify-between gap-gutter-sm">
              <h3 className="font-label text-label-md text-light-on-surface dark:text-dark-on-surface">
                Edition attributes
              </h3>
              {onSaveEdition && !editingEdition && (
                <button
                  type="button"
                  disabled={isBusy}
                  onClick={() => {
                    resetEditionFields(book);
                    setEditingEdition(true);
                  }}
                  className="inline-flex items-center gap-1 px-gutter-sm py-1 rounded-full bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant text-light-primary dark:text-dark-primary hover:border-light-primary dark:hover:border-dark-primary font-label text-label-sm transition-colors duration-state-change disabled:opacity-50"
                >
                  <span aria-hidden="true" className="material-symbols-outlined text-[15px]">
                    edit
                  </span>
                  <span>Edit edition</span>
                </button>
              )}
            </div>

            {!editingEdition ? (
              <dl className="grid grid-cols-2 gap-gutter-sm">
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
            ) : (
              <form
                onSubmit={(e) => void handleSaveEdition(e)}
                aria-label="Edit edition attributes"
                className="flex flex-col gap-gutter-sm"
              >
                {editionError && (
                  <div
                    role="alert"
                    className="rounded-md bg-light-error-container dark:bg-dark-error-container border border-light-error dark:border-dark-error px-gutter-sm py-gutter-xs font-body text-label-md text-light-on-error-container dark:text-dark-on-error-container"
                  >
                    {editionError}
                  </div>
                )}

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-gutter-sm">
                  <div className="flex flex-col gap-1">
                    <label
                      htmlFor="edition-format"
                      className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant"
                    >
                      Format
                    </label>
                    <select
                      id="edition-format"
                      value={editionFormat}
                      disabled={savingEdition}
                      onChange={(event) =>
                        setEditionFormat(event.target.value as BookFormat | "")
                      }
                      className={EDITION_INPUT_CLASSES}
                    >
                      <option value="">Unspecified</option>
                      {FORMAT_OPTIONS.map((opt) => (
                        <option key={opt} value={opt}>
                          {FORMAT_LABELS[opt]}
                        </option>
                      ))}
                    </select>
                  </div>

                  <div className="flex flex-col gap-1">
                    <label
                      htmlFor="edition-language"
                      className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant"
                    >
                      Language
                    </label>
                    <input
                      id="edition-language"
                      type="text"
                      placeholder="e.g. es, en, Spanish"
                      value={editionLanguage}
                      disabled={savingEdition}
                      onChange={(event) => setEditionLanguage(event.target.value)}
                      className={EDITION_INPUT_CLASSES}
                    />
                  </div>
                </div>

                <div
                  className={`grid grid-cols-1 ${
                    showPagesInput && showDurationInput ? "sm:grid-cols-2" : ""
                  } gap-gutter-sm`}
                >
                  {showPagesInput && (
                    <div className="flex flex-col gap-1">
                      <label
                        htmlFor="edition-pages"
                        className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant"
                      >
                        Pages
                      </label>
                      <input
                        id="edition-pages"
                        type="number"
                        min={1}
                        step={1}
                        placeholder="e.g. 256"
                        value={editionPageCount}
                        disabled={savingEdition}
                        onChange={(event) => setEditionPageCount(event.target.value)}
                        className={`${EDITION_INPUT_CLASSES} font-mono text-mono-sm tabular-nums`}
                      />
                    </div>
                  )}

                  {showDurationInput && (
                    <div className="flex flex-col gap-1">
                      <label
                        htmlFor="edition-duration"
                        className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant"
                      >
                        Audio duration (min)
                      </label>
                      <input
                        id="edition-duration"
                        type="number"
                        min={1}
                        step={1}
                        placeholder="e.g. 540"
                        value={editionDurationMinutes}
                        disabled={savingEdition}
                        onChange={(event) => setEditionDurationMinutes(event.target.value)}
                        className={`${EDITION_INPUT_CLASSES} font-mono text-mono-sm tabular-nums`}
                      />
                    </div>
                  )}
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-gutter-sm">
                  <div className="flex flex-col gap-1">
                    <label
                      htmlFor="edition-publisher"
                      className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant"
                    >
                      Publisher
                    </label>
                    <input
                      id="edition-publisher"
                      type="text"
                      placeholder="e.g. Debolsillo"
                      value={editionPublisher}
                      disabled={savingEdition}
                      onChange={(event) => setEditionPublisher(event.target.value)}
                      className={EDITION_INPUT_CLASSES}
                    />
                  </div>

                  <div className="flex flex-col gap-1">
                    <label
                      htmlFor="edition-publish-date"
                      className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant"
                    >
                      Published
                    </label>
                    <input
                      id="edition-publish-date"
                      type="text"
                      placeholder="e.g. 2018"
                      value={editionPublishDate}
                      disabled={savingEdition}
                      onChange={(event) => setEditionPublishDate(event.target.value)}
                      className={`${EDITION_INPUT_CLASSES} font-mono text-mono-sm tabular-nums`}
                    />
                  </div>
                </div>

                <div className="flex flex-col gap-1">
                  <label
                    htmlFor="edition-literary-form"
                    className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant"
                  >
                    Literary form
                  </label>
                  <select
                    id="edition-literary-form"
                    value={editionLiteraryForm}
                    disabled={savingEdition}
                    onChange={(event) =>
                      setEditionLiteraryForm(event.target.value as LiteraryForm | "")
                    }
                    className={EDITION_INPUT_CLASSES}
                  >
                    <option value="">Unspecified</option>
                    {LITERARY_FORM_OPTIONS.map((opt) => (
                      <option key={opt} value={opt}>
                        {LITERARY_FORM_LABELS[opt]}
                      </option>
                    ))}
                  </select>
                </div>

                <div className="flex flex-col gap-1">
                  <span className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                    Genres
                  </span>
                  <div className="flex flex-wrap gap-1.5">
                    {CANONICAL_GENRES.map((genre) => {
                      const active = editionGenres.includes(genre);
                      return (
                        <button
                          key={genre}
                          type="button"
                          disabled={savingEdition}
                          aria-pressed={active}
                          onClick={() => toggleEditionGenre(genre)}
                          className={`px-gutter-sm py-0.5 rounded-full border font-label text-label-sm transition-colors duration-state-change disabled:opacity-50 ${
                            active
                              ? "bg-light-surface-variant dark:bg-dark-surface-variant border-light-primary dark:border-dark-primary text-light-primary dark:text-dark-primary"
                              : "bg-light-surface-container-lowest dark:bg-dark-surface-container-low border-light-outline-variant dark:border-dark-outline-variant text-light-on-surface-variant dark:text-dark-on-surface-variant hover:border-light-primary dark:hover:border-dark-primary"
                          }`}
                        >
                          {genre}
                        </button>
                      );
                    })}
                  </div>
                </div>

                <div className="flex flex-col gap-1">
                  <label
                    htmlFor="edition-cover-url"
                    className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant"
                  >
                    Cover URL (http:// or https://)
                  </label>
                  <input
                    id="edition-cover-url"
                    type="text"
                    inputMode="url"
                    placeholder="https://example.com/cover.jpg"
                    value={editionCoverUrl}
                    disabled={savingEdition}
                    onChange={(event) => setEditionCoverUrl(event.target.value)}
                    className={`${EDITION_INPUT_CLASSES} font-mono text-mono-sm`}
                  />
                </div>

                <div className="flex items-center justify-end gap-gutter-sm pt-gutter-xs">
                  <button
                    type="button"
                    disabled={savingEdition}
                    onClick={() => {
                      resetEditionFields(book);
                      setEditingEdition(false);
                    }}
                    className="px-gutter-md py-1.5 rounded-full bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant font-label text-label-md text-light-on-surface dark:text-dark-on-surface disabled:opacity-50"
                  >
                    Cancel
                  </button>
                  <button
                    type="submit"
                    disabled={savingEdition}
                    className="inline-flex items-center gap-1 px-gutter-md py-1.5 rounded-full bg-light-primary dark:bg-dark-primary text-light-on-primary dark:text-dark-on-primary hover:bg-light-primary-container dark:hover:bg-dark-primary-container dark:hover:text-dark-on-primary-container font-label text-label-md disabled:opacity-60 transition-colors duration-state-change"
                  >
                    <span aria-hidden="true" className="material-symbols-outlined text-[16px]">
                      check
                    </span>
                    <span>{savingEdition ? "Saving..." : "Save edition"}</span>
                  </button>
                </div>
              </form>
            )}
          </div>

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
                  disabled={saving}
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
                    showZeroOption
                    disabled={saving}
                    labelPrefix="Drawer rating"
                    onChange={setRating}
                  />
                  {rating !== null && (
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
                  disabled={saving}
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
                  disabled={saving}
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
                disabled={saving}
                onChange={(event) => setNotes(event.target.value)}
                className="w-full rounded-md bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant px-gutter-md py-gutter-sm font-body text-body-md text-light-on-surface dark:text-dark-on-surface focus:border-light-primary dark:focus:border-dark-primary focus:ring-0 disabled:opacity-50"
              />
            </div>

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
          </form>
        </div>
      </aside>
    </div>
  );
}
