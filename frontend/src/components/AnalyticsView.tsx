import { useCallback, useEffect, useState } from "react";

import { ApiError, BookTrackerApiClient } from "../api/client";
import { safeHttpUrl } from "../config";
import type {
  AnalyticsAdvancedResponse,
  AnalyticsOverviewResponse,
  AnnualGoalProgressResponse,
  BookFormat,
  CloudStatusResponse,
  LiteraryForm,
  UpsertReadingGoalRequest,
} from "../types/api";
import {
  FORMAT_LABELS,
  LITERARY_FORM_LABELS,
  formatAuthors,
  formatAverageStars,
  formatDuration,
  formatProgressSummary,
  formatSessionDate,
  formatStarValue,
} from "../utils/formatters";
import {
  HorizontalRankList,
  SegmentedStatusBar,
  VerticalBarChart,
  type VerticalBarDatum,
} from "./AnalyticsCharts";
import { GoalEditorModal } from "./GoalEditorModal";
import { ReadingGoalSection } from "./ReadingGoalSection";

export interface AnalyticsViewProps {
  client: BookTrackerApiClient;
  cloudStatus?: CloudStatusResponse;
  refreshKey?: number;
  onOpenAddBook: () => void;
  onOpenLogSession?: () => void;
  onGoalChanged?: () => void;
  onUnauthorized?: () => void;
}

type PaceMetric = "books" | "pages" | "audio";
type SessionPaceGranularity = "weekly" | "monthly";
type SessionPaceMetric = "pages" | "minutes";

const SHORT_MONTHS = [
  "Jan",
  "Feb",
  "Mar",
  "Apr",
  "May",
  "Jun",
  "Jul",
  "Aug",
  "Sep",
  "Oct",
  "Nov",
  "Dec",
] as const;

function formatMonthAxisLabel(monthKey: string, includeYear: boolean): string {
  const [yearPart, monthPart] = monthKey.split("-");
  const monthIdx = Number(monthPart) - 1;
  const shortMonth = SHORT_MONTHS[monthIdx] ?? monthPart ?? monthKey;
  if (!includeYear || !yearPart) {
    return shortMonth;
  }
  return `${shortMonth} '${yearPart.slice(-2)}`;
}

function formatWeekAxisLabel(periodStart: string, fallbackPeriod: string): string {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(periodStart.trim());
  if (!match) {
    return fallbackPeriod;
  }
  const monthLabel = SHORT_MONTHS[Number(match[2]) - 1];
  const day = Number(match[3]);
  if (!monthLabel || day < 1 || day > 31) {
    return fallbackPeriod;
  }
  return `${monthLabel} ${day}`;
}

function formatDayCount(days: number): string {
  return `${days} ${days === 1 ? "day" : "days"}`;
}

function formatFormatLabel(raw: string): string {
  if (raw === "unspecified") {
    return "Unspecified";
  }
  return FORMAT_LABELS[raw as BookFormat] ?? raw;
}

function formatLiteraryFormLabel(raw: string): string {
  if (raw === "unspecified") {
    return "Unspecified";
  }
  return LITERARY_FORM_LABELS[raw as LiteraryForm] ?? raw;
}

function formatLanguageLabel(raw: string): string {
  if (raw === "unspecified") {
    return "Unspecified";
  }
  return raw.toUpperCase();
}

function getLocalTodayIsoDate(): string {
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

function formatError(err: unknown): string {
  if (err instanceof ApiError) {
    return `HTTP ${err.status}: ${err.detail}`;
  }
  if (err instanceof Error) {
    return err.message;
  }
  return "Could not load reading analytics.";
}

interface KpiCardProps {
  label: string;
  value: string;
  subtitle: string;
  icon: string;
}

function KpiCard({ label, value, subtitle, icon }: KpiCardProps) {
  return (
    <div className="rounded-md bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant p-gutter-md flex flex-col gap-gutter-xs">
      <div className="flex items-center justify-between gap-gutter-xs">
        <span className="font-label text-label-md text-light-on-surface-variant dark:text-dark-on-surface-variant">
          {label}
        </span>
        <span
          aria-hidden="true"
          className="material-symbols-outlined text-[18px] text-light-primary dark:text-dark-primary"
        >
          {icon}
        </span>
      </div>
      <span className="font-headline text-headline-lg text-light-on-surface dark:text-dark-on-surface tabular-nums">
        {value}
      </span>
      <span className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
        {subtitle}
      </span>
    </div>
  );
}

export function AnalyticsView({
  client,
  cloudStatus,
  refreshKey = 0,
  onOpenAddBook,
  onOpenLogSession,
  onGoalChanged,
  onUnauthorized,
}: AnalyticsViewProps) {
  const currentCalendarYear = new Date().getFullYear();
  const [selectedYear, setSelectedYear] = useState<number | null>(null);
  const [paceMetric, setPaceMetric] = useState<PaceMetric>("books");
  const [sessionPaceGranularity, setSessionPaceGranularity] =
    useState<SessionPaceGranularity>("weekly");
  const [sessionPaceMetric, setSessionPaceMetric] = useState<SessionPaceMetric>("pages");
  const [overview, setOverview] = useState<AnalyticsOverviewResponse | null>(null);
  const [advanced, setAdvanced] = useState<AnalyticsAdvancedResponse | null>(null);
  const [goalProgress, setGoalProgress] = useState<AnnualGoalProgressResponse | null>(null);
  const [allGoals, setAllGoals] = useState<AnnualGoalProgressResponse[]>([]);
  const [goalEditorOpen, setGoalEditorOpen] = useState(false);
  const [goalSaving, setGoalSaving] = useState(false);
  const [goalError, setGoalError] = useState<string | null>(null);
  const [advancedLocked, setAdvancedLocked] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [reloadTick, setReloadTick] = useState(0);

  const goalYear = selectedYear ?? currentCalendarYear;

  const shouldRequestAdvanced =
    !cloudStatus?.official_cloud_mode || cloudStatus.advanced_analytics_enabled;

  const loadAnalytics = useCallback(
    async (signal: AbortSignal) => {
      setLoading(true);
      setError(null);
      try {
        const params = selectedYear !== null ? { year: selectedYear } : {};
        const todayIso = getLocalTodayIsoDate();
        const goalPromise = client
          .getReadingGoal(goalYear, todayIso, signal)
          .then((res) => (isValidGoalProgress(res) ? res : null))
          .catch(() => null);
        const allGoalsPromise = client
          .listReadingGoals(todayIso, signal)
          .then((res) =>
            res && Array.isArray(res.items) ? res.items.filter(isValidGoalProgress) : [],
          )
          .catch(() => []);

        if (!shouldRequestAdvanced) {
          const [ov, gp, goalsList] = await Promise.all([
            client.getAnalyticsOverview(params, signal),
            goalPromise,
            allGoalsPromise,
          ]);
          if (signal.aborted) {
            return;
          }
          setOverview(ov);
          setAdvanced(null);
          setGoalProgress(gp);
          setAllGoals(goalsList);
          setAdvancedLocked(true);
          setLoading(false);
          return;
        }

        const [ov, advResult, gp, goalsList] = await Promise.all([
          client.getAnalyticsOverview(params, signal),
          client
            .getAnalyticsAdvanced({ ...params, today: todayIso }, signal)
            .catch((advErr) => {
              if (advErr instanceof ApiError && advErr.status === 403) {
                return null;
              }
              throw advErr;
            }),
          goalPromise,
          allGoalsPromise,
        ]);
        if (signal.aborted) {
          return;
        }
        setOverview(ov);
        setAdvanced(advResult);
        setGoalProgress(gp);
        setAllGoals(goalsList);
        setAdvancedLocked(advResult === null);
        setLoading(false);
      } catch (err) {
        if (signal.aborted) {
          return;
        }
        if (err instanceof ApiError && err.status === 401 && onUnauthorized) {
          onUnauthorized();
          setLoading(false);
          return;
        }
        setError(formatError(err));
        setLoading(false);
      }
    },
    [client, goalYear, onUnauthorized, selectedYear, shouldRequestAdvanced],
  );

  useEffect(() => {
    const controller = new AbortController();
    void loadAnalytics(controller.signal);
    return () => controller.abort();
  }, [loadAnalytics, refreshKey, reloadTick]);

  const handleSaveGoal = useCallback(
    async (targetYear: number, payload: UpsertReadingGoalRequest) => {
      setGoalSaving(true);
      setGoalError(null);
      try {
        const todayIso = getLocalTodayIsoDate();
        const saved = await client.upsertReadingGoal(targetYear, payload, todayIso);
        setGoalEditorOpen(false);
        if (targetYear === goalYear) {
          setGoalProgress(saved);
        } else {
          setSelectedYear(targetYear);
        }
        const refreshed = await client
          .listReadingGoals(todayIso)
          .then((res) =>
            res && Array.isArray(res.items) ? res.items.filter(isValidGoalProgress) : [],
          )
          .catch(() => null);
        if (refreshed !== null) {
          setAllGoals(refreshed);
        }
        onGoalChanged?.();
      } catch (err) {
        setGoalError(formatError(err));
      } finally {
        setGoalSaving(false);
      }
    },
    [client, goalYear, onGoalChanged],
  );

  const handleDeleteGoal = useCallback(
    async (targetYear: number) => {
      setGoalSaving(true);
      setGoalError(null);
      try {
        await client.deleteReadingGoal(targetYear);
        setGoalEditorOpen(false);
        const todayIso = getLocalTodayIsoDate();
        setGoalProgress((prev) =>
          prev && prev.year === targetYear
            ? {
                ...prev,
                has_goal: false,
                goal: null,
                books: null,
                pages: null,
                listening_minutes: null,
              }
            : prev,
        );
        setAllGoals((prev) => prev.filter((item) => item.year !== targetYear));
        const refreshed = await client
          .listReadingGoals(todayIso)
          .then((res) =>
            res && Array.isArray(res.items) ? res.items.filter(isValidGoalProgress) : [],
          )
          .catch(() => null);
        if (refreshed !== null) {
          setAllGoals(refreshed);
        }
        onGoalChanged?.();
      } catch (err) {
        setGoalError(formatError(err));
      } finally {
        setGoalSaving(false);
      }
    },
    [client, onGoalChanged],
  );

  const safeSupporterUrl = safeHttpUrl(cloudStatus?.supporter_url);
  const savedGoalYears = allGoals.filter((item) => item.has_goal).map((item) => item.year);
  const availableYears = Array.from(
    new Set([
      ...(overview?.available_years ?? advanced?.available_years ?? []),
      currentCalendarYear,
      ...savedGoalYears,
    ]),
  ).sort((a, b) => b - a);
  const isEmptyLibrary =
    !loading &&
    !error &&
    overview !== null &&
    overview.kpis.total_tracked_editions === 0 &&
    selectedYear === null;

  const ratingBars: VerticalBarDatum[] = overview
    ? overview.rating_distribution.map((bucket) => ({
        key: String(bucket.rating),
        label: `${formatStarValue(bucket.rating)}★`,
        value: bucket.count,
        displayValue: String(bucket.count),
        tooltip: `${formatStarValue(bucket.rating)} stars: ${bucket.count} ${bucket.count === 1 ? "book" : "books"}`,
      }))
    : [];

  const monthlyBars: VerticalBarDatum[] = advanced
    ? advanced.monthly_pace.map((pt) => {
        const value =
          paceMetric === "books"
            ? pt.completed_editions
            : paceMetric === "pages"
              ? pt.pages_read
              : pt.audio_minutes;
        const displayValue =
          paceMetric === "books"
            ? String(pt.completed_editions)
            : paceMetric === "pages"
              ? pt.pages_read.toLocaleString()
              : formatDuration(pt.audio_minutes);
        return {
          key: pt.month,
          label: formatMonthAxisLabel(pt.month, selectedYear === null),
          value,
          displayValue,
          tooltip: `${pt.month}: ${pt.completed_editions} completed, ${pt.pages_read.toLocaleString()} pages, ${formatDuration(pt.audio_minutes)} audio`,
        };
      })
    : [];

  const sessionSourcePoints =
    advanced === null
      ? []
      : sessionPaceGranularity === "weekly"
        ? (advanced.weekly_session_pace ?? [])
        : (advanced.monthly_session_pace ?? []);

  const sessionPaceBars: VerticalBarDatum[] = sessionSourcePoints.map((pt) => {
    const value = sessionPaceMetric === "pages" ? pt.pages_read : pt.duration_minutes;
    const displayValue =
      sessionPaceMetric === "pages"
        ? pt.pages_read.toLocaleString()
        : formatDuration(pt.duration_minutes);
    const label =
      sessionPaceGranularity === "weekly"
        ? formatWeekAxisLabel(pt.period_start, pt.period)
        : formatMonthAxisLabel(pt.period, selectedYear === null);
    const audioSuffix =
      pt.audio_minutes > 0 ? ` (${formatDuration(pt.audio_minutes)} audio)` : "";
    return {
      key: pt.period,
      label,
      value,
      displayValue,
      tooltip: `${pt.period}: ${pt.sessions_count} ${pt.sessions_count === 1 ? "session" : "sessions"}, ${pt.pages_read.toLocaleString()} pages, ${formatDuration(pt.duration_minutes)} logged${audioSuffix}`,
    };
  });

  const yearlyBars: VerticalBarDatum[] = advanced
    ? advanced.yearly_pace.map((pt) => ({
        key: String(pt.year),
        label: String(pt.year),
        value: pt.completed_editions,
        displayValue: String(pt.completed_editions),
        tooltip: `${pt.year}: ${pt.completed_editions} editions (${pt.completed_works} works), ${pt.pages_read.toLocaleString()} pages, ${formatDuration(pt.audio_minutes)} audio`,
      }))
    : [];

  const maxGenreCount = Math.max(...(overview?.top_genres.map((g) => g.work_count) ?? [0]), 1);
  const maxAuthorCount = Math.max(...(overview?.top_authors.map((a) => a.work_count) ?? [0]), 1);
  const maxFormatCount = Math.max(
    ...(advanced?.format_breakdown.map((f) => f.edition_count) ?? [0]),
    1,
  );
  const maxFormCount = Math.max(
    ...(advanced?.literary_form_breakdown.map((lf) => lf.work_count) ?? [0]),
    1,
  );
  const maxLangCount = Math.max(
    ...(advanced?.language_breakdown.map((l) => l.edition_count) ?? [0]),
    1,
  );

  const partialDateParts: string[] = [];
  if (advanced && advanced.undated_completed_count > 0) {
    partialDateParts.push(
      `${advanced.undated_completed_count} undated completed ${advanced.undated_completed_count === 1 ? "book" : "books"}`,
    );
  }
  if (advanced && advanced.year_only_completed_count > 0) {
    partialDateParts.push(
      `${advanced.year_only_completed_count} year-only ${advanced.year_only_completed_count === 1 ? "date" : "dates"}`,
    );
  }

  return (
    <div className="flex flex-col gap-gutter-lg">
      {/* Header & Year Selector */}
      <section className="flex flex-wrap items-end justify-between gap-gutter-md">
        <div>
          <h1 className="font-headline text-headline-lg text-light-on-surface dark:text-dark-on-surface">
            Reading Analytics
          </h1>
          <p className="font-body text-body-md text-light-on-surface-variant dark:text-dark-on-surface-variant">
            {selectedYear === null
              ? "All-time reading metrics across your tracked editions and distinct works."
              : `Reading activity dated in ${selectedYear} (multi-year trend stays visible below).`}
          </p>
        </div>

        <div className="flex items-center gap-gutter-sm">
          <div className="inline-flex items-center rounded-full bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant overflow-hidden">
            <label htmlFor="analytics-year-select" className="sr-only">
              Filter analytics by year
            </label>
            <select
              id="analytics-year-select"
              value={selectedYear === null ? "all" : String(selectedYear)}
              onChange={(event) => {
                const raw = event.target.value;
                setSelectedYear(raw === "all" ? null : Number(raw));
              }}
              className="bg-transparent border-none pl-gutter-md pr-8 py-gutter-xs font-label text-label-md text-light-on-surface dark:text-dark-on-surface focus:ring-0"
            >
              <option value="all">All Time</option>
              {availableYears.map((yr) => (
                <option key={yr} value={String(yr)}>
                  Year: {yr}
                </option>
              ))}
            </select>
          </div>

          <button
            type="button"
            onClick={() => setReloadTick((prev) => prev + 1)}
            disabled={loading}
            aria-label="Refresh analytics"
            className="inline-flex items-center justify-center w-9 h-9 rounded-full bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant text-light-on-surface-variant dark:text-dark-on-surface-variant hover:border-light-primary dark:hover:border-dark-primary hover:text-light-primary dark:hover:text-dark-primary disabled:opacity-50 transition-colors duration-state-change"
          >
            <span aria-hidden="true" className="material-symbols-outlined text-[18px]">
              refresh
            </span>
          </button>
        </div>
      </section>

      {/* Loading Skeleton */}
      {loading && (
        <section aria-label="Loading analytics" className="flex flex-col gap-gutter-md">
          <div className="grid grid-cols-2 lg:grid-cols-3 gap-gutter-md">
            {[0, 1, 2, 3, 4, 5].map((slot) => (
              <div
                key={slot}
                className="h-28 rounded-md bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant animate-pulse"
              />
            ))}
          </div>
          <div className="h-56 rounded-md bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant animate-pulse" />
        </section>
      )}

      {/* Error Banner */}
      {!loading && error && (
        <section
          role="alert"
          className="rounded-md bg-light-error-container dark:bg-dark-error-container border border-light-error dark:border-dark-error p-gutter-lg flex flex-col gap-gutter-sm"
        >
          <h2 className="font-headline text-title-lg text-light-on-error-container dark:text-dark-on-error-container">
            Could not load reading analytics
          </h2>
          <p className="font-body text-body-md text-light-on-error-container dark:text-dark-on-error-container">
            {error}
          </p>
          <div>
            <button
              type="button"
              onClick={() => setReloadTick((prev) => prev + 1)}
              className="inline-flex items-center gap-1.5 px-gutter-md py-gutter-xs rounded-full bg-light-error dark:bg-dark-error text-light-on-error dark:text-dark-on-error font-label text-label-md"
            >
              Retry
            </button>
          </div>
        </section>
      )}

      {/* Empty Library State */}
      {isEmptyLibrary && (
        <>
          <ReadingGoalSection
            year={goalYear}
            goalProgress={goalProgress}
            savedYears={savedGoalYears}
            onSelectYear={(yr) => setSelectedYear(yr)}
            onEditGoal={() => {
              setGoalError(null);
              setGoalEditorOpen(true);
            }}
          />
          <section className="rounded-md bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant p-gutter-xl text-center flex flex-col items-center gap-gutter-md">
          <span
            aria-hidden="true"
            className="material-symbols-outlined text-[36px] text-light-primary dark:text-dark-primary"
          >
            monitoring
          </span>
          <h2 className="font-headline text-headline-md text-light-on-surface dark:text-dark-on-surface">
            No reading analytics yet
          </h2>
          <p className="font-body text-body-md text-light-on-surface-variant dark:text-dark-on-surface-variant max-w-md">
            Track your first book to unlock completion KPIs, half-star rating distributions,
            reading pace charts, and top authors or genres.
          </p>
          <button
            type="button"
            onClick={onOpenAddBook}
            className="inline-flex items-center gap-1.5 px-gutter-lg py-gutter-sm rounded-full bg-light-primary dark:bg-dark-primary text-light-on-primary dark:text-dark-on-primary hover:bg-light-primary-container dark:hover:bg-dark-primary-container dark:hover:text-dark-on-primary-container font-label text-label-lg transition-colors duration-state-change"
          >
            <span aria-hidden="true" className="material-symbols-outlined text-[18px]">
              add
            </span>
            <span>Add a book</span>
          </button>
        </section>
        </>
      )}

      {/* Core Overview Section */}
      {!loading && !error && overview && !isEmptyLibrary && (
        <>
          <ReadingGoalSection
            year={goalYear}
            goalProgress={goalProgress}
            savedYears={savedGoalYears}
            onSelectYear={(yr) => setSelectedYear(yr)}
            onEditGoal={() => {
              setGoalError(null);
              setGoalEditorOpen(true);
            }}
          />

          <section aria-label="Library overview metrics" className="grid grid-cols-2 lg:grid-cols-3 gap-gutter-md">
            <KpiCard
              label="Completed"
              value={String(overview.kpis.completed_works)}
              subtitle={`${overview.kpis.completed_works === 1 ? "work" : "works"} · ${overview.kpis.completed_editions} ${overview.kpis.completed_editions === 1 ? "edition" : "editions"}`}
              icon="check_circle"
            />
            <KpiCard
              label="Tracked Library"
              value={String(overview.kpis.distinct_works)}
              subtitle={`${overview.kpis.distinct_works === 1 ? "distinct work" : "distinct works"} · ${overview.kpis.total_tracked_editions} ${overview.kpis.total_tracked_editions === 1 ? "edition" : "editions"}`}
              icon="shelves"
            />
            <KpiCard
              label="Total Reads"
              value={String(overview.kpis.total_reads_including_rereads)}
              subtitle={`+${overview.kpis.total_rereads} ${overview.kpis.total_rereads === 1 ? "reread" : "rereads"} logged`}
              icon="repeat"
            />
            <KpiCard
              label="Average Rating"
              value={
                overview.kpis.average_rating !== null
                  ? `${formatAverageStars(overview.kpis.average_rating)} ★`
                  : "—"
              }
              subtitle={`${overview.kpis.rated_count} rated · ${overview.unrated_count} unrated`}
              icon="star"
            />
            <KpiCard
              label="Pages Read"
              value={overview.kpis.total_pages_read.toLocaleString()}
              subtitle="Logged sessions & completed books"
              icon="menu_book"
            />
            <KpiCard
              label="Audio Listened"
              value={
                overview.kpis.total_audio_minutes > 0
                  ? formatDuration(overview.kpis.total_audio_minutes)
                  : "0m"
              }
              subtitle="Audiobook sessions & completed"
              icon="headphones"
            />
          </section>

          {/* Status Breakdown + Rating Distribution */}
          <section className="grid grid-cols-1 lg:grid-cols-2 gap-gutter-lg">
            <div className="rounded-md bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant p-gutter-lg flex flex-col gap-gutter-md">
              <div>
                <h2 className="font-headline text-title-lg text-light-on-surface dark:text-dark-on-surface">
                  Shelf Status Breakdown
                </h2>
                <p className="font-body text-body-md text-light-on-surface-variant dark:text-dark-on-surface-variant">
                  Distribution across tracked editions.
                </p>
              </div>
              <SegmentedStatusBar items={overview.status_breakdown} />
            </div>

            <div className="rounded-md bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant p-gutter-lg flex flex-col gap-gutter-md">
              <div className="flex items-baseline justify-between gap-gutter-sm">
                <div>
                  <h2 className="font-headline text-title-lg text-light-on-surface dark:text-dark-on-surface">
                    Rating Distribution
                  </h2>
                  <p className="font-body text-body-md text-light-on-surface-variant dark:text-dark-on-surface-variant">
                    Half-star ratings from 0★ to 5★ ({overview.unrated_count} unrated).
                  </p>
                </div>
              </div>
              <VerticalBarChart
                ariaLabel="Half-star rating distribution"
                data={ratingBars}
                tone="accent"
              />
            </div>
          </section>

          {/* Top Genres & Top Authors (Work-level) */}
          <section className="grid grid-cols-1 lg:grid-cols-2 gap-gutter-lg">
            <div className="rounded-md bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant p-gutter-lg flex flex-col gap-gutter-md">
              <div>
                <h2 className="font-headline text-title-lg text-light-on-surface dark:text-dark-on-surface">
                  Top Genres
                </h2>
                <p className="font-body text-body-md text-light-on-surface-variant dark:text-dark-on-surface-variant">
                  Counted by distinct work so multiple editions never double-count.
                </p>
              </div>
              <HorizontalRankList
                emptyMessage="No genre tags tracked for this period."
                rows={overview.top_genres.map((item) => ({
                  key: item.name,
                  label: item.name,
                  value: item.work_count,
                  maxValue: maxGenreCount,
                  primaryStat: `${item.work_count} ${item.work_count === 1 ? "work" : "works"}`,
                  secondaryStat:
                    item.average_rating !== null
                      ? `${formatAverageStars(item.average_rating)} ★`
                      : undefined,
                }))}
              />
            </div>

            <div className="rounded-md bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant p-gutter-lg flex flex-col gap-gutter-md">
              <div>
                <h2 className="font-headline text-title-lg text-light-on-surface dark:text-dark-on-surface">
                  Top Authors
                </h2>
                <p className="font-body text-body-md text-light-on-surface-variant dark:text-dark-on-surface-variant">
                  Most-tracked authors by distinct work.
                </p>
              </div>
              <HorizontalRankList
                tone="secondary"
                emptyMessage="No author credits tracked for this period."
                rows={overview.top_authors.map((item) => ({
                  key: item.name,
                  label: item.name,
                  value: item.work_count,
                  maxValue: maxAuthorCount,
                  primaryStat: `${item.work_count} ${item.work_count === 1 ? "work" : "works"}`,
                  secondaryStat:
                    item.average_rating !== null
                      ? `${formatAverageStars(item.average_rating)} ★`
                      : undefined,
                }))}
              />
            </div>
          </section>

          {/* Advanced Reading Insights */}
          {advanced && (
            <section
              aria-label="Advanced reading insights"
              className="flex flex-col gap-gutter-lg pt-gutter-md border-t border-light-outline-variant dark:border-dark-outline-variant"
            >
              <div className="flex flex-wrap items-center justify-between gap-gutter-sm">
                <div>
                  <h2 className="font-headline text-headline-md text-light-on-surface dark:text-dark-on-surface">
                    Advanced Reading Insights
                  </h2>
                  <p className="font-body text-body-md text-light-on-surface-variant dark:text-dark-on-surface-variant">
                    Session streaks, weekly & monthly pace, active progress, formats, languages,
                    rereads, and highest-rated genres.
                  </p>
                </div>
              </div>

              {/* Reading Activity, Streaks & Active Books Progress */}
              {advanced.session_activity && (
                <div
                  aria-label="Reading activity and streaks"
                  className="flex flex-col gap-gutter-md"
                >
                  {/* Streak & Session Summary Strip */}
                  <div className="grid grid-cols-2 lg:grid-cols-4 gap-gutter-md">
                    <div className="rounded-md bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant p-gutter-md flex flex-col gap-gutter-xs">
                      <div className="flex items-center justify-between gap-gutter-xs">
                        <span className="font-label text-label-md text-light-on-surface-variant dark:text-dark-on-surface-variant">
                          Current Streak
                        </span>
                        <span
                          aria-hidden="true"
                          className="material-symbols-outlined text-[18px] text-accent"
                        >
                          local_fire_department
                        </span>
                      </div>
                      <span className="font-headline text-headline-lg text-light-on-surface dark:text-dark-on-surface tabular-nums">
                        {formatDayCount(advanced.session_activity.current_streak_days)}
                      </span>
                      {advanced.session_activity.current_streak_days > 0 &&
                      !advanced.session_activity.read_today ? (
                        <span className="inline-flex w-fit items-center px-2 py-0.5 rounded-full bg-light-secondary-container/40 dark:bg-dark-secondary-container/40 font-label text-label-sm text-light-secondary dark:text-dark-secondary">
                          Read today to keep it going
                        </span>
                      ) : advanced.session_activity.read_today ? (
                        <span className="inline-flex w-fit items-center px-2 py-0.5 rounded-full bg-light-surface-variant dark:bg-dark-surface-variant font-label text-label-sm text-light-primary dark:text-dark-primary">
                          Logged today
                        </span>
                      ) : (
                        <span className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                          Log a session to start
                        </span>
                      )}
                    </div>

                    <KpiCard
                      label="Longest Streak"
                      value={formatDayCount(advanced.session_activity.longest_streak_days)}
                      subtitle={
                        selectedYear !== null ? `Best run in ${selectedYear}` : "Best all-time run"
                      }
                      icon="emoji_events"
                    />

                    <KpiCard
                      label="Active Reading Days"
                      value={String(advanced.session_activity.active_reading_days)}
                      subtitle={`${advanced.session_activity.total_sessions} ${advanced.session_activity.total_sessions === 1 ? "session" : "sessions"} logged`}
                      icon="calendar_month"
                    />

                    <KpiCard
                      label="Daily Session Pace"
                      value={
                        advanced.session_activity.average_pages_per_active_day !== null
                          ? `${advanced.session_activity.average_pages_per_active_day} pp/day`
                          : advanced.session_activity.total_minutes_logged > 0
                            ? formatDuration(advanced.session_activity.total_minutes_logged)
                            : "—"
                      }
                      subtitle={
                        advanced.session_activity.total_minutes_logged > 0
                          ? `${advanced.session_activity.total_pages_logged.toLocaleString()} pp · ${formatDuration(advanced.session_activity.total_minutes_logged)}`
                          : `${advanced.session_activity.total_pages_logged.toLocaleString()} pages from sessions`
                      }
                      icon="speed"
                    />
                  </div>

                  {/* Session Pace Chart + Active Books Progress */}
                  <div className="grid grid-cols-1 lg:grid-cols-12 gap-gutter-lg">
                    <div className="lg:col-span-7 rounded-md bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant p-gutter-lg flex flex-col gap-gutter-md">
                      <div className="flex flex-wrap items-start justify-between gap-gutter-sm">
                        <div>
                          <h3 className="font-headline text-title-lg text-light-on-surface dark:text-dark-on-surface">
                            Session Activity & Pace
                          </h3>
                          <p className="font-body text-body-md text-light-on-surface-variant dark:text-dark-on-surface-variant">
                            {sessionPaceGranularity === "weekly"
                              ? selectedYear === null
                                ? "Rolling 12-week reading pace from logged sessions."
                                : `Active weeks in ${selectedYear} from logged sessions.`
                              : selectedYear === null
                                ? "Monthly pages & reading time across logged sessions."
                                : `Monthly session pace across ${selectedYear}.`}
                          </p>
                        </div>

                        <div className="flex flex-wrap items-center gap-1.5">
                          <div
                            role="group"
                            aria-label="Session pace granularity"
                            className="inline-flex rounded-full bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant p-0.5"
                          >
                            {(
                              [
                                { id: "weekly", label: "Weekly" },
                                { id: "monthly", label: "Monthly" },
                              ] as const
                            ).map((option) => (
                              <button
                                key={option.id}
                                type="button"
                                aria-pressed={sessionPaceGranularity === option.id}
                                onClick={() => setSessionPaceGranularity(option.id)}
                                className={`px-gutter-sm py-1 rounded-full font-label text-label-sm transition-colors duration-state-change ${
                                  sessionPaceGranularity === option.id
                                    ? "bg-light-primary dark:bg-dark-primary text-light-on-primary dark:text-dark-on-primary"
                                    : "text-light-on-surface-variant dark:text-dark-on-surface-variant hover:text-light-on-surface dark:hover:text-dark-on-surface"
                                }`}
                              >
                                {option.label}
                              </button>
                            ))}
                          </div>

                          <div
                            role="group"
                            aria-label="Session pace metric"
                            className="inline-flex rounded-full bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant p-0.5"
                          >
                            {(
                              [
                                { id: "pages", label: "Pages" },
                                { id: "minutes", label: "Time" },
                              ] as const
                            ).map((option) => (
                              <button
                                key={option.id}
                                type="button"
                                aria-pressed={sessionPaceMetric === option.id}
                                onClick={() => setSessionPaceMetric(option.id)}
                                className={`px-gutter-sm py-1 rounded-full font-label text-label-sm transition-colors duration-state-change ${
                                  sessionPaceMetric === option.id
                                    ? "bg-light-surface-variant dark:bg-dark-surface-variant text-light-primary dark:text-dark-primary"
                                    : "text-light-on-surface-variant dark:text-dark-on-surface-variant hover:text-light-on-surface dark:hover:text-dark-on-surface"
                                }`}
                              >
                                {option.label}
                              </button>
                            ))}
                          </div>
                        </div>
                      </div>

                      {sessionPaceBars.length > 0 ? (
                        <VerticalBarChart
                          ariaLabel={`Session ${sessionPaceGranularity} pace by ${sessionPaceMetric}`}
                          data={sessionPaceBars}
                          tone={sessionPaceMetric === "pages" ? "primary" : "secondary"}
                        />
                      ) : (
                        <div className="rounded-md bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant/60 dark:border-dark-outline-variant/60 p-gutter-lg text-center flex flex-col items-center gap-gutter-sm">
                          <p className="font-body text-body-md text-light-on-surface-variant dark:text-dark-on-surface-variant">
                            {selectedYear !== null
                              ? `No reading sessions logged in ${selectedYear} yet.`
                              : "Log your first reading session to unlock weekly pace and reading streaks."}
                          </p>
                          {onOpenLogSession && (
                            <button
                              type="button"
                              onClick={onOpenLogSession}
                              className="inline-flex items-center gap-1 px-gutter-md py-1.5 rounded-full bg-light-surface-variant dark:bg-dark-surface-variant text-light-primary dark:text-dark-primary hover:bg-light-primary hover:text-light-on-primary dark:hover:bg-dark-primary dark:hover:text-dark-on-primary font-label text-label-md transition-colors duration-state-change"
                            >
                              <span
                                aria-hidden="true"
                                className="material-symbols-outlined text-[16px]"
                              >
                                edit_calendar
                              </span>
                              <span>Log Session</span>
                            </button>
                          )}
                        </div>
                      )}
                    </div>

                    {/* Currently Reading Progress Card */}
                    <div className="lg:col-span-5 rounded-md bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant p-gutter-lg flex flex-col gap-gutter-md">
                      <div className="flex items-center justify-between gap-gutter-sm">
                        <div>
                          <h3 className="font-headline text-title-lg text-light-on-surface dark:text-dark-on-surface">
                            Currently Reading
                          </h3>
                          <p className="font-body text-body-md text-light-on-surface-variant dark:text-dark-on-surface-variant">
                            Live progress across active books.
                          </p>
                        </div>
                        <span className="px-2 py-0.5 rounded-full bg-light-surface-container-high dark:bg-dark-surface-container-high font-mono text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums">
                          {(advanced.active_books ?? []).length}
                        </span>
                      </div>

                      {(advanced.active_books ?? []).length === 0 ? (
                        <p className="font-body text-body-md text-light-on-surface-variant dark:text-dark-on-surface-variant py-gutter-md">
                          No books currently in progress.
                        </p>
                      ) : (
                        <ul className="flex flex-col gap-gutter-sm max-h-72 overflow-y-auto pr-0.5">
                          {(advanced.active_books ?? []).map((item) => {
                            const summary = item.progress
                              ? formatProgressSummary(
                                  {
                                    format: item.format,
                                    page_count: item.page_count,
                                    duration_minutes: item.duration_minutes,
                                  },
                                  item.progress,
                                )
                              : null;

                            return (
                              <li
                                key={item.record_id}
                                className="rounded-md bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant/60 dark:border-dark-outline-variant/60 px-3 py-2.5 flex flex-col gap-1.5"
                              >
                                <div className="flex items-start justify-between gap-2">
                                  <div className="min-w-0">
                                    <p className="font-label text-label-md font-medium text-light-on-surface dark:text-dark-on-surface truncate">
                                      {item.title}
                                    </p>
                                    {item.authors.length > 0 && (
                                      <p className="font-body text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant truncate">
                                        {formatAuthors(item.authors)}
                                      </p>
                                    )}
                                  </div>
                                  {item.format && (
                                    <span className="shrink-0 px-2 py-0.5 rounded-full bg-light-surface-container-high dark:bg-dark-surface-container-high font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                                      {formatFormatLabel(item.format)}
                                    </span>
                                  )}
                                </div>

                                {item.progress ? (
                                  <>
                                    <div className="flex flex-wrap items-center justify-between gap-2 font-mono text-label-sm tabular-nums">
                                      <span className="text-light-primary dark:text-dark-primary font-medium">
                                        {summary}
                                      </span>
                                      {item.progress.last_session_date && (
                                        <span className="font-label text-light-on-surface-variant dark:text-dark-on-surface-variant">
                                          {formatSessionDate(item.progress.last_session_date)}
                                        </span>
                                      )}
                                    </div>
                                    {item.progress.progress_percent !== null && (
                                      <div
                                        role="progressbar"
                                        aria-label={`Progress for ${item.title}`}
                                        aria-valuenow={Math.round(item.progress.progress_percent)}
                                        aria-valuemin={0}
                                        aria-valuemax={100}
                                        className="h-1.5 w-full rounded-full bg-light-surface-container-high dark:bg-dark-surface-container-high overflow-hidden"
                                      >
                                        <div
                                          className="h-full rounded-full bg-light-primary dark:bg-dark-primary transition-all"
                                          style={{
                                            width: `${Math.min(100, Math.max(0, item.progress.progress_percent))}%`,
                                          }}
                                        />
                                      </div>
                                    )}
                                    {item.progress.latest_chapter && (
                                      <span className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant truncate">
                                        {item.progress.latest_chapter}
                                      </span>
                                    )}
                                  </>
                                ) : (
                                  <span className="font-body text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                                    No sessions logged yet
                                  </span>
                                )}
                              </li>
                            );
                          })}
                        </ul>
                      )}
                    </div>
                  </div>
                </div>
              )}

              {/* Monthly & Yearly Pace */}
              <div className="grid grid-cols-1 lg:grid-cols-2 gap-gutter-lg">
                <div className="rounded-md bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant p-gutter-lg flex flex-col gap-gutter-md">
                  <div className="flex flex-wrap items-center justify-between gap-gutter-sm">
                    <div>
                      <h3 className="font-headline text-title-lg text-light-on-surface dark:text-dark-on-surface">
                        Monthly Reading Pace
                      </h3>
                      <p className="font-body text-body-md text-light-on-surface-variant dark:text-dark-on-surface-variant">
                        {selectedYear === null
                          ? "Chronological monthly completions across all dated books."
                          : `Jan–Dec completions in ${selectedYear}.`}
                      </p>
                    </div>
                    <div
                      role="group"
                      aria-label="Monthly pace metric"
                      className="inline-flex rounded-full bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant p-0.5"
                    >
                      {(
                        [
                          { id: "books", label: "Books" },
                          { id: "pages", label: "Pages" },
                          { id: "audio", label: "Audio" },
                        ] as const
                      ).map((opt) => (
                        <button
                          key={opt.id}
                          type="button"
                          aria-pressed={paceMetric === opt.id}
                          onClick={() => setPaceMetric(opt.id)}
                          className={`px-gutter-sm py-1 rounded-full font-label text-label-sm transition-colors duration-state-change ${
                            paceMetric === opt.id
                              ? "bg-light-primary dark:bg-dark-primary text-light-on-primary dark:text-dark-on-primary"
                              : "text-light-on-surface-variant dark:text-dark-on-surface-variant hover:text-light-on-surface dark:hover:text-dark-on-surface"
                          }`}
                        >
                          {opt.label}
                        </button>
                      ))}
                    </div>
                  </div>

                  <VerticalBarChart
                    ariaLabel="Monthly reading pace"
                    data={monthlyBars}
                    tone="primary"
                    emptyMessage="Add a YYYY-MM or YYYY-MM-DD read date to completed books to plot monthly pace."
                  />

                  {partialDateParts.length > 0 && (
                    <p
                      role="note"
                      className="rounded-md bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant px-gutter-md py-gutter-xs font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant"
                    >
                      Not plotted by month: {partialDateParts.join(" and ")} (included in KPI
                      totals).
                    </p>
                  )}
                </div>

                <div className="rounded-md bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant p-gutter-lg flex flex-col gap-gutter-md">
                  <div>
                    <h3 className="font-headline text-title-lg text-light-on-surface dark:text-dark-on-surface">
                      Yearly Reading Pace
                    </h3>
                    <p className="font-body text-body-md text-light-on-surface-variant dark:text-dark-on-surface-variant">
                      Multi-year trajectory of completed editions (includes year-only dates).
                    </p>
                  </div>
                  <VerticalBarChart
                    ariaLabel="Yearly reading pace"
                    data={yearlyBars}
                    tone="secondary"
                    emptyMessage="No dated completed books yet."
                  />
                </div>
              </div>

              {/* Format, Literary Form & Language */}
              <div className="grid grid-cols-1 md:grid-cols-3 gap-gutter-lg">
                <div className="rounded-md bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant p-gutter-lg flex flex-col gap-gutter-md">
                  <h3 className="font-headline text-title-lg text-light-on-surface dark:text-dark-on-surface">
                    Formats
                  </h3>
                  <HorizontalRankList
                    emptyMessage="No editions tracked."
                    rows={advanced.format_breakdown.map((item) => ({
                      key: item.format,
                      label: formatFormatLabel(item.format),
                      value: item.edition_count,
                      maxValue: maxFormatCount,
                      primaryStat: String(item.edition_count),
                      secondaryStat:
                        item.audio_minutes > 0
                          ? formatDuration(item.audio_minutes)
                          : item.pages_read > 0
                            ? `${item.pages_read.toLocaleString()} pp.`
                            : undefined,
                    }))}
                  />
                </div>

                <div className="rounded-md bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant p-gutter-lg flex flex-col gap-gutter-md">
                  <h3 className="font-headline text-title-lg text-light-on-surface dark:text-dark-on-surface">
                    Literary Forms
                  </h3>
                  <HorizontalRankList
                    tone="secondary"
                    emptyMessage="No works tracked."
                    rows={advanced.literary_form_breakdown.map((item) => ({
                      key: item.literary_form,
                      label: formatLiteraryFormLabel(item.literary_form),
                      value: item.work_count,
                      maxValue: maxFormCount,
                      primaryStat: `${item.work_count} ${item.work_count === 1 ? "work" : "works"}`,
                      secondaryStat:
                        item.average_rating !== null
                          ? `${formatAverageStars(item.average_rating)} ★`
                          : undefined,
                    }))}
                  />
                </div>

                <div className="rounded-md bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant p-gutter-lg flex flex-col gap-gutter-md">
                  <h3 className="font-headline text-title-lg text-light-on-surface dark:text-dark-on-surface">
                    Languages
                  </h3>
                  <HorizontalRankList
                    tone="accent"
                    emptyMessage="No edition languages recorded."
                    rows={advanced.language_breakdown.map((item) => ({
                      key: item.language,
                      label: formatLanguageLabel(item.language),
                      value: item.edition_count,
                      maxValue: maxLangCount,
                      primaryStat: String(item.edition_count),
                      secondaryStat: `${item.completed_count} done`,
                    }))}
                  />
                </div>
              </div>

              {/* Reread Highlights & Highest-Rated Genres */}
              <div className="grid grid-cols-1 lg:grid-cols-2 gap-gutter-lg">
                <div className="rounded-md bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant p-gutter-lg flex flex-col gap-gutter-md">
                  <div>
                    <h3 className="font-headline text-title-lg text-light-on-surface dark:text-dark-on-surface">
                      Most Reread Works
                    </h3>
                    <p className="font-body text-body-md text-light-on-surface-variant dark:text-dark-on-surface-variant">
                      Favorites you have returned to across editions.
                    </p>
                  </div>
                  {advanced.reread_highlights.length === 0 ? (
                    <p className="font-body text-body-md text-light-on-surface-variant dark:text-dark-on-surface-variant py-gutter-sm">
                      No rereads logged yet.
                    </p>
                  ) : (
                    <ul className="divide-y divide-light-outline-variant dark:divide-dark-outline-variant">
                      {advanced.reread_highlights.map((item, idx) => (
                        <li
                          key={`${item.work_id ?? item.title}-${idx}`}
                          className="py-gutter-sm first:pt-0 last:pb-0 flex items-center justify-between gap-gutter-md"
                        >
                          <div className="min-w-0">
                            <p className="font-headline text-title-md text-light-on-surface dark:text-dark-on-surface truncate">
                              {item.title}
                            </p>
                            <p className="font-body text-label-md text-light-on-surface-variant dark:text-dark-on-surface-variant truncate">
                              {formatAuthors(item.authors)}
                            </p>
                          </div>
                          <div className="flex items-center gap-gutter-sm shrink-0">
                            {item.best_rating !== null && (
                              <span className="font-mono text-mono-sm text-accent tabular-nums">
                                {formatStarValue(item.best_rating)} ★
                              </span>
                            )}
                            <span className="px-gutter-sm py-0.5 rounded-full bg-light-surface-variant dark:bg-dark-surface-variant text-light-primary dark:text-dark-primary font-mono text-mono-sm tabular-nums">
                              {item.total_rereads}×
                            </span>
                          </div>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>

                <div className="rounded-md bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant p-gutter-lg flex flex-col gap-gutter-md">
                  <div>
                    <h3 className="font-headline text-title-lg text-light-on-surface dark:text-dark-on-surface">
                      Highest-Rated Genres
                    </h3>
                    <p className="font-body text-body-md text-light-on-surface-variant dark:text-dark-on-surface-variant">
                      Mean distinct-work rating (0–5★ scale).
                    </p>
                  </div>
                  <HorizontalRankList
                    tone="accent"
                    emptyMessage="Rate books to see your highest-rated genres."
                    rows={advanced.genre_rating_insights.map((item) => ({
                      key: item.genre,
                      label: item.genre,
                      value: item.average_rating,
                      maxValue: 10,
                      primaryStat: `${formatAverageStars(item.average_rating)} ★`,
                      secondaryStat: `${item.rated_work_count}/${item.work_count} rated`,
                    }))}
                  />
                </div>
              </div>
            </section>
          )}

          {/* Optional Voluntary Supporter Perk Callout (Cloud Free Tier Only) */}
          {!advanced && advancedLocked && (
            <section
              aria-label="Supporter reading insights"
              className="rounded-md bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant p-gutter-lg flex flex-col gap-gutter-sm"
            >
              <div className="flex flex-wrap items-center justify-between gap-gutter-sm">
                <div className="flex items-center gap-gutter-xs">
                  <span
                    aria-hidden="true"
                    className="material-symbols-outlined text-[20px] text-light-primary dark:text-dark-primary"
                  >
                    auto_awesome
                  </span>
                  <h2 className="font-headline text-title-lg text-light-on-surface dark:text-dark-on-surface">
                    Advanced Reading Insights
                  </h2>
                </div>
                <span className="px-gutter-sm py-0.5 rounded-full bg-light-surface-variant dark:bg-dark-surface-variant text-light-primary dark:text-dark-primary font-label text-label-sm">
                  Voluntary Supporter Perk
                </span>
              </div>
              <p className="font-body text-body-md text-light-on-surface-variant dark:text-dark-on-surface-variant">
                Full library tracking, reading sessions, progress bars, works, and Core Analytics
                above are always free. Supporting Leafline on the hosted cloud unlocks streaks,
                weekly &amp; monthly session pace charts, format &amp; language breakdowns, and
                unlimited cloud storage—or you can self-host Leafline for free with zero limits.
              </p>
              {safeSupporterUrl && (
                <div className="pt-gutter-xs">
                  <a
                    href={safeSupporterUrl}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-center gap-1.5 px-gutter-md py-gutter-xs rounded-full bg-light-primary dark:bg-dark-primary text-light-on-primary dark:text-dark-on-primary hover:bg-light-primary-container dark:hover:bg-dark-primary-container dark:hover:text-dark-on-primary-container font-label text-label-md transition-colors duration-state-change"
                  >
                    <span>Support Leafline</span>
                    <span aria-hidden="true" className="material-symbols-outlined text-[16px]">
                      open_in_new
                    </span>
                  </a>
                </div>
              )}
            </section>
          )}
        </>
      )}

      <GoalEditorModal
        open={goalEditorOpen}
        year={goalYear}
        initialGoal={goalProgress?.goal ?? null}
        saving={goalSaving}
        error={goalError}
        onSave={handleSaveGoal}
        onDelete={handleDeleteGoal}
        onClose={() => {
          if (!goalSaving) {
            setGoalEditorOpen(false);
            setGoalError(null);
          }
        }}
      />
    </div>
  );
}
