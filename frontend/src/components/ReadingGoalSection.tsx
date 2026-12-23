import type {
  AnnualGoalProgressResponse,
  GoalMetricProgressResponse,
  GoalPaceStatus,
} from "../types/api";
import { formatDuration } from "../utils/formatters";

export interface ReadingGoalSectionProps {
  year: number;
  goalProgress: AnnualGoalProgressResponse | null;
  savedYears: number[];
  onSelectYear: (year: number) => void;
  onEditGoal: () => void;
}

const PACE_LABELS: Record<GoalPaceStatus, string> = {
  completed: "Goal reached",
  ahead: "Ahead of pace",
  on_track: "On track",
  behind: "Behind pace",
  missed: "Year ended",
  not_started: "Upcoming",
};

const PACE_STYLES: Record<GoalPaceStatus, string> = {
  completed:
    "bg-light-primary-container dark:bg-dark-primary-container text-light-on-primary-container dark:text-dark-on-primary-container border border-light-primary/25 dark:border-dark-primary/35",
  ahead:
    "bg-light-surface-variant dark:bg-dark-surface-variant text-light-primary dark:text-dark-primary",
  on_track:
    "bg-light-surface-variant/70 dark:bg-dark-surface-variant/70 text-light-primary dark:text-dark-primary",
  behind:
    "bg-light-secondary-container/40 dark:bg-dark-secondary-container/40 text-light-secondary dark:text-dark-secondary",
  missed:
    "bg-light-surface-container-high dark:bg-dark-surface-container-high text-light-on-surface-variant dark:text-dark-on-surface-variant",
  not_started:
    "bg-light-surface-container-high dark:bg-dark-surface-container-high text-light-on-surface-variant dark:text-dark-on-surface-variant",
};

function formatMetricValue(metric: GoalMetricProgressResponse, value: number): string {
  if (metric.metric === "listening_minutes") {
    return formatDuration(Math.round(value));
  }
  return Math.round(value).toLocaleString();
}

function formatMetricMeta(metric: GoalMetricProgressResponse): {
  title: string;
  icon: string;
  unitSuffix: string;
} {
  if (metric.metric === "books") {
    return {
      title: "Books",
      icon: "menu_book",
      unitSuffix: metric.target === 1 ? "book" : "books",
    };
  }
  if (metric.metric === "pages") {
    return {
      title: "Pages",
      icon: "auto_stories",
      unitSuffix: "pp.",
    };
  }
  return {
    title: "Listening",
    icon: "headphones",
    unitSuffix: "",
  };
}

function buildPaceDetail(metric: GoalMetricProgressResponse, year: number): string {
  if (metric.pace_status === "completed") {
    if (metric.actual > metric.target) {
      const extra = formatMetricValue(metric, metric.actual - metric.target);
      const suffix =
        metric.metric === "books" ? " over" : metric.metric === "pages" ? " pp. over" : " over";
      return `Goal reached! +${extra}${suffix}`;
    }
    return "Goal reached!";
  }

  if (metric.pace_status === "missed") {
    const remainingText = formatMetricValue(metric, metric.remaining);
    return `Ended at ${metric.percent_complete}% (${remainingText} short)`;
  }

  if (metric.pace_status === "not_started") {
    return `Starts in ${year}`;
  }

  const remainingText = formatMetricValue(metric, metric.remaining);
  const deltaPart =
    metric.pace_delta !== null && Math.abs(metric.pace_delta) >= 0.5
      ? metric.metric === "listening_minutes"
        ? `${metric.pace_delta > 0 ? "+" : "−"}${formatDuration(Math.round(Math.abs(metric.pace_delta)))} vs pace`
        : `${metric.pace_delta > 0 ? "+" : "−"}${Math.abs(metric.pace_delta).toFixed(1)} vs pace`
      : null;

  let weeklyPart = "";
  if (metric.needed_per_week !== null && metric.needed_per_week > 0) {
    if (metric.metric === "listening_minutes") {
      weeklyPart = `${formatDuration(Math.ceil(metric.needed_per_week))}/wk to finish`;
    } else if (metric.metric === "pages") {
      weeklyPart = `${Math.ceil(metric.needed_per_week).toLocaleString()} pp./wk to finish`;
    } else {
      weeklyPart = `${metric.needed_per_week.toFixed(1)}/wk to finish`;
    }
  }

  const parts = [deltaPart, `${remainingText} left`, weeklyPart].filter(Boolean);
  return parts.join(" · ");
}

export function ReadingGoalSection({
  year,
  goalProgress,
  savedYears,
  onSelectYear,
  onEditGoal,
}: ReadingGoalSectionProps) {
  const activeMetrics: GoalMetricProgressResponse[] = [];
  if (goalProgress?.books) {
    activeMetrics.push(goalProgress.books);
  }
  if (goalProgress?.pages) {
    activeMetrics.push(goalProgress.pages);
  }
  if (goalProgress?.listening_minutes) {
    activeMetrics.push(goalProgress.listening_minutes);
  }

  const otherYears = savedYears.filter((y) => y !== year);

  if (!goalProgress?.has_goal || activeMetrics.length === 0) {
    return (
      <section
        aria-label={`${year} reading goals`}
        className="rounded-md bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-dashed border-light-outline-variant dark:border-dark-outline-variant p-gutter-md flex flex-wrap items-center justify-between gap-gutter-md"
      >
        <div className="flex items-center gap-gutter-sm min-w-0">
          <span
            aria-hidden="true"
            className="material-symbols-outlined text-[24px] text-light-primary dark:text-dark-primary shrink-0"
          >
            flag
          </span>
          <div className="min-w-0">
            <h2 className="font-headline text-title-md text-light-on-surface dark:text-dark-on-surface">
              Set your {year} reading goals
            </h2>
            <p className="font-body text-body-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
              Track yearly targets for books, pages, or listening hours alongside your reading
              analytics.
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-gutter-xs shrink-0">
          {otherYears.slice(0, 3).map((savedYear) => (
            <button
              key={savedYear}
              type="button"
              onClick={() => onSelectYear(savedYear)}
              className="px-gutter-sm py-1 rounded-full bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant hover:border-light-primary dark:hover:border-dark-primary hover:text-light-primary dark:hover:text-dark-primary transition-colors"
            >
              {savedYear}
            </button>
          ))}
          <button
            type="button"
            onClick={onEditGoal}
            className="inline-flex items-center gap-1.5 px-gutter-md py-1.5 rounded-full bg-light-primary dark:bg-dark-primary text-light-on-primary dark:text-dark-on-primary hover:bg-light-primary-container dark:hover:bg-dark-primary-container dark:hover:text-dark-on-primary-container font-label text-label-md transition-colors duration-state-change"
          >
            <span aria-hidden="true" className="material-symbols-outlined text-[16px]">
              add
            </span>
            <span>Set goal</span>
          </button>
        </div>
      </section>
    );
  }

  const gridColsClass =
    activeMetrics.length === 1
      ? "grid-cols-1"
      : activeMetrics.length === 2
        ? "grid-cols-1 md:grid-cols-2"
        : "grid-cols-1 md:grid-cols-3";

  return (
    <section
      aria-label={`${year} reading goals`}
      className="rounded-md bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant p-gutter-lg flex flex-col gap-gutter-md"
    >
      <div className="flex flex-wrap items-center justify-between gap-gutter-sm">
        <div className="flex items-center gap-gutter-xs">
          <span
            aria-hidden="true"
            className="material-symbols-outlined text-[20px] text-light-primary dark:text-dark-primary"
          >
            flag
          </span>
          <h2 className="font-headline text-title-lg text-light-on-surface dark:text-dark-on-surface">
            {year} Reading Goals
          </h2>
          {goalProgress.days_remaining > 0 && goalProgress.days_elapsed > 0 && (
            <span className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
              · {goalProgress.days_remaining} {goalProgress.days_remaining === 1 ? "day" : "days"}{" "}
              left
            </span>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-gutter-xs">
          {otherYears.slice(0, 3).map((savedYear) => (
            <button
              key={savedYear}
              type="button"
              onClick={() => onSelectYear(savedYear)}
              className="px-gutter-sm py-1 rounded-full bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant hover:border-light-primary dark:hover:border-dark-primary hover:text-light-primary dark:hover:text-dark-primary transition-colors"
            >
              {savedYear}
            </button>
          ))}
          <button
            type="button"
            onClick={onEditGoal}
            className="inline-flex items-center gap-1 px-gutter-md py-1 rounded-full bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant text-light-on-surface dark:text-dark-on-surface hover:border-light-primary dark:hover:border-dark-primary hover:text-light-primary dark:hover:text-dark-primary font-label text-label-md transition-colors duration-state-change"
          >
            <span aria-hidden="true" className="material-symbols-outlined text-[16px]">
              edit
            </span>
            <span>Edit goal</span>
          </button>
        </div>
      </div>

      <div className={`grid ${gridColsClass} gap-gutter-md`}>
        {activeMetrics.map((metric) => {
          const meta = formatMetricMeta(metric);
          const actualText = formatMetricValue(metric, metric.actual);
          const targetText = formatMetricValue(metric, metric.target);
          const isCompleted = metric.pace_status === "completed";

          return (
            <div
              key={metric.metric}
              className="rounded-md bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant/80 dark:border-dark-outline-variant/80 p-gutter-md flex flex-col gap-gutter-sm"
            >
              <div className="flex items-center justify-between gap-gutter-xs">
                <div className="flex items-center gap-1.5">
                  <span
                    aria-hidden="true"
                    className={`material-symbols-outlined text-[18px] text-light-primary dark:text-dark-primary ${
                      isCompleted ? "icon-filled" : ""
                    }`}
                  >
                    {isCompleted ? "check_circle" : meta.icon}
                  </span>
                  <span className="font-label text-label-md text-light-on-surface-variant dark:text-dark-on-surface-variant">
                    {meta.title}
                  </span>
                </div>

                <span
                  className={`px-2 py-0.5 rounded-full font-label text-label-sm ${PACE_STYLES[metric.pace_status]}`}
                >
                  {PACE_LABELS[metric.pace_status]}
                </span>
              </div>

              <div className="flex items-baseline justify-between gap-gutter-xs">
                <span className="font-headline text-headline-md text-light-on-surface dark:text-dark-on-surface tabular-nums">
                  {actualText}{" "}
                  <span className="font-body text-body-md text-light-on-surface-variant dark:text-dark-on-surface-variant">
                    / {targetText}
                    {meta.unitSuffix ? ` ${meta.unitSuffix}` : ""}
                  </span>
                </span>
                <span className="font-mono text-mono-sm text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums">
                  {metric.percent_complete}%
                </span>
              </div>

              <div
                role="progressbar"
                aria-label={`${year} ${meta.title.toLowerCase()} goal progress`}
                aria-valuemin={0}
                aria-valuemax={100}
                aria-valuenow={Math.round(metric.bar_percent)}
                className="h-2.5 w-full rounded-full bg-light-surface-container-high dark:bg-dark-surface-container-high overflow-hidden"
              >
                <div
                  className="h-full rounded-full bg-light-primary dark:bg-dark-primary transition-[width] duration-progress-fill ease-progress-fill"
                  style={{ width: `${metric.bar_percent}%` }}
                />
              </div>

              <p className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                {buildPaceDetail(metric, year)}
              </p>
            </div>
          );
        })}
      </div>
    </section>
  );
}
