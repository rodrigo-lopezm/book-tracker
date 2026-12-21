import { useEffect, useState } from "react";

function prefersReducedMotion(): boolean {
  if (typeof window === "undefined" || typeof window.matchMedia !== "function") {
    return true;
  }
  return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

/**
 * Keeps a closable surface (modal, drawer, collapsible panel, or toast) mounted
 * briefly so its CSS exit animation can play before unmounting.
 * Immediately unmounts when reduced motion is enabled (or in headless tests).
 */
export function useAnimatedPresence(
  open: boolean,
  exitDurationMs = 115,
): { rendered: boolean; closing: boolean } {
  const [rendered, setRendered] = useState(open);
  const shouldAnimateExit = exitDurationMs > 0 && !prefersReducedMotion();

  if (open && !rendered) {
    setRendered(true);
  } else if (!open && rendered && !shouldAnimateExit) {
    setRendered(false);
  }

  useEffect(() => {
    if (open || !rendered || !shouldAnimateExit) {
      return;
    }
    const timer = window.setTimeout(() => {
      setRendered(false);
    }, exitDurationMs);
    return () => window.clearTimeout(timer);
  }, [open, rendered, shouldAnimateExit, exitDurationMs]);

  const isRendered = open || (rendered && shouldAnimateExit);
  return { rendered: isRendered, closing: isRendered && !open };
}

/**
 * Retains the last non-null value while a surface is animating out so its
 * contents remain visible during the closing transition.
 */
export function usePreservedValue<T>(value: T | null, keepPrevious: boolean): T | null {
  const [cached, setCached] = useState<T | null>(value);

  if (value !== null && value !== cached) {
    setCached(value);
  } else if (!keepPrevious && cached !== null && value === null) {
    setCached(null);
  }

  return value ?? (keepPrevious ? cached : null);
}
