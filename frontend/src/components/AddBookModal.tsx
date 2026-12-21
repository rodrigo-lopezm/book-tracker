import { useEffect, useRef, useState } from "react";

import { ApiError, BookTrackerApiClient } from "../api/client";
import { useAnimatedPresence } from "../hooks/useAnimatedPresence";
import type {
  BookFormat,
  BookLookupResponse,
  CloudStatusResponse,
  LiteraryForm,
  ReadingStatus,
  TrackBookRequest,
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
  formatEditionMeta,
} from "../utils/formatters";
import { cleanIsbn, isValidHttpUrl, validateIsbn } from "../utils/isbn";
import type { QueuedScanItem } from "../utils/scanQueue";
import { BookCover } from "./BookCover";
import { IsbnScannerPanel } from "./IsbnScannerPanel";
import { StarRating } from "./StarRating";

export interface AddBookModalProps {
  open: boolean;
  client: BookTrackerApiClient;
  cloudStatus?: CloudStatusResponse;
  defaultStatus?: ReadingStatus;
  contextNotice?: string | null;
  scanQueue?: QueuedScanItem[];
  onEnqueueScan?: (isbn: string) => { added: boolean; queueCount: number };
  onRemoveQueuedScan?: (isbn: string) => void;
  onClearScanQueue?: () => void;
  onClose: () => void;
  onBookAdded: (record: UserBookResponse, wasAlreadyTracked: boolean) => void;
}

type AddMode = "isbn" | "manual";

function parseCommaList(raw: string): string[] {
  return raw
    .split(",")
    .map((entry) => entry.trim())
    .filter((entry) => entry.length > 0);
}

const INPUT_CLASSES =
  "w-full rounded-md bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant px-gutter-md py-gutter-sm font-body text-body-md text-light-on-surface dark:text-dark-on-surface placeholder:text-light-on-surface-variant dark:placeholder:text-dark-on-surface-variant focus:border-light-primary dark:focus:border-dark-primary focus:ring-0 disabled:opacity-50";

export function AddBookModal({
  open,
  client,
  cloudStatus,
  defaultStatus = "to_read",
  contextNotice = null,
  scanQueue = [],
  onEnqueueScan,
  onRemoveQueuedScan,
  onClearScanQueue,
  onClose,
  onBookAdded,
}: AddBookModalProps) {
  const [mode, setMode] = useState<AddMode>("isbn");
  const [scannerOpen, setScannerOpen] = useState(false);

  // ISBN lookup mode state
  const [isbnInput, setIsbnInput] = useState("");
  const [lookingUp, setLookingUp] = useState(false);
  const [lookupResult, setLookupResult] = useState<BookLookupResponse | null>(null);
  const [fallbackCoverUrl, setFallbackCoverUrl] = useState("");
  const [isbnStatus, setIsbnStatus] = useState<ReadingStatus>(defaultStatus);
  const [isbnRating, setIsbnRating] = useState<number | null>(null);
  const [isbnNotes, setIsbnNotes] = useState("");

  // Manual / No-ISBN mode state
  const [manualNotice, setManualNotice] = useState<string | null>(null);
  const [manualTitle, setManualTitle] = useState("");
  const [manualAuthors, setManualAuthors] = useState("");
  const [manualStatus, setManualStatus] = useState<ReadingStatus>(defaultStatus);
  const [manualRating, setManualRating] = useState<number | null>(null);
  const [manualFormat, setManualFormat] = useState<BookFormat | "">("");
  const [manualLiteraryForm, setManualLiteraryForm] = useState<LiteraryForm | "">("");
  const [manualGenres, setManualGenres] = useState<string[]>([]);
  const [manualCoverUrl, setManualCoverUrl] = useState("");
  const [showMoreDetails, setShowMoreDetails] = useState(false);
  const [manualIsbn, setManualIsbn] = useState("");
  const [manualPublishDate, setManualPublishDate] = useState("");
  const [manualPageCount, setManualPageCount] = useState("");
  const [manualDurationMinutes, setManualDurationMinutes] = useState("");
  const [manualLanguage, setManualLanguage] = useState("");
  const [manualPublisher, setManualPublisher] = useState("");
  const [manualNotes, setManualNotes] = useState("");

  const [submitting, setSubmitting] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [failedLookupIsbn, setFailedLookupIsbn] = useState<string | null>(null);
  const lookupAbortRef = useRef<AbortController | null>(null);

  useEffect(() => {
    if (!open) {
      lookupAbortRef.current?.abort();
      lookupAbortRef.current = null;
      return;
    }
    setMode("isbn");
    setScannerOpen(false);
    setIsbnInput("");
    setLookingUp(false);
    setLookupResult(null);
    setFallbackCoverUrl("");
    setIsbnStatus(defaultStatus);
    setIsbnRating(null);
    setIsbnNotes("");
    setManualNotice(null);
    setManualTitle("");
    setManualAuthors("");
    setManualStatus(defaultStatus);
    setManualRating(null);
    setManualFormat("");
    setManualLiteraryForm("");
    setManualGenres([]);
    setManualCoverUrl("");
    setShowMoreDetails(false);
    setManualIsbn("");
    setManualPublishDate("");
    setManualPageCount("");
    setManualDurationMinutes("");
    setManualLanguage("");
    setManualPublisher("");
    setManualNotes("");
    setSubmitting(false);
    setErrorMessage(null);
    setFailedLookupIsbn(null);
    return () => {
      lookupAbortRef.current?.abort();
      lookupAbortRef.current = null;
    };
  }, [open, defaultStatus]);

  useEffect(() => {
    if (!open) {
      return;
    }
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !lookingUp && !submitting) {
        if (scannerOpen) {
          setScannerOpen(false);
        } else {
          onClose();
        }
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [open, lookingUp, submitting, scannerOpen, onClose]);

  const { rendered, closing } = useAnimatedPresence(open, 115);

  if (!rendered) {
    return null;
  }

  const performLookup = async (rawIsbn: string) => {
    const cleaned = cleanIsbn(rawIsbn);
    if (!cleaned || !validateIsbn(cleaned)) {
      setErrorMessage("Please enter a valid 10- or 13-digit ISBN before looking up.");
      setLookupResult(null);
      return;
    }

    lookupAbortRef.current?.abort();
    const controller = new AbortController();
    lookupAbortRef.current = controller;
    setLookingUp(true);
    setErrorMessage(null);
    setFailedLookupIsbn(null);
    setLookupResult(null);

    try {
      const result = await client.lookupBook(cleaned, controller.signal);
      if (controller.signal.aborted) {
        return;
      }
      setLookupResult(result);
      setFallbackCoverUrl("");
      if (result.existing_record) {
        setIsbnStatus(result.existing_record.status);
        setIsbnRating(result.existing_record.rating);
        setIsbnNotes(result.existing_record.notes ?? "");
      } else {
        setIsbnStatus(defaultStatus);
        setIsbnRating(null);
        setIsbnNotes("");
      }
    } catch (err) {
      if (controller.signal.aborted) {
        return;
      }
      if (err instanceof ApiError && err.status === 404) {
        setManualIsbn(cleaned);
        setShowMoreDetails(true);
        setManualNotice(
          `No metadata was found for ISBN ${cleaned}. You can enter its details manually below.`,
        );
        setErrorMessage(null);
        setFailedLookupIsbn(null);
        setScannerOpen(false);
        setMode("manual");
      } else {
        setFailedLookupIsbn(cleaned);
        setErrorMessage(
          err instanceof Error
            ? err.message
            : "External catalog lookup failed. You can retry or enter the book manually.",
        );
      }
    } finally {
      if (lookupAbortRef.current === controller) {
        lookupAbortRef.current = null;
      }
      if (!controller.signal.aborted) {
        setLookingUp(false);
      }
    }
  };

  const handleLookupSubmit = async (event: React.FormEvent) => {
    event.preventDefault();
    await performLookup(isbnInput);
  };

  const handleTrackFromLookup = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!lookupResult || !lookupResult.book.isbn) {
      return;
    }

    if (fallbackCoverUrl.trim() && !isValidHttpUrl(fallbackCoverUrl)) {
      setErrorMessage("Cover URL must start with http:// or https://.");
      return;
    }

    const payload: TrackBookRequest = {
      isbn: lookupResult.book.isbn,
      status: isbnStatus,
      rating: isbnRating,
      notes: isbnNotes.trim() ? isbnNotes.trim() : null,
    };
    if (lookupResult.book.cover_url === null && fallbackCoverUrl.trim()) {
      payload.cover_url = fallbackCoverUrl.trim();
    }

    setSubmitting(true);
    setErrorMessage(null);
    try {
      const { record, created } = await client.trackBookWithMeta(payload);
      if (lookupResult.book.isbn) {
        onRemoveQueuedScan?.(lookupResult.book.isbn);
      } else if (isbnInput.trim()) {
        onRemoveQueuedScan?.(isbnInput);
      }
      onBookAdded(record, !created);
      onClose();
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Could not add book.");
    } finally {
      setSubmitting(false);
    }
  };

  const toggleManualGenre = (genre: string) => {
    setManualGenres((prev) =>
      prev.includes(genre) ? prev.filter((item) => item !== genre) : [...prev, genre],
    );
  };

  const handleManualSubmit = async (event: React.FormEvent) => {
    event.preventDefault();
    const trimmedTitle = manualTitle.trim();
    if (!trimmedTitle) {
      setErrorMessage("Title is required for manual entries.");
      return;
    }

    const cleanedIsbn = manualIsbn.trim() ? cleanIsbn(manualIsbn) : null;
    if (cleanedIsbn !== null && !validateIsbn(cleanedIsbn)) {
      setErrorMessage("Optional ISBN must be a valid ISBN-10 or ISBN-13 (or leave blank).");
      return;
    }

    if (manualCoverUrl.trim() && !isValidHttpUrl(manualCoverUrl)) {
      setErrorMessage("Cover URL must start with http:// or https://.");
      return;
    }

    let pageCount: number | null = null;
    let durationMinutes: number | null = null;
    const showManualPages = manualFormat !== "audiobook";
    const showManualDuration = manualFormat === "" || manualFormat === "audiobook";

    if (showManualDuration && manualDurationMinutes.trim()) {
      if (!/^[1-9]\d*$/.test(manualDurationMinutes.trim())) {
        setErrorMessage("Duration must be a positive whole number of minutes.");
        return;
      }
      durationMinutes = Number.parseInt(manualDurationMinutes.trim(), 10);
    }
    if (showManualPages && manualPageCount.trim()) {
      if (!/^[1-9]\d*$/.test(manualPageCount.trim())) {
        setErrorMessage("Page count must be a positive whole number.");
        return;
      }
      pageCount = Number.parseInt(manualPageCount.trim(), 10);
    }

    const payload: TrackBookRequest = {
      isbn: cleanedIsbn,
      title: trimmedTitle,
      authors: parseCommaList(manualAuthors),
      genres: manualGenres.length > 0 ? manualGenres : null,
      status: manualStatus,
      rating: manualRating,
      format: manualFormat || null,
      literary_form: manualLiteraryForm || null,
      cover_url: manualCoverUrl.trim() ? manualCoverUrl.trim() : null,
      publish_date: manualPublishDate.trim() ? manualPublishDate.trim() : null,
      page_count: pageCount,
      duration_minutes: durationMinutes,
      language: manualLanguage.trim() ? manualLanguage.trim() : null,
      publisher: manualPublisher.trim() ? manualPublisher.trim() : null,
      notes: manualNotes.trim() ? manualNotes.trim() : null,
    };

    setSubmitting(true);
    setErrorMessage(null);
    try {
      const { record, created } = await client.trackBookWithMeta(payload);
      if (cleanedIsbn) {
        onRemoveQueuedScan?.(cleanedIsbn);
      }
      onBookAdded(record, !created);
      onClose();
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Could not save manual entry.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div
      className={`fixed inset-0 z-50 flex items-center justify-center p-gutter-md ${
        closing ? "pointer-events-none" : ""
      }`}
      role="dialog"
      aria-modal="true"
      aria-labelledby="add-book-modal-title"
    >
      {/* Backdrop */}
      <div
        aria-hidden="true"
        onClick={() => {
          if (!lookingUp && !submitting && !closing) {
            onClose();
          }
        }}
        className={`fixed inset-0 bg-light-inverse-surface/50 dark:bg-black/70 backdrop-blur-[2px] ${
          closing ? "animate-backdrop-out" : "animate-backdrop-in"
        }`}
      />

      {/* Modal Panel */}
      <div
        className={`relative z-10 w-full max-w-2xl max-h-[90vh] overflow-y-auto rounded-lg bg-light-surface dark:bg-dark-surface border border-light-outline-variant dark:border-dark-outline-variant shadow-xl flex flex-col ${
          closing ? "animate-modal-out" : "animate-modal-in"
        }`}
      >
        {/* Header */}
        <div className="sticky top-0 z-10 bg-light-surface dark:bg-dark-surface border-b border-light-outline-variant dark:border-dark-outline-variant px-gutter-lg py-gutter-md flex items-center justify-between gap-gutter-sm">
          <div>
            <h2
              id="add-book-modal-title"
              className="font-headline text-headline-md text-light-on-surface dark:text-dark-on-surface"
            >
              Add a Book
            </h2>
            <p className="font-body text-label-md text-light-on-surface-variant dark:text-dark-on-surface-variant">
              Look up metadata by ISBN or add an edition manually.
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            disabled={lookingUp || submitting}
            aria-label="Close add book modal"
            className="inline-flex items-center justify-center w-8 h-8 rounded-full bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant text-light-on-surface dark:text-dark-on-surface hover:bg-light-surface-container-high dark:hover:bg-dark-surface-container-high transition-colors duration-state-change"
          >
            <span aria-hidden="true" className="material-symbols-outlined text-[18px]">
              close
            </span>
          </button>
        </div>

        {/* Context Notice (e.g. returning to Log Session) */}
        {contextNotice && (
          <div
            role="status"
            className="mx-gutter-lg mt-gutter-md rounded-md bg-light-surface-variant/70 dark:bg-dark-surface-variant/70 border border-light-outline-variant dark:border-dark-outline-variant px-gutter-md py-gutter-sm flex items-center gap-gutter-sm font-body text-body-md text-light-on-surface dark:text-dark-on-surface"
          >
            <span
              aria-hidden="true"
              className="material-symbols-outlined text-[18px] text-light-primary dark:text-dark-primary shrink-0"
            >
              info
            </span>
            <span>{contextNotice}</span>
          </div>
        )}

        {/* Cloud Free Quota Notice (when at cap) */}
        {cloudStatus?.official_cloud_mode &&
          cloudStatus.max_tracked_books !== null &&
          cloudStatus.tracked_books_count !== null &&
          cloudStatus.tracked_books_count >= cloudStatus.max_tracked_books && (
            <div
              role="note"
              className="mx-gutter-lg mt-gutter-md rounded-md bg-light-secondary-container/40 dark:bg-dark-secondary-container/40 border border-light-outline-variant dark:border-dark-outline-variant px-gutter-md py-gutter-sm font-body text-body-sm text-light-on-surface dark:text-dark-on-surface"
            >
              Free cloud library limit ({cloudStatus.tracked_books_count}/
              {cloudStatus.max_tracked_books} books) reached. You can still update already-tracked
              editions, support Leafline for unlimited cloud storage, or self-host for free.
            </div>
          )}

        {/* Mode Switch Tabs */}
        <div className="px-gutter-lg pt-gutter-md">
          <div
            role="tablist"
            aria-label="Add book mode"
            className="inline-flex rounded-full bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant p-0.5"
          >
            <button
              type="button"
              role="tab"
              aria-selected={mode === "isbn"}
              disabled={lookingUp || submitting}
              onClick={() => {
                setMode("isbn");
                setManualNotice(null);
                setErrorMessage(null);
                setFailedLookupIsbn(null);
              }}
              className={`inline-flex items-center gap-1.5 px-gutter-md py-1.5 rounded-full font-label text-label-md disabled:opacity-50 transition-colors duration-state-change ${
                mode === "isbn"
                  ? "bg-light-primary dark:bg-dark-primary text-light-on-primary dark:text-dark-on-primary"
                  : "text-light-on-surface-variant dark:text-dark-on-surface-variant hover:text-light-on-surface dark:hover:text-dark-on-surface"
              }`}
            >
              <span aria-hidden="true" className="material-symbols-outlined text-[16px]">
                barcode_scanner
              </span>
              <span>By ISBN</span>
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={mode === "manual"}
              disabled={lookingUp || submitting}
              onClick={() => {
                setMode("manual");
                setScannerOpen(false);
                setErrorMessage(null);
                setFailedLookupIsbn(null);
              }}
              className={`inline-flex items-center gap-1.5 px-gutter-md py-1.5 rounded-full font-label text-label-md disabled:opacity-50 transition-colors duration-state-change ${
                mode === "manual"
                  ? "bg-light-primary dark:bg-dark-primary text-light-on-primary dark:text-dark-on-primary"
                  : "text-light-on-surface-variant dark:text-dark-on-surface-variant hover:text-light-on-surface dark:hover:text-dark-on-surface"
              }`}
            >
              <span aria-hidden="true" className="material-symbols-outlined text-[16px]">
                edit_note
              </span>
              <span>Manual / No ISBN</span>
            </button>
          </div>
        </div>

        {/* Modal Body */}
        <div className="p-gutter-lg flex flex-col gap-gutter-md">
          {errorMessage && (
            <div
              role="alert"
              className="rounded-md bg-light-error-container dark:bg-dark-error-container border border-light-error dark:border-dark-error px-gutter-md py-gutter-sm font-body text-body-md text-light-on-error-container dark:text-dark-on-error-container flex flex-col gap-gutter-xs"
            >
              <span>{errorMessage}</span>
              {mode === "isbn" && failedLookupIsbn && (
                <div>
                  <button
                    type="button"
                    disabled={lookingUp || submitting}
                    onClick={() => {
                      setManualIsbn(failedLookupIsbn);
                      setShowMoreDetails(true);
                      setManualNotice(
                        `External lookup was unavailable for ISBN ${failedLookupIsbn}. Enter its details manually below.`,
                      );
                      setErrorMessage(null);
                      setFailedLookupIsbn(null);
                      setMode("manual");
                    }}
                    className="font-label text-label-md underline hover:opacity-80 disabled:opacity-50"
                  >
                    Enter details manually instead
                  </button>
                </div>
              )}
            </div>
          )}

          {mode === "isbn" ? (
            <div className="flex flex-col gap-gutter-md">
              {/* Lookup Form */}
              <form
                onSubmit={(event) => void handleLookupSubmit(event)}
                className="flex flex-col sm:flex-row gap-gutter-sm"
              >
                <div className="flex-1">
                  <label htmlFor="add-isbn-input" className="sr-only">
                    ISBN-10 or ISBN-13
                  </label>
                  <input
                    id="add-isbn-input"
                    type="text"
                    placeholder="Enter ISBN-10 or ISBN-13 (e.g. 9780441172719)"
                    value={isbnInput}
                    disabled={lookingUp || submitting}
                    onChange={(event) => setIsbnInput(event.target.value)}
                    className={`${INPUT_CLASSES} font-mono text-mono-sm`}
                  />
                </div>
                <div className="flex items-center gap-gutter-sm shrink-0">
                  <button
                    type="button"
                    disabled={lookingUp || submitting}
                    aria-label="Scan ISBN barcode"
                    aria-expanded={scannerOpen}
                    onClick={() => setScannerOpen((prev) => !prev)}
                    className={`inline-flex items-center justify-center gap-1.5 px-gutter-md py-gutter-sm rounded-full border font-label text-label-md disabled:opacity-60 transition-colors duration-state-change ${
                      scannerOpen
                        ? "bg-light-surface-variant dark:bg-dark-surface-variant border-light-primary dark:border-dark-primary text-light-primary dark:text-dark-primary"
                        : "bg-light-surface-container-low dark:bg-dark-surface-container border-light-outline-variant dark:border-dark-outline-variant text-light-on-surface dark:text-dark-on-surface hover:border-light-primary dark:hover:border-dark-primary hover:text-light-primary dark:hover:text-dark-primary"
                    }`}
                  >
                    <span aria-hidden="true" className="material-symbols-outlined text-[18px]">
                      qr_code_scanner
                    </span>
                    <span>Scan</span>
                  </button>
                  <button
                    type="submit"
                    disabled={lookingUp || submitting}
                    className="inline-flex items-center justify-center gap-1.5 px-gutter-lg py-gutter-sm rounded-full bg-light-primary dark:bg-dark-primary text-light-on-primary dark:text-dark-on-primary hover:bg-light-primary-container dark:hover:bg-dark-primary-container dark:hover:text-dark-on-primary-container disabled:opacity-60 font-label text-label-lg shrink-0 transition-colors duration-state-change"
                  >
                    <span aria-hidden="true" className="material-symbols-outlined text-[18px]">
                      search
                    </span>
                    <span>{lookingUp ? "Looking up..." : "Lookup"}</span>
                  </button>
                </div>
              </form>

              {/* Inline Camera / Photo Barcode Scanner */}
              <IsbnScannerPanel
                open={scannerOpen}
                queueCount={scanQueue.length}
                queuedIsbns={new Set(scanQueue.map((item) => item.isbn))}
                onSingleScan={(isbn) => {
                  setScannerOpen(false);
                  setIsbnInput(isbn);
                  void performLookup(isbn);
                }}
                onBulkScan={(isbn) => {
                  if (onEnqueueScan) {
                    return onEnqueueScan(isbn);
                  }
                  return { added: false, queueCount: scanQueue.length };
                }}
                onClose={() => setScannerOpen(false)}
              />

              {/* Persistent Bulk-Scan Queue */}
              {scanQueue.length > 0 && (
                <section
                  aria-label="Scanned ISBN queue"
                  className="rounded-md bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant p-gutter-md flex flex-col gap-gutter-xs"
                >
                  <div className="flex items-center justify-between gap-gutter-sm">
                    <h3 className="font-label text-label-md text-light-on-surface dark:text-dark-on-surface">
                      Scanned queue ({scanQueue.length})
                    </h3>
                    {onClearScanQueue && (
                      <button
                        type="button"
                        disabled={lookingUp || submitting}
                        onClick={onClearScanQueue}
                        className="font-label text-label-sm text-light-error dark:text-dark-error hover:underline disabled:opacity-40"
                      >
                        Clear all
                      </button>
                    )}
                  </div>
                  <p className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                    Pick any book below to look up and add whenever you&apos;re ready.
                  </p>
                  <div className="flex flex-wrap gap-gutter-xs pt-0.5">
                    {scanQueue.map((item) => (
                      <div
                        key={item.isbn}
                        className="inline-flex items-center rounded-full bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant overflow-hidden"
                      >
                        <button
                          type="button"
                          disabled={lookingUp || submitting}
                          onClick={() => {
                            setScannerOpen(false);
                            setMode("isbn");
                            setIsbnInput(item.isbn);
                            void performLookup(item.isbn);
                          }}
                          className="pl-gutter-sm pr-1.5 py-1 font-mono text-mono-sm text-light-primary dark:text-dark-primary hover:bg-light-surface-variant dark:hover:bg-dark-surface-variant disabled:opacity-50 transition-colors duration-state-change"
                        >
                          {item.isbn}
                        </button>
                        {onRemoveQueuedScan && (
                          <button
                            type="button"
                            disabled={lookingUp || submitting}
                            aria-label={`Remove ${item.isbn} from queue`}
                            onClick={() => onRemoveQueuedScan(item.isbn)}
                            className="pr-2 pl-1 py-1 text-light-on-surface-variant dark:text-dark-on-surface-variant hover:text-light-error dark:hover:text-dark-error disabled:opacity-40 transition-colors duration-state-change"
                          >
                            <span aria-hidden="true" className="material-symbols-outlined text-[14px]">
                              close
                            </span>
                          </button>
                        )}
                      </div>
                    ))}
                  </div>
                </section>
              )}

              {/* Lookup Preview Card & Save Form */}
              {lookupResult && (
                <form
                  onSubmit={(event) => void handleTrackFromLookup(event)}
                  className="flex flex-col gap-gutter-md rounded-md bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant p-gutter-md"
                >
                  {lookupResult.already_tracked && (
                    <div
                      role="note"
                      className="rounded-md bg-light-surface-variant dark:bg-dark-surface-variant border border-light-outline-variant dark:border-dark-outline-variant px-gutter-md py-gutter-sm font-body text-label-md text-light-primary dark:text-dark-primary"
                    >
                      This edition is already in your library. Saving will update your existing
                      reading record.
                    </div>
                  )}

                  <div className="flex gap-gutter-md items-start">
                    <BookCover
                      title={lookupResult.book.title}
                      authors={lookupResult.book.authors}
                      coverUrl={lookupResult.book.cover_url ?? (fallbackCoverUrl.trim() || null)}
                      variant="drawer"
                      loading="eager"
                      className="w-20 aspect-[2/3] rounded-sm shrink-0"
                      imgClassName="object-cover border border-light-outline-variant dark:border-dark-outline-variant"
                    />
                    <div className="min-w-0 flex-1 flex flex-col gap-gutter-xs">
                      <h3 className="font-headline text-title-lg text-light-on-surface dark:text-dark-on-surface">
                        {lookupResult.book.title}
                      </h3>
                      <p className="font-body text-body-md text-light-on-surface-variant dark:text-dark-on-surface-variant">
                        {formatAuthors(lookupResult.book.authors)}
                      </p>
                      <p className="font-mono text-mono-sm text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums">
                        ISBN {lookupResult.book.isbn}
                        {lookupResult.book.publish_date
                          ? ` · ${lookupResult.book.publish_date}`
                          : ""}
                      </p>
                      {formatEditionMeta(lookupResult.book) && (
                        <p className="font-mono text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                          {formatEditionMeta(lookupResult.book)}
                        </p>
                      )}
                      <div className="flex flex-wrap items-center gap-gutter-xs pt-0.5">
                        <span className="px-gutter-sm py-0.5 rounded-full bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                          {lookupResult.in_local_catalog
                            ? "Local catalog"
                            : SOURCE_LABELS[lookupResult.book.source]}
                        </span>
                        {(lookupResult.book.genres ?? []).map((genre) => (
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

                  {lookupResult.book.cover_url === null && !lookupResult.in_local_catalog && (
                    <div className="flex flex-col gap-gutter-xs">
                      <label
                        htmlFor="lookup-fallback-cover"
                        className="font-label text-label-md text-light-on-surface-variant dark:text-dark-on-surface-variant"
                      >
                        Optional cover URL (none returned by provider)
                      </label>
                      <input
                        id="lookup-fallback-cover"
                        type="url"
                        placeholder="https://example.com/cover.jpg"
                        value={fallbackCoverUrl}
                        disabled={submitting}
                        onChange={(event) => setFallbackCoverUrl(event.target.value)}
                        className={INPUT_CLASSES}
                      />
                    </div>
                  )}

                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-gutter-md">
                    <div className="flex flex-col gap-gutter-xs">
                      <label
                        htmlFor="lookup-status"
                        className="font-label text-label-md text-light-on-surface-variant dark:text-dark-on-surface-variant"
                      >
                        Shelf status
                      </label>
                      <select
                        id="lookup-status"
                        value={isbnStatus}
                        disabled={submitting}
                        onChange={(event) => setIsbnStatus(event.target.value as ReadingStatus)}
                        className={INPUT_CLASSES}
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
                          value={isbnRating}
                          size="md"
                          showZeroOption
                          disabled={submitting}
                          labelPrefix="New book rating"
                          onChange={setIsbnRating}
                        />
                        {isbnRating !== null && (
                          <button
                            type="button"
                            onClick={() => setIsbnRating(null)}
                            className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant hover:text-light-primary dark:hover:text-dark-primary underline"
                          >
                            Clear
                          </button>
                        )}
                      </div>
                    </div>
                  </div>

                  <div className="flex flex-col gap-gutter-xs">
                    <label
                      htmlFor="lookup-notes"
                      className="font-label text-label-md text-light-on-surface-variant dark:text-dark-on-surface-variant"
                    >
                      Personal notes (optional)
                    </label>
                    <textarea
                      id="lookup-notes"
                      rows={2}
                      placeholder="Where you heard about it, reading goals, or impressions..."
                      value={isbnNotes}
                      disabled={submitting}
                      onChange={(event) => setIsbnNotes(event.target.value)}
                      className={INPUT_CLASSES}
                    />
                  </div>

                  <div className="flex items-center justify-end gap-gutter-sm pt-gutter-xs">
                    <button
                      type="button"
                      disabled={submitting}
                      onClick={onClose}
                      className="px-gutter-md py-gutter-sm rounded-full bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant font-label text-label-md"
                    >
                      Cancel
                    </button>
                    <button
                      type="submit"
                      disabled={submitting}
                      className="inline-flex items-center gap-1.5 px-gutter-lg py-gutter-sm rounded-full bg-light-primary dark:bg-dark-primary text-light-on-primary dark:text-dark-on-primary hover:bg-light-primary-container dark:hover:bg-dark-primary-container dark:hover:text-dark-on-primary-container disabled:opacity-60 font-label text-label-lg transition-colors duration-state-change"
                    >
                      <span aria-hidden="true" className="material-symbols-outlined text-[18px]">
                        {lookupResult.already_tracked ? "save" : "library_add"}
                      </span>
                      <span>
                        {submitting
                          ? "Saving..."
                          : lookupResult.already_tracked
                            ? "Update Record"
                            : "Add to Library"}
                      </span>
                    </button>
                  </div>
                </form>
              )}
            </div>
          ) : (
            /* Manual / No-ISBN Form */
            <form
              onSubmit={(event) => void handleManualSubmit(event)}
              className="flex flex-col gap-gutter-md"
            >
              {manualNotice && (
                <div
                  role="note"
                  className="rounded-md bg-light-surface-variant/70 dark:bg-dark-surface-variant/70 border border-light-outline-variant dark:border-dark-outline-variant px-gutter-md py-gutter-sm font-body text-label-md text-light-on-surface dark:text-dark-on-surface"
                >
                  {manualNotice}
                </div>
              )}

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-gutter-md">
                <div className="flex flex-col gap-gutter-xs sm:col-span-2">
                  <label
                    htmlFor="manual-title"
                    className="font-label text-label-md text-light-on-surface-variant dark:text-dark-on-surface-variant"
                  >
                    Title *
                  </label>
                  <input
                    id="manual-title"
                    type="text"
                    required
                    placeholder="e.g. Local Indie Zine"
                    value={manualTitle}
                    disabled={submitting}
                    onChange={(event) => setManualTitle(event.target.value)}
                    className={INPUT_CLASSES}
                  />
                </div>

                <div className="flex flex-col gap-gutter-xs sm:col-span-2">
                  <label
                    htmlFor="manual-authors"
                    className="font-label text-label-md text-light-on-surface-variant dark:text-dark-on-surface-variant"
                  >
                    Author(s) (comma-separated)
                  </label>
                  <input
                    id="manual-authors"
                    type="text"
                    placeholder="e.g. Ursula K. Le Guin, Jane Doe"
                    value={manualAuthors}
                    disabled={submitting}
                    onChange={(event) => setManualAuthors(event.target.value)}
                    className={INPUT_CLASSES}
                  />
                </div>

                <div className="flex flex-col gap-gutter-xs">
                  <label
                    htmlFor="manual-status"
                    className="font-label text-label-md text-light-on-surface-variant dark:text-dark-on-surface-variant"
                  >
                    Shelf status
                  </label>
                  <select
                    id="manual-status"
                    value={manualStatus}
                    disabled={submitting}
                    onChange={(event) => setManualStatus(event.target.value as ReadingStatus)}
                    className={INPUT_CLASSES}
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
                      value={manualRating}
                      size="md"
                      showZeroOption
                      disabled={submitting}
                      labelPrefix="Manual book rating"
                      onChange={setManualRating}
                    />
                    {manualRating !== null && (
                      <button
                        type="button"
                        onClick={() => setManualRating(null)}
                        className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant hover:text-light-primary dark:hover:text-dark-primary underline"
                      >
                        Clear
                      </button>
                    )}
                  </div>
                </div>

                <div className="flex flex-col gap-gutter-xs">
                  <label
                    htmlFor="manual-format"
                    className="font-label text-label-md text-light-on-surface-variant dark:text-dark-on-surface-variant"
                  >
                    Format
                  </label>
                  <select
                    id="manual-format"
                    value={manualFormat}
                    disabled={submitting}
                    onChange={(event) =>
                      setManualFormat(event.target.value as BookFormat | "")
                    }
                    className={INPUT_CLASSES}
                  >
                    <option value="">Unspecified</option>
                    {FORMAT_OPTIONS.map((option) => (
                      <option key={option} value={option}>
                        {FORMAT_LABELS[option]}
                      </option>
                    ))}
                  </select>
                </div>

                <div className="flex flex-col gap-gutter-xs">
                  <label
                    htmlFor="manual-literary-form"
                    className="font-label text-label-md text-light-on-surface-variant dark:text-dark-on-surface-variant"
                  >
                    Literary form
                  </label>
                  <select
                    id="manual-literary-form"
                    value={manualLiteraryForm}
                    disabled={submitting}
                    onChange={(event) =>
                      setManualLiteraryForm(event.target.value as LiteraryForm | "")
                    }
                    className={INPUT_CLASSES}
                  >
                    <option value="">Unspecified</option>
                    {LITERARY_FORM_OPTIONS.map((option) => (
                      <option key={option} value={option}>
                        {LITERARY_FORM_LABELS[option]}
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              {/* Genres multi-select chips */}
              <div className="flex flex-col gap-gutter-xs">
                <span className="font-label text-label-md text-light-on-surface-variant dark:text-dark-on-surface-variant">
                  Genres
                </span>
                <div className="flex flex-wrap gap-1.5">
                  {CANONICAL_GENRES.map((genre) => {
                    const selected = manualGenres.includes(genre);
                    return (
                      <button
                        key={genre}
                        type="button"
                        aria-pressed={selected}
                        disabled={submitting}
                        onClick={() => toggleManualGenre(genre)}
                        className={`px-gutter-sm py-1 rounded-full font-label text-label-sm border transition-colors duration-state-change ${
                          selected
                            ? "bg-light-primary dark:bg-dark-primary text-light-on-primary dark:text-dark-on-primary border-light-primary dark:border-dark-primary"
                            : "bg-light-surface-container-low dark:bg-dark-surface-container text-light-on-surface-variant dark:text-dark-on-surface-variant border-light-outline-variant dark:border-dark-outline-variant hover:border-light-primary dark:hover:border-dark-primary"
                        }`}
                      >
                        {genre}
                      </button>
                    );
                  })}
                </div>
              </div>

              {/* Cover URL */}
              <div className="flex flex-col gap-gutter-xs">
                <label
                  htmlFor="manual-cover-url"
                  className="font-label text-label-md text-light-on-surface-variant dark:text-dark-on-surface-variant"
                >
                  Cover image URL (optional)
                </label>
                <input
                  id="manual-cover-url"
                  type="url"
                  placeholder="https://example.com/cover.jpg"
                  value={manualCoverUrl}
                  disabled={submitting}
                  onChange={(event) => setManualCoverUrl(event.target.value)}
                  className={INPUT_CLASSES}
                />
              </div>

              {/* Collapsible More Details */}
              <div className="border-t border-light-outline-variant dark:border-dark-outline-variant pt-gutter-sm">
                <button
                  type="button"
                  aria-expanded={showMoreDetails}
                  onClick={() => setShowMoreDetails((prev) => !prev)}
                  className="inline-flex items-center gap-1 font-label text-label-md text-light-primary dark:text-dark-primary hover:underline"
                >
                  <span aria-hidden="true" className="material-symbols-outlined text-[18px]">
                    {showMoreDetails ? "expand_less" : "expand_more"}
                  </span>
                  <span>More details</span>
                </button>

                {showMoreDetails && (
                  <div className="mt-gutter-md grid grid-cols-1 sm:grid-cols-2 gap-gutter-md">
                    <div className="flex flex-col gap-gutter-xs">
                      <label
                        htmlFor="manual-isbn"
                        className="font-label text-label-md text-light-on-surface-variant dark:text-dark-on-surface-variant"
                      >
                        ISBN (optional)
                      </label>
                      <input
                        id="manual-isbn"
                        type="text"
                        placeholder="Leave blank if no ISBN"
                        value={manualIsbn}
                        disabled={submitting}
                        onChange={(event) => setManualIsbn(event.target.value)}
                        className={`${INPUT_CLASSES} font-mono text-mono-sm`}
                      />
                      <span className="font-body text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                        Known ISBNs use existing catalog metadata; use &ldquo;By ISBN&rdquo; to
                        preview first.
                      </span>
                    </div>

                    <div className="flex flex-col gap-gutter-xs">
                      <label
                        htmlFor="manual-publish-date"
                        className="font-label text-label-md text-light-on-surface-variant dark:text-dark-on-surface-variant"
                      >
                        Publish date
                      </label>
                      <input
                        id="manual-publish-date"
                        type="text"
                        placeholder="YYYY or YYYY-MM-DD"
                        value={manualPublishDate}
                        disabled={submitting}
                        onChange={(event) => setManualPublishDate(event.target.value)}
                        className={`${INPUT_CLASSES} font-mono text-mono-sm`}
                      />
                    </div>

                    {manualFormat !== "audiobook" && (
                      <div className="flex flex-col gap-gutter-xs">
                        <label
                          htmlFor="manual-pages"
                          className="font-label text-label-md text-light-on-surface-variant dark:text-dark-on-surface-variant"
                        >
                          Pages
                        </label>
                        <input
                          id="manual-pages"
                          type="number"
                          min={1}
                          step={1}
                          placeholder="e.g. 320"
                          value={manualPageCount}
                          disabled={submitting}
                          onChange={(event) => setManualPageCount(event.target.value)}
                          className={`${INPUT_CLASSES} font-mono text-mono-sm`}
                        />
                      </div>
                    )}

                    {(manualFormat === "" || manualFormat === "audiobook") && (
                      <div className="flex flex-col gap-gutter-xs">
                        <label
                          htmlFor="manual-duration"
                          className="font-label text-label-md text-light-on-surface-variant dark:text-dark-on-surface-variant"
                        >
                          Duration (minutes)
                        </label>
                        <input
                          id="manual-duration"
                          type="number"
                          min={1}
                          step={1}
                          placeholder="e.g. 540"
                          value={manualDurationMinutes}
                          disabled={submitting}
                          onChange={(event) => setManualDurationMinutes(event.target.value)}
                          className={`${INPUT_CLASSES} font-mono text-mono-sm`}
                        />
                      </div>
                    )}

                    <div className="flex flex-col gap-gutter-xs">
                      <label
                        htmlFor="manual-language"
                        className="font-label text-label-md text-light-on-surface-variant dark:text-dark-on-surface-variant"
                      >
                        Language
                      </label>
                      <input
                        id="manual-language"
                        type="text"
                        placeholder="e.g. en, es, fr"
                        value={manualLanguage}
                        disabled={submitting}
                        onChange={(event) => setManualLanguage(event.target.value)}
                        className={INPUT_CLASSES}
                      />
                    </div>

                    <div className="flex flex-col gap-gutter-xs sm:col-span-2">
                      <label
                        htmlFor="manual-publisher"
                        className="font-label text-label-md text-light-on-surface-variant dark:text-dark-on-surface-variant"
                      >
                        Publisher
                      </label>
                      <input
                        id="manual-publisher"
                        type="text"
                        placeholder="e.g. Self-published"
                        value={manualPublisher}
                        disabled={submitting}
                        onChange={(event) => setManualPublisher(event.target.value)}
                        className={INPUT_CLASSES}
                      />
                    </div>

                    <div className="flex flex-col gap-gutter-xs sm:col-span-2">
                      <label
                        htmlFor="manual-notes"
                        className="font-label text-label-md text-light-on-surface-variant dark:text-dark-on-surface-variant"
                      >
                        Personal notes
                      </label>
                      <textarea
                        id="manual-notes"
                        rows={2}
                        placeholder="Favorite quotes, edition details, or thoughts..."
                        value={manualNotes}
                        disabled={submitting}
                        onChange={(event) => setManualNotes(event.target.value)}
                        className={INPUT_CLASSES}
                      />
                    </div>
                  </div>
                )}
              </div>

              <div className="flex items-center justify-end gap-gutter-sm pt-gutter-sm border-t border-light-outline-variant dark:border-dark-outline-variant">
                <button
                  type="button"
                  disabled={submitting}
                  onClick={onClose}
                  className="px-gutter-md py-gutter-sm rounded-full bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant font-label text-label-md"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={submitting}
                  className="inline-flex items-center gap-1.5 px-gutter-lg py-gutter-sm rounded-full bg-light-primary dark:bg-dark-primary text-light-on-primary dark:text-dark-on-primary hover:bg-light-primary-container dark:hover:bg-dark-primary-container dark:hover:text-dark-on-primary-container disabled:opacity-60 font-label text-label-lg transition-colors duration-state-change"
                >
                  <span aria-hidden="true" className="material-symbols-outlined text-[18px]">
                    library_add
                  </span>
                  <span>{submitting ? "Saving..." : "Add to Library"}</span>
                </button>
              </div>
            </form>
          )}
        </div>
      </div>
    </div>
  );
}
