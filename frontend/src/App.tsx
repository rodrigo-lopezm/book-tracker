import { useCallback, useEffect, useRef, useState } from "react";

import { ApiError, BookTrackerApiClient, apiClient as defaultApiClient } from "./api/client";
import { safeHttpUrl } from "./config";
import { AccountModal } from "./components/AccountModal";
import { AddBookModal } from "./components/AddBookModal";
import { AnalyticsView } from "./components/AnalyticsView";
import { AppShell, type NavSection } from "./components/AppShell";
import { AuthSignInView, describeAuthError } from "./components/AuthSignInView";
import { BookDetailDrawer } from "./components/BookDetailDrawer";
import { BookGrid } from "./components/BookGrid";
import { BookTable } from "./components/BookTable";
import { FilterBar } from "./components/FilterBar";
import { ImportExportModal, type ImportExportSummary } from "./components/ImportExportModal";
import { LibraryGoalStrip } from "./components/LibraryGoalStrip";
import { LogSessionModal } from "./components/LogSessionModal";
import { PrivacyModal } from "./components/PrivacyModal";
import { ShelfManagerModal } from "./components/ShelfManagerModal";
import { SupportView } from "./components/SupportView";
import { Toast, type ToastMessage } from "./components/Toast";
import { UpdateModal } from "./components/UpdateModal";
import { WorksView } from "./components/WorksView";
import { useInstallPrompt } from "./hooks/useInstallPrompt";
import { useTheme } from "./hooks/useTheme";
import { useUpdateChecker } from "./hooks/useUpdateChecker";
import type {
  AnnualGoalProgressResponse,
  AuthMeResponse,
  ChangePasswordRequest,
  LocalLoginRequest,
  LocalRegisterRequest,
  OAuthProvider,
  PatchBookEditionRequest,
  PatchUserBookRequest,
  ReadingSessionCreateResponse,
  ReadingStatus,
  ShelfResponse,
  SortDirection,
  UserBookResponse,
  UserBookSortField,
} from "./types/api";
import {
  EMPTY_LIBRARY_FILTERS,
  type LibraryFilters,
  countActiveFilters,
} from "./utils/filters";
import { SORT_FIELD_LABELS, formatRatingOutOfFive } from "./utils/formatters";
import {
  type QueuedScanItem,
  enqueueScannedIsbn,
  readScanQueue,
  readScanQueueBannerDismissed,
  removeScannedIsbn,
  writeScanQueue,
  writeScanQueueBannerDismissed,
} from "./utils/scanQueue";

export interface AppProps {
  client?: BookTrackerApiClient;
  onNavigate?: (url: string) => void;
}

type ViewMode = "grid" | "table";

const VIEW_MODE_STORAGE_KEY = "book-tracker-view-mode";
const PAGE_SIZE = 12;
const SEARCH_DEBOUNCE_MS = 300;

const SORT_FIELDS: readonly UserBookSortField[] = [
  "title",
  "author",
  "rating",
  "status",
  "read_date",
  "publish_date",
  "rereads",
  "created_at",
] as const;

const SECTION_HEADINGS: Record<
  Exclude<NavSection, "works" | "analytics" | "support">,
  { title: string; subtitle: string }
> =
  {
    library: {
      title: "My Library",
      subtitle: "Browse your tracked editions as a visual cover grid or sortable editorial table.",
    },
    reading: {
      title: "Currently Reading",
      subtitle: "Active books on your nightstand right now.",
    },
    to_read: {
      title: "Up Next",
      subtitle: "Queued editions waiting for their turn.",
    },
    completed: {
      title: "Completed",
      subtitle: "Finished reads, ratings, and reread history.",
    },
  };

function readInitialViewMode(): ViewMode {
  if (typeof window === "undefined") {
    return "grid";
  }
  try {
    const stored = window.localStorage.getItem(VIEW_MODE_STORAGE_KEY);
    if (stored === "grid" || stored === "table") {
      return stored;
    }
  } catch {
    return "grid";
  }
  return "grid";
}

function sectionToStatus(section: NavSection): ReadingStatus | undefined {
  if (section === "reading" || section === "to_read" || section === "completed") {
    return section;
  }
  return undefined;
}

function formatErrorMessage(err: unknown, fallback: string): string {
  if (err instanceof ApiError) {
    return `HTTP ${err.status}: ${err.detail}`;
  }
  if (err instanceof Error) {
    return err.message;
  }
  return fallback;
}

function getLocalTodayIso(): string {
  const now = new Date();
  const year = now.getFullYear();
  const month = String(now.getMonth() + 1).padStart(2, "0");
  const day = String(now.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

function isValidGoalProgress(value: unknown): value is AnnualGoalProgressResponse {
  if (!value || typeof value !== "object") {
    return false;
  }
  const candidate = value as Partial<AnnualGoalProgressResponse>;
  return typeof candidate.year === "number" && typeof candidate.has_goal === "boolean";
}

function isValidShelf(value: unknown): value is ShelfResponse {
  if (!value || typeof value !== "object") {
    return false;
  }
  const candidate = value as Partial<ShelfResponse>;
  return (
    typeof candidate.id === "number" &&
    typeof candidate.name === "string" &&
    typeof candidate.slug === "string"
  );
}

function consumeAuthQueryParams(): { authError: string | null; authLinked: string | null } {
  if (typeof window === "undefined") {
    return { authError: null, authLinked: null };
  }
  const url = new URL(window.location.href);
  const authError = url.searchParams.get("auth_error");
  const authLinked = url.searchParams.get("auth_linked");
  if (authError || authLinked) {
    url.searchParams.delete("auth_error");
    url.searchParams.delete("auth_linked");
    const nextUrl = `${url.pathname}${url.search}${url.hash}`;
    try {
      window.history.replaceState({}, "", nextUrl || "/");
    } catch {
      // Ignore history API errors in restricted test contexts.
    }
  }
  return { authError, authLinked };
}

const FALLBACK_SELF_HOSTED_AUTH: AuthMeResponse = {
  auth_enabled: false,
  authenticated: true,
  providers: [],
  user: null,
};

export function App({ client = defaultApiClient, onNavigate }: AppProps) {
  const { isDark, toggleTheme } = useTheme();
  const { canInstall, promptInstall } = useInstallPrompt();
  const [authState, setAuthState] = useState<AuthMeResponse | null>(null);
  const [authBootError, setAuthBootError] = useState<string | null>(null);
  const [authBootAttempt, setAuthBootAttempt] = useState(0);
  const [authError, setAuthError] = useState<string | null>(null);
  const [accountOpen, setAccountOpen] = useState(false);
  const [privacyOpen, setPrivacyOpen] = useState(false);
  const [importExportOpen, setImportExportOpen] = useState(false);
  const [updatesOpen, setUpdatesOpen] = useState(false);

  const [activeSection, setActiveSection] = useState<NavSection>("library");
  const [viewMode, setViewMode] = useState<ViewMode>(readInitialViewMode);
  const [sort, setSort] = useState<{ by: UserBookSortField; dir: SortDirection }>({
    by: "title",
    dir: "asc",
  });
  const [offset, setOffset] = useState(0);

  const [searchQuery, setSearchQuery] = useState("");
  const [debouncedSearch, setDebouncedSearch] = useState("");
  const [filters, setFilters] = useState<LibraryFilters>(EMPTY_LIBRARY_FILTERS);
  const [debouncedAuthor, setDebouncedAuthor] = useState("");
  const [addBookOpen, setAddBookOpen] = useState(false);
  const [addBookForSession, setAddBookForSession] = useState(false);
  const [scanQueue, setScanQueue] = useState<QueuedScanItem[]>(readScanQueue);
  const scanQueueRef = useRef<QueuedScanItem[]>(scanQueue);
  scanQueueRef.current = scanQueue;
  const [scanQueueBannerDismissed, setScanQueueBannerDismissed] = useState<boolean>(
    readScanQueueBannerDismissed,
  );
  const [logSessionOpen, setLogSessionOpen] = useState(false);
  const [logSessionInitialBook, setLogSessionInitialBook] = useState<UserBookResponse | null>(null);
  const [sessionsRefreshKey, setSessionsRefreshKey] = useState(0);
  const [analyticsRefreshKey, setAnalyticsRefreshKey] = useState(0);
  const [goalsRefreshKey, setGoalsRefreshKey] = useState(0);
  const [currentYearGoal, setCurrentYearGoal] = useState<AnnualGoalProgressResponse | null>(null);
  const [shelves, setShelves] = useState<ShelfResponse[]>([]);
  const [shelvesRefreshKey, setShelvesRefreshKey] = useState(0);
  const [shelfManagerOpen, setShelfManagerOpen] = useState(false);

  const [healthy, setHealthy] = useState<boolean | null>(null);
  const showUpdatesControl = Boolean(
    authState &&
      (!authState.auth_enabled || authState.authenticated) &&
      !(authState.cloud?.official_cloud_mode && authState.user?.role !== "admin"),
  );
  const updateChecker = useUpdateChecker({
    client,
    enabled: showUpdatesControl && healthy !== false,
  });
  const [books, setBooks] = useState<UserBookResponse[]>([]);
  const [totalBooks, setTotalBooks] = useState<number | null>(null);
  const [libraryTotal, setLibraryTotal] = useState<number | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [selectedBook, setSelectedBook] = useState<UserBookResponse | null>(null);
  const [pendingRecordIds, setPendingRecordIds] = useState<Set<number>>(() => new Set());
  const [toast, setToast] = useState<ToastMessage | null>(null);
  const toastIdRef = useRef(0);
  const healthyRef = useRef<boolean | null>(null);
  const libraryAbortRef = useRef<AbortController | null>(null);
  const returnToLogSessionRef = useRef(false);
  const initialAuthQueryRef = useRef<{ authError: string | null; authLinked: string | null } | null>(
    null,
  );

  const updateHealthy = useCallback((next: boolean | null) => {
    healthyRef.current = next;
    setHealthy(next);
  }, []);

  const showToast = useCallback((tone: "info" | "error", text: string) => {
    toastIdRef.current += 1;
    setToast({ id: toastIdRef.current, tone, text });
  }, []);

  const handleSessionExpired = useCallback(() => {
    setAuthState((prev) =>
      prev?.auth_enabled ? { ...prev, authenticated: false, user: null } : prev,
    );
    setSelectedBook(null);
    setAccountOpen(false);
    setImportExportOpen(false);
    setUpdatesOpen(false);
    setAddBookOpen(false);
    setAddBookForSession(false);
    setLogSessionOpen(false);
    setLogSessionInitialBook(null);
    returnToLogSessionRef.current = false;
    setBooks([]);
    setTotalBooks(null);
    setLibraryTotal(null);
    setCurrentYearGoal(null);
    setShelves([]);
    setShelfManagerOpen(false);
  }, []);

  useEffect(() => {
    return client.subscribeUnauthorized(() => {
      handleSessionExpired();
    });
  }, [client, handleSessionExpired]);

  useEffect(() => {
    const controller = new AbortController();
    if (initialAuthQueryRef.current === null) {
      initialAuthQueryRef.current = consumeAuthQueryParams();
    }
    const { authError: queryError, authLinked } = initialAuthQueryRef.current;
    setAuthBootError(null);

    client
      .getAuthMe(controller.signal)
      .then((me) => {
        if (controller.signal.aborted) {
          return;
        }
        setAuthBootError(null);
        setAuthState(me);
        if (queryError) {
          if (me.auth_enabled && me.authenticated) {
            const friendly = describeAuthError(queryError);
            if (friendly) {
              showToast("error", friendly);
            }
          } else {
            setAuthError(queryError);
          }
        } else if (authLinked && me.auth_enabled && me.authenticated) {
          const label =
            authLinked === "github" ? "GitHub" : authLinked === "google" ? "Google" : authLinked;
          showToast("info", `Connected ${label} to your account.`);
        }
      })
      .catch((err) => {
        if (controller.signal.aborted) {
          return;
        }
        if (err instanceof ApiError && err.status === 404) {
          setAuthBootError(null);
          setAuthState(FALLBACK_SELF_HOSTED_AUTH);
          return;
        }
        updateHealthy(false);
        setAuthBootError(formatErrorMessage(err, "Could not reach the Book Tracker API."));
      });

    return () => controller.abort();
  }, [authBootAttempt, client, showToast, updateHealthy]);

  useEffect(() => {
    try {
      window.localStorage.setItem(VIEW_MODE_STORAGE_KEY, viewMode);
    } catch {
      // Ignore storage failures in restricted contexts.
    }
  }, [viewMode]);

  useEffect(() => {
    const trimmed = searchQuery.trim();
    if (trimmed === debouncedSearch) {
      return;
    }
    const timer = window.setTimeout(() => {
      setDebouncedSearch(trimmed);
      setOffset(0);
    }, SEARCH_DEBOUNCE_MS);
    return () => window.clearTimeout(timer);
  }, [searchQuery, debouncedSearch]);

  useEffect(() => {
    const trimmed = filters.author.trim();
    if (trimmed === debouncedAuthor) {
      return;
    }
    const timer = window.setTimeout(() => {
      setDebouncedAuthor(trimmed);
      setOffset(0);
    }, SEARCH_DEBOUNCE_MS);
    return () => window.clearTimeout(timer);
  }, [filters.author, debouncedAuthor]);

  const effectiveStatus: ReadingStatus | undefined =
    sectionToStatus(activeSection) ?? (filters.status || undefined);

  const isUnfilteredLibrary =
    activeSection === "library" &&
    !debouncedSearch &&
    !debouncedAuthor &&
    !filters.genre &&
    filters.minRating === null &&
    !filters.format &&
    !filters.literaryForm &&
    !filters.status &&
    !filters.shelf &&
    !filters.lentOnly;

  const loadLibrary = useCallback(
    async (options?: { forceHealthCheck?: boolean }) => {
      libraryAbortRef.current?.abort();
      const controller = new AbortController();
      libraryAbortRef.current = controller;
      const { signal } = controller;

      setLoading(true);
      setError(null);
      const shouldCheckHealth = options?.forceHealthCheck || healthyRef.current !== true;

      try {
        const booksPromise = client.listBooks(
          {
            q: debouncedSearch || undefined,
            author: debouncedAuthor || undefined,
            genre: filters.genre || undefined,
            status: effectiveStatus,
            min_rating: filters.minRating ?? undefined,
            format: filters.format || undefined,
            literary_form: filters.literaryForm || undefined,
            shelf: filters.shelf || undefined,
            lent: filters.lentOnly ? true : undefined,
            sort_by: sort.by,
            sort_dir: sort.dir,
            limit: PAGE_SIZE,
            offset,
          },
          signal,
        );
        const [healthOk, booksPage] = shouldCheckHealth
          ? await Promise.all([
              client.getHealth(signal).then((res) => res.status === "ok"),
              booksPromise,
            ])
          : [true, await booksPromise];

        if (signal.aborted) {
          return;
        }

        updateHealthy(healthOk);
        setBooks(booksPage.items);
        setTotalBooks(booksPage.total);
        if (isUnfilteredLibrary) {
          setLibraryTotal(booksPage.total);
          setAuthState((prev) =>
            prev?.cloud
              ? {
                  ...prev,
                  cloud: {
                    ...prev.cloud,
                    tracked_books_count: booksPage.total,
                  },
                }
              : prev,
          );
        }
        setLoading(false);
      } catch (err) {
        if (signal.aborted) {
          return;
        }
        if (err instanceof ApiError && err.status === 401 && authState?.auth_enabled) {
          setAuthState((prev) =>
            prev ? { ...prev, authenticated: false, user: null } : prev,
          );
          setBooks([]);
          setTotalBooks(null);
          setLoading(false);
          return;
        }
        updateHealthy(false);
        setBooks([]);
        setTotalBooks(null);
        setError(formatErrorMessage(err, "Could not reach the Book Tracker API."));
        setLoading(false);
      }
    },
    [
      authState?.auth_enabled,
      client,
      debouncedSearch,
      debouncedAuthor,
      filters.genre,
      filters.minRating,
      filters.format,
      filters.literaryForm,
      filters.shelf,
      filters.lentOnly,
      effectiveStatus,
      sort.by,
      sort.dir,
      offset,
      isUnfilteredLibrary,
      updateHealthy,
    ],
  );

  const authReady = authState !== null && (!authState.auth_enabled || authState.authenticated);

  useEffect(() => {
    if (!authReady) {
      libraryAbortRef.current?.abort();
      return;
    }

    if (activeSection === "works" || activeSection === "analytics" || activeSection === "support") {
      libraryAbortRef.current?.abort();
      if (healthyRef.current === true) {
        return;
      }
      const controller = new AbortController();
      client
        .getHealth(controller.signal)
        .then((res) => {
          if (!controller.signal.aborted) {
            updateHealthy(res.status === "ok");
          }
        })
        .catch(() => {
          if (!controller.signal.aborted) {
            updateHealthy(false);
          }
        });
      return () => controller.abort();
    }

    void loadLibrary();
    return () => {
      libraryAbortRef.current?.abort();
    };
  }, [activeSection, authReady, client, loadLibrary, updateHealthy]);

  useEffect(() => {
    if (!authReady || healthy === false || activeSection !== "library") {
      return;
    }
    const controller = new AbortController();
    client
      .getReadingGoal(new Date().getFullYear(), getLocalTodayIso(), controller.signal)
      .then((res) => {
        if (controller.signal.aborted) {
          return;
        }
        setCurrentYearGoal(isValidGoalProgress(res) && res.has_goal ? res : null);
      })
      .catch(() => {
        if (!controller.signal.aborted) {
          setCurrentYearGoal(null);
        }
      });
    return () => controller.abort();
  }, [activeSection, analyticsRefreshKey, authReady, client, goalsRefreshKey, healthy]);

  useEffect(() => {
    if (!authReady || healthy === false) {
      return;
    }
    const controller = new AbortController();
    client
      .listShelves(controller.signal)
      .then((res) => {
        if (controller.signal.aborted) {
          return;
        }
        const validItems = Array.isArray(res.items)
          ? res.items.filter((item) => isValidShelf(item))
          : [];
        setShelves(validItems);
      })
      .catch(() => {
        if (!controller.signal.aborted) {
          setShelves([]);
        }
      });
    return () => controller.abort();
  }, [authReady, client, healthy, shelvesRefreshKey]);

  const handleLocalLogin = useCallback(
    async (payload: LocalLoginRequest) => {
      const user = await client.loginLocal(payload);
      let refreshed: AuthMeResponse | null = null;
      try {
        refreshed = await client.getAuthMe();
      } catch {
        setAuthState((prev) => (prev ? { ...prev, authenticated: true, user } : prev));
        setAuthError(null);
        return;
      }
      setAuthState(refreshed);
      if (refreshed.auth_enabled && !refreshed.authenticated) {
        throw new Error(
          'Sign-in succeeded, but your browser did not keep the session cookie. If you are accessing this server over plain HTTP (not HTTPS), set COOKIE_SECURE="false" in your server .env and restart the backend, or ensure cookies are allowed for this site.',
        );
      }
      setAuthError(null);
    },
    [client],
  );

  const handleLocalRegister = useCallback(
    async (payload: LocalRegisterRequest) => {
      const user = await client.registerLocal(payload);
      let refreshed: AuthMeResponse | null = null;
      try {
        refreshed = await client.getAuthMe();
      } catch {
        setAuthState((prev) => (prev ? { ...prev, authenticated: true, user } : prev));
        setAuthError(null);
        showToast("info", `Welcome to Leafline, ${user.display_name || user.username || "reader"}!`);
        return;
      }
      setAuthState(refreshed);
      if (refreshed.auth_enabled && !refreshed.authenticated) {
        throw new Error(
          'Your account was created, but your browser did not keep the session cookie. If you are accessing this server over plain HTTP (not HTTPS), set COOKIE_SECURE="false" in your server .env and restart the backend, then sign in.',
        );
      }
      setAuthError(null);
      showToast("info", `Welcome to Leafline, ${user.display_name || user.username || "reader"}!`);
    },
    [client, showToast],
  );

  const handleChangePassword = useCallback(
    async (payload: ChangePasswordRequest) => {
      const updatedUser = await client.changePassword(payload);
      setAuthState((prev) => (prev ? { ...prev, user: updatedUser } : prev));
      showToast("info", "Password updated. Other devices have been signed out.");
    },
    [client, showToast],
  );

  const handleLinkProvider = useCallback(
    async (provider: OAuthProvider) => {
      const { authorize_url } = await client.startOAuthLink(provider, "/");
      const safeUrl = safeHttpUrl(authorize_url);
      if (!safeUrl) {
        throw new Error("Received an invalid OAuth authorization URL.");
      }
      if (onNavigate) {
        onNavigate(safeUrl);
      } else {
        window.location.assign(safeUrl);
      }
    },
    [client, onNavigate],
  );

  const handleUnlinkProvider = useCallback(
    async (provider: OAuthProvider) => {
      const updatedUser = await client.unlinkOAuthProvider(provider);
      setAuthState((prev) => (prev ? { ...prev, user: updatedUser } : prev));
      const label = provider === "github" ? "GitHub" : "Google";
      showToast("info", `Disconnected ${label} from your account.`);
    },
    [client, showToast],
  );

  const clearSignedOutState = useCallback(() => {
    setAccountOpen(false);
    setImportExportOpen(false);
    setSelectedBook(null);
    setAddBookOpen(false);
    setAddBookForSession(false);
    setLogSessionOpen(false);
    setLogSessionInitialBook(null);
    returnToLogSessionRef.current = false;
    scanQueueRef.current = [];
    setScanQueue([]);
    writeScanQueue([]);
    setScanQueueBannerDismissed(false);
    writeScanQueueBannerDismissed(false);
    setBooks([]);
    setTotalBooks(null);
    setLibraryTotal(null);
    setCurrentYearGoal(null);
    setShelves([]);
    setShelfManagerOpen(false);
    setAuthState((prev) =>
      prev ? { ...prev, authenticated: false, user: null } : prev,
    );
  }, []);

  const handleLogout = useCallback(async () => {
    await client.logout();
    clearSignedOutState();
  }, [clearSignedOutState, client]);

  const handleLogoutAll = useCallback(async () => {
    await client.logoutAll();
    clearSignedOutState();
  }, [clearSignedOutState, client]);

  const handleUpdateDisplayName = useCallback(
    async (displayName: string | null) => {
      const updatedUser = await client.updateProfile({ display_name: displayName });
      setAuthState((prev) => (prev ? { ...prev, user: updatedUser } : prev));
      showToast("info", "Updated your profile display name.");
    },
    [client, showToast],
  );

  const handleExportData = useCallback(async () => {
    const exported = await client.exportMyData();
    const serialized = JSON.stringify(exported, null, 2);
    if (typeof window !== "undefined" && typeof URL.createObjectURL === "function") {
      const blob = new Blob([serialized], { type: "application/json" });
      const blobUrl = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = blobUrl;
      link.download = "leafline-data-export.json";
      document.body.appendChild(link);
      link.click();
      document.body.removeChild(link);
      window.setTimeout(() => URL.revokeObjectURL(blobUrl), 1000);
    }
    showToast("info", "Exported your reading archive as JSON.");
  }, [client, showToast]);

  const handleDeleteAccount = useCallback(async () => {
    await client.deleteMyAccount({ confirm: "DELETE" });
    setAccountOpen(false);
    setPrivacyOpen(false);
    setImportExportOpen(false);
    setSelectedBook(null);
    scanQueueRef.current = [];
    setScanQueue([]);
    writeScanQueue([]);
    setScanQueueBannerDismissed(false);
    writeScanQueueBannerDismissed(false);
    setBooks([]);
    setTotalBooks(null);
    setLibraryTotal(null);
    setCurrentYearGoal(null);
    setShelves([]);
    setShelfManagerOpen(false);
    setAuthState((prev) =>
      prev ? { ...prev, authenticated: false, user: null } : prev,
    );
  }, [client]);

  const handleSelectSection = useCallback((section: NavSection) => {
    setActiveSection(section);
    setOffset(0);
    setSelectedBook(null);
  }, []);

  const handleSearchChange = useCallback(
    (value: string) => {
      setSearchQuery(value);
      if (
        value.trim().length > 0 &&
        (activeSection === "works" || activeSection === "analytics" || activeSection === "support")
      ) {
        setActiveSection("library");
        setOffset(0);
      }
    },
    [activeSection],
  );

  const handleFiltersChange = useCallback((next: LibraryFilters) => {
    setFilters(next);
    setOffset(0);
  }, []);

  const handleClearAllFilters = useCallback(() => {
    setSearchQuery("");
    setDebouncedSearch("");
    setFilters(EMPTY_LIBRARY_FILTERS);
    setDebouncedAuthor("");
    setOffset(0);
  }, []);

  const handleSortFieldToggle = useCallback((field: UserBookSortField) => {
    setOffset(0);
    setSort((current) => {
      if (current.by === field) {
        return { by: field, dir: current.dir === "asc" ? "desc" : "asc" };
      }
      const defaultDir: SortDirection =
        field === "rating" || field === "rereads" || field === "read_date" ? "desc" : "asc";
      return { by: field, dir: defaultDir };
    });
  }, []);

  const reloadAfterShelfRemoval = useCallback(async () => {
    if (books.length <= 1 && offset > 0) {
      setOffset((prev) => Math.max(0, prev - PAGE_SIZE));
    } else {
      await loadLibrary();
    }
  }, [books.length, loadLibrary, offset]);

  const violatesActiveViewFilters = useCallback(
    (updated: UserBookResponse): boolean => {
      if (effectiveStatus !== undefined && updated.status !== effectiveStatus) {
        return true;
      }
      if (
        filters.minRating !== null &&
        (updated.rating === null || updated.rating < filters.minRating)
      ) {
        return true;
      }
      if (filters.format && updated.book.format !== filters.format) {
        return true;
      }
      if (filters.literaryForm && updated.book.literary_form !== filters.literaryForm) {
        return true;
      }
      if (filters.genre && !(updated.book.genres ?? []).includes(filters.genre)) {
        return true;
      }
      if (
        filters.shelf &&
        !(updated.shelves ?? []).some((shelfItem) => shelfItem.slug === filters.shelf)
      ) {
        return true;
      }
      if (filters.lentOnly && !updated.lent_to) {
        return true;
      }
      return false;
    },
    [
      effectiveStatus,
      filters.format,
      filters.genre,
      filters.lentOnly,
      filters.literaryForm,
      filters.minRating,
      filters.shelf,
    ],
  );

  const applyOptimisticPatch = useCallback(
    async (
      item: UserBookResponse,
      patch: PatchUserBookRequest,
      successLabel: string,
    ) => {
      const recordId = item.id;
      const previousItem = item;
      const optimisticItem: UserBookResponse = {
        ...item,
        status: patch.status !== undefined ? patch.status : item.status,
        rating: patch.rating !== undefined ? patch.rating : item.rating,
        rereads: patch.rereads !== undefined ? patch.rereads : item.rereads,
        notes: patch.notes !== undefined ? patch.notes : item.notes,
        read_date: patch.read_date !== undefined ? patch.read_date : item.read_date,
        lent_to: patch.lent_to !== undefined ? patch.lent_to : item.lent_to,
        lent_date: patch.lent_date !== undefined ? patch.lent_date : item.lent_date,
      };

      setBooks((prev) => prev.map((entry) => (entry.id === recordId ? optimisticItem : entry)));
      setSelectedBook((prev) => (prev && prev.id === recordId ? optimisticItem : prev));
      setPendingRecordIds((prev) => {
        const next = new Set(prev);
        next.add(recordId);
        return next;
      });

      try {
        const updated = await client.patchBookRecord(recordId, patch);
        if (violatesActiveViewFilters(updated)) {
          await reloadAfterShelfRemoval();
        } else {
          setBooks((prev) => prev.map((entry) => (entry.id === updated.id ? updated : entry)));
        }
        setSelectedBook((prev) => (prev && prev.id === updated.id ? updated : prev));
        showToast("info", successLabel);
      } catch (err) {
        setBooks((prev) => prev.map((entry) => (entry.id === recordId ? previousItem : entry)));
        setSelectedBook((prev) => (prev && prev.id === recordId ? previousItem : prev));
        showToast("error", `Update failed — reverted: ${formatErrorMessage(err, "Network error")}`);
      } finally {
        setPendingRecordIds((prev) => {
          const next = new Set(prev);
          next.delete(recordId);
          return next;
        });
      }
    },
    [client, reloadAfterShelfRemoval, showToast, violatesActiveViewFilters],
  );

  const handleQuickStatusChange = useCallback(
    (item: UserBookResponse, nextStatus: ReadingStatus) => {
      void applyOptimisticPatch(item, { status: nextStatus }, `Updated "${item.book.title}".`);
    },
    [applyOptimisticPatch],
  );

  const handleQuickRatingChange = useCallback(
    (item: UserBookResponse, nextRating: number | null) => {
      const msg =
        nextRating === null
          ? `Cleared rating for "${item.book.title}".`
          : `Rated "${item.book.title}" ${formatRatingOutOfFive(nextRating)}.`;
      void applyOptimisticPatch(item, { rating: nextRating }, msg);
    },
    [applyOptimisticPatch],
  );

  const handleDrawerSave = useCallback(
    async (recordId: number, patch: PatchUserBookRequest) => {
      const updated = await client.patchBookRecord(recordId, patch);
      setSelectedBook(updated);
      if (violatesActiveViewFilters(updated)) {
        await reloadAfterShelfRemoval();
      } else {
        setBooks((prev) => prev.map((entry) => (entry.id === updated.id ? updated : entry)));
      }
      showToast("info", `Saved changes to "${updated.book.title}".`);
    },
    [client, reloadAfterShelfRemoval, showToast, violatesActiveViewFilters],
  );

  const handleDrawerSaveEdition = useCallback(
    async (recordId: number, patch: PatchBookEditionRequest) => {
      const updated = await client.patchBookEditionRecord(recordId, patch);
      setSelectedBook(updated);
      setAnalyticsRefreshKey((prev) => prev + 1);
      if (violatesActiveViewFilters(updated)) {
        await reloadAfterShelfRemoval();
      } else {
        setBooks((prev) => prev.map((entry) => (entry.id === updated.id ? updated : entry)));
      }
      showToast("info", `Updated edition details for "${updated.book.title}".`);
    },
    [client, reloadAfterShelfRemoval, showToast, violatesActiveViewFilters],
  );

  const handleDrawerResetEditionOverride = useCallback(
    async (recordId: number) => {
      const updated = await client.resetBookEditionOverride(recordId);
      setSelectedBook(updated);
      setAnalyticsRefreshKey((prev) => prev + 1);
      if (violatesActiveViewFilters(updated)) {
        await reloadAfterShelfRemoval();
      } else {
        setBooks((prev) => prev.map((entry) => (entry.id === updated.id ? updated : entry)));
      }
      showToast("info", `Reset personal overrides for "${updated.book.title}".`);
    },
    [client, reloadAfterShelfRemoval, showToast, violatesActiveViewFilters],
  );

  const handleDrawerDelete = useCallback(
    async (recordId: number) => {
      const deletedTitle = selectedBook?.book.title ?? `Record #${recordId}`;
      await client.deleteBookRecord(recordId);
      setSelectedBook(null);
      setShelvesRefreshKey((prev) => prev + 1);
      setLibraryTotal((prev) => (prev !== null ? Math.max(0, prev - 1) : prev));
      setAuthState((prev) =>
        prev?.cloud && prev.cloud.tracked_books_count !== null
          ? {
              ...prev,
              cloud: {
                ...prev.cloud,
                tracked_books_count: Math.max(0, prev.cloud.tracked_books_count - 1),
              },
            }
          : prev,
      );
      await reloadAfterShelfRemoval();
      showToast("info", `Removed "${deletedTitle}" from your library.`);
    },
    [client, reloadAfterShelfRemoval, selectedBook, showToast],
  );

  const handleSetBookShelves = useCallback(
    async (recordId: number, shelfIds: number[]) => {
      const updated = await client.setBookShelves(recordId, { shelf_ids: shelfIds });
      setSelectedBook((prev) => (prev && prev.id === updated.id ? updated : prev));
      setShelvesRefreshKey((prev) => prev + 1);
      if (violatesActiveViewFilters(updated)) {
        await reloadAfterShelfRemoval();
      } else {
        setBooks((prev) => prev.map((entry) => (entry.id === updated.id ? updated : entry)));
      }
    },
    [client, reloadAfterShelfRemoval, violatesActiveViewFilters],
  );

  const handleQuickCreateShelf = useCallback(
    async (name: string): Promise<ShelfResponse> => {
      const created = await client.createShelf({ name });
      setShelves((prev) =>
        [...prev, created].sort((a, b) => a.name.toLowerCase().localeCompare(b.name.toLowerCase())),
      );
      setShelvesRefreshKey((prev) => prev + 1);
      showToast("info", `Created shelf "${created.name}".`);
      return created;
    },
    [client, showToast],
  );

  const handleShelvesUpdated = useCallback(
    (nextShelves: ShelfResponse[]) => {
      setShelves(nextShelves);
      if (filters.shelf && !nextShelves.some((item) => item.slug === filters.shelf)) {
        setFilters((prev) => ({ ...prev, shelf: "" }));
        setOffset(0);
      } else if (
        activeSection !== "works" &&
        activeSection !== "analytics" &&
        activeSection !== "support"
      ) {
        void loadLibrary();
      }
      if (selectedBook) {
        const shelfById = new Map(nextShelves.map((item) => [item.id, item]));
        setSelectedBook((prev) =>
          prev
            ? {
                ...prev,
                shelves: (prev.shelves ?? [])
                  .map((item) => shelfById.get(item.id))
                  .filter((item): item is ShelfResponse => Boolean(item)),
              }
            : null,
        );
      }
    },
    [activeSection, filters.shelf, loadLibrary, selectedBook],
  );

  const handleOpenLogSession = useCallback((book: UserBookResponse | null = null) => {
    setLogSessionInitialBook(book);
    setLogSessionOpen(true);
  }, []);

  const handleRequestAddNewBookFromSession = useCallback(() => {
    returnToLogSessionRef.current = true;
    setAddBookForSession(true);
    setLogSessionOpen(false);
    setAddBookOpen(true);
  }, []);

  const handleAddBookClose = useCallback(() => {
    setAddBookOpen(false);
    if (returnToLogSessionRef.current) {
      returnToLogSessionRef.current = false;
      setAddBookForSession(false);
      setLogSessionInitialBook(null);
      setLogSessionOpen(true);
    }
  }, []);

  const handleEnqueueScan = useCallback((isbn: string) => {
    const next = enqueueScannedIsbn(scanQueueRef.current, isbn);
    if (next.added) {
      scanQueueRef.current = next.items;
      setScanQueue(next.items);
      writeScanQueue(next.items);
      setScanQueueBannerDismissed(false);
      writeScanQueueBannerDismissed(false);
    }
    return {
      added: next.added,
      queueCount: next.items.length,
      reason: next.reason,
    };
  }, []);

  const handleRemoveQueuedScan = useCallback((isbn: string) => {
    const next = removeScannedIsbn(scanQueueRef.current, isbn);
    scanQueueRef.current = next;
    setScanQueue(next);
    writeScanQueue(next);
    if (next.length === 0) {
      setScanQueueBannerDismissed(false);
      writeScanQueueBannerDismissed(false);
    }
  }, []);

  const handleClearScanQueue = useCallback(() => {
    scanQueueRef.current = [];
    setScanQueue([]);
    writeScanQueue([]);
    setScanQueueBannerDismissed(false);
    writeScanQueueBannerDismissed(false);
  }, []);

  const handleDismissScanBanner = useCallback(() => {
    setScanQueueBannerDismissed(true);
    writeScanQueueBannerDismissed(true);
  }, []);

  const handleImportCompleted = useCallback(
    (summary: ImportExportSummary) => {
      setAnalyticsRefreshKey((prev) => prev + 1);
      if ((summary.sessionsRestored ?? 0) > 0) {
        setSessionsRefreshKey((prev) => prev + 1);
      }
      if ((summary.goalsRestored ?? 0) > 0) {
        setGoalsRefreshKey((prev) => prev + 1);
      }
      if ((summary.shelvesRestored ?? 0) > 0 || summary.imported > 0) {
        setShelvesRefreshKey((prev) => prev + 1);
      }
      const isOnLibrarySection =
        activeSection !== "works" && activeSection !== "analytics" && activeSection !== "support";
      if (summary.imported > 0 && (!isUnfilteredLibrary || !isOnLibrarySection)) {
        setLibraryTotal((prev) => (prev !== null ? prev + summary.imported : prev));
        setAuthState((prev) =>
          prev?.cloud && prev.cloud.tracked_books_count !== null
            ? {
                ...prev,
                cloud: {
                  ...prev.cloud,
                  tracked_books_count: prev.cloud.tracked_books_count + summary.imported,
                },
              }
            : prev,
        );
      }
      if (isOnLibrarySection) {
        if (offset !== 0) {
          setOffset(0);
        } else {
          void loadLibrary();
        }
      }
      const parts: string[] = [];
      if (summary.imported > 0) {
        parts.push(`imported ${summary.imported}`);
      }
      if (summary.updated > 0) {
        parts.push(`updated ${summary.updated}`);
      }
      if (summary.enriched > 0) {
        parts.push(`enriched ${summary.enriched}`);
      }
      if ((summary.sessionsRestored ?? 0) > 0) {
        parts.push(
          `restored ${summary.sessionsRestored} ${
            summary.sessionsRestored === 1 ? "session" : "sessions"
          }`,
        );
      }
      if ((summary.overridesRestored ?? 0) > 0) {
        parts.push(
          `restored ${summary.overridesRestored} ${
            summary.overridesRestored === 1 ? "override" : "overrides"
          }`,
        );
      }
      if ((summary.goalsRestored ?? 0) > 0) {
        parts.push(
          `restored ${summary.goalsRestored} ${
            summary.goalsRestored === 1 ? "goal" : "goals"
          }`,
        );
      }
      if ((summary.shelvesRestored ?? 0) > 0) {
        parts.push(
          `restored ${summary.shelvesRestored} ${
            summary.shelvesRestored === 1 ? "shelf" : "shelves"
          }`,
        );
      }
      if ((summary.quotesRestored ?? 0) > 0) {
        parts.push(
          `restored ${summary.quotesRestored} ${
            summary.quotesRestored === 1 ? "quote" : "quotes"
          }`,
        );
      }
      const isRestore =
        summary.sessionsRestored !== undefined ||
        summary.overridesRestored !== undefined ||
        summary.goalsRestored !== undefined ||
        summary.shelvesRestored !== undefined ||
        summary.quotesRestored !== undefined;
      const prefix = isRestore ? "JSON restore" : "CSV import";
      showToast(
        "info",
        parts.length > 0 ? `${prefix} complete: ${parts.join(", ")}.` : `${prefix} finished.`,
      );
    },
    [activeSection, isUnfilteredLibrary, loadLibrary, offset, showToast],
  );

  const handleBookAdded = useCallback(
    (record: UserBookResponse, wasAlreadyTracked: boolean) => {
      if (!wasAlreadyTracked) {
        setLibraryTotal((prev) => (prev !== null ? prev + 1 : prev));
        setAuthState((prev) =>
          prev?.cloud && prev.cloud.tracked_books_count !== null
            ? {
                ...prev,
                cloud: {
                  ...prev.cloud,
                  tracked_books_count: prev.cloud.tracked_books_count + 1,
                },
              }
            : prev,
        );
      }
      showToast(
        "info",
        wasAlreadyTracked
          ? `Updated "${record.book.title}" in your library.`
          : `Added "${record.book.title}" to your library.`,
      );
      if (activeSection === "analytics") {
        setAnalyticsRefreshKey((prev) => prev + 1);
      } else if (activeSection === "works" || activeSection === "support") {
        setActiveSection("library");
        setOffset(0);
      } else if (offset !== 0) {
        setOffset(0);
      } else {
        void loadLibrary();
      }

      if (returnToLogSessionRef.current) {
        returnToLogSessionRef.current = false;
        setAddBookForSession(false);
        setLogSessionInitialBook(record);
        setLogSessionOpen(true);
      }
    },
    [activeSection, loadLibrary, offset, showToast],
  );

  const handleSessionLogged = useCallback(
    (result: ReadingSessionCreateResponse) => {
      const updated = result.record;
      setSelectedBook((prev) => (prev && prev.id === updated.id ? updated : prev));
      setSessionsRefreshKey((prev) => prev + 1);
      setAnalyticsRefreshKey((prev) => prev + 1);
      if (activeSection !== "works" && activeSection !== "analytics" && activeSection !== "support") {
        if (violatesActiveViewFilters(updated)) {
          void reloadAfterShelfRemoval();
        } else {
          const existsInPage = books.some((entry) => entry.id === updated.id);
          if (existsInPage) {
            setBooks((prev) => prev.map((entry) => (entry.id === updated.id ? updated : entry)));
          } else {
            void loadLibrary();
          }
        }
      }
      showToast("info", `Logged reading session for "${updated.book.title}".`);
    },
    [
      activeSection,
      books,
      loadLibrary,
      reloadAfterShelfRemoval,
      showToast,
      violatesActiveViewFilters,
    ],
  );

  const handleMarkCompletedFromSession = useCallback(
    async (recordId: number, readDate: string) => {
      const updated = await client.patchBookRecord(recordId, {
        status: "completed",
        read_date: readDate,
      });
      setSelectedBook((prev) => (prev && prev.id === updated.id ? updated : prev));
      setAnalyticsRefreshKey((prev) => prev + 1);
      if (activeSection !== "works" && activeSection !== "analytics" && activeSection !== "support") {
        if (violatesActiveViewFilters(updated)) {
          await reloadAfterShelfRemoval();
        } else {
          setBooks((prev) => prev.map((entry) => (entry.id === updated.id ? updated : entry)));
        }
      }
      showToast("info", `Marked "${updated.book.title}" as completed.`);
    },
    [activeSection, client, reloadAfterShelfRemoval, showToast, violatesActiveViewFilters],
  );

  const handleDrawerSessionDeleted = useCallback(
    async (recordId: number) => {
      setAnalyticsRefreshKey((prev) => prev + 1);
      try {
        const refreshed = await client.getBookRecord(recordId);
        setSelectedBook((prev) => (prev && prev.id === refreshed.id ? refreshed : prev));
        setBooks((prev) => prev.map((entry) => (entry.id === refreshed.id ? refreshed : entry)));
      } catch {
        // Keep current view if record refresh fails.
      }
      showToast("info", "Deleted reading session.");
    },
    [client, showToast],
  );

  const hasPrev = offset > 0;
  const hasNext = totalBooks !== null && offset + books.length < totalBooks;
  const currentHeading =
    activeSection === "works" || activeSection === "analytics" || activeSection === "support"
      ? null
      : SECTION_HEADINGS[activeSection];
  const activeFilterCount = countActiveFilters(
    filters,
    activeSection === "library",
    searchQuery.trim().length > 0,
  );

  if (authState === null) {
    if (authBootError) {
      return (
        <div className="min-h-screen flex items-center justify-center p-gutter-lg bg-light-surface dark:bg-dark-surface text-light-on-surface dark:text-dark-on-surface">
          <section
            role="alert"
            className="w-full max-w-lg rounded-md bg-light-error-container dark:bg-dark-error-container border border-light-error dark:border-dark-error p-gutter-lg flex flex-col gap-gutter-sm"
          >
            <div className="flex items-center justify-between gap-gutter-sm">
              <h1 className="font-headline text-title-lg text-light-on-error-container dark:text-dark-on-error-container">
                Unable to connect to the backend
              </h1>
              <span className="inline-flex items-center gap-1.5 px-gutter-sm py-0.5 rounded-full border border-light-error dark:border-dark-error font-label text-label-sm text-light-on-error-container dark:text-dark-on-error-container">
                <span aria-hidden="true" className="w-2 h-2 rounded-full bg-light-error dark:bg-dark-error" />
                <span>API offline</span>
              </span>
            </div>
            <p className="font-body text-body-md text-light-on-error-container dark:text-dark-on-error-container">
              {authBootError}
            </p>
            <p className="font-body text-body-sm text-light-on-error-container/90 dark:text-dark-on-error-container/90">
              If the backend is waking up from sleep or starting locally, wait a few seconds and retry.
            </p>
            <div className="pt-gutter-xs">
              <button
                type="button"
                onClick={() => setAuthBootAttempt((prev) => prev + 1)}
                className="inline-flex items-center gap-1.5 px-gutter-md py-gutter-xs rounded-full bg-light-error dark:bg-dark-error text-light-on-error dark:text-dark-on-error font-label text-label-md hover:opacity-90 transition-opacity"
              >
                <span aria-hidden="true" className="material-symbols-outlined text-[16px]">
                  refresh
                </span>
                <span>Retry connection</span>
              </button>
            </div>
          </section>
        </div>
      );
    }

    return (
      <div className="min-h-screen flex items-center justify-center bg-light-surface dark:bg-dark-surface text-light-on-surface-variant dark:text-dark-on-surface-variant">
        <span className="font-label text-label-lg">Loading Leafline...</span>
      </div>
    );
  }

  if (authState.auth_enabled && !authState.authenticated) {
    return (
      <>
        <AuthSignInView
          providers={authState.providers}
          localAuthEnabled={Boolean(authState.local_auth_enabled)}
          allowRegistration={Boolean(authState.allow_registration)}
          getLoginUrl={(provider) => client.getOAuthUrl(provider, "login", "/")}
          onLocalLogin={handleLocalLogin}
          onLocalRegister={handleLocalRegister}
          authError={authError}
          onDismissError={() => setAuthError(null)}
          onOpenPrivacy={() => setPrivacyOpen(true)}
          isDark={isDark}
          onToggleTheme={toggleTheme}
        />
        <PrivacyModal
          open={privacyOpen}
          authEnabled={true}
          localAuthEnabled={Boolean(authState.local_auth_enabled)}
          cloudMode={Boolean(authState.cloud?.official_cloud_mode)}
          onClose={() => setPrivacyOpen(false)}
        />
      </>
    );
  }

  return (
    <AppShell
      activeSection={activeSection}
      onSelectSection={handleSelectSection}
      searchQuery={searchQuery}
      onSearchChange={handleSearchChange}
      onOpenAddBook={() => setAddBookOpen(true)}
      onOpenLogSession={() => handleOpenLogSession(null)}
      authUser={authState.auth_enabled ? authState.user : null}
      onOpenAccount={authState.auth_enabled ? () => setAccountOpen(true) : undefined}
      onOpenUpdates={showUpdatesControl ? () => setUpdatesOpen(true) : undefined}
      hasUpdateAvailable={updateChecker.hasIndicatorDot}
      latestUpdateVersion={
        updateChecker.swUpdateReady ? null : (updateChecker.updateStatus?.latest_version ?? null)
      }
      onOpenPrivacy={() => setPrivacyOpen(true)}
      canInstallApp={canInstall}
      onInstallApp={async () => {
        const outcome = await promptInstall();
        if (outcome === "accepted") {
          showToast("info", "Leafline installed! You can launch it from your home screen.");
        }
      }}
      isDark={isDark}
      onToggleTheme={toggleTheme}
      apiHealthy={healthy}
      totalBooks={libraryTotal ?? totalBooks}
    >
      {/* Toggleable & Dismissible Update Available Banner */}
      {updateChecker.hasBannerNotification && (
        <div
          role="region"
          aria-label="Update available"
          className="mb-gutter-md rounded-md bg-light-surface-variant/80 dark:bg-dark-surface-variant/80 border border-light-primary/40 dark:border-dark-primary/40 px-gutter-md py-gutter-sm flex flex-wrap items-center justify-between gap-gutter-sm"
        >
          <div className="flex items-center gap-gutter-sm min-w-0">
            <span
              aria-hidden="true"
              className="material-symbols-outlined text-[20px] text-light-primary dark:text-dark-primary shrink-0"
            >
              system_update_alt
            </span>
            <span className="font-body text-body-sm text-light-on-surface dark:text-dark-on-surface">
              {updateChecker.swUpdateReady ? (
                <>A refreshed version of Leafline is ready to apply.</>
              ) : (
                <>
                  Leafline <strong>v{updateChecker.updateStatus?.latest_version}</strong> is
                  available (running v{updateChecker.updateStatus?.current_version}).
                </>
              )}
            </span>
          </div>
          <div className="flex flex-wrap items-center gap-gutter-xs shrink-0">
            {updateChecker.swUpdateReady ? (
              <button
                type="button"
                onClick={updateChecker.applySwUpdate}
                className="px-gutter-md py-1 rounded-full bg-light-primary dark:bg-dark-primary text-light-on-primary dark:text-dark-on-primary font-label text-label-sm hover:opacity-90 transition-opacity"
              >
                Update now
              </button>
            ) : updateChecker.updateStatus?.can_trigger_update ? (
              <button
                type="button"
                disabled={updateChecker.applying}
                onClick={() => {
                  void updateChecker.applyServerUpdate().then((ok) => {
                    if (ok) {
                      showToast("info", "Server update triggered. Reload once containers restart.");
                    } else {
                      setUpdatesOpen(true);
                    }
                  });
                }}
                className="px-gutter-md py-1 rounded-full bg-light-primary dark:bg-dark-primary text-light-on-primary dark:text-dark-on-primary font-label text-label-sm hover:opacity-90 disabled:opacity-50 transition-opacity"
              >
                {updateChecker.applying ? "Updating..." : "Update now"}
              </button>
            ) : (
              <button
                type="button"
                onClick={() => setUpdatesOpen(true)}
                className="px-gutter-md py-1 rounded-full bg-light-primary dark:bg-dark-primary text-light-on-primary dark:text-dark-on-primary font-label text-label-sm hover:opacity-90 transition-opacity"
              >
                How to update
              </button>
            )}
            <button
              type="button"
              onClick={() => updateChecker.setNotificationsEnabled(false)}
              className="px-gutter-sm py-1 rounded-full text-light-on-surface-variant dark:text-dark-on-surface-variant hover:text-light-on-surface dark:hover:text-dark-on-surface font-label text-label-sm transition-colors"
            >
              Turn off
            </button>
            <button
              type="button"
              aria-label="Dismiss update notification"
              onClick={updateChecker.dismissBanner}
              className="inline-flex items-center justify-center w-7 h-7 rounded-full text-light-on-surface-variant dark:text-dark-on-surface-variant hover:bg-light-surface-container-high dark:hover:bg-dark-surface-container-high transition-colors"
            >
              <span aria-hidden="true" className="material-symbols-outlined text-[16px]">
                close
              </span>
            </button>
          </div>
        </div>
      )}

      {activeSection === "works" ? (
        <div key="works" className="animate-panel-in">
          <WorksView client={client} onUnauthorized={handleSessionExpired} />
        </div>
      ) : activeSection === "analytics" ? (
        <div key="analytics" className="animate-panel-in">
          <AnalyticsView
            client={client}
            cloudStatus={authState.cloud}
            refreshKey={analyticsRefreshKey}
            onOpenAddBook={() => setAddBookOpen(true)}
            onOpenLogSession={() => handleOpenLogSession(null)}
            onGoalChanged={() => setGoalsRefreshKey((prev) => prev + 1)}
            onUnauthorized={handleSessionExpired}
          />
        </div>
      ) : activeSection === "support" ? (
        <div key="support" className="animate-panel-in">
          <SupportView />
        </div>
      ) : (
        <div key={activeSection} className="flex flex-col gap-gutter-lg animate-panel-in">
          {/* Dismissible Bulk-Scan Queue Reminder Banner */}
          {scanQueue.length > 0 && !scanQueueBannerDismissed && (
            <div
              role="status"
              className="rounded-md bg-light-surface-variant/80 dark:bg-dark-surface-variant/80 border border-light-outline-variant dark:border-dark-outline-variant px-gutter-md py-gutter-sm flex flex-wrap items-center justify-between gap-gutter-sm"
            >
              <div className="flex items-center gap-gutter-sm min-w-0">
                <span
                  aria-hidden="true"
                  className="material-symbols-outlined text-[20px] text-light-primary dark:text-dark-primary shrink-0"
                >
                  qr_code_scanner
                </span>
                <span className="font-body text-body-sm text-light-on-surface dark:text-dark-on-surface">
                  You have <strong>{scanQueue.length}</strong> scanned{" "}
                  {scanQueue.length === 1 ? "book" : "books"} waiting in your review queue.
                </span>
              </div>
              <div className="flex items-center gap-gutter-xs shrink-0">
                <button
                  type="button"
                  onClick={() => setAddBookOpen(true)}
                  className="px-gutter-md py-1 rounded-full bg-light-primary dark:bg-dark-primary text-light-on-primary dark:text-dark-on-primary font-label text-label-sm hover:opacity-90 transition-opacity"
                >
                  Review queue
                </button>
                <button
                  type="button"
                  aria-label="Dismiss scanned queue reminder"
                  onClick={handleDismissScanBanner}
                  className="inline-flex items-center justify-center w-7 h-7 rounded-full text-light-on-surface-variant dark:text-dark-on-surface-variant hover:bg-light-surface-container-high dark:hover:bg-dark-surface-container-high transition-colors"
                >
                  <span aria-hidden="true" className="material-symbols-outlined text-[16px]">
                    close
                  </span>
                </button>
              </div>
            </div>
          )}

          {/* Optional Current-Year Reading Goal Strip (Library only, when a goal is set) */}
          {activeSection === "library" && (
            <LibraryGoalStrip
              goalProgress={currentYearGoal}
              onOpenAnalytics={() => handleSelectSection("analytics")}
            />
          )}

          {/* Header & View Toolbar */}
          <section className="flex flex-col gap-gutter-md">
            <div className="flex flex-wrap items-end justify-between gap-gutter-md">
              <div>
                <h1 className="font-headline text-headline-lg text-light-on-surface dark:text-dark-on-surface">
                  {currentHeading?.title}
                </h1>
                <p className="font-body text-body-md text-light-on-surface-variant dark:text-dark-on-surface-variant">
                  {currentHeading?.subtitle}
                </p>
              </div>

              {/* View Mode Toggle + Sort Controls + Refresh */}
              <div className="flex flex-wrap items-center gap-gutter-sm">
                {/* Sort Field + Direction */}
                <div className="inline-flex items-center rounded-full bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant overflow-hidden">
                  <label htmlFor="library-sort-select" className="sr-only">
                    Sort books by
                  </label>
                  <select
                    id="library-sort-select"
                    value={sort.by}
                    onChange={(event) => {
                      const nextField = event.target.value as UserBookSortField;
                      setSort((prev) => ({ ...prev, by: nextField }));
                      setOffset(0);
                    }}
                    className="bg-transparent border-none pl-gutter-md pr-7 py-gutter-xs font-label text-label-md text-light-on-surface dark:text-dark-on-surface focus:ring-0"
                  >
                    {SORT_FIELDS.map((field) => (
                      <option key={field} value={field}>
                        Sort: {SORT_FIELD_LABELS[field]}
                      </option>
                    ))}
                  </select>
                  <button
                    type="button"
                    onClick={() => {
                      setSort((prev) => ({
                        ...prev,
                        dir: prev.dir === "asc" ? "desc" : "asc",
                      }));
                      setOffset(0);
                    }}
                    aria-label={
                      sort.dir === "asc"
                        ? "Sort ascending (click for descending)"
                        : "Sort descending (click for ascending)"
                    }
                    className="inline-flex items-center justify-center px-gutter-sm py-gutter-xs border-l border-light-outline-variant dark:border-dark-outline-variant text-light-on-surface-variant dark:text-dark-on-surface-variant hover:text-light-primary dark:hover:text-dark-primary transition-colors duration-state-change"
                  >
                    <span aria-hidden="true" className="material-symbols-outlined text-[18px]">
                      {sort.dir === "asc" ? "arrow_upward" : "arrow_downward"}
                    </span>
                  </button>
                </div>

                {/* Cover Grid / Sortable Table Toggle */}
                <div
                  role="group"
                  aria-label="Library view mode"
                  className="inline-flex items-center rounded-full bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant p-0.5"
                >
                  <button
                    type="button"
                    onClick={() => setViewMode("grid")}
                    aria-pressed={viewMode === "grid"}
                    className={`inline-flex items-center gap-1 px-gutter-md py-1 rounded-full font-label text-label-md transition-colors duration-state-change ${
                      viewMode === "grid"
                        ? "bg-light-inverse-surface dark:bg-dark-inverse-surface text-light-inverse-on-surface dark:text-dark-inverse-on-surface"
                        : "text-light-on-surface-variant dark:text-dark-on-surface-variant hover:text-light-on-surface dark:hover:text-dark-on-surface"
                    }`}
                  >
                    <span aria-hidden="true" className="material-symbols-outlined text-[16px]">
                      grid_view
                    </span>
                    <span>Grid</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => setViewMode("table")}
                    aria-pressed={viewMode === "table"}
                    className={`inline-flex items-center gap-1 px-gutter-md py-1 rounded-full font-label text-label-md transition-colors duration-state-change ${
                      viewMode === "table"
                        ? "bg-light-inverse-surface dark:bg-dark-inverse-surface text-light-inverse-on-surface dark:text-dark-inverse-on-surface"
                        : "text-light-on-surface-variant dark:text-dark-on-surface-variant hover:text-light-on-surface dark:hover:text-dark-on-surface"
                    }`}
                  >
                    <span aria-hidden="true" className="material-symbols-outlined text-[16px]">
                      table_rows
                    </span>
                    <span>Table</span>
                  </button>
                </div>

                {/* Import / Export CSV */}
                <button
                  type="button"
                  onClick={() => setImportExportOpen(true)}
                  className="inline-flex items-center gap-1.5 px-gutter-md py-1.5 rounded-full bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant text-light-on-surface dark:text-dark-on-surface hover:border-light-primary dark:hover:border-dark-primary hover:text-light-primary dark:hover:text-dark-primary font-label text-label-md transition-colors duration-state-change"
                >
                  <span aria-hidden="true" className="material-symbols-outlined text-[16px]">
                    swap_vert
                  </span>
                  <span>Import / Export</span>
                </button>

                {/* Refresh */}
                <button
                  type="button"
                  onClick={() => void loadLibrary({ forceHealthCheck: true })}
                  disabled={loading}
                  aria-label="Refresh library"
                  className="inline-flex items-center justify-center w-9 h-9 rounded-full bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant text-light-on-surface-variant dark:text-dark-on-surface-variant hover:border-light-primary dark:hover:border-dark-primary hover:text-light-primary dark:hover:text-dark-primary active:scale-95 disabled:opacity-50 transition-all duration-state-change"
                >
                  <span
                    aria-hidden="true"
                    className={`material-symbols-outlined text-[18px] ${
                      loading ? "animate-spin" : ""
                    }`}
                  >
                    refresh
                  </span>
                </button>
              </div>
            </div>

            {/* Combined Filter Bar */}
            <FilterBar
              filters={filters}
              showStatusFilter={activeSection === "library"}
              hasSearchQuery={searchQuery.trim().length > 0}
              shelves={shelves}
              onManageShelves={() => setShelfManagerOpen(true)}
              onChange={handleFiltersChange}
              onClearAll={handleClearAllFilters}
            />
          </section>

          {/* Initial Cold Loading Skeleton */}
          {loading && books.length === 0 && (
            <section
              aria-label="Loading library"
              className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-gutter-lg"
            >
              {[0, 1, 2, 3, 4, 5].map((slot) => (
                <div
                  key={slot}
                  className="rounded-md bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant overflow-hidden animate-pulse"
                >
                  <div className="aspect-video w-full bg-light-surface-container-high dark:bg-dark-surface-container-high" />
                  <div className="p-gutter-md flex flex-col gap-gutter-sm">
                    <div className="h-5 w-3/4 rounded bg-light-surface-container-high dark:bg-dark-surface-container-high" />
                    <div className="h-4 w-1/2 rounded bg-light-surface-container dark:bg-dark-surface-container" />
                    <div className="pt-gutter-sm mt-gutter-xs border-t border-light-surface-container-high dark:border-dark-outline-variant flex items-center justify-between gap-2">
                      <div className="h-6 w-28 rounded-full bg-light-surface-container dark:bg-dark-surface-container" />
                      <div className="h-4 w-20 rounded bg-light-surface-container dark:bg-dark-surface-container" />
                    </div>
                  </div>
                </div>
              ))}
            </section>
          )}

          {/* Error State */}
          {!loading && error && (
            <section
              role="alert"
              className="rounded-md bg-light-error-container dark:bg-dark-error-container border border-light-error dark:border-dark-error p-gutter-lg flex flex-col gap-gutter-sm"
            >
              <h2 className="font-headline text-title-lg text-light-on-error-container dark:text-dark-on-error-container">
                Unable to connect to the backend
              </h2>
              <p className="font-body text-body-md text-light-on-error-container dark:text-dark-on-error-container">
                {error}
              </p>
              <div className="flex flex-wrap items-center gap-gutter-sm pt-gutter-xs">
                <button
                  type="button"
                  onClick={() => void loadLibrary({ forceHealthCheck: true })}
                  className="inline-flex items-center gap-1.5 px-gutter-md py-gutter-xs rounded-full bg-light-error dark:bg-dark-error text-light-on-error dark:text-dark-on-error font-label text-label-md hover:opacity-90 transition-opacity"
                >
                  <span aria-hidden="true" className="material-symbols-outlined text-[16px]">
                    refresh
                  </span>
                  <span>Retry</span>
                </button>
                {!authState.cloud?.official_cloud_mode && (
                  <span className="font-mono text-mono-sm text-light-on-error-container/90 dark:text-dark-on-error-container/90">
                    Local API: uv run uvicorn src.api.app:app --reload
                  </span>
                )}
              </div>
            </section>
          )}

          {/* Empty State */}
          {!loading && !error && books.length === 0 && (
            <section className="rounded-md bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant p-gutter-xl text-center flex flex-col items-center gap-gutter-md">
              <span
                aria-hidden="true"
                className="material-symbols-outlined text-[36px] text-light-primary dark:text-dark-primary"
              >
                {activeFilterCount > 0 ? "search_off" : "menu_book"}
              </span>
              <h2 className="font-headline text-headline-md text-light-on-surface dark:text-dark-on-surface">
                {activeFilterCount > 0 ? "No matching books found" : "No books on this shelf yet"}
              </h2>
              <p className="font-body text-body-md text-light-on-surface-variant dark:text-dark-on-surface-variant max-w-md">
                {activeFilterCount > 0
                  ? "Try adjusting your search query or clearing one or more active filters."
                  : activeSection === "library"
                    ? "Start your personal library by looking up an ISBN or adding an edition manually."
                    : "Switch to Library to browse all tracked books, update a book's status, or add a new book."}
              </p>
              {activeFilterCount > 0 ? (
                <button
                  type="button"
                  onClick={handleClearAllFilters}
                  className="inline-flex items-center gap-1.5 px-gutter-lg py-gutter-sm rounded-full bg-light-surface-variant dark:bg-dark-surface-variant text-light-primary dark:text-dark-primary hover:bg-light-primary hover:text-light-on-primary dark:hover:bg-dark-primary dark:hover:text-dark-on-primary font-label text-label-lg transition-colors duration-state-change"
                >
                  <span aria-hidden="true" className="material-symbols-outlined text-[18px]">
                    filter_alt_off
                  </span>
                  <span>Clear filters</span>
                </button>
              ) : (
                <button
                  type="button"
                  onClick={() => setAddBookOpen(true)}
                  className="inline-flex items-center gap-1.5 px-gutter-lg py-gutter-sm rounded-full bg-light-primary dark:bg-dark-primary text-light-on-primary dark:text-dark-on-primary hover:bg-light-primary-container dark:hover:bg-dark-primary-container dark:hover:text-dark-on-primary-container font-label text-label-lg transition-colors duration-state-change"
                >
                  <span aria-hidden="true" className="material-symbols-outlined text-[18px]">
                    add
                  </span>
                  <span>Add your first book</span>
                </button>
              )}
            </section>
          )}

          {/* Library Content (Cover Grid or Sortable Table — stays mounted during refreshes for snappy UX) */}
          {!error && books.length > 0 && (
            <div
              aria-busy={loading}
              className={`flex flex-col gap-gutter-lg transition-opacity duration-state-change ${
                loading ? "opacity-60 pointer-events-none" : "opacity-100"
              }`}
            >
              {viewMode === "grid" ? (
                <BookGrid
                  books={books}
                  pendingRecordIds={pendingRecordIds}
                  onSelectBook={setSelectedBook}
                  onQuickStatusChange={handleQuickStatusChange}
                  onQuickRatingChange={handleQuickRatingChange}
                  onLogSession={handleOpenLogSession}
                />
              ) : (
                <BookTable
                  books={books}
                  sortBy={sort.by}
                  sortDir={sort.dir}
                  pendingRecordIds={pendingRecordIds}
                  onSortChange={handleSortFieldToggle}
                  onSelectBook={setSelectedBook}
                  onQuickStatusChange={handleQuickStatusChange}
                  onQuickRatingChange={handleQuickRatingChange}
                  onLogSession={handleOpenLogSession}
                />
              )}

              {/* Server-Side Pagination Footer */}
              <footer className="flex flex-wrap items-center justify-between gap-gutter-md pt-gutter-sm border-t border-light-outline-variant dark:border-dark-outline-variant">
                <span className="font-mono text-mono-sm text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums">
                  Showing {offset + 1}–{offset + books.length} of {totalBooks ?? books.length}
                </span>

                <div className="flex items-center gap-gutter-sm">
                  <button
                    type="button"
                    disabled={!hasPrev || loading}
                    onClick={() => setOffset((prev) => Math.max(0, prev - PAGE_SIZE))}
                    className="inline-flex items-center gap-1 px-gutter-md py-gutter-xs rounded-full bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant hover:border-light-primary dark:hover:border-dark-primary active:scale-[0.97] font-label text-label-md text-light-on-surface dark:text-dark-on-surface disabled:opacity-40 transition-all duration-state-change"
                  >
                    <span aria-hidden="true" className="material-symbols-outlined text-[16px]">
                      chevron_left
                    </span>
                    <span>Previous</span>
                  </button>
                  <button
                    type="button"
                    disabled={!hasNext || loading}
                    onClick={() => setOffset((prev) => prev + PAGE_SIZE)}
                    className="inline-flex items-center gap-1 px-gutter-md py-gutter-xs rounded-full bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant hover:border-light-primary dark:hover:border-dark-primary active:scale-[0.97] font-label text-label-md text-light-on-surface dark:text-dark-on-surface disabled:opacity-40 transition-all duration-state-change"
                  >
                    <span>Next</span>
                    <span aria-hidden="true" className="material-symbols-outlined text-[16px]">
                      chevron_right
                    </span>
                  </button>
                </div>
              </footer>
            </div>
          )}
        </div>
      )}

      {/* Edition & Reading Record Detail Drawer */}
      <BookDetailDrawer
        book={selectedBook}
        client={client}
        cloudMode={Boolean(authState.cloud?.official_cloud_mode)}
        escapeDisabled={
          addBookOpen ||
          logSessionOpen ||
          accountOpen ||
          privacyOpen ||
          importExportOpen ||
          updatesOpen ||
          shelfManagerOpen
        }
        sessionsRefreshKey={sessionsRefreshKey}
        availableShelves={shelves}
        onClose={() => setSelectedBook(null)}
        onSave={handleDrawerSave}
        onSaveEdition={handleDrawerSaveEdition}
        onResetEditionOverride={handleDrawerResetEditionOverride}
        onDelete={handleDrawerDelete}
        onOpenLogSession={handleOpenLogSession}
        onSessionDeleted={handleDrawerSessionDeleted}
        onSetBookShelves={handleSetBookShelves}
        onQuickCreateShelf={handleQuickCreateShelf}
        onOpenShelfManager={() => setShelfManagerOpen(true)}
      />

      {/* Custom Shelves & Tags Manager Modal */}
      <ShelfManagerModal
        open={shelfManagerOpen}
        client={client}
        shelves={shelves}
        onShelvesUpdated={handleShelvesUpdated}
        onClose={() => setShelfManagerOpen(false)}
      />

      {/* Add Book Modal (ISBN lookup + Manual / No-ISBN entry) */}
      <AddBookModal
        open={addBookOpen}
        client={client}
        cloudStatus={authState.cloud}
        defaultStatus={addBookForSession ? "reading" : (sectionToStatus(activeSection) ?? "to_read")}
        contextNotice={
          addBookForSession ? "After adding this book, you'll return to Log Session." : null
        }
        scanQueue={scanQueue}
        onEnqueueScan={handleEnqueueScan}
        onRemoveQueuedScan={handleRemoveQueuedScan}
        onClearScanQueue={handleClearScanQueue}
        onClose={handleAddBookClose}
        onBookAdded={handleBookAdded}
      />

      {/* Unified Log Reading Session Modal */}
      <LogSessionModal
        open={logSessionOpen}
        client={client}
        initialBook={logSessionInitialBook}
        onClose={() => setLogSessionOpen(false)}
        onRequestAddNewBook={handleRequestAddNewBookFromSession}
        onSessionLogged={handleSessionLogged}
        onMarkCompleted={handleMarkCompletedFromSession}
      />

      {/* Account & Linked OAuth Providers Modal */}
      {authState.auth_enabled && (
        <AccountModal
          open={accountOpen}
          user={authState.user}
          cloudStatus={authState.cloud}
          localAuthEnabled={Boolean(authState.local_auth_enabled)}
          availableProviders={authState.providers}
          onLinkProvider={handleLinkProvider}
          onUnlinkProvider={handleUnlinkProvider}
          onChangePassword={handleChangePassword}
          onUpdateDisplayName={handleUpdateDisplayName}
          onOpenImportExport={() => {
            setAccountOpen(false);
            setImportExportOpen(true);
          }}
          onExportData={handleExportData}
          onDeleteAccount={handleDeleteAccount}
          onOpenPrivacy={() => {
            setAccountOpen(false);
            setPrivacyOpen(true);
          }}
          onLogout={handleLogout}
          onLogoutAll={handleLogoutAll}
          onClose={() => setAccountOpen(false)}
        />
      )}

      {/* Privacy, Cookies & GDPR Data Portability Modal */}
      <PrivacyModal
        open={privacyOpen}
        authEnabled={authState.auth_enabled}
        localAuthEnabled={Boolean(authState.local_auth_enabled)}
        cloudMode={Boolean(authState.cloud?.official_cloud_mode)}
        onExportData={handleExportData}
        onClose={() => setPrivacyOpen(false)}
      />

      {/* CSV Import & Export Modal */}
      <ImportExportModal
        open={importExportOpen}
        client={client}
        cloudStatus={authState.cloud}
        onClose={() => setImportExportOpen(false)}
        onImportCompleted={handleImportCompleted}
        onExportJson={handleExportData}
      />

      {/* App & Server Updates Modal */}
      {showUpdatesControl && (
        <UpdateModal
          open={updatesOpen}
          notificationsEnabled={updateChecker.notificationsEnabled}
          onToggleNotifications={updateChecker.setNotificationsEnabled}
          updateStatus={updateChecker.updateStatus}
          checking={updateChecker.checking}
          applying={updateChecker.applying}
          applyMessage={updateChecker.applyMessage}
          errorMessage={updateChecker.errorMessage}
          swUpdateReady={updateChecker.swUpdateReady}
          onCheckNow={updateChecker.checkNow}
          onApplySwUpdate={updateChecker.applySwUpdate}
          onApplyServerUpdate={updateChecker.applyServerUpdate}
          onClose={() => setUpdatesOpen(false)}
        />
      )}

      {/* Feedback & Rollback Toast */}
      <Toast toast={toast} onDismiss={() => setToast(null)} />
    </AppShell>
  );
}

export default App;
