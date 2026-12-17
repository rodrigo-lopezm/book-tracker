/**
 * Placeholder application brand name (easily renamed in one place).
 */
export const APP_NAME = "Leafline";

export const SOURCE_REPOSITORY_URL = "https://github.com/rodrigo-lopezm/book-tracker";

export const DEFAULT_API_BASE_URL = "http://localhost:8000";

export function resolveApiBaseUrl(raw?: string): string {
  const candidate = (raw ?? import.meta.env.VITE_API_BASE_URL ?? DEFAULT_API_BASE_URL).trim();
  if (candidate === "/" || candidate.toLowerCase() === "same-origin") {
    return "";
  }
  const normalized = candidate.replace(/\/+$/, "");
  return normalized || DEFAULT_API_BASE_URL;
}

export function safeHttpUrl(url: string | null | undefined): string | null {
  if (!url) {
    return null;
  }
  const trimmed = url.trim();
  if (!trimmed) {
    return null;
  }
  try {
    const parsed = new URL(trimmed);
    if ((parsed.protocol === "http:" || parsed.protocol === "https:") && Boolean(parsed.hostname)) {
      return parsed.toString();
    }
    return null;
  } catch {
    return null;
  }
}

export function safeCoverUrl(url: string | null | undefined): string | null {
  return safeHttpUrl(url);
}
