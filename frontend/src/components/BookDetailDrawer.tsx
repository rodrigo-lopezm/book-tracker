import { useEffect, useRef, useState } from "react";

import { BookTrackerApiClient } from "../api/client";
import { useAnimatedPresence, usePreservedValue } from "../hooks/useAnimatedPresence";
import type {
  BookFormat,
  BookQuoteResponse,
  CommunityFieldSuggestionResponse,
  LiteraryForm,
  PatchBookEditionRequest,
  PatchUserBookRequest,
  ReadingProgressResponse,
  ReadingSessionResponse,
  ReadingStatus,
  ShelfResponse,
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
  formatProgressSummary,
  formatSessionDate,
} from "../utils/formatters";
import { isValidHttpUrl } from "../utils/isbn";
import { getShelfBadgeClasses, getShelfDotClasses } from "../utils/shelves";
import { BookCover } from "./BookCover";
import { StarRating } from "./StarRating";

export interface BookDetailDrawerProps {
  book: UserBookResponse | null;
  client?: BookTrackerApiClient;
  cloudMode?: boolean;
  escapeDisabled?: boolean;
  sessionsRefreshKey?: number;
  availableShelves?: ShelfResponse[];
  onClose: () => void;
  onSave: (recordId: number, patch: PatchUserBookRequest) => Promise<void>;
  onSaveEdition?: (recordId: number, patch: PatchBookEditionRequest) => Promise<void>;
  onResetEditionOverride?: (recordId: number) => Promise<void>;
  onDelete: (recordId: number) => Promise<void>;
  onOpenLogSession?: (book: UserBookResponse) => void;
  onSessionDeleted?: (recordId: number) => Promise<void> | void;
  onSetBookShelves?: (recordId: number, shelfIds: number[]) => Promise<void>;
  onQuickCreateShelf?: (name: string) => Promise<ShelfResponse>;
  onOpenShelfManager?: () => void;
}

function getLocalTodayIso(): string {
  const now = new Date();
  const year = now.getFullYear();
  const month = String(now.getMonth() + 1).padStart(2, "0");
  const day = String(now.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

function isValidBookQuote(value: unknown): value is BookQuoteResponse {
  if (!value || typeof value !== "object") {
    return false;
  }
  const candidate = value as Partial<BookQuoteResponse>;
  return typeof candidate.id === "number" && typeof candidate.quote_text === "string";
}

function formatSuggestionFieldLabel(field: CommunityFieldSuggestionResponse["field"]): string {
  switch (field) {
    case "format":
      return "Format";
    case "literary_form":
      return "Literary form";
    case "language":
      return "Language";
    case "genres":
      return "Genres";
    case "page_count":
      return "Pages";
    case "duration_minutes":
      return "Audio length";
  }
}

function formatSuggestionValue(suggestion: CommunityFieldSuggestionResponse): string {
  const val = suggestion.suggested_value;
  if (suggestion.field === "format" && typeof val === "string") {
    return FORMAT_LABELS[val as BookFormat] ?? val;
  }
  if (suggestion.field === "literary_form" && typeof val === "string") {
    return LITERARY_FORM_LABELS[val as LiteraryForm] ?? val;
  }
  if (suggestion.field === "language" && typeof val === "string") {
    return val.toUpperCase();
  }
  if (suggestion.field === "genres" && Array.isArray(val)) {
    return val.join(", ");
  }
  if (suggestion.field === "page_count" && typeof val === "number") {
    return `${val} pages`;
  }
  if (suggestion.field === "duration_minutes" && typeof val === "number") {
    return formatDuration(val);
  }
  return String(val);
}

function suggestionToEditionPatch(
  suggestion: CommunityFieldSuggestionResponse,
): PatchBookEditionRequest {
  switch (suggestion.field) {
    case "format":
      return { format: suggestion.suggested_value as BookFormat };
    case "literary_form":
      return { literary_form: suggestion.suggested_value as LiteraryForm };
    case "language":
      return { language: String(suggestion.suggested_value) };
    case "genres":
      return { genres: suggestion.suggested_value as string[] };
    case "page_count":
      return { page_count: Number(suggestion.suggested_value) };
    case "duration_minutes":
      return { duration_minutes: Number(suggestion.suggested_value) };
  }
}

const EDITION_INPUT_CLASSES =
  "w-full rounded-md bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant px-gutter-sm py-1.5 font-body text-body-md text-light-on-surface dark:text-dark-on-surface focus:border-light-primary dark:focus:border-dark-primary focus:ring-0 disabled:opacity-50";

export function BookDetailDrawer({
  book: bookProp,
  client,
  cloudMode = false,
  escapeDisabled = false,
  sessionsRefreshKey = 0,
  availableShelves = [],
  onClose,
  onSave,
  onSaveEdition,
  onResetEditionOverride,
  onDelete,
  onOpenLogSession,
  onSessionDeleted,
  onSetBookShelves,
  onQuickCreateShelf,
  onOpenShelfManager,
}: BookDetailDrawerProps) {
  const [status, setStatus] = useState<ReadingStatus>("to_read");
  const [rating, setRating] = useState<number | null>(null);
  const [rereads, setRereads] = useState<string>("0");
  const [readDate, setReadDate] = useState<string>("");
  const [notes, setNotes] = useState<string>("");
  const [lentTo, setLentTo] = useState<string>("");
  const [lentDate, setLentDate] = useState<string>("");
  const [markingReturned, setMarkingReturned] = useState(false);
  const [saving, setSaving] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [confirmingDelete, setConfirmingDelete] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  // Custom shelves assignment state
  const [savingShelves, setSavingShelves] = useState(false);
  const [shelfError, setShelfError] = useState<string | null>(null);
  const [quickShelfName, setQuickShelfName] = useState("");
  const [creatingShelf, setCreatingShelf] = useState(false);

  // Favorite quotes state
  const [quotes, setQuotes] = useState<BookQuoteResponse[]>([]);
  const [quotesLoading, setQuotesLoading] = useState(false);
  const [quotesError, setQuotesError] = useState<string | null>(null);
  const [quoteFormOpen, setQuoteFormOpen] = useState(false);
  const [quoteText, setQuoteText] = useState("");
  const [quotePage, setQuotePage] = useState("");
  const [quoteChapter, setQuoteChapter] = useState("");
  const [quoteNote, setQuoteNote] = useState("");
  const [savingQuote, setSavingQuote] = useState(false);
  const [deletingQuoteId, setDeletingQuoteId] = useState<number | null>(null);

  // Reading sessions history state
  const [sessions, setSessions] = useState<ReadingSessionResponse[]>([]);
  const [sessionsProgress, setSessionsProgress] = useState<ReadingProgressResponse | null>(null);
  const [sessionsLoaded, setSessionsLoaded] = useState(false);
  const [sessionsLoading, setSessionsLoading] = useState(false);
  const [sessionsError, setSessionsError] = useState<string | null>(null);
  const [deletingSessionId, setDeletingSessionId] = useState<number | null>(null);
  const prevBookRef = useRef<UserBookResponse | null>(null);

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
  const [suggestions, setSuggestions] = useState<CommunityFieldSuggestionResponse[]>([]);
  const [applyingField, setApplyingField] = useState<string | null>(null);
  const [resettingOverride, setResettingOverride] = useState(false);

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

  const { rendered, closing } = useAnimatedPresence(Boolean(bookProp), 140);
  const activeBook = usePreservedValue(bookProp, rendered);

  useEffect(() => {
    if (!bookProp) {
      prevBookRef.current = null;
      return;
    }
    const prev = prevBookRef.current;
    prevBookRef.current = bookProp;

    if (!prev || prev.id !== bookProp.id) {
      setStatus(bookProp.status);
      setRating(bookProp.rating);
      setRereads(String(bookProp.rereads));
      setReadDate(bookProp.read_date ?? "");
      setNotes(bookProp.notes ?? "");
      setLentTo(bookProp.lent_to ?? "");
      setLentDate(bookProp.lent_date ?? "");
      setMarkingReturned(false);
      setSaving(false);
      setDeleting(false);
      setConfirmingDelete(false);
      setFormError(null);
      setEditingEdition(false);
      setSavingEdition(false);
      setShelfError(null);
      setQuickShelfName("");
      setQuoteFormOpen(false);
      setQuoteText("");
      setQuotePage("");
      setQuoteChapter("");
      setQuoteNote("");
      setQuotesError(null);
      resetEditionFields(bookProp);
      return;
    }

    // Same record refreshed (e.g. after logging a session or applying a community suggestion):
    // sync only server-changed fields so unsaved local notes/edits are preserved.
    if (bookProp.status !== prev.status) {
      setStatus(bookProp.status);
    }
    if (bookProp.rating !== prev.rating) {
      setRating(bookProp.rating);
    }
    if (bookProp.rereads !== prev.rereads) {
      setRereads(String(bookProp.rereads));
    }
    if (bookProp.read_date !== prev.read_date) {
      setReadDate(bookProp.read_date ?? "");
    }
    if (bookProp.notes !== prev.notes) {
      setNotes(bookProp.notes ?? "");
    }
    if (bookProp.lent_to !== prev.lent_to) {
      setLentTo(bookProp.lent_to ?? "");
    }
    if (bookProp.lent_date !== prev.lent_date) {
      setLentDate(bookProp.lent_date ?? "");
    }
    if (!editingEdition) {
      resetEditionFields(bookProp);
    }
  }, [bookProp, editingEdition]);

  const currentBookId = bookProp?.id ?? null;

  useEffect(() => {
    if (currentBookId === null || !client) {
      setSessions([]);
      setSessionsProgress(null);
      setSessionsLoaded(false);
      setSessionsLoading(false);
      setSessionsError(null);
      return;
    }
    const controller = new AbortController();
    setSessionsLoaded(false);
    setSessionsLoading(true);
    setSessionsError(null);
    client
      .listReadingSessions(currentBookId, controller.signal)
      .then((res) => {
        if (controller.signal.aborted) {
          return;
        }
        const validItems = Array.isArray(res.items)
          ? res.items.filter((item) => typeof item?.session_date === "string")
          : [];
        setSessions(validItems);
        setSessionsProgress(res.progress && res.progress.session_count > 0 ? res.progress : null);
        setSessionsLoaded(true);
        setSessionsLoading(false);
      })
      .catch((err) => {
        if (controller.signal.aborted) {
          return;
        }
        setSessionsError(err instanceof Error ? err.message : "Could not load reading sessions.");
        setSessionsLoading(false);
      });
    return () => controller.abort();
  }, [currentBookId, client, sessionsRefreshKey]);

  useEffect(() => {
    if (currentBookId === null || !client) {
      setQuotes([]);
      setQuotesLoading(false);
      setQuotesError(null);
      return;
    }
    const controller = new AbortController();
    setQuotesLoading(true);
    setQuotesError(null);
    client
      .listBookQuotes(currentBookId, controller.signal)
      .then((res) => {
        if (controller.signal.aborted) {
          return;
        }
        const validItems = Array.isArray(res.items)
          ? res.items.filter((item) => isValidBookQuote(item))
          : [];
        setQuotes(validItems);
        setQuotesLoading(false);
      })
      .catch(() => {
        if (controller.signal.aborted) {
          return;
        }
        setQuotes([]);
        setQuotesLoading(false);
      });
    return () => controller.abort();
  }, [currentBookId, client]);

  const editionConsensusFingerprint = bookProp
    ? [
        bookProp.book.format ?? "",
        bookProp.book.literary_form ?? "",
        bookProp.book.language ?? "",
        bookProp.book.page_count ?? "",
        bookProp.book.duration_minutes ?? "",
        (bookProp.book.genres ?? []).join("|"),
      ].join("::")
    : "";

  useEffect(() => {
    if (currentBookId === null || !client || !cloudMode) {
      setSuggestions([]);
      return;
    }
    const controller = new AbortController();
    client
      .getBookCommunitySuggestions(currentBookId, controller.signal)
      .then((res) => {
        if (!controller.signal.aborted) {
          setSuggestions(Array.isArray(res.suggestions) ? res.suggestions : []);
        }
      })
      .catch(() => {
        if (!controller.signal.aborted) {
          setSuggestions([]);
        }
      });
    return () => controller.abort();
  }, [currentBookId, client, cloudMode, editionConsensusFingerprint]);

  useEffect(() => {
    if (!bookProp || escapeDisabled) {
      return;
    }
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !saving && !savingEdition && !deleting) {
        onClose();
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [bookProp, escapeDisabled, onClose, saving, savingEdition, deleting]);

  if (!rendered || !activeBook) {
    return null;
  }

  const book = activeBook;

  const recordId = book.id;
  const assignedShelfIds = new Set((book.shelves ?? []).map((item) => item.id));
  const isBusy =
    saving ||
    markingReturned ||
    savingEdition ||
    savingShelves ||
    creatingShelf ||
    savingQuote ||
    deleting ||
    deletingSessionId !== null ||
    deletingQuoteId !== null ||
    applyingField !== null ||
    resettingOverride;

  const handleToggleShelf = async (shelfId: number) => {
    if (!onSetBookShelves) {
      return;
    }
    const nextIds = new Set(assignedShelfIds);
    if (nextIds.has(shelfId)) {
      nextIds.delete(shelfId);
    } else {
      nextIds.add(shelfId);
    }
    setSavingShelves(true);
    setShelfError(null);
    try {
      await onSetBookShelves(recordId, Array.from(nextIds));
    } catch (err) {
      setShelfError(err instanceof Error ? err.message : "Could not update custom shelves.");
    } finally {
      setSavingShelves(false);
    }
  };

  const handleQuickCreateShelf = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!onQuickCreateShelf || !onSetBookShelves) {
      return;
    }
    const trimmed = quickShelfName.trim();
    if (!trimmed) {
      setShelfError("Enter a shelf name.");
      return;
    }
    setCreatingShelf(true);
    setShelfError(null);
    try {
      const created = await onQuickCreateShelf(trimmed);
      setQuickShelfName("");
      const nextIds = Array.from(new Set([...assignedShelfIds, created.id]));
      await onSetBookShelves(recordId, nextIds);
    } catch (err) {
      setShelfError(err instanceof Error ? err.message : "Could not create shelf.");
    } finally {
      setCreatingShelf(false);
    }
  };

  const handleCreateQuote = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!client) {
      return;
    }
    const cleanQuote = quoteText.trim();
    if (!cleanQuote) {
      setQuotesError("Quote text cannot be empty.");
      return;
    }
    let parsedPage: number | null = null;
    const cleanPage = quotePage.trim();
    if (cleanPage) {
      if (!/^[1-9]\d*$/.test(cleanPage)) {
        setQuotesError("Page number must be a positive integer.");
        return;
      }
      parsedPage = Number.parseInt(cleanPage, 10);
    }

    setSavingQuote(true);
    setQuotesError(null);
    try {
      const created = await client.createBookQuote(recordId, {
        quote_text: cleanQuote,
        page_number: parsedPage,
        chapter: quoteChapter.trim() || null,
        note: quoteNote.trim() || null,
      });
      setQuotes((prev) => [created, ...prev]);
      setQuoteText("");
      setQuotePage("");
      setQuoteChapter("");
      setQuoteNote("");
      setQuoteFormOpen(false);
    } catch (err) {
      setQuotesError(err instanceof Error ? err.message : "Could not save quote.");
    } finally {
      setSavingQuote(false);
    }
  };

  const handleDeleteQuote = async (quoteId: number) => {
    if (!client) {
      return;
    }
    setDeletingQuoteId(quoteId);
    setQuotesError(null);
    try {
      await client.deleteBookQuote(recordId, quoteId);
      setQuotes((prev) => prev.filter((item) => item.id !== quoteId));
    } catch (err) {
      setQuotesError(err instanceof Error ? err.message : "Could not delete quote.");
    } finally {
      setDeletingQuoteId(null);
    }
  };

  const handleMarkReturned = async () => {
    setMarkingReturned(true);
    setFormError(null);
    try {
      await onSave(recordId, { lent_to: null, lent_date: null });
      setLentTo("");
      setLentDate("");
    } catch (err) {
      setFormError(err instanceof Error ? err.message : "Could not mark book as returned.");
    } finally {
      setMarkingReturned(false);
    }
  };

  const handleApplySuggestion = async (suggestion: CommunityFieldSuggestionResponse) => {
    if (!onSaveEdition) {
      return;
    }
    setApplyingField(suggestion.field);
    setEditionError(null);
    try {
      await onSaveEdition(recordId, suggestionToEditionPatch(suggestion));
    } catch (err) {
      setEditionError(err instanceof Error ? err.message : "Could not apply suggestion.");
    } finally {
      setApplyingField(null);
    }
  };

  const handleResetOverride = async () => {
    if (!onResetEditionOverride) {
      return;
    }
    setResettingOverride(true);
    setEditionError(null);
    try {
      await onResetEditionOverride(recordId);
    } catch (err) {
      setEditionError(err instanceof Error ? err.message : "Could not reset personal overrides.");
    } finally {
      setResettingOverride(false);
    }
  };
  const showPagesInput = editionFormat !== "audiobook";
  const showDurationInput = editionFormat === "" || editionFormat === "audiobook";
  const effectiveProgress = sessionsLoaded ? sessionsProgress : (book.progress ?? null);

  const handleDeleteSession = async (sessionId: number) => {
    if (!client) {
      return;
    }
    setDeletingSessionId(sessionId);
    setSessionsError(null);
    try {
      await client.deleteReadingSession(recordId, sessionId);
      const refreshed = await client.listReadingSessions(recordId);
      setSessions(refreshed.items);
      setSessionsProgress(refreshed.progress.session_count > 0 ? refreshed.progress : null);
      setSessionsLoaded(true);
      await onSessionDeleted?.(recordId);
    } catch (err) {
      setSessionsError(err instanceof Error ? err.message : "Could not delete reading session.");
    } finally {
      setDeletingSessionId(null);
    }
  };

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

    const nextFormat: BookFormat | null = editionFormat || null;
    const nextLanguage: string | null = trimmedLanguage || null;
    const nextPublisher: string | null = trimmedPublisher || null;
    const nextPublishDate: string | null = trimmedPublishDate || null;
    const nextLiteraryForm: LiteraryForm | null = editionLiteraryForm || null;
    const nextGenres: string[] | null = editionGenres.length > 0 ? editionGenres : null;
    const nextCoverUrl: string | null = trimmedCover || null;

    const patch: PatchBookEditionRequest = {};
    if (nextFormat !== book.book.format) {
      patch.format = nextFormat;
    }
    if (nextLanguage !== book.book.language) {
      patch.language = nextLanguage;
    }
    if (parsedPages !== book.book.page_count) {
      patch.page_count = parsedPages;
    }
    if (parsedDuration !== book.book.duration_minutes) {
      patch.duration_minutes = parsedDuration;
    }
    if (nextPublisher !== book.book.publisher) {
      patch.publisher = nextPublisher;
    }
    if (nextPublishDate !== book.book.publish_date) {
      patch.publish_date = nextPublishDate;
    }
    if (nextLiteraryForm !== book.book.literary_form) {
      patch.literary_form = nextLiteraryForm;
    }
    const existingGenres = book.book.genres ?? [];
    const genresChanged =
      (nextGenres ?? []).length !== existingGenres.length ||
      (nextGenres ?? []).some((g, idx) => g !== existingGenres[idx]);
    if (genresChanged) {
      patch.genres = nextGenres;
    }
    if (nextCoverUrl !== book.book.cover_url) {
      patch.cover_url = nextCoverUrl;
    }

    if (Object.keys(patch).length === 0) {
      setEditingEdition(false);
      return;
    }

    setSavingEdition(true);
    setEditionError(null);
    try {
      await onSaveEdition(recordId, patch);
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
    const cleanLentTo = lentTo.trim();
    const cleanLentDate = cleanLentTo ? lentDate.trim() : "";

    if (cleanLentDate && !/^\d{4}-\d{2}-\d{2}$/.test(cleanLentDate)) {
      setFormError("Lent date must use YYYY-MM-DD format.");
      return;
    }

    setSaving(true);
    setFormError(null);
    try {
      await onSave(recordId, {
        status,
        rating,
        rereads: parsedRereads,
        read_date: cleanDate ? cleanDate : null,
        notes: cleanNotes ? cleanNotes : null,
        lent_to: cleanLentTo ? cleanLentTo : null,
        lent_date: cleanLentTo && cleanLentDate ? cleanLentDate : null,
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
      className={`fixed inset-0 z-40 flex justify-end ${closing ? "pointer-events-none" : ""}`}
      role="dialog"
      aria-modal="true"
      aria-labelledby="detail-drawer-title"
    >
      {/* Backdrop */}
      <div
        aria-hidden="true"
        onClick={() => {
          if (!isBusy && !closing) {
            onClose();
          }
        }}
        className={`fixed inset-0 bg-light-inverse-surface/45 dark:bg-black/65 backdrop-blur-[2px] ${
          closing ? "animate-backdrop-out" : "animate-backdrop-in"
        }`}
      />

      {/* Drawer Panel */}
      <aside
        className={`relative z-10 w-full max-w-lg h-full overflow-y-auto bg-light-surface dark:bg-dark-surface border-l border-light-outline-variant dark:border-dark-outline-variant shadow-2xl flex flex-col ${
          closing ? "animate-drawer-out" : "animate-drawer-in"
        }`}
      >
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
              <div className="flex flex-wrap items-center gap-1.5">
                <h3 className="font-label text-label-md text-light-on-surface dark:text-dark-on-surface">
                  Edition attributes
                </h3>
                {cloudMode && book.has_user_override && (
                  <span className="px-2 py-0.5 rounded-full bg-light-surface-variant dark:bg-dark-surface-variant text-light-primary dark:text-dark-primary font-label text-label-sm">
                    Personal override
                  </span>
                )}
              </div>
              <div className="flex items-center gap-1.5">
                {cloudMode && book.has_user_override && onResetEditionOverride && !editingEdition && (
                  <button
                    type="button"
                    disabled={isBusy}
                    onClick={() => void handleResetOverride()}
                    className="inline-flex items-center gap-1 px-gutter-sm py-1 rounded-full bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant text-light-on-surface-variant dark:text-dark-on-surface-variant hover:border-light-primary dark:hover:border-dark-primary font-label text-label-sm transition-colors duration-state-change disabled:opacity-50"
                  >
                    <span>{resettingOverride ? "Resetting..." : "Reset"}</span>
                  </button>
                )}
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
            </div>

            {!editingEdition ? (
              <>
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
              {cloudMode && suggestions.length > 0 && (
                <div
                  aria-label="Community edition suggestions"
                  className="rounded-md bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant/80 dark:border-dark-outline-variant/80 p-gutter-sm flex flex-col gap-2"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-label text-label-sm text-light-primary dark:text-dark-primary">
                      Community suggestions
                    </span>
                    <span className="font-body text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                      Structured metadata consensus
                    </span>
                  </div>
                  <ul className="flex flex-col gap-1.5">
                    {suggestions.map((item) => (
                      <li
                        key={item.field}
                        className="flex items-center justify-between gap-2 text-body-sm"
                      >
                        <div className="min-w-0">
                          <span className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                            {formatSuggestionFieldLabel(item.field)}:{" "}
                          </span>
                          <span className="font-body text-body-sm text-light-on-surface dark:text-dark-on-surface">
                            {formatSuggestionValue(item)}
                          </span>
                          <span className="ml-1.5 font-mono text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                            ({item.support_count} readers)
                          </span>
                        </div>
                        {onSaveEdition && (
                          <button
                            type="button"
                            disabled={isBusy}
                            onClick={() => void handleApplySuggestion(item)}
                            className="shrink-0 px-2.5 py-0.5 rounded-full bg-light-surface-variant dark:bg-dark-surface-variant text-light-primary dark:text-dark-primary hover:bg-light-primary hover:text-light-on-primary dark:hover:bg-dark-primary dark:hover:text-dark-on-primary font-label text-label-sm transition-colors duration-state-change disabled:opacity-50"
                          >
                            {applyingField === item.field ? "Applying..." : "Apply"}
                          </button>
                        )}
                      </li>
                    ))}
                  </ul>
                </div>
              )}
              </>
            ) : (
              <form
                onSubmit={(e) => void handleSaveEdition(e)}
                aria-label="Edit edition attributes"
                className="flex flex-col gap-gutter-sm"
              >
                {cloudMode && (
                  <p className="font-body text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                    Edits are saved as personal overrides for your library.
                  </p>
                )}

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

          {/* Custom Shelves & Tags */}
          {onSetBookShelves && (
            <section
              aria-label="Custom shelves"
              className="rounded-md bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant p-gutter-md flex flex-col gap-gutter-sm"
            >
              <div className="flex items-center justify-between gap-gutter-sm">
                <h3 className="font-label text-label-md text-light-on-surface dark:text-dark-on-surface">
                  Custom shelves
                </h3>
                {onOpenShelfManager && (
                  <button
                    type="button"
                    disabled={isBusy}
                    onClick={onOpenShelfManager}
                    className="font-label text-label-sm text-light-primary dark:text-dark-primary hover:underline disabled:opacity-50"
                  >
                    Manage
                  </button>
                )}
              </div>

              {shelfError && (
                <div
                  role="alert"
                  className="rounded-md bg-light-error-container dark:bg-dark-error-container border border-light-error dark:border-dark-error px-gutter-sm py-1.5 font-body text-label-md text-light-on-error-container dark:text-dark-on-error-container"
                >
                  {shelfError}
                </div>
              )}

              {availableShelves.length === 0 ? (
                <p className="font-body text-label-md text-light-on-surface-variant dark:text-dark-on-surface-variant">
                  No custom shelves yet. Create one below to tag this book.
                </p>
              ) : (
                <div className="flex flex-wrap gap-1.5">
                  {availableShelves.map((shelf) => {
                    const active = assignedShelfIds.has(shelf.id);
                    return (
                      <button
                        key={shelf.id}
                        type="button"
                        disabled={isBusy}
                        aria-pressed={active}
                        onClick={() => void handleToggleShelf(shelf.id)}
                        className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full border font-label text-label-sm transition-colors disabled:opacity-50 ${
                          active
                            ? getShelfBadgeClasses(shelf.color)
                            : "bg-light-surface-container-lowest dark:bg-dark-surface-container-low border-light-outline-variant dark:border-dark-outline-variant text-light-on-surface-variant dark:text-dark-on-surface-variant hover:border-light-primary dark:hover:border-dark-primary"
                        }`}
                      >
                        <span
                          aria-hidden="true"
                          className={`w-2 h-2 rounded-full ${getShelfDotClasses(shelf.color)}`}
                        />
                        <span>{shelf.name}</span>
                        {active && (
                          <span aria-hidden="true" className="material-symbols-outlined text-[13px]">
                            check
                          </span>
                        )}
                      </button>
                    );
                  })}
                </div>
              )}

              {onQuickCreateShelf && (
                <form
                  onSubmit={(event) => void handleQuickCreateShelf(event)}
                  className="flex items-center gap-gutter-xs pt-1"
                >
                  <input
                    type="text"
                    aria-label="Quick create custom shelf"
                    maxLength={60}
                    placeholder="New shelf (e.g. Owned, Book Club)"
                    value={quickShelfName}
                    disabled={isBusy}
                    onChange={(event) => setQuickShelfName(event.target.value)}
                    className={`${EDITION_INPUT_CLASSES} flex-1`}
                  />
                  <button
                    type="submit"
                    disabled={isBusy}
                    className="shrink-0 inline-flex items-center gap-1 px-gutter-sm py-1.5 rounded-full bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant text-light-primary dark:text-dark-primary hover:border-light-primary dark:hover:border-dark-primary font-label text-label-sm disabled:opacity-50"
                  >
                    <span aria-hidden="true" className="material-symbols-outlined text-[15px]">
                      add
                    </span>
                    <span>{creatingShelf ? "Adding..." : "Add shelf"}</span>
                  </button>
                </form>
              )}
            </section>
          )}

          {/* Reading Sessions History & Progress */}
          {(client || onOpenLogSession) && (
            <section
              aria-label="Reading sessions"
              className="rounded-md bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant p-gutter-md flex flex-col gap-gutter-md"
            >
              <div className="flex items-center justify-between gap-gutter-sm">
                <div className="flex items-center gap-gutter-sm">
                  <h3 className="font-label text-label-md text-light-on-surface dark:text-dark-on-surface">
                    Reading sessions
                  </h3>
                  {effectiveProgress && (
                    <span className="px-2 py-0.5 rounded-full bg-light-surface-container-high dark:bg-dark-surface-container-high font-mono text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums">
                      {effectiveProgress.session_count}
                    </span>
                  )}
                </div>

                {onOpenLogSession && (
                  <button
                    type="button"
                    disabled={isBusy}
                    onClick={() => onOpenLogSession(book)}
                    className="inline-flex items-center gap-1 px-gutter-sm py-1 rounded-full bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant text-light-primary dark:text-dark-primary hover:border-light-primary dark:hover:border-dark-primary font-label text-label-sm disabled:opacity-50 transition-colors duration-state-change"
                  >
                    <span aria-hidden="true" className="material-symbols-outlined text-[15px]">
                      add
                    </span>
                    <span>Log session</span>
                  </button>
                )}
              </div>

              {effectiveProgress && (
                <div className="rounded-md bg-light-surface-container-lowest/70 dark:bg-dark-surface-container-low/80 border border-light-outline-variant/60 dark:border-dark-outline-variant/60 px-gutter-sm py-2.5 flex flex-col gap-2">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                      <span className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                        Progress
                      </span>
                      <span className="font-mono text-label-md font-medium text-light-on-surface dark:text-dark-on-surface tabular-nums">
                        {formatProgressSummary(book.book, effectiveProgress)}
                      </span>
                    </div>
                    <div className="flex flex-wrap items-center gap-2 font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                      {effectiveProgress.latest_chapter && (
                        <span>{effectiveProgress.latest_chapter}</span>
                      )}
                      {effectiveProgress.total_minutes_logged > 0 &&
                        book.book.format !== "audiobook" && (
                          <span className="font-mono tabular-nums">
                            {formatDuration(effectiveProgress.total_minutes_logged)} total
                          </span>
                        )}
                    </div>
                  </div>
                  {effectiveProgress.progress_percent !== null && (
                    <div
                      role="progressbar"
                      aria-label={`Reading progress for ${book.book.title}`}
                      aria-valuenow={Math.round(effectiveProgress.progress_percent)}
                      aria-valuemin={0}
                      aria-valuemax={100}
                      className="h-1.5 w-full rounded-full bg-light-surface-container-high dark:bg-dark-surface-container-high overflow-hidden"
                    >
                      <div
                        className="h-full rounded-full bg-light-primary dark:bg-dark-primary transition-all"
                        style={{
                          width: `${Math.min(100, Math.max(0, effectiveProgress.progress_percent))}%`,
                        }}
                      />
                    </div>
                  )}
                </div>
              )}

              {sessionsError && (
                <div
                  role="alert"
                  className="rounded-md bg-light-error-container dark:bg-dark-error-container border border-light-error dark:border-dark-error px-gutter-sm py-1.5 font-body text-label-md text-light-on-error-container dark:text-dark-on-error-container"
                >
                  {sessionsError}
                </div>
              )}

              {client && sessionsLoading && (
                <p className="font-body text-label-md text-light-on-surface-variant dark:text-dark-on-surface-variant">
                  Loading sessions...
                </p>
              )}

              {client && !sessionsLoading && !sessionsError && sessions.length === 0 && (
                <p className="font-body text-label-md text-light-on-surface-variant dark:text-dark-on-surface-variant">
                  No reading sessions logged yet.
                </p>
              )}

              {client && !sessionsLoading && sessions.length > 0 && (
                <ol className="relative flex flex-col gap-gutter-sm max-h-64 overflow-y-auto pr-0.5">
                  {sessions.map((session, index) => {
                    const isDeletingThis = deletingSessionId === session.id;
                    const isLast = index === sessions.length - 1;

                    return (
                      <li key={session.id} className="relative pl-5">
                        {/* Subtle timeline rail & node */}
                        {!isLast && (
                          <span
                            aria-hidden="true"
                            className="absolute left-[5px] top-4 -bottom-3 w-px bg-light-outline-variant/70 dark:bg-dark-outline-variant/70"
                          />
                        )}
                        <span
                          aria-hidden="true"
                          className="absolute left-0 top-2.5 w-[11px] h-[11px] rounded-full border-2 border-light-primary dark:border-dark-primary bg-light-surface-container-low dark:bg-dark-surface-container"
                        />

                        <div className="rounded-md bg-light-surface-container-lowest/80 dark:bg-dark-surface-container-low/90 border border-light-outline-variant/60 dark:border-dark-outline-variant/60 px-3 py-2.5 flex flex-col gap-2">
                          <div className="flex items-center justify-between gap-2">
                            <time
                              dateTime={session.session_date}
                              title={session.session_date}
                              className="font-label text-label-md font-medium text-light-on-surface dark:text-dark-on-surface"
                            >
                              {formatSessionDate(session.session_date)}
                            </time>
                            <button
                              type="button"
                              disabled={isBusy}
                              onClick={() => void handleDeleteSession(session.id)}
                              aria-label={`Delete session on ${session.session_date}`}
                              className="shrink-0 inline-flex items-center justify-center w-6 h-6 rounded-full text-light-on-surface-variant/75 dark:text-dark-on-surface-variant/75 hover:text-light-error dark:hover:text-dark-error hover:bg-light-error-container/50 dark:hover:bg-dark-error-container/50 disabled:opacity-40 transition-colors duration-state-change"
                            >
                              <span
                                aria-hidden="true"
                                className="material-symbols-outlined text-[15px]"
                              >
                                {isDeletingThis ? "hourglass_empty" : "delete"}
                              </span>
                            </button>
                          </div>

                          {(session.pages_read !== null ||
                            session.current_page !== null ||
                            session.duration_minutes !== null ||
                            session.current_chapter) && (
                            <div className="flex flex-wrap items-center gap-1.5">
                              {session.pages_read !== null && (
                                <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-light-surface-variant dark:bg-dark-surface-variant font-label text-label-sm font-medium text-light-primary dark:text-dark-primary tabular-nums">
                                  <span>
                                    +{session.pages_read}{" "}
                                    {session.pages_read === 1 ? "page" : "pages"}
                                  </span>
                                </span>
                              )}
                              {session.current_page !== null && (
                                <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-light-surface-container-high dark:bg-dark-surface-container-high font-label text-label-sm text-light-on-surface dark:text-dark-on-surface tabular-nums">
                                  <span
                                    aria-hidden="true"
                                    className="material-symbols-outlined text-[13px] text-light-on-surface-variant dark:text-dark-on-surface-variant"
                                  >
                                    bookmark
                                  </span>
                                  <span>Page {session.current_page}</span>
                                </span>
                              )}
                              {session.duration_minutes !== null && (
                                <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-light-surface-container-high dark:bg-dark-surface-container-high font-label text-label-sm text-light-on-surface dark:text-dark-on-surface tabular-nums">
                                  <span
                                    aria-hidden="true"
                                    className="material-symbols-outlined text-[13px] text-light-on-surface-variant dark:text-dark-on-surface-variant"
                                  >
                                    schedule
                                  </span>
                                  <span>{formatDuration(session.duration_minutes)}</span>
                                </span>
                              )}
                              {session.current_chapter && (
                                <span className="inline-flex items-center px-2 py-0.5 rounded-full border border-light-outline-variant dark:border-dark-outline-variant font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                                  {session.current_chapter}
                                </span>
                              )}
                            </div>
                          )}

                          {session.notes && (
                            <p className="font-body text-body-md text-light-on-surface-variant dark:text-dark-on-surface-variant break-words leading-relaxed">
                              {session.notes}
                            </p>
                          )}
                        </div>
                      </li>
                    );
                  })}
                </ol>
              )}
            </section>
          )}

          {/* Favorite Quotes & Passages */}
          {client && (
            <section
              aria-label="Favorite quotes"
              className="rounded-md bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant p-gutter-md flex flex-col gap-gutter-md"
            >
              <div className="flex items-center justify-between gap-gutter-sm">
                <div className="flex items-center gap-gutter-sm">
                  <h3 className="font-label text-label-md text-light-on-surface dark:text-dark-on-surface">
                    Favorite quotes
                  </h3>
                  {quotes.length > 0 && (
                    <span className="px-2 py-0.5 rounded-full bg-light-surface-container-high dark:bg-dark-surface-container-high font-mono text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums">
                      {quotes.length}
                    </span>
                  )}
                </div>

                {!quoteFormOpen && (
                  <button
                    type="button"
                    disabled={isBusy}
                    onClick={() => {
                      setQuotesError(null);
                      setQuoteFormOpen(true);
                    }}
                    className="inline-flex items-center gap-1 px-gutter-sm py-1 rounded-full bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant text-light-primary dark:text-dark-primary hover:border-light-primary dark:hover:border-dark-primary font-label text-label-sm disabled:opacity-50 transition-colors duration-state-change"
                  >
                    <span aria-hidden="true" className="material-symbols-outlined text-[15px]">
                      add
                    </span>
                    <span>Add quote</span>
                  </button>
                )}
              </div>

              {quotesError && (
                <div
                  role="alert"
                  className="rounded-md bg-light-error-container dark:bg-dark-error-container border border-light-error dark:border-dark-error px-gutter-sm py-1.5 font-body text-label-md text-light-on-error-container dark:text-dark-on-error-container"
                >
                  {quotesError}
                </div>
              )}

              {quoteFormOpen && (
                <form
                  onSubmit={(event) => void handleCreateQuote(event)}
                  aria-label="Add favorite quote"
                  className="rounded-md bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant p-gutter-sm flex flex-col gap-gutter-sm"
                >
                  <div className="flex flex-col gap-1">
                    <label
                      htmlFor="drawer-quote-text"
                      className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant"
                    >
                      Passage / Quote
                    </label>
                    <textarea
                      id="drawer-quote-text"
                      rows={3}
                      maxLength={2000}
                      placeholder="Paste or type a memorable line..."
                      value={quoteText}
                      disabled={savingQuote}
                      onChange={(event) => setQuoteText(event.target.value)}
                      className={EDITION_INPUT_CLASSES}
                    />
                  </div>
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-gutter-xs">
                    <div className="flex flex-col gap-1">
                      <label
                        htmlFor="drawer-quote-page"
                        className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant"
                      >
                        Page (optional)
                      </label>
                      <input
                        id="drawer-quote-page"
                        type="number"
                        min={1}
                        step={1}
                        placeholder="e.g. 42"
                        value={quotePage}
                        disabled={savingQuote}
                        onChange={(event) => setQuotePage(event.target.value)}
                        className={`${EDITION_INPUT_CLASSES} font-mono text-mono-sm tabular-nums`}
                      />
                    </div>
                    <div className="flex flex-col gap-1">
                      <label
                        htmlFor="drawer-quote-chapter"
                        className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant"
                      >
                        Chapter (optional)
                      </label>
                      <input
                        id="drawer-quote-chapter"
                        type="text"
                        maxLength={200}
                        placeholder="e.g. Chapter 4"
                        value={quoteChapter}
                        disabled={savingQuote}
                        onChange={(event) => setQuoteChapter(event.target.value)}
                        className={EDITION_INPUT_CLASSES}
                      />
                    </div>
                  </div>
                  <div className="flex flex-col gap-1">
                    <label
                      htmlFor="drawer-quote-note"
                      className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant"
                    >
                      Reflection / Note (optional)
                    </label>
                    <input
                      id="drawer-quote-note"
                      type="text"
                      maxLength={1000}
                      placeholder="Why this passage stood out..."
                      value={quoteNote}
                      disabled={savingQuote}
                      onChange={(event) => setQuoteNote(event.target.value)}
                      className={EDITION_INPUT_CLASSES}
                    />
                  </div>
                  <div className="flex items-center justify-end gap-gutter-xs">
                    <button
                      type="button"
                      disabled={savingQuote}
                      onClick={() => {
                        setQuoteFormOpen(false);
                        setQuotesError(null);
                      }}
                      className="px-gutter-sm py-1 rounded-full border border-light-outline-variant dark:border-dark-outline-variant font-label text-label-sm"
                    >
                      Cancel
                    </button>
                    <button
                      type="submit"
                      disabled={savingQuote}
                      className="px-gutter-md py-1 rounded-full bg-light-primary dark:bg-dark-primary text-light-on-primary dark:text-dark-on-primary font-label text-label-sm disabled:opacity-60"
                    >
                      {savingQuote ? "Saving..." : "Save quote"}
                    </button>
                  </div>
                </form>
              )}

              {quotesLoading && (
                <p className="font-body text-label-md text-light-on-surface-variant dark:text-dark-on-surface-variant">
                  Loading quotes...
                </p>
              )}

              {!quotesLoading && quotes.length === 0 && !quoteFormOpen && (
                <p className="font-body text-label-md text-light-on-surface-variant dark:text-dark-on-surface-variant">
                  No saved quotes yet.
                </p>
              )}

              {!quotesLoading && quotes.length > 0 && (
                <ul className="flex flex-col gap-gutter-sm max-h-72 overflow-y-auto pr-0.5">
                  {quotes.map((item) => {
                    const isDeletingThis = deletingQuoteId === item.id;
                    return (
                      <li
                        key={item.id}
                        className="rounded-md bg-light-surface-container-lowest/80 dark:bg-dark-surface-container-low/90 border border-light-outline-variant/60 dark:border-dark-outline-variant/60 p-3 flex flex-col gap-2"
                      >
                        <div className="flex items-start justify-between gap-2">
                          <blockquote className="border-l-2 border-light-primary dark:border-dark-primary pl-3 font-body text-body-md italic text-light-on-surface dark:text-dark-on-surface whitespace-pre-wrap break-words flex-1">
                            {item.quote_text}
                          </blockquote>
                          <button
                            type="button"
                            disabled={isBusy}
                            onClick={() => void handleDeleteQuote(item.id)}
                            aria-label="Delete quote"
                            className="shrink-0 inline-flex items-center justify-center w-6 h-6 rounded-full text-light-on-surface-variant/75 dark:text-dark-on-surface-variant/75 hover:text-light-error dark:hover:text-dark-error hover:bg-light-error-container/50 dark:hover:bg-dark-error-container/50 disabled:opacity-40 transition-colors"
                          >
                            <span aria-hidden="true" className="material-symbols-outlined text-[15px]">
                              {isDeletingThis ? "hourglass_empty" : "delete"}
                            </span>
                          </button>
                        </div>
                        {(item.page_number !== null || item.chapter) && (
                          <div className="flex flex-wrap items-center gap-1.5 pl-3">
                            {item.page_number !== null && (
                              <span className="px-2 py-0.5 rounded-full bg-light-surface-container-high dark:bg-dark-surface-container-high font-mono text-[11px] text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums">
                                p. {item.page_number}
                              </span>
                            )}
                            {item.chapter && (
                              <span className="px-2 py-0.5 rounded-full border border-light-outline-variant dark:border-dark-outline-variant font-label text-[11px] text-light-on-surface-variant dark:text-dark-on-surface-variant">
                                {item.chapter}
                              </span>
                            )}
                          </div>
                        )}
                        {item.note && (
                          <p className="pl-3 font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant break-words">
                            {item.note}
                          </p>
                        )}
                      </li>
                    );
                  })}
                </ul>
              )}
            </section>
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
                  Read date (YYYY, YYYY-MM, or YYYY-MM-DD)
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

            {/* Physical Lending Tracker */}
            <div className="rounded-md bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant p-gutter-md flex flex-col gap-gutter-sm">
              <div className="flex items-center justify-between gap-gutter-sm">
                <div className="flex items-center gap-1.5">
                  <span
                    aria-hidden="true"
                    className="material-symbols-outlined text-[17px] text-light-secondary dark:text-dark-secondary"
                  >
                    swap_horiz
                  </span>
                  <span className="font-label text-label-md text-light-on-surface dark:text-dark-on-surface">
                    Physical lending
                  </span>
                </div>
                {book.lent_to && (
                  <button
                    type="button"
                    disabled={isBusy}
                    onClick={() => void handleMarkReturned()}
                    className="inline-flex items-center gap-1 px-gutter-sm py-0.5 rounded-full bg-light-primary-container/50 dark:bg-dark-primary-container text-light-on-primary-container dark:text-dark-on-primary-container hover:opacity-90 font-label text-label-sm disabled:opacity-50 transition-opacity"
                  >
                    <span aria-hidden="true" className="material-symbols-outlined text-[14px]">
                      assignment_return
                    </span>
                    <span>{markingReturned ? "Updating..." : "Mark returned"}</span>
                  </button>
                )}
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-gutter-sm">
                <div className="flex flex-col gap-1">
                  <label
                    htmlFor="drawer-lent-to"
                    className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant"
                  >
                    Lent to
                  </label>
                  <input
                    id="drawer-lent-to"
                    type="text"
                    maxLength={120}
                    placeholder="e.g. Alex"
                    value={lentTo}
                    disabled={saving || markingReturned}
                    onChange={(event) => {
                      const nextVal = event.target.value;
                      setLentTo(nextVal);
                      if (!nextVal.trim()) {
                        setLentDate("");
                      }
                    }}
                    className={EDITION_INPUT_CLASSES}
                  />
                </div>
                <div className="flex flex-col gap-1">
                  <div className="flex items-center justify-between gap-1">
                    <label
                      htmlFor="drawer-lent-date"
                      className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant"
                    >
                      Lent date (YYYY-MM-DD)
                    </label>
                    {lentTo.trim() && (
                      <button
                        type="button"
                        disabled={saving || markingReturned}
                        onClick={() => setLentDate(getLocalTodayIso())}
                        className="font-label text-[11px] text-light-primary dark:text-dark-primary hover:underline"
                      >
                        Today
                      </button>
                    )}
                  </div>
                  <input
                    id="drawer-lent-date"
                    type="text"
                    placeholder="2026-04-01"
                    value={lentDate}
                    disabled={saving || markingReturned || !lentTo.trim()}
                    onChange={(event) => setLentDate(event.target.value)}
                    className={`${EDITION_INPUT_CLASSES} font-mono text-mono-sm tabular-nums`}
                  />
                </div>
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
