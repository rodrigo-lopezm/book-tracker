import { useState } from "react";
import { formatStarValue } from "../utils/formatters";

export interface StarRatingProps {
  /** Integer 0–10 half-star scale (0 = 0★, 1 = 0.5★, ..., 10 = 5.0★) or null when unrated. */
  value: number | null;
  onChange?: (next: number | null) => void;
  disabled?: boolean;
  labelPrefix?: string;
  size?: "sm" | "md";
  /** Show an explicit 0★ toggle button (distinct from unrated/null). */
  showZeroOption?: boolean;
}

const STARS = [1, 2, 3, 4, 5] as const;

export function StarRating({
  value,
  onChange,
  disabled = false,
  labelPrefix = "Rating",
  size = "sm",
  showZeroOption = false,
}: StarRatingProps) {
  const [hoverValue, setHoverValue] = useState<number | null>(null);
  const interactive = !disabled && Boolean(onChange);
  const displayValue = hoverValue ?? value;
  const iconClass = size === "md" ? "text-[24px]" : "text-[16px]";
  const slotSizeClass = size === "md" ? "w-6 h-6" : "w-4 h-4";
  const starsGapClass = size === "md" ? "gap-0.5" : "gap-0";

  const handleSelect = (
    event: React.MouseEvent<HTMLButtonElement>,
    target: number,
  ) => {
    event.stopPropagation();
    if (!onChange || disabled) {
      return;
    }
    // Clicking the currently active rating clears it back to unrated (null).
    onChange(value === target ? null : target);
  };

  return (
    <div
      role="group"
      aria-label={labelPrefix}
      onMouseLeave={() => setHoverValue(null)}
      className="inline-flex items-center gap-1 shrink-0"
    >
      {showZeroOption && (
        <button
          type="button"
          disabled={!interactive}
          onClick={(event) => handleSelect(event, 0)}
          onMouseEnter={() => interactive && setHoverValue(0)}
          onFocus={() => interactive && setHoverValue(0)}
          onBlur={() => setHoverValue(null)}
          aria-label={
            value === 0
              ? `${labelPrefix}: clear 0 star rating`
              : `${labelPrefix}: set 0 stars`
          }
          aria-pressed={value === 0}
          title={value === 0 ? "Click again to clear rating" : "Rate 0/5"}
          className={`inline-flex items-center justify-center rounded-full px-1.5 py-0.5 font-mono text-mono-sm tabular-nums border transition-colors duration-state-change focus:outline-none focus-visible:ring-2 focus-visible:ring-light-primary dark:focus-visible:ring-dark-primary ${
            !interactive
              ? "cursor-not-allowed opacity-50"
              : "cursor-pointer"
          } ${
            value === 0
              ? "bg-accent/15 border-accent text-accent font-medium"
              : "border-light-outline-variant dark:border-dark-outline-variant text-light-on-surface-variant dark:text-dark-on-surface-variant hover:border-accent hover:text-accent"
          }`}
        >
          0★
        </button>
      )}

      <div className={`inline-flex items-center ${starsGapClass}`}>
        {STARS.map((star) => {
          const halfVal = star * 2 - 1;
          const fullVal = star * 2;
          const isFull = displayValue !== null && displayValue >= fullVal;
          const isHalf = !isFull && displayValue !== null && displayValue === halfVal;
          const isCurrentHalf = value === halfVal;
          const isCurrentFull = value === fullVal;
          const halfLabel = formatStarValue(halfVal);
          const fullLabel = formatStarValue(fullVal);

          return (
            <span
              key={star}
              className={`relative inline-flex items-center justify-center ${slotSizeClass} ${
                interactive && hoverValue !== null && (hoverValue === halfVal || hoverValue === fullVal)
                  ? "scale-110"
                  : ""
              } transition-transform duration-state-change`}
            >
              <span
                aria-hidden="true"
                className={`material-symbols-outlined pointer-events-none select-none leading-none transition-colors duration-state-change ${iconClass} ${
                  isFull
                    ? "text-accent icon-filled"
                    : isHalf
                      ? "text-accent"
                      : "text-light-outline-variant dark:text-dark-outline"
                }`}
              >
                {isHalf ? "star_half" : "star"}
              </span>

              {/* Left half-star button */}
              <button
                type="button"
                disabled={!interactive}
                onClick={(event) => handleSelect(event, halfVal)}
                onMouseEnter={() => interactive && setHoverValue(halfVal)}
                onFocus={() => interactive && setHoverValue(halfVal)}
                onBlur={() => setHoverValue(null)}
                aria-label={
                  isCurrentHalf
                    ? `${labelPrefix}: clear ${halfLabel} star rating`
                    : `${labelPrefix}: set ${halfLabel} stars`
                }
                aria-pressed={isCurrentHalf}
                title={
                  isCurrentHalf
                    ? "Click again to clear rating"
                    : `Rate ${halfLabel}/5`
                }
                className={`absolute inset-y-0 left-0 w-1/2 rounded-l-sm focus:outline-none focus-visible:ring-2 focus-visible:ring-light-primary dark:focus-visible:ring-dark-primary ${
                  interactive ? "cursor-pointer" : "cursor-not-allowed"
                }`}
              />

              {/* Right full-star button */}
              <button
                type="button"
                disabled={!interactive}
                onClick={(event) => handleSelect(event, fullVal)}
                onMouseEnter={() => interactive && setHoverValue(fullVal)}
                onFocus={() => interactive && setHoverValue(fullVal)}
                onBlur={() => setHoverValue(null)}
                aria-label={
                  isCurrentFull
                    ? `${labelPrefix}: clear ${fullLabel} star rating`
                    : `${labelPrefix}: set ${fullLabel} ${star === 1 ? "star" : "stars"}`
                }
                aria-pressed={isCurrentFull}
                title={
                  isCurrentFull
                    ? "Click again to clear rating"
                    : `Rate ${fullLabel}/5`
                }
                className={`absolute inset-y-0 right-0 w-1/2 rounded-r-sm focus:outline-none focus-visible:ring-2 focus-visible:ring-light-primary dark:focus-visible:ring-dark-primary ${
                  interactive ? "cursor-pointer" : "cursor-not-allowed"
                }`}
              />
            </span>
          );
        })}
      </div>

      {/* Fixed-width readout prevents horizontal layout shift when toggling between null, whole, and half stars */}
      <span
        aria-hidden="true"
        className={`inline-block shrink-0 text-right font-mono tabular-nums text-light-on-surface-variant dark:text-dark-on-surface-variant ${
          size === "md" ? "w-8 text-mono-sm" : "w-6 text-[11px] leading-none"
        }`}
      >
        {displayValue !== null ? formatStarValue(displayValue) : ""}
      </span>
    </div>
  );
}
