import type { ReadingStatus, StatusCountResponse } from "../types/api";
import { STATUS_LABELS } from "../utils/formatters";

export interface VerticalBarDatum {
  key: string;
  label: string;
  value: number;
  displayValue: string;
  tooltip: string;
}

export interface VerticalBarChartProps {
  ariaLabel: string;
  data: VerticalBarDatum[];
  tone?: "primary" | "accent" | "secondary";
  emptyMessage?: string;
}

const BAR_TONE_CLASSES: Record<NonNullable<VerticalBarChartProps["tone"]>, string> = {
  primary: "fill-light-primary dark:fill-dark-primary",
  accent: "fill-accent dark:fill-accent",
  secondary: "fill-light-secondary dark:fill-dark-secondary",
};

/**
 * Lightweight zero-dependency SVG column chart styled with Leafline Stitch tokens.
 */
export function VerticalBarChart({
  ariaLabel,
  data,
  tone = "primary",
  emptyMessage = "No data available for this period.",
}: VerticalBarChartProps) {
  if (data.length === 0) {
    return (
      <p className="font-body text-body-md text-light-on-surface-variant dark:text-dark-on-surface-variant py-gutter-lg text-center">
        {emptyMessage}
      </p>
    );
  }

  const maxValue = Math.max(...data.map((d) => d.value), 1);
  const svgHeight = 160;
  const chartTop = 22;
  const chartBottom = 132;
  const chartHeight = chartBottom - chartTop;
  const slotWidth = Math.max(28, Math.floor(600 / Math.max(data.length, 1)));
  const svgWidth = Math.max(data.length * slotWidth, 240);
  const barWidth = Math.max(12, Math.min(34, Math.floor(slotWidth * 0.56)));

  return (
    <div className="w-full overflow-x-auto">
      <svg
        role="img"
        aria-label={ariaLabel}
        viewBox={`0 0 ${svgWidth} ${svgHeight}`}
        className="w-full min-w-[260px] h-44 select-none"
      >
        {/* Baseline */}
        <line
          x1={0}
          y1={chartBottom}
          x2={svgWidth}
          y2={chartBottom}
          className="stroke-light-outline-variant dark:stroke-dark-outline-variant"
          strokeWidth={1}
        />

        {data.map((datum, index) => {
          const xCenter = index * slotWidth + slotWidth / 2;
          const barHeight =
            datum.value > 0 ? Math.max(4, Math.round((datum.value / maxValue) * chartHeight)) : 0;
          const yTop = chartBottom - barHeight;
          const barX = xCenter - barWidth / 2;

          return (
            <g key={datum.key}>
              <title>{datum.tooltip}</title>
              {/* Subtle column track */}
              <rect
                x={barX}
                y={chartTop}
                width={barWidth}
                height={chartHeight}
                rx={4}
                className="fill-light-surface-container-low dark:fill-dark-surface-container-high opacity-60"
              />
              {barHeight > 0 && (
                <rect
                  x={barX}
                  y={yTop}
                  width={barWidth}
                  height={barHeight}
                  rx={4}
                  className={`${BAR_TONE_CLASSES[tone]} transition-all duration-progress-fill ease-progress-fill`}
                />
              )}
              {datum.value > 0 && (
                <text
                  x={xCenter}
                  y={Math.max(12, yTop - 6)}
                  textAnchor="middle"
                  className="fill-light-on-surface dark:fill-dark-on-surface font-mono text-[10px]"
                >
                  {datum.displayValue}
                </text>
              )}
              <text
                x={xCenter}
                y={svgHeight - 8}
                textAnchor="middle"
                className="fill-light-on-surface-variant dark:fill-dark-on-surface-variant font-label text-[10px]"
              >
                {datum.label}
              </text>
            </g>
          );
        })}
      </svg>
    </div>
  );
}

export interface HorizontalRankRow {
  key: string;
  label: string;
  value: number;
  maxValue: number;
  primaryStat: string;
  secondaryStat?: string;
}

export interface HorizontalRankListProps {
  rows: HorizontalRankRow[];
  tone?: "primary" | "accent" | "secondary";
  emptyMessage: string;
}

const RANK_FILL_CLASSES: Record<NonNullable<HorizontalRankListProps["tone"]>, string> = {
  primary: "bg-light-primary dark:bg-dark-primary",
  accent: "bg-accent",
  secondary: "bg-light-secondary dark:bg-dark-secondary",
};

export function HorizontalRankList({
  rows,
  tone = "primary",
  emptyMessage,
}: HorizontalRankListProps) {
  if (rows.length === 0) {
    return (
      <p className="font-body text-body-md text-light-on-surface-variant dark:text-dark-on-surface-variant py-gutter-md">
        {emptyMessage}
      </p>
    );
  }

  return (
    <ul className="flex flex-col gap-gutter-sm">
      {rows.map((row) => {
        const pct =
          row.value > 0 && row.maxValue > 0
            ? Math.min(100, Math.max(4, Math.round((row.value / row.maxValue) * 100)))
            : 0;
        return (
          <li key={row.key} className="flex flex-col gap-1">
            <div className="flex items-baseline justify-between gap-gutter-sm">
              <span className="font-body text-body-md text-light-on-surface dark:text-dark-on-surface truncate">
                {row.label}
              </span>
              <div className="flex items-baseline gap-gutter-sm shrink-0">
                {row.secondaryStat && (
                  <span className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                    {row.secondaryStat}
                  </span>
                )}
                <span className="font-mono text-mono-sm text-light-on-surface dark:text-dark-on-surface tabular-nums">
                  {row.primaryStat}
                </span>
              </div>
            </div>
            <div className="h-2 w-full rounded-full bg-light-surface-container-high dark:bg-dark-surface-container-high overflow-hidden">
              <div
                style={{ width: `${pct}%` }}
                className={`h-full rounded-full ${RANK_FILL_CLASSES[tone]} transition-all duration-progress-fill ease-progress-fill`}
              />
            </div>
          </li>
        );
      })}
    </ul>
  );
}

const STATUS_SEGMENT_COLORS: Record<ReadingStatus, { bar: string; dot: string }> = {
  completed: {
    bar: "bg-light-primary dark:bg-dark-primary",
    dot: "bg-light-primary dark:bg-dark-primary",
  },
  reading: {
    bar: "bg-accent",
    dot: "bg-accent",
  },
  to_read: {
    bar: "bg-light-outline dark:bg-dark-outline",
    dot: "bg-light-outline dark:bg-dark-outline",
  },
  abandoned: {
    bar: "bg-light-tertiary dark:bg-dark-tertiary",
    dot: "bg-light-tertiary dark:bg-dark-tertiary",
  },
};

export interface SegmentedStatusBarProps {
  items: StatusCountResponse[];
}

export function SegmentedStatusBar({ items }: SegmentedStatusBarProps) {
  const total = items.reduce((sum, item) => sum + item.count, 0);

  return (
    <div className="flex flex-col gap-gutter-md">
      <div
        role="img"
        aria-label="Reading status distribution"
        className="h-3.5 w-full rounded-full bg-light-surface-container-high dark:bg-dark-surface-container-high overflow-hidden flex"
      >
        {total > 0 &&
          items
            .filter((item) => item.count > 0)
            .map((item) => {
              const pct = (item.count / total) * 100;
              return (
                <div
                  key={item.status}
                  style={{ width: `${pct}%` }}
                  title={`${STATUS_LABELS[item.status]}: ${item.count} (${Math.round(pct)}%)`}
                  className={`${STATUS_SEGMENT_COLORS[item.status].bar} h-full transition-all duration-progress-fill`}
                />
              );
            })}
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 gap-gutter-sm">
        {items.map((item) => {
          const pct = total > 0 ? Math.round((item.count / total) * 100) : 0;
          return (
            <div
              key={item.status}
              className="rounded-md bg-light-surface-container-low dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant px-gutter-md py-gutter-sm flex items-center justify-between gap-gutter-sm"
            >
              <span className="inline-flex items-center gap-2 min-w-0">
                <span
                  aria-hidden="true"
                  className={`w-2.5 h-2.5 rounded-full shrink-0 ${STATUS_SEGMENT_COLORS[item.status].dot}`}
                />
                <span className="font-label text-label-md text-light-on-surface-variant dark:text-dark-on-surface-variant">
                  {STATUS_LABELS[item.status]}
                </span>
              </span>
              <span className="font-mono text-mono-sm text-light-on-surface dark:text-dark-on-surface tabular-nums shrink-0">
                {item.count}{" "}
                <span className="text-light-on-surface-variant dark:text-dark-on-surface-variant">
                  ({pct}%)
                </span>
              </span>
            </div>
          );
        })}
      </div>
    </div>
  );
}
