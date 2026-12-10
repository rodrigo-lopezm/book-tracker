import { useState } from "react";

import { safeCoverUrl } from "../config";
import { formatAuthors } from "../utils/formatters";

export interface BookCoverProps {
  title: string;
  authors?: string[];
  coverUrl?: string | null;
  variant?: "card" | "compact" | "drawer";
  loading?: "lazy" | "eager";
  className?: string;
  imgClassName?: string;
}

interface ClothTheme {
  surface: string;
  accentRule: string;
  authorText: string;
}

const CLOTH_THEMES: readonly ClothTheme[] = [
  {
    surface:
      "bg-light-primary dark:bg-dark-primary-container text-light-on-primary dark:text-dark-on-primary-container border-light-primary/40 dark:border-dark-primary/40",
    accentRule: "border-light-on-primary/25 dark:border-dark-on-primary-container/25",
    authorText: "text-light-on-primary/80 dark:text-dark-on-primary-container/80",
  },
  {
    surface:
      "bg-light-surface-variant dark:bg-dark-surface-container-highest text-light-primary dark:text-dark-primary border-light-outline-variant dark:border-dark-outline-variant",
    accentRule: "border-light-primary/25 dark:border-dark-primary/25",
    authorText: "text-light-on-surface-variant dark:text-dark-on-surface-variant",
  },
  {
    surface:
      "bg-light-tertiary dark:bg-dark-tertiary-container text-light-on-tertiary dark:text-dark-on-tertiary-container border-light-tertiary/40 dark:border-dark-tertiary/40",
    accentRule: "border-light-on-tertiary/25 dark:border-dark-on-tertiary-container/25",
    authorText: "text-light-on-tertiary/80 dark:text-dark-on-tertiary-container/80",
  },
  {
    surface:
      "bg-light-secondary dark:bg-dark-secondary-container text-light-on-secondary dark:text-dark-on-secondary-container border-light-secondary/40 dark:border-dark-secondary/40",
    accentRule: "border-light-on-secondary/25 dark:border-dark-on-secondary-container/25",
    authorText: "text-light-on-secondary/80 dark:text-dark-on-secondary-container/80",
  },
] as const;

function pickClothTheme(seedText: string): ClothTheme {
  let hash = 0;
  for (let i = 0; i < seedText.length; i += 1) {
    hash = (hash * 31 + seedText.charCodeAt(i)) >>> 0;
  }
  return CLOTH_THEMES[hash % CLOTH_THEMES.length];
}

function getTitleInitial(title: string): string {
  const trimmed = title.trim();
  if (!trimmed) {
    return "?";
  }
  const match = trimmed.match(/[\p{L}\p{N}]/u);
  return (match ? match[0] : trimmed[0]).toUpperCase();
}

export function BookCover({
  title,
  authors = [],
  coverUrl,
  variant = "card",
  loading = "lazy",
  className = "",
  imgClassName = "",
}: BookCoverProps) {
  const safeSrc = safeCoverUrl(coverUrl ?? null);
  const [failedSrc, setFailedSrc] = useState<string | null>(null);

  const showImage = safeSrc !== null && failedSrc !== safeSrc;

  if (showImage) {
    return (
      <img
        src={safeSrc}
        alt={`Cover of ${title}`}
        loading={loading}
        onError={() => setFailedSrc(safeSrc)}
        onLoad={(event) => {
          const img = event.currentTarget;
          // Open Library returns a 1x1 transparent GIF when no cover exists for an ID.
          if (img.naturalWidth > 0 && img.naturalWidth <= 1 && img.naturalHeight <= 1) {
            setFailedSrc(safeSrc);
          }
        }}
        className={`${className} ${imgClassName}`.trim()}
      />
    );
  }

  const theme = pickClothTheme(`${title}|${authors[0] ?? ""}`);
  const authorSummary = authors.length > 0 ? formatAuthors(authors) : "";

  if (variant === "compact") {
    return (
      <div
        role="img"
        aria-label={`Placeholder cover for ${title}`}
        data-testid="book-cover-placeholder"
        className={`relative overflow-hidden border flex items-center justify-center select-none ${theme.surface} ${className}`}
      >
        <span
          aria-hidden="true"
          className="absolute inset-y-0 left-0 w-1 bg-black/15 dark:bg-black/30"
        />
        <span className="font-headline font-bold text-label-md pl-0.5 leading-none">
          {getTitleInitial(title)}
        </span>
      </div>
    );
  }

  const isDrawer = variant === "drawer";

  return (
    <div
      role="img"
      aria-label={`Placeholder cover for ${title}`}
      data-testid="book-cover-placeholder"
      className={`relative overflow-hidden border shadow-sm select-none ${theme.surface} ${className}`}
    >
      {/* Subtle clothbound spine edge */}
      <span
        aria-hidden="true"
        className="absolute inset-y-0 left-0 w-2 bg-black/15 dark:bg-black/30"
      />
      <span
        aria-hidden="true"
        className="absolute inset-y-0 left-2 w-px bg-white/15 dark:bg-white/10"
      />

      {/* Framed typographic plate */}
      <div
        className={`h-full w-full flex flex-col justify-between pl-3 pr-2 py-2 ${
          isDrawer ? "gap-1" : "gap-1.5"
        }`}
      >
        <div className={`h-full w-full border rounded-[2px] flex flex-col justify-between p-1.5 ${theme.accentRule}`}>
          <span className="font-mono text-[8px] tracking-widest uppercase opacity-60 leading-none">
            Ed.
          </span>

          <span
            className={`font-headline font-semibold text-center leading-tight line-clamp-3 break-words ${
              isDrawer ? "text-[11px]" : "text-label-sm"
            }`}
          >
            {title}
          </span>

          <span
            className={`font-body text-center truncate leading-tight ${
              isDrawer ? "text-[9px]" : "text-[10px]"
            } ${theme.authorText}`}
          >
            {authorSummary || "\u00A0"}
          </span>
        </div>
      </div>
    </div>
  );
}
