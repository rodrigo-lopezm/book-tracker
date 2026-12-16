/** Strip spaces, ASCII hyphens, and Unicode dashes and uppercase trailing 'X' for ISBN validation. */
export function cleanIsbn(raw: string): string {
  return raw.replace(/[\s\-\u2010-\u2015\u2212]+/g, "").toUpperCase();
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

  if (/^(978|979)\d{10}$/.test(cleaned)) {
    let total = 0;
    for (let i = 0; i < 13; i += 1) {
      const digit = Number.parseInt(cleaned[i], 10);
      total += digit * (i % 2 === 0 ? 1 : 3);
    }
    return total % 10 === 0;
  }

  return false;
}

/** Convert a valid ISBN-10 or ISBN-13 to canonical 13-digit ISBN-13, or null if invalid. */
export function toIsbn13(raw: string): string | null {
  const cleaned = cleanIsbn(raw);
  if (!validateIsbn(cleaned)) {
    return null;
  }
  if (cleaned.length === 13) {
    return cleaned;
  }
  const core = `978${cleaned.slice(0, 9)}`;
  let total = 0;
  for (let i = 0; i < 12; i += 1) {
    total += Number.parseInt(core[i], 10) * (i % 2 === 0 ? 1 : 3);
  }
  const check = (10 - (total % 10)) % 10;
  return `${core}${check}`;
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
