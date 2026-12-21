import { useEffect, useMemo, useState } from "react";

import { BookTrackerApiClient } from "../api/client";
import { useAnimatedPresence } from "../hooks/useAnimatedPresence";
import type {
  CreateReadingSessionRequest,
  ReadingSessionCreateResponse,
  ReadingStatus,
  UserBookResponse,
} from "../types/api";
import {
  STATUS_LABELS,
  formatAuthors,
  formatDuration,
  formatEditionMeta,
  formatProgressSummary,
} from "../utils/formatters";
import { BookCover } from "./BookCover";
import { cleanIsbn, toIsbn13 } from "../utils/isbn";

export interface LogSessionModalProps {
  open: boolean;
  client: BookTrackerApiClient;
  initialBook: UserBookResponse | null;
  onClose: () => void;
  onRequestAddNewBook: () => void;
  onSessionLogged: (result: ReadingSessionCreateResponse) => void;
  onMarkCompleted: (recordId: number, readDate: string) => Promise<void>;
}

const INPUT_CLASSES =
  "w-full rounded-md bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant px-gutter-md py-gutter-sm font-body text-body-md text-light-on-surface dark:text-dark-on-surface placeholder:text-light-on-surface-variant dark:placeholder:text-dark-on-surface-variant focus:border-light-primary dark:focus:border-dark-primary focus:ring-0 disabled:opacity-50";

const STATUS_PICKER_ORDER: Record<ReadingStatus, number> = {
  reading: 0,
  to_read: 1,
  completed: 2,
  abandoned: 3,
};

function getTodayIsoDate(): string {
  const now = new Date();
  const year = now.getFullYear();
  const month = String(now.getMonth() + 1).padStart(2, "0");
  const day = String(now.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

function reachedBookEnd(result: ReadingSessionCreateResponse): boolean {
  const { record, session } = result;
  if (record.status === "completed") {
    return false;
  }
  const progress = record.progress;
  if (record.book.format === "audiobook") {
    return Boolean(
      record.book.duration_minutes &&
        progress &&
        progress.progress_percent !== null &&
        progress.progress_percent >= 100,
    );
  }
  if (record.book.page_count !== null) {
    if (session.current_page !== null && session.current_page >= record.book.page_count) {
      return true;
    }
    if (progress && progress.progress_percent !== null && progress.progress_percent >= 100) {
      return true;
    }
  }
  return false;
}

export function LogSessionModal({
  open,
  client,
  initialBook,
  onClose,
  onRequestAddNewBook,
  onSessionLogged,
  onMarkCompleted,
}: LogSessionModalProps) {
  const [selectedBook, setSelectedBook] = useState<UserBookResponse | null>(initialBook);
  const [pickerBooks, setPickerBooks] = useState<UserBookResponse[]>([]);
  const [pickerLoading, setPickerLoading] = useState(false);
  const [pickerError, setPickerError] = useState<string | null>(null);
  const [pickerSearch, setPickerSearch] = useState("");
  const [debouncedPickerSearch, setDebouncedPickerSearch] = useState("");
  const [changingBook, setChangingBook] = useState(false);

  const [sessionDate, setSessionDate] = useState<string>(getTodayIsoDate);
  const [currentPage, setCurrentPage] = useState("");
  const [pagesRead, setPagesRead] = useState("");
  const [pagesReadManual, setPagesReadManual] = useState(false);
  const [durationMinutes, setDurationMinutes] = useState("");
  const [currentChapter, setCurrentChapter] = useState("");
  const [notes, setNotes] = useState("");

  const [submitting, setSubmitting] = useState(false);
  const [markingCompleted, setMarkingCompleted] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [completionPrompt, setCompletionPrompt] = useState<{
    recordId: number;
    title: string;
    sessionDate: string;
  } | null>(null);

  useEffect(() => {
    if (!open) {
      return;
    }
    setSelectedBook(initialBook);
    setChangingBook(initialBook === null);
    setPickerSearch("");
    setDebouncedPickerSearch("");
    setPickerError(null);
    setSessionDate(getTodayIsoDate());
    setCurrentPage("");
    setPagesRead("");
    setPagesReadManual(false);
    setDurationMinutes("");
    setCurrentChapter("");
    setNotes("");
    setSubmitting(false);
    setMarkingCompleted(false);
    setErrorMessage(null);
    setCompletionPrompt(null);
  }, [open, initialBook]);

  useEffect(() => {
    if (!open || !changingBook) {
      return;
    }
    const trimmed = pickerSearch.trim();
    if (!trimmed) {
      setDebouncedPickerSearch("");
      return;
    }
    const timer = window.setTimeout(() => {
      setDebouncedPickerSearch(trimmed);
    }, 200);
    return () => window.clearTimeout(timer);
  }, [open, changingBook, pickerSearch]);

  useEffect(() => {
    if (!open || !changingBook) {
      return;
    }
    const controller = new AbortController();
    setPickerLoading(true);
    setPickerError(null);
    client
      .listBooks(
        {
          q: debouncedPickerSearch || undefined,
          limit: 100,
          sort_by: "title",
          sort_dir: "asc",
        },
        controller.signal,
      )
      .then((res) => {
        if (controller.signal.aborted) {
          return;
        }
        const sorted = [...res.items].sort((a, b) => {
          const rankDiff = STATUS_PICKER_ORDER[a.status] - STATUS_PICKER_ORDER[b.status];
          if (rankDiff !== 0) {
            return rankDiff;
          }
          return a.book.title.localeCompare(b.book.title);
        });
        setPickerBooks(sorted);
        setPickerLoading(false);
      })
      .catch((err) => {
        if (controller.signal.aborted) {
          return;
        }
        setPickerError(err instanceof Error ? err.message : "Could not load your library.");
        setPickerLoading(false);
      });
    return () => controller.abort();
  }, [open, changingBook, client, debouncedPickerSearch]);

  useEffect(() => {
    if (!open) {
      return;
    }
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !submitting && !markingCompleted) {
        onClose();
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [open, submitting, markingCompleted, onClose]);

  const filteredPickerBooks = useMemo(() => {
    const rawQuery = pickerSearch.trim();
    if (!rawQuery) {
      return pickerBooks;
    }
    const query = rawQuery.toLowerCase();
    const cleanedQuery = cleanIsbn(rawQuery);
    const canonicalIsbn13 = toIsbn13(rawQuery);
    return pickerBooks.filter((item) => {
      const titleMatch = item.book.title.toLowerCase().includes(query);
      const authorMatch = item.book.authors.some((a) => a.toLowerCase().includes(query));
      const storedIsbn = item.book.isbn ?? "";
      const isbnMatch =
        storedIsbn.toLowerCase().includes(query) ||
        (cleanedQuery.length >= 4 && storedIsbn.toUpperCase().includes(cleanedQuery)) ||
        (canonicalIsbn13 !== null && storedIsbn === canonicalIsbn13);
      return titleMatch || authorMatch || isbnMatch;
    });
  }, [pickerBooks, pickerSearch]);

  const { rendered, closing } = useAnimatedPresence(open, 115);

  if (!rendered) {
    return null;
  }

  const isAudiobook = selectedBook?.book.format === "audiobook";
  const previousLatestPage = selectedBook?.progress?.latest_page ?? null;
  const previousLatestChapter = selectedBook?.progress?.latest_chapter ?? null;

  const handleSelectBookFromPicker = (book: UserBookResponse) => {
    setSelectedBook(book);
    setChangingBook(false);
    setCurrentPage("");
    setPagesRead("");
    setPagesReadManual(false);
    setErrorMessage(null);
  };

  const handleCurrentPageChange = (rawValue: string) => {
    setCurrentPage(rawValue);
    if (pagesReadManual) {
      return;
    }
    const trimmed = rawValue.trim();
    if (/^\d+$/.test(trimmed)) {
      const parsedCurrent = Number.parseInt(trimmed, 10);
      const baseline = previousLatestPage ?? 0;
      const delta = parsedCurrent - baseline;
      if (delta > 0) {
        setPagesRead(String(delta));
      } else {
        setPagesRead("");
      }
    } else if (trimmed === "") {
      setPagesRead("");
    }
  };

  const handlePagesReadChange = (rawValue: string) => {
    setPagesRead(rawValue);
    setPagesReadManual(rawValue.trim().length > 0);
  };

  const handleSubmit = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!selectedBook) {
      setErrorMessage("Please select a book first.");
      return;
    }

    const cleanDate = sessionDate.trim();
    if (!/^\d{4}-\d{2}-\d{2}$/.test(cleanDate)) {
      setErrorMessage("Session date must be in YYYY-MM-DD format.");
      return;
    }

    let parsedCurrentPage: number | null = null;
    let parsedPagesRead: number | null = null;
    if (!isAudiobook) {
      const trimmedCurrent = currentPage.trim();
      if (trimmedCurrent !== "") {
        if (!/^\d+$/.test(trimmedCurrent)) {
          setErrorMessage("Current page must be 0 or a positive whole number.");
          return;
        }
        parsedCurrentPage = Number.parseInt(trimmedCurrent, 10);
      }

      const trimmedPages = pagesRead.trim();
      if (trimmedPages !== "") {
        if (!/^[1-9]\d*$/.test(trimmedPages)) {
          setErrorMessage("Pages read must be a positive whole number.");
          return;
        }
        parsedPagesRead = Number.parseInt(trimmedPages, 10);
      }
    }

    let parsedDuration: number | null = null;
    const trimmedDuration = durationMinutes.trim();
    if (trimmedDuration !== "") {
      if (!/^[1-9]\d*$/.test(trimmedDuration)) {
        setErrorMessage("Duration must be a positive whole number of minutes.");
        return;
      }
      parsedDuration = Number.parseInt(trimmedDuration, 10);
    }

    const cleanChapter = currentChapter.trim() || null;
    const cleanNotes = notes.trim() || null;

    if (
      parsedPagesRead === null &&
      parsedCurrentPage === null &&
      parsedDuration === null &&
      cleanChapter === null &&
      cleanNotes === null
    ) {
      setErrorMessage(
        "Log at least one detail (pages read, current page, duration, chapter, or notes).",
      );
      return;
    }

    const payload: CreateReadingSessionRequest = {
      session_date: cleanDate,
      pages_read: parsedPagesRead,
      current_page: parsedCurrentPage,
      duration_minutes: parsedDuration,
      current_chapter: cleanChapter,
      notes: cleanNotes,
    };

    setSubmitting(true);
    setErrorMessage(null);
    try {
      const result = await client.createReadingSession(selectedBook.id, payload);
      onSessionLogged(result);
      setSelectedBook(result.record);
      if (reachedBookEnd(result)) {
        setCompletionPrompt({
          recordId: result.record.id,
          title: result.record.book.title,
          sessionDate: result.session.session_date,
        });
      } else {
        onClose();
      }
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Could not log reading session.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleConfirmCompleted = async () => {
    if (!completionPrompt) {
      return;
    }
    setMarkingCompleted(true);
    setErrorMessage(null);
    try {
      await onMarkCompleted(completionPrompt.recordId, completionPrompt.sessionDate);
      onClose();
    } catch (err) {
      setErrorMessage(err instanceof Error ? err.message : "Could not mark book completed.");
    } finally {
      setMarkingCompleted(false);
    }
  };

  const isBusy = submitting || markingCompleted;
  const autoDerivedHint =
    !isAudiobook && !pagesReadManual && pagesRead.trim() !== "" && currentPage.trim() !== ""
      ? previousLatestPage !== null
        ? `Auto from p. ${previousLatestPage} → ${currentPage.trim()} (editable)`
        : `Auto from current page (editable)`
      : null;

  return (
    <div
      className={`fixed inset-0 z-50 flex items-center justify-center p-gutter-md ${
        closing ? "pointer-events-none" : ""
      }`}
      role="dialog"
      aria-modal="true"
      aria-labelledby="log-session-modal-title"
    >
      {/* Backdrop */}
      <div
        aria-hidden="true"
        onClick={() => {
          if (!isBusy && !closing) {
            onClose();
          }
        }}
        className={`fixed inset-0 bg-light-inverse-surface/50 dark:bg-black/70 backdrop-blur-[2px] ${
          closing ? "animate-backdrop-out" : "animate-backdrop-in"
        }`}
      />

      {/* Modal Panel */}
      <div
        className={`relative z-10 w-full max-w-xl max-h-[90vh] overflow-y-auto rounded-lg bg-light-surface dark:bg-dark-surface border border-light-outline-variant dark:border-dark-outline-variant shadow-xl flex flex-col ${
          closing ? "animate-modal-out" : "animate-modal-in"
        }`}
      >
        {/* Header */}
        <div className="sticky top-0 z-10 bg-light-surface dark:bg-dark-surface border-b border-light-outline-variant dark:border-dark-outline-variant px-gutter-lg py-gutter-md flex items-center justify-between gap-gutter-sm">
          <div>
            <h2
              id="log-session-modal-title"
              className="font-headline text-headline-md text-light-on-surface dark:text-dark-on-surface"
            >
              Log Reading Session
            </h2>
            <p className="font-body text-label-md text-light-on-surface-variant dark:text-dark-on-surface-variant">
              Track pages, time, chapter progress, and quick session notes.
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            disabled={isBusy}
            aria-label="Close log session modal"
            className="inline-flex items-center justify-center w-8 h-8 rounded-full bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant text-light-on-surface dark:text-dark-on-surface hover:bg-light-surface-container-high dark:hover:bg-dark-surface-container-high transition-colors duration-state-change"
          >
            <span aria-hidden="true" className="material-symbols-outlined text-[18px]">
              close
            </span>
          </button>
        </div>

        {/* Body */}
        <div className="p-gutter-lg flex flex-col gap-gutter-md">
          {errorMessage && (
            <div
              role="alert"
              className="rounded-md bg-light-error-container dark:bg-dark-error-container border border-light-error dark:border-dark-error px-gutter-md py-gutter-sm font-body text-body-md text-light-on-error-container dark:text-dark-on-error-container"
            >
              {errorMessage}
            </div>
          )}

          {/* Completion Prompt after logging a session that reaches the end */}
          {completionPrompt ? (
            <div
              role="status"
              className="rounded-md bg-light-surface-variant/75 dark:bg-dark-surface-variant/75 border border-light-primary dark:border-dark-primary p-gutter-md flex flex-col gap-gutter-md"
            >
              <div className="flex items-start gap-gutter-sm">
                <span
                  aria-hidden="true"
                  className="material-symbols-outlined icon-filled text-[22px] text-light-primary dark:text-dark-primary shrink-0"
                >
                  celebration
                </span>
                <div className="flex flex-col gap-1">
                  <h3 className="font-headline text-title-lg text-light-on-surface dark:text-dark-on-surface">
                    Reached the end — Mark completed?
                  </h3>
                  <p className="font-body text-body-md text-light-on-surface-variant dark:text-dark-on-surface-variant">
                    Your session for <strong>{completionPrompt.title}</strong> reached 100%. Mark it
                    as completed with read date{" "}
                    <span className="font-mono text-mono-sm">{completionPrompt.sessionDate}</span>?
                  </p>
                </div>
              </div>
              <div className="flex flex-wrap items-center justify-end gap-gutter-sm">
                <button
                  type="button"
                  disabled={markingCompleted}
                  onClick={onClose}
                  className="px-gutter-md py-gutter-xs rounded-full bg-light-surface-container-lowest dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant font-label text-label-md text-light-on-surface dark:text-dark-on-surface disabled:opacity-50"
                >
                  Keep reading
                </button>
                <button
                  type="button"
                  disabled={markingCompleted}
                  onClick={() => void handleConfirmCompleted()}
                  className="inline-flex items-center gap-1 px-gutter-md py-gutter-xs rounded-full bg-light-primary dark:bg-dark-primary text-light-on-primary dark:text-dark-on-primary hover:bg-light-primary-container dark:hover:bg-dark-primary-container dark:hover:text-dark-on-primary-container font-label text-label-md disabled:opacity-60 transition-colors duration-state-change"
                >
                  <span aria-hidden="true" className="material-symbols-outlined text-[16px]">
                    check_circle
                  </span>
                  <span>{markingCompleted ? "Marking..." : "Mark completed"}</span>
                </button>
              </div>
            </div>
          ) : changingBook || !selectedBook ? (
            /* Book Picker Step */
            <div className="flex flex-col gap-gutter-md">
              <div className="flex flex-wrap items-center justify-between gap-gutter-sm">
                <label
                  htmlFor="session-book-search"
                  className="font-label text-label-lg text-light-on-surface dark:text-dark-on-surface"
                >
                  Choose a book
                </label>
                <button
                  type="button"
                  onClick={onRequestAddNewBook}
                  className="inline-flex items-center gap-1 px-gutter-md py-1 rounded-full bg-light-primary dark:bg-dark-primary text-light-on-primary dark:text-dark-on-primary hover:bg-light-primary-container dark:hover:bg-dark-primary-container dark:hover:text-dark-on-primary-container font-label text-label-md transition-colors duration-state-change"
                >
                  <span aria-hidden="true" className="material-symbols-outlined text-[16px]">
                    add
                  </span>
                  <span>New book</span>
                </button>
              </div>

              <input
                id="session-book-search"
                type="search"
                value={pickerSearch}
                onChange={(event) => setPickerSearch(event.target.value)}
                placeholder="Filter by title, author, or ISBN..."
                className={INPUT_CLASSES}
              />

              {pickerLoading && (
                <p className="font-body text-body-md text-light-on-surface-variant dark:text-dark-on-surface-variant py-gutter-md text-center">
                  Loading your library...
                </p>
              )}

              {pickerError && (
                <div
                  role="alert"
                  className="rounded-md bg-light-error-container dark:bg-dark-error-container border border-light-error dark:border-dark-error px-gutter-md py-gutter-sm font-body text-body-md text-light-on-error-container dark:text-dark-on-error-container"
                >
                  {pickerError}
                </div>
              )}

              {!pickerLoading && !pickerError && filteredPickerBooks.length === 0 && (
                <div className="rounded-md bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant p-gutter-lg text-center flex flex-col items-center gap-gutter-sm">
                  <p className="font-body text-body-md text-light-on-surface-variant dark:text-dark-on-surface-variant">
                    {pickerSearch.trim().length > 0
                      ? "No matching books found in your library."
                      : "Your library is empty. Add a book first to log a reading session."}
                  </p>
                  <button
                    type="button"
                    onClick={onRequestAddNewBook}
                    className="inline-flex items-center gap-1 px-gutter-md py-1.5 rounded-full bg-light-primary dark:bg-dark-primary text-light-on-primary dark:text-dark-on-primary font-label text-label-md"
                  >
                    <span aria-hidden="true" className="material-symbols-outlined text-[16px]">
                      add
                    </span>
                    <span>Add a new book</span>
                  </button>
                </div>
              )}

              {!pickerLoading && !pickerError && filteredPickerBooks.length > 0 && (
                <ul
                  aria-label="Tracked books"
                  className="max-h-72 overflow-y-auto divide-y divide-light-surface-container-high dark:divide-dark-outline-variant rounded-md border border-light-outline-variant dark:border-dark-outline-variant bg-light-surface-container-lowest dark:bg-dark-surface-container-low"
                >
                  {filteredPickerBooks.map((item) => {
                    const summary = item.progress
                      ? formatProgressSummary(item.book, item.progress)
                      : null;
                    return (
                      <li key={item.id}>
                        <button
                          type="button"
                          onClick={() => handleSelectBookFromPicker(item)}
                          className="w-full px-gutter-md py-gutter-sm flex items-center gap-gutter-sm text-left hover:bg-light-surface-container-low dark:hover:bg-dark-surface-container transition-colors duration-state-change"
                        >
                          <BookCover
                            title={item.book.title}
                            authors={item.book.authors}
                            coverUrl={item.book.cover_url}
                            variant="compact"
                            className="w-8 h-12 rounded-sm shrink-0"
                            imgClassName="object-cover border border-light-outline-variant dark:border-dark-outline-variant"
                          />
                          <div className="min-w-0 flex-1">
                            <p className="font-headline text-title-md text-light-on-surface dark:text-dark-on-surface truncate">
                              {item.book.title}
                            </p>
                            <p className="font-body text-label-md text-light-on-surface-variant dark:text-dark-on-surface-variant truncate">
                              {formatAuthors(item.book.authors)}
                            </p>
                            {summary && (
                              <p className="font-mono text-label-sm text-light-primary dark:text-dark-primary tabular-nums">
                                {summary}
                              </p>
                            )}
                          </div>
                          <span className="shrink-0 px-gutter-sm py-0.5 rounded-full bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                            {STATUS_LABELS[item.status]}
                          </span>
                        </button>
                      </li>
                    );
                  })}
                </ul>
              )}
            </div>
          ) : (
            /* Session Entry Form */
            <form onSubmit={(event) => void handleSubmit(event)} className="flex flex-col gap-gutter-md">
              {/* Selected Book Summary Card */}
              <div className="rounded-md bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant p-gutter-md flex items-start gap-gutter-sm">
                <BookCover
                  title={selectedBook.book.title}
                  authors={selectedBook.book.authors}
                  coverUrl={selectedBook.book.cover_url}
                  variant="compact"
                  className="w-10 h-14 rounded-sm shrink-0"
                  imgClassName="object-cover border border-light-outline-variant dark:border-dark-outline-variant"
                />
                <div className="min-w-0 flex-1 flex flex-col gap-1">
                  <div className="flex items-start justify-between gap-gutter-xs">
                    <div className="min-w-0">
                      <p className="font-headline text-title-md text-light-on-surface dark:text-dark-on-surface truncate">
                        {selectedBook.book.title}
                      </p>
                      <p className="font-body text-label-md text-light-on-surface-variant dark:text-dark-on-surface-variant truncate">
                        {formatAuthors(selectedBook.book.authors)}
                      </p>
                    </div>
                    <button
                      type="button"
                      disabled={isBusy}
                      onClick={() => setChangingBook(true)}
                      className="shrink-0 font-label text-label-sm text-light-primary dark:text-dark-primary hover:underline"
                    >
                      Change book
                    </button>
                  </div>

                  {formatEditionMeta(selectedBook.book) && (
                    <p className="font-mono text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums">
                      {formatEditionMeta(selectedBook.book)}
                    </p>
                  )}

                  {selectedBook.progress && (
                    <div className="flex flex-col gap-1 pt-0.5">
                      <span className="font-mono text-label-sm text-light-primary dark:text-dark-primary tabular-nums">
                        {formatProgressSummary(selectedBook.book, selectedBook.progress)}
                        {selectedBook.progress.total_minutes_logged > 0 &&
                        selectedBook.book.format !== "audiobook"
                          ? ` · ${formatDuration(selectedBook.progress.total_minutes_logged)} logged`
                          : ""}
                      </span>
                      {selectedBook.progress.progress_percent !== null && (
                        <div className="h-1.5 w-full rounded-full bg-light-surface-container-high dark:bg-dark-surface-container-high overflow-hidden">
                          <div
                            className="h-full rounded-full bg-light-primary dark:bg-dark-primary transition-all"
                            style={{
                              width: `${Math.min(100, Math.max(0, selectedBook.progress.progress_percent))}%`,
                            }}
                          />
                        </div>
                      )}
                    </div>
                  )}

                  {selectedBook.status === "to_read" && (
                    <p className="font-label text-label-sm text-light-primary dark:text-dark-primary">
                      Logging a session will automatically move this book to Currently Reading.
                    </p>
                  )}
                </div>
              </div>

              {/* Date & Duration */}
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-gutter-md">
                <div className="flex flex-col gap-gutter-xs">
                  <label
                    htmlFor="session-date"
                    className="font-label text-label-md text-light-on-surface-variant dark:text-dark-on-surface-variant"
                  >
                    Session date
                  </label>
                  <input
                    id="session-date"
                    type="date"
                    required
                    value={sessionDate}
                    disabled={isBusy}
                    onChange={(event) => setSessionDate(event.target.value)}
                    className={`${INPUT_CLASSES} font-mono text-mono-sm tabular-nums`}
                  />
                </div>

                <div className="flex flex-col gap-gutter-xs">
                  <label
                    htmlFor="session-duration"
                    className="font-label text-label-md text-light-on-surface-variant dark:text-dark-on-surface-variant"
                  >
                    Duration (minutes)
                  </label>
                  <input
                    id="session-duration"
                    type="number"
                    min={1}
                    step={1}
                    placeholder={isAudiobook ? "e.g. 45" : "Optional (e.g. 30)"}
                    value={durationMinutes}
                    disabled={isBusy}
                    onChange={(event) => setDurationMinutes(event.target.value)}
                    className={`${INPUT_CLASSES} font-mono text-mono-sm tabular-nums`}
                  />
                </div>
              </div>

              {/* Print / E-book Page Inputs (hidden only for audiobooks) */}
              {!isAudiobook && (
                <div className="grid grid-cols-1 sm:grid-cols-2 gap-gutter-md">
                  <div className="flex flex-col gap-gutter-xs">
                    <label
                      htmlFor="session-current-page"
                      className="font-label text-label-md text-light-on-surface-variant dark:text-dark-on-surface-variant"
                    >
                      Current page
                    </label>
                    <input
                      id="session-current-page"
                      type="number"
                      min={0}
                      step={1}
                      placeholder={
                        previousLatestPage !== null
                          ? `Last: p. ${previousLatestPage}`
                          : selectedBook.book.page_count !== null
                            ? `Out of ${selectedBook.book.page_count}`
                            : "e.g. 120"
                      }
                      value={currentPage}
                      disabled={isBusy}
                      onChange={(event) => handleCurrentPageChange(event.target.value)}
                      className={`${INPUT_CLASSES} font-mono text-mono-sm tabular-nums`}
                    />
                  </div>

                  <div className="flex flex-col gap-gutter-xs">
                    <label
                      htmlFor="session-pages-read"
                      className="font-label text-label-md text-light-on-surface-variant dark:text-dark-on-surface-variant"
                    >
                      Pages read
                    </label>
                    <input
                      id="session-pages-read"
                      type="number"
                      min={1}
                      step={1}
                      placeholder="e.g. 35"
                      value={pagesRead}
                      disabled={isBusy}
                      onChange={(event) => handlePagesReadChange(event.target.value)}
                      className={`${INPUT_CLASSES} font-mono text-mono-sm tabular-nums`}
                    />
                    {autoDerivedHint && (
                      <span className="font-label text-label-sm text-light-primary dark:text-dark-primary">
                        {autoDerivedHint}
                      </span>
                    )}
                  </div>
                </div>
              )}

              {/* Current Chapter */}
              <div className="flex flex-col gap-gutter-xs">
                <label
                  htmlFor="session-chapter"
                  className="font-label text-label-md text-light-on-surface-variant dark:text-dark-on-surface-variant"
                >
                  Current chapter / bookmark
                </label>
                <input
                  id="session-chapter"
                  type="text"
                  maxLength={200}
                  placeholder={
                    previousLatestChapter ? `Last: ${previousLatestChapter}` : "e.g. Chapter 7"
                  }
                  value={currentChapter}
                  disabled={isBusy}
                  onChange={(event) => setCurrentChapter(event.target.value)}
                  className={INPUT_CLASSES}
                />
              </div>

              {/* Session Notes */}
              <div className="flex flex-col gap-gutter-xs">
                <label
                  htmlFor="session-notes"
                  className="font-label text-label-md text-light-on-surface-variant dark:text-dark-on-surface-variant"
                >
                  Session notes
                </label>
                <textarea
                  id="session-notes"
                  rows={3}
                  maxLength={4000}
                  placeholder="Thoughts, favorite quotes, or stopping point..."
                  value={notes}
                  disabled={isBusy}
                  onChange={(event) => setNotes(event.target.value)}
                  className={`${INPUT_CLASSES} resize-y`}
                />
              </div>

              {/* Submit Footer */}
              <div className="flex items-center justify-end gap-gutter-sm pt-gutter-xs border-t border-light-outline-variant dark:border-dark-outline-variant">
                <button
                  type="button"
                  disabled={isBusy}
                  onClick={onClose}
                  className="px-gutter-md py-gutter-xs rounded-full bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant font-label text-label-md text-light-on-surface dark:text-dark-on-surface disabled:opacity-50"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={isBusy}
                  className="inline-flex items-center gap-1.5 px-gutter-lg py-gutter-xs rounded-full bg-light-primary dark:bg-dark-primary text-light-on-primary dark:text-dark-on-primary hover:bg-light-primary-container dark:hover:bg-dark-primary-container dark:hover:text-dark-on-primary-container font-label text-label-md disabled:opacity-60 transition-colors duration-state-change"
                >
                  <span aria-hidden="true" className="material-symbols-outlined text-[18px]">
                    check
                  </span>
                  <span>{submitting ? "Saving..." : "Log session"}</span>
                </button>
              </div>
            </form>
          )}
        </div>
      </div>
    </div>
  );
}
