/** Strip hyphens and spaces and uppercase trailing 'X' for ISBN validation. */
export function cleanIsbn(raw: string): string {
  return raw.replace(/[\s-]+/g, "").toUpperCase();
}

/** Local modulo-11 (ISBN-10) and modulo-10 (ISBN-13) validator mirroring src/core/utils.py. */
export function validateIsbn(raw: string): boolean {
  const cleaned = cleanIsbn(raw);
  if (/^\d{9}[\dX]$/.test(cleaned)) {
    let total = 0;
    for (let i = 0; i < 10; i += 1) {
      const ch = cleaned[i];
      const digit = ch === "X" ? 10 : Number.parseInt(ch, 10);
      total += digit * (10 - i);
    }
    return total % 11 === 0;
  }

  if (/^\d{13}$/.test(cleaned)) {
    let total = 0;
    for (let i = 0; i < 13; i += 1) {
      const digit = Number.parseInt(cleaned[i], 10);
      total += digit * (i % 2 === 0 ? 1 : 3);
    }
    return total % 10 === 0;
  }

  return false;
}

/** Validate an optional cover URL strictly as http:// or https:// with a hostname. */
export function isValidHttpUrl(raw: string): boolean {
  const trimmed = raw.trim();
  if (!trimmed) {
    return true;
  }
  try {
    const parsed = new URL(trimmed);
    return (parsed.protocol === "http:" || parsed.protocol === "https:") && Boolean(parsed.hostname);
  } catch {
    return false;
  }
}
