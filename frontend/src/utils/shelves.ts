import type { ShelfColor } from "../types/api";

export const SHELF_COLOR_OPTIONS: readonly ShelfColor[] = [
  "sage",
  "amber",
  "terracotta",
  "slate",
  "plum",
  "ocean",
] as const;

export const SHELF_COLOR_LABELS: Record<ShelfColor, string> = {
  sage: "Sage",
  amber: "Amber",
  terracotta: "Terracotta",
  slate: "Slate",
  plum: "Plum",
  ocean: "Ocean",
};

export const SHELF_COLOR_BADGE_CLASSES: Record<ShelfColor, string> = {
  sage: "bg-light-surface-variant dark:bg-dark-surface-variant border-light-primary/30 dark:border-dark-primary/35 text-light-primary dark:text-dark-primary",
  amber:
    "bg-light-secondary-container/35 dark:bg-dark-secondary-container/45 border-light-secondary/30 dark:border-dark-secondary/35 text-light-secondary dark:text-dark-secondary",
  terracotta:
    "bg-light-tertiary-container/25 dark:bg-dark-tertiary-container/45 border-light-tertiary/30 dark:border-dark-tertiary/35 text-light-tertiary dark:text-dark-tertiary",
  slate:
    "bg-light-surface-container-high dark:bg-dark-surface-container-high border-light-outline/35 dark:border-dark-outline/40 text-light-on-surface-variant dark:text-dark-on-surface-variant",
  plum: "bg-purple-100/80 dark:bg-purple-950/60 border-purple-400/40 dark:border-purple-400/35 text-purple-900 dark:text-purple-200",
  ocean:
    "bg-sky-100/80 dark:bg-sky-950/60 border-sky-400/40 dark:border-sky-400/35 text-sky-900 dark:text-sky-200",
};

export const SHELF_COLOR_DOT_CLASSES: Record<ShelfColor, string> = {
  sage: "bg-light-primary dark:bg-dark-primary",
  amber: "bg-accent",
  terracotta: "bg-light-tertiary dark:bg-dark-tertiary",
  slate: "bg-light-outline dark:bg-dark-outline",
  plum: "bg-purple-600 dark:bg-purple-300",
  ocean: "bg-sky-600 dark:bg-sky-300",
};

export function getShelfBadgeClasses(color: ShelfColor | null | undefined): string {
  return SHELF_COLOR_BADGE_CLASSES[color ?? "sage"] ?? SHELF_COLOR_BADGE_CLASSES.sage;
}

export function getShelfDotClasses(color: ShelfColor | null | undefined): string {
  return SHELF_COLOR_DOT_CLASSES[color ?? "sage"] ?? SHELF_COLOR_DOT_CLASSES.sage;
}
