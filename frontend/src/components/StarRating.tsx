export interface StarRatingProps {
  value: number | null;
  onChange?: (next: number | null) => void;
  disabled?: boolean;
  labelPrefix?: string;
  size?: "sm" | "md";
}

const STARS = [1, 2, 3, 4, 5] as const;

export function StarRating({
  value,
  onChange,
  disabled = false,
  labelPrefix = "Rating",
  size = "sm",
}: StarRatingProps) {
  const iconClass = size === "md" ? "text-[22px]" : "text-[17px]";

  return (
    <div
      role="group"
      aria-label={labelPrefix}
      className="inline-flex items-center gap-0.5"
    >
      {STARS.map((star) => {
        const filled = value !== null && star <= value;
        const isCurrent = value === star;
        return (
          <button
            key={star}
            type="button"
            disabled={disabled || !onChange}
            onClick={(event) => {
              event.stopPropagation();
              if (!onChange || disabled) {
                return;
              }
              // Clicking the active rating clears it back to null.
              onChange(isCurrent ? null : star);
            }}
            aria-label={
              isCurrent
                ? `${labelPrefix}: clear ${star} star rating`
                : `${labelPrefix}: set ${star} ${star === 1 ? "star" : "stars"}`
            }
            aria-pressed={isCurrent}
            title={isCurrent ? "Click again to clear rating" : `Rate ${star}/5`}
            className={`inline-flex items-center justify-center rounded-sm p-0.5 transition-colors duration-state-change ease-state-change focus:outline-none focus-visible:ring-2 focus-visible:ring-light-primary dark:focus-visible:ring-dark-primary ${
              disabled || !onChange
                ? "cursor-not-allowed opacity-50"
                : "cursor-pointer hover:scale-105"
            } ${
              filled
                ? "text-accent"
                : "text-light-outline-variant dark:text-dark-outline hover:text-accent/70"
            }`}
          >
            <span
              aria-hidden="true"
              className={`material-symbols-outlined ${iconClass} ${filled ? "icon-filled" : ""}`}
            >
              star
            </span>
          </button>
        );
      })}
    </div>
  );
}
