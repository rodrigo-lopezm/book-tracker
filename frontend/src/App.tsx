import { useCallback, useEffect, useState } from "react";

import { ApiError, BookTrackerApiClient, apiClient as defaultApiClient } from "./api/client";
import { AppShell, type NavSection } from "./components/AppShell";
import { safeCoverUrl } from "./config";
import { useTheme } from "./hooks/useTheme";
import type { ReadingStatus, UserBookResponse } from "./types/api";

export interface AppProps {
  client?: BookTrackerApiClient;
}

const STATUS_LABELS: Record<ReadingStatus, string> = {
  reading: "Currently Reading",
  to_read: "Up Next",
  completed: "Completed",
  abandoned: "Abandoned",
};

interface ConnectionSnapshot {
  loading: boolean;
  healthy: boolean | null;
  books: UserBookResponse[];
  totalBooks: number | null;
  error: string | null;
}

const INITIAL_SNAPSHOT: ConnectionSnapshot = {
  loading: true,
  healthy: null,
  books: [],
  totalBooks: null,
  error: null,
};

function formatEditionMeta(item: UserBookResponse): string {
  const parts: string[] = [];
  if (item.book.format) {
    parts.push(item.book.format);
  }
  if (item.book.page_count !== null) {
    parts.push(`${item.book.page_count} pp.`);
  }
  if (item.book.duration_minutes !== null) {
    const hours = Math.floor(item.book.duration_minutes / 60);
    const mins = item.book.duration_minutes % 60;
    parts.push(hours > 0 ? `${hours}h ${mins}m` : `${mins}m`);
  }
  if (item.book.language) {
    parts.push(item.book.language.toUpperCase());
  }
  return parts.join(" · ");
}

export function App({ client = defaultApiClient }: AppProps) {
  const { isDark, toggleTheme } = useTheme();
  const [activeSection, setActiveSection] = useState<NavSection>("library");
  const [snapshot, setSnapshot] = useState<ConnectionSnapshot>(INITIAL_SNAPSHOT);

  const loadSnapshot = useCallback(
    async (signal?: AbortSignal) => {
      setSnapshot((prev) => ({ ...prev, loading: true, error: null }));

      try {
        const [health, booksPage] = await Promise.all([
          client.getHealth(signal),
          client.listBooks({ limit: 12, offset: 0, sort_by: "title", sort_dir: "asc" }, signal),
        ]);

        if (signal?.aborted) {
          return;
        }

        setSnapshot({
          loading: false,
          healthy: health.status === "ok",
          books: booksPage.items,
          totalBooks: booksPage.total,
          error: null,
        });
      } catch (err) {
        if (signal?.aborted) {
          return;
        }
        const message =
          err instanceof ApiError
            ? `Backend responded with HTTP ${err.status}: ${err.detail}`
            : err instanceof Error
              ? err.message
              : "Could not reach the Book Tracker API.";
        setSnapshot({
          loading: false,
          healthy: false,
          books: [],
          totalBooks: null,
          error: message,
        });
      }
    },
    [client],
  );

  useEffect(() => {
    const controller = new AbortController();
    void loadSnapshot(controller.signal);
    return () => controller.abort();
  }, [loadSnapshot]);

  const filteredPreview =
    activeSection === "reading" || activeSection === "to_read" || activeSection === "completed"
      ? snapshot.books.filter((item) => item.status === activeSection)
      : snapshot.books;

  return (
    <AppShell
      activeSection={activeSection}
      onSelectSection={setActiveSection}
      isDark={isDark}
      onToggleTheme={toggleTheme}
      apiHealthy={snapshot.healthy}
      totalBooks={snapshot.totalBooks}
    >
      <div className="flex flex-col gap-gutter-xl">
        {/* Status & Connection Banner */}
        <section
          aria-label="Backend connection status"
          className="rounded-md bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant px-gutter-lg py-gutter-md flex flex-wrap items-center justify-between gap-gutter-md"
        >
          <div className="flex items-center gap-gutter-md">
            <div
              aria-hidden="true"
              className="w-10 h-10 rounded-full bg-light-primary-container dark:bg-dark-primary-container text-light-on-primary-container dark:text-dark-on-primary-container flex items-center justify-center shrink-0"
            >
              <span className="material-symbols-outlined text-[20px]">auto_stories</span>
            </div>
            <div>
              <h1 className="font-headline text-headline-md text-light-on-surface dark:text-dark-on-surface">
                Your reading lounge
              </h1>
              <p className="font-body text-body-md text-light-on-surface-variant dark:text-dark-on-surface-variant">
                Connected to{" "}
                <code className="font-mono text-mono-sm text-light-primary dark:text-dark-primary">
                  {client.baseUrl}
                </code>
              </p>
            </div>
          </div>

          <div className="flex items-center gap-gutter-lg">
            <div className="flex flex-col">
              <span className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                API health
              </span>
              <span className="font-mono text-mono-sm text-light-on-surface dark:text-dark-on-surface tabular-nums">
                {snapshot.loading
                  ? "checking..."
                  : snapshot.healthy
                    ? "ok"
                    : "unreachable"}
              </span>
            </div>

            <div className="flex flex-col">
              <span className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                Tracked books
              </span>
              <span className="font-mono text-mono-sm text-light-primary dark:text-dark-primary tabular-nums">
                {snapshot.totalBooks ?? "—"}
              </span>
            </div>

            <button
              type="button"
              onClick={() => void loadSnapshot()}
              disabled={snapshot.loading}
              className="inline-flex items-center gap-gutter-xs px-gutter-md py-gutter-sm rounded-full bg-light-primary dark:bg-dark-primary text-light-on-primary dark:text-dark-on-primary hover:bg-light-primary-container dark:hover:bg-dark-primary-container dark:hover:text-dark-on-primary-container disabled:opacity-60 transition-colors duration-state-change ease-state-change"
            >
              <span aria-hidden="true" className="material-symbols-outlined text-[18px]">
                refresh
              </span>
              <span className="font-label text-label-lg">Refresh</span>
            </button>
          </div>
        </section>

        {/* Loading State */}
        {snapshot.loading && (
          <section
            aria-label="Loading library"
            className="grid grid-cols-1 md:grid-cols-3 gap-gutter-lg"
          >
            {[0, 1, 2].map((slot) => (
              <div
                key={slot}
                className="h-44 rounded-md bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant animate-pulse"
              />
            ))}
          </section>
        )}

        {/* Error State */}
        {!snapshot.loading && snapshot.error && (
          <section
            role="alert"
            className="rounded-md bg-light-error-container dark:bg-dark-error-container border border-light-error dark:border-dark-error p-gutter-lg flex flex-col gap-gutter-sm"
          >
            <h2 className="font-headline text-title-lg text-light-on-error-container dark:text-dark-on-error-container">
              Unable to connect to the FastAPI backend
            </h2>
            <p className="font-body text-body-md text-light-on-error-container dark:text-dark-on-error-container">
              {snapshot.error}
            </p>
            <p className="font-mono text-mono-sm text-light-on-error-container dark:text-dark-on-error-container">
              Start the API locally with: uv run uvicorn src.api.app:app --reload
            </p>
          </section>
        )}

        {/* Connected Empty State */}
        {!snapshot.loading && !snapshot.error && filteredPreview.length === 0 && (
          <section className="rounded-md bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant p-gutter-xl text-center flex flex-col items-center gap-gutter-sm">
            <span
              aria-hidden="true"
              className="material-symbols-outlined text-[36px] text-light-primary dark:text-dark-primary"
            >
              menu_book
            </span>
            <h2 className="font-headline text-headline-md text-light-on-surface dark:text-dark-on-surface">
              No books on this shelf yet
            </h2>
            <p className="font-body text-body-md text-light-on-surface-variant dark:text-dark-on-surface-variant max-w-md">
              Your backend is connected and healthy. Full Cover Grid, Sortable Table, and ISBN
              Lookup flows are coming next in Increments 6.2 and 6.3.
            </p>
          </section>
        )}

        {/* Connected Library Preview */}
        {!snapshot.loading && !snapshot.error && filteredPreview.length > 0 && (
          <section aria-labelledby="library-preview-heading" className="flex flex-col gap-gutter-md">
            <div className="flex items-center justify-between gap-gutter-sm">
              <h2
                id="library-preview-heading"
                className="font-headline text-headline-lg text-light-on-surface dark:text-dark-on-surface"
              >
                Library snapshot
              </h2>
              <span className="font-mono text-mono-sm text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums">
                Showing {filteredPreview.length} of {snapshot.totalBooks ?? filteredPreview.length}
              </span>
            </div>

            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-gutter-lg">
              {filteredPreview.map((item) => {
                const cover = safeCoverUrl(item.book.cover_url);
                const meta = formatEditionMeta(item);
                return (
                  <article
                    key={item.id}
                    className="flex gap-gutter-md p-gutter-md rounded-md bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant hover:border-light-primary dark:hover:border-dark-primary transition-colors duration-state-change ease-state-change"
                  >
                    <div className="w-16 h-24 rounded-sm overflow-hidden bg-light-surface-container dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant shrink-0 flex items-center justify-center">
                      {cover ? (
                        <img
                          src={cover}
                          alt={`Cover of ${item.book.title}`}
                          className="w-full h-full object-cover"
                        />
                      ) : (
                        <span
                          aria-hidden="true"
                          className="material-symbols-outlined text-[24px] text-light-on-surface-variant dark:text-dark-on-surface-variant"
                        >
                          book_2
                        </span>
                      )}
                    </div>

                    <div className="min-w-0 flex-1 flex flex-col justify-between gap-gutter-xs">
                      <div>
                        <h3 className="font-headline text-title-lg text-light-on-surface dark:text-dark-on-surface truncate">
                          {item.book.title}
                        </h3>
                        <p className="font-body text-body-md text-light-on-surface-variant dark:text-dark-on-surface-variant truncate">
                          {item.book.authors.length > 0
                            ? item.book.authors.join(", ")
                            : "Unknown author"}
                        </p>
                      </div>

                      <div className="flex flex-wrap items-center gap-gutter-xs">
                        <span className="px-gutter-sm py-0.5 rounded-full bg-light-surface-variant dark:bg-dark-surface-variant text-light-primary dark:text-dark-primary font-label text-label-sm">
                          {STATUS_LABELS[item.status]}
                        </span>
                        {item.rating !== null && (
                          <span className="font-mono text-mono-sm text-light-secondary dark:text-dark-secondary tabular-nums">
                            {item.rating}/5 ★
                          </span>
                        )}
                      </div>

                      {meta && (
                        <p className="font-mono text-mono-sm text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums truncate">
                          {meta}
                        </p>
                      )}
                    </div>
                  </article>
                );
              })}
            </div>
          </section>
        )}
      </div>
    </AppShell>
  );
}

export default App;
