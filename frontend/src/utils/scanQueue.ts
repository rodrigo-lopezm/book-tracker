import { toIsbn13 } from "./isbn";

export const SCAN_QUEUE_STORAGE_KEY = "leafline-isbn-scan-queue";
export const SCAN_QUEUE_DISMISSED_KEY = "leafline-isbn-scan-queue-dismissed";
export const MAX_SCAN_QUEUE_SIZE = 100;

export interface QueuedScanItem {
  isbn: string;
  scannedAt: string;
}

export type EnqueueScanReason = "added" | "duplicate" | "full" | "invalid";

export interface EnqueueScanResult {
  items: QueuedScanItem[];
  added: boolean;
  isbn: string | null;
  reason: EnqueueScanReason;
}

function getStorage(): Storage | null {
  if (typeof window === "undefined") {
    return null;
  }
  try {
    return window.localStorage;
  } catch {
    return null;
  }
}

export function readScanQueue(): QueuedScanItem[] {
  const storage = getStorage();
  if (!storage) {
    return [];
  }
  try {
    const raw = storage.getItem(SCAN_QUEUE_STORAGE_KEY);
    if (!raw) {
      return [];
    }
    const parsed = JSON.parse(raw) as unknown;
    if (!Array.isArray(parsed)) {
      return [];
    }
    const seen = new Set<string>();
    const items: QueuedScanItem[] = [];
    for (const entry of parsed) {
      if (!entry || typeof entry !== "object") {
        continue;
      }
      const rawIsbn = (entry as { isbn?: unknown }).isbn;
      const rawScannedAt = (entry as { scannedAt?: unknown }).scannedAt;
      if (typeof rawIsbn !== "string") {
        continue;
      }
      const canonical = toIsbn13(rawIsbn);
      if (!canonical || seen.has(canonical)) {
        continue;
      }
      seen.add(canonical);
      items.push({
        isbn: canonical,
        scannedAt:
          typeof rawScannedAt === "string" && rawScannedAt.trim()
            ? rawScannedAt
            : new Date().toISOString(),
      });
      if (items.length >= MAX_SCAN_QUEUE_SIZE) {
        break;
      }
    }
    return items;
  } catch {
    return [];
  }
}

export function writeScanQueue(items: QueuedScanItem[]): void {
  const storage = getStorage();
  if (!storage) {
    return;
  }
  try {
    if (items.length === 0) {
      storage.removeItem(SCAN_QUEUE_STORAGE_KEY);
    } else {
      storage.setItem(SCAN_QUEUE_STORAGE_KEY, JSON.stringify(items.slice(0, MAX_SCAN_QUEUE_SIZE)));
    }
  } catch {
    // Ignore storage quota or private-browsing failures.
  }
}

export function enqueueScannedIsbn(
  items: QueuedScanItem[],
  rawIsbn: string,
  scannedAt: string = new Date().toISOString(),
): EnqueueScanResult {
  const canonical = toIsbn13(rawIsbn);
  if (!canonical) {
    return { items, added: false, isbn: null, reason: "invalid" };
  }
  if (items.some((item) => item.isbn === canonical)) {
    return { items, added: false, isbn: canonical, reason: "duplicate" };
  }
  if (items.length >= MAX_SCAN_QUEUE_SIZE) {
    return { items, added: false, isbn: canonical, reason: "full" };
  }
  return {
    items: [...items, { isbn: canonical, scannedAt }],
    added: true,
    isbn: canonical,
    reason: "added",
  };
}

export function removeScannedIsbn(items: QueuedScanItem[], rawIsbn: string): QueuedScanItem[] {
  const canonical = toIsbn13(rawIsbn) ?? rawIsbn.trim();
  return items.filter((item) => item.isbn !== canonical);
}

export function readScanQueueBannerDismissed(): boolean {
  const storage = getStorage();
  if (!storage) {
    return false;
  }
  try {
    return storage.getItem(SCAN_QUEUE_DISMISSED_KEY) === "true";
  } catch {
    return false;
  }
}

export function writeScanQueueBannerDismissed(dismissed: boolean): void {
  const storage = getStorage();
  if (!storage) {
    return;
  }
  try {
    if (dismissed) {
      storage.setItem(SCAN_QUEUE_DISMISSED_KEY, "true");
    } else {
      storage.removeItem(SCAN_QUEUE_DISMISSED_KEY);
    }
  } catch {
    // Ignore storage quota or private-browsing failures.
  }
}
