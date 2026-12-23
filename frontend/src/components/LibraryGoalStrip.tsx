import type { AnnualGoalProgressResponse, GoalMetricProgressResponse } from "../types/api";
import { formatDuration } from "../utils/formatters";

export interface LibraryGoalStripProps {
  goalProgress: AnnualGoalProgressResponse | null;
  onOpenAnalytics: () => void;
}

function formatCompactChip(metric: GoalMetricProgressResponse): {
  label: string;
  icon: string;
  fraction: string;
} {
  if (metric.metric === "books") {
    return {
      label: "Books",
      icon: "menu_book",
      fraction: `${metric.actual.toLocaleString()}/${metric.target.toLocaleString()}`,
    };
  }
  if (metric.metric === "pages") {
    return {
      label: "Pages",
      icon: "auto_stories",
      fraction: `${metric.actual.toLocaleString()}/${metric.target.toLocaleString()}`,
    };
  }
  return {
    label: "Audio",
    icon: "headphones",
    fraction: `${formatDuration(metric.actual)}/${formatDuration(metric.target)}`,
  };
}

export function LibraryGoalStrip({ goalProgress, onOpenAnalytics }: LibraryGoalStripProps) {
  if (!goalProgress || !goalProgress.has_goal) {
    return null;
  }

  const metrics: GoalMetricProgressResponse[] = [];
  if (goalProgress.books) {
    metrics.push(goalProgress.books);
  }
  if (goalProgress.pages) {
    metrics.push(goalProgress.pages);
  }
  if (goalProgress.listening_minutes) {
    metrics.push(goalProgress.listening_minutes);
  }

  if (metrics.length === 0) {
    return null;
  }

  return (
    <section
      aria-label={`${goalProgress.year} reading goal progress`}
      className="rounded-md bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant px-gutter-md py-gutter-sm flex flex-wrap items-center justify-between gap-gutter-sm"
    >
      <div className="flex flex-wrap items-center gap-gutter-md min-w-0">
        <div className="inline-flex items-center gap-1.5 shrink-0">
          <span
            aria-hidden="true"
            className="material-symbols-outlined text-[18px] text-light-primary dark:text-dark-primary"
          >
            flag
          </span>
          <span className="font-label text-label-md text-light-on-surface dark:text-dark-on-surface">
            {goalProgress.year} Goal
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-gutter-md">
          {metrics.map((metric) => {
            const chip = formatCompactChip(metric);
            const isCompleted = metric.pace_status === "completed";
            return (
              <div key={metric.metric} className="inline-flex items-center gap-2 min-w-0">
                <span
                  aria-hidden="true"
                  className={`material-symbols-outlined text-[16px] text-light-primary dark:text-dark-primary ${
                    isCompleted ? "icon-filled" : ""
                  }`}
                >
                  {isCompleted ? "check_circle" : chip.icon}
                </span>
                <span className="font-mono text-mono-sm text-light-on-surface dark:text-dark-on-surface tabular-nums whitespace-nowrap">
                  {chip.fraction}
                </span>
                <div
                  role="progressbar"
                  aria-label={`${goalProgress.year} ${chip.label.toLowerCase()} goal`}
                  aria-valuemin={0}
                  aria-valuemax={100}
                  aria-valuenow={Math.round(metric.bar_percent)}
                  className="w-16 h-1.5 rounded-full bg-light-surface-container-high dark:bg-dark-surface-container-high overflow-hidden shrink-0"
                >
                  <div
                    className="h-full rounded-full bg-light-primary dark:bg-dark-primary transition-[width] duration-progress-fill ease-progress-fill"
                    style={{ width: `${metric.bar_percent}%` }}
                  />
                </div>
                <span className="hidden sm:inline font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant tabular-nums">
                  {metric.percent_complete}%
                </span>
              </div>
            );
          })}
        </div>
      </div>

      <button
        type="button"
        onClick={onOpenAnalytics}
        className="inline-flex items-center gap-1 px-gutter-sm py-1 rounded-full text-light-primary dark:text-dark-primary hover:bg-light-surface-variant/70 dark:hover:bg-dark-surface-variant/70 font-label text-label-sm transition-colors shrink-0"
      >
        <span>Analytics</span>
        <span aria-hidden="true" className="material-symbols-outlined text-[15px]">
          chevron_right
        </span>
      </button>
    </section>
  );
}
