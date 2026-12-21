import { useCallback, useEffect, useRef, useState } from "react";

import { ApiError, type BookTrackerApiClient } from "../api/client";
import { useAnimatedPresence, usePreservedValue } from "../hooks/useAnimatedPresence";
import type { BookResponse, WorkRankingResponse } from "../types/api";
import {
  LITERARY_FORM_LABELS,
  formatAuthors,
  formatAverageStars,
  formatEditionMeta,
  formatRatingOutOfFive,
} from "../utils/formatters";

export interface WorksViewProps {
  client: BookTrackerApiClient;
  onUnauthorized?: () => void;
}

const WORKS_PAGE_SIZE = 10;

export function WorksView({ client, onUnauthorized }: WorksViewProps) {
  const [rankings, setRankings] = useState<WorkRankingResponse[]>([]);
  const [total, setTotal] = useState(0);
  const [offset, setOffset] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [expandedWorkId, setExpandedWorkId] = useState<number | null>(null);
  const { rendered: editionsPanelRendered, closing: editionsPanelClosing } = useAnimatedPresence(
    expandedWorkId !== null,
    110,
  );
  const activeExpandedWorkId = usePreservedValue(expandedWorkId, editionsPanelRendered);
  const [editionsByWork, setEditionsByWork] = useState<Record<number, BookResponse[]>>({});
  const [loadingWorkId, setLoadingWorkId] = useState<number | null>(null);
  const [editionsErrorByWork, setEditionsErrorByWork] = useState<Record<number, string>>({});
  const editionsAbortRef = useRef<AbortController | null>(null);

  useEffect(() => {
    return () => {
      editionsAbortRef.current?.abort();
    };
  }, []);

  const loadRankings = useCallback(
    async (pageOffset: number, signal?: AbortSignal) => {
      setLoading(true);
      setError(null);
      try {
        const page = await client.listWorkRankings(
          { limit: WORKS_PAGE_SIZE, offset: pageOffset },
          signal,
        );
        if (signal?.aborted) {
          return;
        }
        setRankings(page.items);
        setTotal(page.total);
      } catch (err) {
        if (signal?.aborted) {
          return;
        }
        if (err instanceof ApiError && err.status === 401 && onUnauthorized) {
          onUnauthorized();
          return;
        }
        setError(
          err instanceof ApiError
            ? `HTTP ${err.status}: ${err.detail}`
            : err instanceof Error
              ? err.message
              : "Could not load work rankings.",
        );
      } finally {
        if (!signal?.aborted) {
          setLoading(false);
        }
      }
    },
    [client, onUnauthorized],
  );

  useEffect(() => {
    const controller = new AbortController();
    void loadRankings(offset, controller.signal);
    return () => controller.abort();
  }, [loadRankings, offset]);

  const handleToggleEditions = async (workId: number) => {
    if (expandedWorkId === workId) {
      setExpandedWorkId(null);
      return;
    }

    setExpandedWorkId(workId);
    if (editionsByWork[workId]) {
      return;
    }

    editionsAbortRef.current?.abort();
    const controller = new AbortController();
    editionsAbortRef.current = controller;

    setLoadingWorkId(workId);
    setEditionsErrorByWork((prev) => {
      const next = { ...prev };
      delete next[workId];
      return next;
    });

    try {
      const editions = await client.listWorkEditions(workId, controller.signal, {
        trackedOnly: true,
      });
      if (controller.signal.aborted) {
        return;
      }
      setEditionsByWork((prev) => ({ ...prev, [workId]: editions }));
    } catch (err) {
      if (controller.signal.aborted) {
        return;
      }
      if (err instanceof ApiError && err.status === 401 && onUnauthorized) {
        onUnauthorized();
        return;
      }
      const message =
        err instanceof ApiError
          ? `HTTP ${err.status}: ${err.detail}`
          : err instanceof Error
            ? err.message
            : "Failed to load editions.";
      setEditionsErrorByWork((prev) => ({ ...prev, [workId]: message }));
    } finally {
      if (!controller.signal.aborted) {
        setLoadingWorkId((current) => (current === workId ? null : current));
      }
    }
  };

  const hasPrev = offset > 0;
  const hasNext = offset + rankings.length < total;

  return (
    <section aria-labelledby="works-rankings-heading" className="flex flex-col gap-gutter-lg">
      <div className="flex flex-wrap items-end justify-between gap-gutter-sm">
        <div>
          <h1
            id="works-rankings-heading"
            className="font-headline text-headline-lg text-light-on-surface dark:text-dark-on-surface"
          >
            Works &amp; Rankings
          </h1>
          <p className="font-body text-body-md text-light-on-surface-variant dark:text-dark-on-surface-variant">
            Aggregated across editions, languages, and publishers.
          </p>
        </div>
        {!loading && !error && (
          <span className="font-mono text-mono-sm text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums">
            {total} {total === 1 ? "work" : "works"} ranked
          </span>
        )}
      </div>

      {loading && (
        <div className="flex flex-col gap-gutter-md" aria-label="Loading work rankings">
          {[0, 1, 2].map((slot) => (
            <div
              key={slot}
              className="h-24 rounded-md bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant animate-pulse"
            />
          ))}
        </div>
      )}

      {!loading && error && (
        <div
          role="alert"
          className="rounded-md bg-light-error-container dark:bg-dark-error-container border border-light-error dark:border-dark-error p-gutter-lg font-body text-body-md text-light-on-error-container dark:text-dark-on-error-container"
        >
          {error}
        </div>
      )}

      {!loading && !error && rankings.length === 0 && (
        <div className="rounded-md bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant p-gutter-xl text-center flex flex-col items-center gap-gutter-sm">
          <span
            aria-hidden="true"
            className="material-symbols-outlined text-[36px] text-light-primary dark:text-dark-primary"
          >
            workspace_premium
          </span>
          <h2 className="font-headline text-headline-md text-light-on-surface dark:text-dark-on-surface">
            No ranked works yet
          </h2>
          <p className="font-body text-body-md text-light-on-surface-variant dark:text-dark-on-surface-variant max-w-md">
            Track and rate books in your library to see work-level rankings and edition groupings.
          </p>
        </div>
      )}

      {!loading && !error && rankings.length > 0 && (
        <div className="flex flex-col gap-gutter-md">
          {rankings.map((entry, idx) => {
            const rankNumber = offset + idx + 1;
            const isExpanded = expandedWorkId === entry.work.id;
            const showEditionsPanel =
              isExpanded || (editionsPanelClosing && activeExpandedWorkId === entry.work.id);
            const isClosingEditions = !isExpanded && showEditionsPanel;
            const editions = editionsByWork[entry.work.id];
            const editionsError = editionsErrorByWork[entry.work.id];
            const isLoadingEditions = loadingWorkId === entry.work.id;

            return (
              <article
                key={entry.work.id}
                className="rounded-md bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant overflow-hidden"
              >
                <div className="p-gutter-md md:p-gutter-lg flex flex-col items-stretch gap-gutter-md md:flex-row md:flex-wrap md:items-center md:justify-between">
                  <div className="flex items-start gap-gutter-md min-w-0 w-full md:w-auto md:flex-1">
                    <span className="w-8 h-8 rounded-full bg-light-surface-variant dark:bg-dark-surface-variant text-light-primary dark:text-dark-primary font-mono text-mono-sm tabular-nums flex items-center justify-center shrink-0">
                      #{rankNumber}
                    </span>

                    <div className="min-w-0 flex-1 flex flex-col gap-gutter-xs">
                      <h2 className="font-headline text-title-lg text-light-on-surface dark:text-dark-on-surface">
                        {entry.work.canonical_title}
                      </h2>
                      <p className="font-body text-body-md text-light-on-surface-variant dark:text-dark-on-surface-variant">
                        {formatAuthors(entry.work.authors)}
                        {entry.work.first_publish_date
                          ? ` · First published ${entry.work.first_publish_date}`
                          : ""}
                      </p>

                      <div className="flex flex-wrap items-center gap-gutter-xs pt-gutter-xs">
                        {entry.work.literary_form && (
                          <span className="px-gutter-sm py-0.5 rounded-full bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                            {LITERARY_FORM_LABELS[entry.work.literary_form]}
                          </span>
                        )}
                        {entry.work.genres.slice(0, 3).map((genre) => (
                          <span
                            key={genre}
                            className="px-gutter-sm py-0.5 rounded-full bg-light-surface-variant/70 dark:bg-dark-surface-variant/70 font-label text-label-sm text-light-primary dark:text-dark-primary"
                          >
                            {genre}
                          </span>
                        ))}
                      </div>
                    </div>
                  </div>

                  {/* Stats & Expand Button */}
                  <div className="flex w-full flex-wrap items-center justify-between gap-gutter-md md:w-auto md:gap-gutter-lg">
                    <div className="flex items-center gap-gutter-md font-mono text-mono-sm tabular-nums">
                      <div className="flex flex-col">
                        <span className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                          Best
                        </span>
                        <span className="text-light-secondary dark:text-dark-secondary">
                          {entry.best_rating !== null
                            ? `${formatRatingOutOfFive(entry.best_rating)} ★`
                            : "—"}
                        </span>
                      </div>

                      <div className="flex flex-col">
                        <span className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                          Avg
                        </span>
                        <span className="text-light-on-surface dark:text-dark-on-surface">
                          {entry.average_rating !== null
                            ? formatAverageStars(entry.average_rating)
                            : "—"}
                        </span>
                      </div>

                      <div className="flex flex-col">
                        <span className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                          Rereads
                        </span>
                        <span className="text-light-on-surface dark:text-dark-on-surface">
                          {entry.total_rereads}
                        </span>
                      </div>
                    </div>

                    <button
                      type="button"
                      onClick={() => void handleToggleEditions(entry.work.id)}
                      aria-expanded={isExpanded}
                      className="inline-flex items-center gap-gutter-xs px-gutter-md py-gutter-xs rounded-full bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant hover:border-light-primary dark:hover:border-dark-primary active:scale-[0.97] font-label text-label-md text-light-on-surface dark:text-dark-on-surface transition-all duration-state-change"
                    >
                      <span>
                        {entry.tracked_editions}{" "}
                        {entry.tracked_editions === 1 ? "edition" : "editions"}
                      </span>
                      <span
                        aria-hidden="true"
                        className={`material-symbols-outlined text-[18px] transition-transform duration-state-change ${
                          isExpanded ? "rotate-180" : ""
                        }`}
                      >
                        expand_more
                      </span>
                    </button>
                  </div>
                </div>

                {/* Expandable Editions List */}
                {showEditionsPanel && (
                  <div
                    className={`border-t border-light-outline-variant dark:border-dark-outline-variant bg-light-surface-container-low dark:bg-dark-surface-container px-gutter-lg py-gutter-md ${
                      isClosingEditions ? "animate-panel-out pointer-events-none" : "animate-panel-in"
                    }`}
                  >
                    {isLoadingEditions && (
                      <p className="font-body text-body-md text-light-on-surface-variant dark:text-dark-on-surface-variant">
                        Loading editions...
                      </p>
                    )}

                    {editionsError && (
                      <p
                        role="alert"
                        className="font-body text-body-md text-light-error dark:text-dark-error"
                      >
                        {editionsError}
                      </p>
                    )}

                    {editions && editions.length === 0 && (
                      <p className="font-body text-body-md text-light-on-surface-variant dark:text-dark-on-surface-variant">
                        No editions linked to this work yet.
                      </p>
                    )}

                    {editions && editions.length > 0 && (
                      <ul className="flex flex-col gap-gutter-sm">
                        {editions.map((edition, edIdx) => {
                          const meta = formatEditionMeta(edition);
                          return (
                            <li
                              key={edition.isbn ?? `${entry.work.id}-ed-${edIdx}`}
                              className="flex flex-wrap items-center justify-between gap-gutter-sm rounded-sm bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant px-gutter-md py-gutter-sm"
                            >
                              <div className="min-w-0">
                                <p className="font-headline text-title-md text-light-on-surface dark:text-dark-on-surface">
                                  {edition.title}
                                </p>
                                <p className="font-body text-label-md text-light-on-surface-variant dark:text-dark-on-surface-variant">
                                  {[edition.publisher, edition.publish_date]
                                    .filter(Boolean)
                                    .join(" · ") || "Unknown publisher"}
                                </p>
                              </div>
                              <div className="flex flex-wrap items-center gap-gutter-md font-mono text-mono-sm text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums">
                                {meta && <span>{meta}</span>}
                                <span>{edition.isbn ?? "No ISBN"}</span>
                              </div>
                            </li>
                          );
                        })}
                      </ul>
                    )}
                  </div>
                )}
              </article>
            );
          })}
        </div>
      )}

      {/* Pagination */}
      {!loading && !error && total > WORKS_PAGE_SIZE && (
        <div className="flex items-center justify-between gap-gutter-md pt-gutter-sm border-t border-light-outline-variant dark:border-dark-outline-variant">
          <span className="font-mono text-mono-sm text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums">
            Showing {offset + 1}–{offset + rankings.length} of {total}
          </span>
          <div className="flex items-center gap-gutter-sm">
            <button
              type="button"
              disabled={!hasPrev}
              onClick={() => setOffset((prev) => Math.max(0, prev - WORKS_PAGE_SIZE))}
              className="px-gutter-md py-gutter-xs rounded-full bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant font-label text-label-md disabled:opacity-40"
            >
              Previous
            </button>
            <button
              type="button"
              disabled={!hasNext}
              onClick={() => setOffset((prev) => prev + WORKS_PAGE_SIZE)}
              className="px-gutter-md py-gutter-xs rounded-full bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant font-label text-label-md disabled:opacity-40"
            >
              Next
            </button>
          </div>
        </div>
      )}
    </section>
  );
}
