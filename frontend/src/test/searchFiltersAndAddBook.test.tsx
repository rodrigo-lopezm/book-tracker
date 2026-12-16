import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import App from "../App";
import { BookTrackerApiClient } from "../api/client";
import type { BookLookupResponse, UserBookResponse } from "../types/api";
import { cleanIsbn, isValidHttpUrl, validateIsbn } from "../utils/isbn";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

const DUNE_RECORD: UserBookResponse = {
  id: 1,
  user_id: "local-user",
  book: {
    isbn: "9780441172719",
    title: "Dune",
    authors: ["Frank Herbert"],
    genres: ["Science Fiction"],
    publish_date: "1965",
    work_id: "openlibrary:/works/OL893415W",
    cover_url: "https://covers.openlibrary.org/b/id/101-M.jpg",
    literary_form: "novel",
    format: "paperback",
    page_count: 412,
    duration_minutes: null,
    language: "en",
    publisher: "Ace",
    source: "open_library",
    created_by_user_id: null,
  },
  status: "completed",
  rating: 9,
  rereads: 1,
  notes: "Desert classic.",
  read_date: "2026-01-10",
};

const LOOKUP_HIT: BookLookupResponse = {
  book: {
    isbn: "9780451524935",
    title: "1984",
    authors: ["George Orwell"],
    genres: ["Classics", "Science Fiction"],
    publish_date: "1949",
    work_id: "openlibrary:/works/OL1168083W",
    cover_url: "https://covers.openlibrary.org/b/id/202-M.jpg",
    literary_form: "novel",
    format: "paperback",
    page_count: 328,
    duration_minutes: null,
    language: "en",
    publisher: "Signet Classic",
    source: "open_library",
    created_by_user_id: null,
  },
  in_local_catalog: false,
  already_tracked: false,
  existing_record: null,
};

beforeEach(() => {
  window.localStorage.clear();
  document.documentElement.classList.remove("dark");
});

afterEach(() => {
  cleanup();
});

describe("frontend ISBN and URL helpers", () => {
  it("validates ISBN-10, ISBN-13, hyphenated inputs, and rejects bad checksums", () => {
    expect(cleanIsbn(" 0-441-17271-7 ")).toBe("0441172717");
    expect(validateIsbn("0-441-17271-7")).toBe(true);
    expect(validateIsbn("978-0-441-17271-9")).toBe(true);
    expect(validateIsbn("080442957X")).toBe(true);
    expect(validateIsbn("9780441172710")).toBe(false);
    expect(validateIsbn("not-an-isbn")).toBe(false);
  });

  it("allows blank or http/https cover URLs and rejects unsafe schemes", () => {
    expect(isValidHttpUrl("")).toBe(true);
    expect(isValidHttpUrl("https://example.com/cover.jpg")).toBe(true);
    expect(isValidHttpUrl("http://example.com/cover.png")).toBe(true);
    expect(isValidHttpUrl("javascript:alert(1)")).toBe(false);
    expect(isValidHttpUrl("ftp://example.com/cover.jpg")).toBe(false);
  });
});

describe("Increment 6.3 — Reactive Search, Combined Filters & Add-Book Flow", () => {
  it("debounces reactive search, combines server-side filters, and resets via Clear filters", async () => {
    const user = userEvent.setup();
    const listUrls: URL[] = [];

    const fetchMock = vi.fn<typeof fetch>().mockImplementation(async (input) => {
      const url = new URL(String(input));
      if (url.pathname === "/health") {
        return jsonResponse({ status: "ok" });
      }
      if (url.pathname === "/api/works/rankings") {
        return jsonResponse({ items: [], total: 0, limit: 10, offset: 0 });
      }
      if (url.pathname === "/api/books") {
        listUrls.push(url);
        return jsonResponse({
          items: [DUNE_RECORD],
          total: 1,
          limit: 12,
          offset: 0,
        });
      }
      return jsonResponse({ detail: "Not found" }, 404);
    });

    const client = new BookTrackerApiClient({
      baseUrl: "http://localhost:8000",
      fetchImpl: fetchMock,
    });

    render(<App client={client} />);
    expect(await screen.findByText("Dune")).toBeInTheDocument();

    // Switch to Works, then type in search -> auto-switches to Library & sends debounced q
    await user.click(screen.getAllByRole("button", { name: /^works$/i })[0]);
    expect(await screen.findByText("Works & Rankings")).toBeInTheDocument();

    const searchInput = screen.getByRole("searchbox", {
      name: /search books, authors, or isbns/i,
    });
    await user.type(searchInput, "9780441");

    await waitFor(
      () => {
        expect(listUrls.some((u) => u.searchParams.get("q") === "9780441")).toBe(true);
      },
      { timeout: 1500 },
    );

    // Filter panel starts collapsed to keep the header compact
    expect(screen.queryByLabelText(/filter by genre/i)).not.toBeInTheDocument();
    const filterToggle = screen.getByRole("button", { name: /^filters/i });
    expect(filterToggle).toHaveAttribute("aria-expanded", "false");
    await user.click(filterToggle);
    expect(filterToggle).toHaveAttribute("aria-expanded", "true");

    // Apply combined filters: Genre, interactive Min Rating (4.5★ -> 9), Format, Literary Form, Status, Author
    await user.selectOptions(screen.getByLabelText(/filter by genre/i), "Science Fiction");
    await user.click(
      screen.getByRole("button", { name: /filter by minimum rating: set 4\.5 stars/i }),
    );
    expect(screen.getByTestId("min-rating-readout")).toHaveTextContent("≥ 4.5 ★");
    await user.selectOptions(screen.getByLabelText(/filter by format/i), "paperback");
    await user.selectOptions(screen.getByLabelText(/filter by literary form/i), "novel");
    await user.selectOptions(screen.getByLabelText(/filter by reading status/i), "completed");
    await user.type(screen.getByLabelText(/filter by author/i), "Herbert");

    await waitFor(
      () => {
        const lastUrl = listUrls[listUrls.length - 1];
        expect(lastUrl.searchParams.get("q")).toBe("9780441");
        expect(lastUrl.searchParams.get("genre")).toBe("Science Fiction");
        expect(lastUrl.searchParams.get("min_rating")).toBe("9");
        expect(lastUrl.searchParams.get("format")).toBe("paperback");
        expect(lastUrl.searchParams.get("literary_form")).toBe("novel");
        expect(lastUrl.searchParams.get("status")).toBe("completed");
        expect(lastUrl.searchParams.get("author")).toBe("Herbert");
      },
      { timeout: 1500 },
    );

    // Collapse menu -> active filter chips stay visible and individually removable
    await user.click(filterToggle);
    expect(screen.queryByLabelText(/filter by genre/i)).not.toBeInTheDocument();
    const minRatingChip = screen.getByRole("button", { name: /remove filter: ≥ 4\.5 ★/i });
    expect(minRatingChip).toBeInTheDocument();

    // Clear filters button shows active count (7) and resets everything
    const clearBtn = screen.getByRole("button", { name: /clear filters \(7\)/i });
    await user.click(clearBtn);

    await waitFor(() => {
      const lastUrl = listUrls[listUrls.length - 1];
      expect(lastUrl.searchParams.has("q")).toBe(false);
      expect(lastUrl.searchParams.has("genre")).toBe(false);
      expect(lastUrl.searchParams.has("min_rating")).toBe(false);
      expect(lastUrl.searchParams.has("format")).toBe(false);
      expect(lastUrl.searchParams.has("literary_form")).toBe(false);
      expect(lastUrl.searchParams.has("status")).toBe(false);
      expect(lastUrl.searchParams.has("author")).toBe(false);
    });
  });

  it("adds a book via ISBN lookup preview and handles invalid ISBN client-side", async () => {
    const user = userEvent.setup();
    let booksState: UserBookResponse[] = [DUNE_RECORD];
    let lookupCalls = 0;
    const postPayloads: Array<Record<string, unknown>> = [];

    const fetchMock = vi.fn<typeof fetch>().mockImplementation(async (input, init) => {
      const url = new URL(String(input));
      if (url.pathname === "/health") {
        return jsonResponse({ status: "ok" });
      }
      if (url.pathname.startsWith("/api/books/lookup/")) {
        lookupCalls += 1;
        return jsonResponse(LOOKUP_HIT);
      }
      if (url.pathname === "/api/books" && init?.method === "POST") {
        const body = JSON.parse(String(init.body)) as Record<string, unknown>;
        postPayloads.push(body);
        const created: UserBookResponse = {
          id: 2,
          user_id: "local-user",
          book: LOOKUP_HIT.book,
          status: (body.status as UserBookResponse["status"]) ?? "to_read",
          rating: (body.rating as number | null) ?? null,
          rereads: 0,
          notes: (body.notes as string | null) ?? null,
          read_date: null,
        };
        booksState = [...booksState, created];
        return jsonResponse(created, 201);
      }
      if (url.pathname === "/api/books") {
        return jsonResponse({
          items: booksState,
          total: booksState.length,
          limit: 12,
          offset: 0,
        });
      }
      return jsonResponse({ detail: "Not found" }, 404);
    });

    const client = new BookTrackerApiClient({
      baseUrl: "http://localhost:8000",
      fetchImpl: fetchMock,
    });

    render(<App client={client} />);
    await screen.findByText("Dune");

    await user.click(screen.getByRole("button", { name: /add book/i }));
    const dialog = await screen.findByRole("dialog", { name: /add a book/i });

    // Invalid ISBN rejected locally without calling lookup endpoint
    const isbnInput = within(dialog).getByLabelText(/isbn-10 or isbn-13/i);
    await user.type(isbnInput, "12345");
    await user.click(within(dialog).getByRole("button", { name: /^lookup$/i }));
    expect(within(dialog).getByRole("alert")).toHaveTextContent(/valid 10- or 13-digit isbn/i);
    expect(lookupCalls).toBe(0);

    // Valid ISBN -> lookup preview -> track book
    await user.clear(isbnInput);
    await user.type(isbnInput, "978-0-451-52493-5");
    await user.click(within(dialog).getByRole("button", { name: /^lookup$/i }));

    expect(await within(dialog).findByText("1984")).toBeInTheDocument();
    expect(within(dialog).getByText("George Orwell")).toBeInTheDocument();
    expect(lookupCalls).toBe(1);

    await user.selectOptions(within(dialog).getByLabelText(/shelf status/i), "completed");
    await user.click(
      within(dialog).getByRole("button", { name: /new book rating: set 4\.5 stars/i }),
    );
    await user.click(within(dialog).getByRole("button", { name: /add to library/i }));

    expect(await screen.findByText('Added "1984" to your library.')).toBeInTheDocument();
    expect(postPayloads[0]).toMatchObject({
      isbn: "9780451524935",
      status: "completed",
      rating: 9,
    });
    expect(await screen.findByText("1984")).toBeInTheDocument();
  });

  it("falls back to manual entry on ISBN 404 and supports ISBN-less manual creation", async () => {
    const user = userEvent.setup();
    let booksState: UserBookResponse[] = [];
    const postPayloads: Array<Record<string, unknown>> = [];

    const fetchMock = vi.fn<typeof fetch>().mockImplementation(async (input, init) => {
      const url = new URL(String(input));
      if (url.pathname === "/health") {
        return jsonResponse({ status: "ok" });
      }
      if (url.pathname.startsWith("/api/books/lookup/")) {
        return jsonResponse({ detail: "Not found" }, 404);
      }
      if (url.pathname === "/api/books" && init?.method === "POST") {
        const body = JSON.parse(String(init.body)) as Record<string, unknown>;
        postPayloads.push(body);
        const created: UserBookResponse = {
          id: 9,
          user_id: "local-user",
          book: {
            isbn: (body.isbn as string | null) ?? null,
            title: String(body.title),
            authors: (body.authors as string[]) ?? [],
            genres: (body.genres as string[] | null) ?? null,
            publish_date: (body.publish_date as string | null) ?? null,
            work_id: null,
            cover_url: (body.cover_url as string | null) ?? null,
            literary_form: (body.literary_form as UserBookResponse["book"]["literary_form"]) ?? null,
            format: (body.format as UserBookResponse["book"]["format"]) ?? null,
            page_count: (body.page_count as number | null) ?? null,
            duration_minutes: (body.duration_minutes as number | null) ?? null,
            language: (body.language as string | null) ?? null,
            publisher: (body.publisher as string | null) ?? null,
            source: "manual",
            created_by_user_id: "local-user",
          },
          status: (body.status as UserBookResponse["status"]) ?? "to_read",
          rating: (body.rating as number | null) ?? null,
          rereads: 0,
          notes: (body.notes as string | null) ?? null,
          read_date: null,
        };
        booksState = [...booksState, created];
        return jsonResponse(created, 201);
      }
      return jsonResponse({
        items: booksState,
        total: booksState.length,
        limit: 12,
        offset: 0,
      });
    });

    const client = new BookTrackerApiClient({
      baseUrl: "http://localhost:8000",
      fetchImpl: fetchMock,
    });

    render(<App client={client} />);
    expect(await screen.findByText("No books on this shelf yet")).toBeInTheDocument();

    // Open via empty-state CTA
    await user.click(screen.getByRole("button", { name: /add your first book/i }));
    const dialog = await screen.findByRole("dialog", { name: /add a book/i });

    // Valid ISBN returns 404 -> drops into Manual tab with ISBN prefilled & notice shown
    await user.type(within(dialog).getByLabelText(/isbn-10 or isbn-13/i), "9780441172719");
    await user.click(within(dialog).getByRole("button", { name: /^lookup$/i }));

    expect(await within(dialog).findByRole("note")).toHaveTextContent(/no metadata was found/i);
    expect(within(dialog).getByLabelText(/isbn \(optional\)/i)).toHaveValue("9780441172719");

    // Clear ISBN to test ISBN-less manual creation with audiobook duration
    await user.clear(within(dialog).getByLabelText(/isbn \(optional\)/i));
    await user.type(within(dialog).getByLabelText(/title \*/i), "Handmade Essay Collection");
    await user.type(within(dialog).getByLabelText(/author\(s\)/i), "Ada Lovelace, Jane Doe");
    await user.selectOptions(within(dialog).getByLabelText(/^format$/i), "audiobook");
    await user.selectOptions(within(dialog).getByLabelText(/literary form/i), "essay");
    await user.click(within(dialog).getByRole("button", { name: "Technology" }));
    await user.type(
      within(dialog).getByLabelText(/cover image url/i),
      "https://example.com/essay-cover.jpg",
    );
    await user.type(within(dialog).getByLabelText(/duration \(minutes\)/i), "185");
    await user.click(within(dialog).getByRole("button", { name: /add to library/i }));

    expect(
      await screen.findByText('Added "Handmade Essay Collection" to your library.'),
    ).toBeInTheDocument();
    expect(postPayloads[0]).toMatchObject({
      isbn: null,
      title: "Handmade Essay Collection",
      authors: ["Ada Lovelace", "Jane Doe"],
      genres: ["Technology"],
      format: "audiobook",
      literary_form: "essay",
      duration_minutes: 185,
      page_count: null,
      cover_url: "https://example.com/essay-cover.jpg",
    });
    expect(await screen.findByText("Handmade Essay Collection")).toBeInTheDocument();
  });

  it("clears the 404 fallback notice on tab switch and shows Updated toast on 200 OK manual upsert", async () => {
    const user = userEvent.setup();
    let booksState: UserBookResponse[] = [DUNE_RECORD];

    const fetchMock = vi.fn<typeof fetch>().mockImplementation(async (input, init) => {
      const url = new URL(String(input));
      if (url.pathname === "/health") {
        return jsonResponse({ status: "ok" });
      }
      if (url.pathname.startsWith("/api/books/lookup/")) {
        return jsonResponse({ detail: "Not found" }, 404);
      }
      if (url.pathname === "/api/books" && init?.method === "POST") {
        const updated: UserBookResponse = { ...DUNE_RECORD, notes: "Updated via manual form" };
        booksState = [updated];
        return jsonResponse(updated, 200);
      }
      if (url.pathname === "/api/books") {
        return jsonResponse({
          items: booksState,
          total: booksState.length,
          limit: 12,
          offset: 0,
        });
      }
      return jsonResponse({ detail: "Not found" }, 404);
    });

    const client = new BookTrackerApiClient({
      baseUrl: "http://localhost:8000",
      fetchImpl: fetchMock,
    });

    render(<App client={client} />);
    expect(await screen.findByText("Dune")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /add book/i }));
    const dialog = await screen.findByRole("dialog", { name: /add a book/i });

    // Trigger 404 fallback notice in Manual tab
    await user.type(within(dialog).getByLabelText(/isbn-10 or isbn-13/i), "9780441172719");
    await user.click(within(dialog).getByRole("button", { name: /^lookup$/i }));
    expect(await within(dialog).findByRole("note")).toHaveTextContent(/no metadata was found/i);

    // Switching back to By ISBN and then Manual clears the stale 404 notice (L1)
    await user.click(within(dialog).getByRole("tab", { name: /by isbn/i }));
    await user.click(within(dialog).getByRole("tab", { name: /manual \/ no isbn/i }));
    expect(within(dialog).queryByRole("note")).not.toBeInTheDocument();

    // Submitting manual entry with an already-tracked ISBN returning 200 OK shows Updated toast (M2)
    await user.type(within(dialog).getByLabelText(/title \*/i), "Dune");
    await user.click(within(dialog).getByRole("button", { name: /add to library/i }));

    expect(await screen.findByText('Updated "Dune" in your library.')).toBeInTheDocument();
  });

  it("explains 503 upstream provider outages clearly and offers manual entry switch", async () => {
    const user = userEvent.setup();
    const fetchMock = vi.fn<typeof fetch>().mockImplementation(async (input) => {
      const url = new URL(String(input));
      if (url.pathname === "/health") {
        return jsonResponse({ status: "ok" });
      }
      if (url.pathname.startsWith("/api/books/lookup/")) {
        return jsonResponse(
          {
            detail:
              "External catalog lookup is temporarily unavailable (Open Library returned HTTP 503.) Please try again shortly or enter the book manually.",
          },
          503,
        );
      }
      return jsonResponse({ items: [], total: 0, limit: 12, offset: 0 });
    });

    const client = new BookTrackerApiClient({
      baseUrl: "http://localhost:8000",
      fetchImpl: fetchMock,
    });

    render(<App client={client} />);
    await screen.findByText("No books on this shelf yet");

    await user.click(screen.getByRole("button", { name: /add your first book/i }));
    const dialog = await screen.findByRole("dialog", { name: /add a book/i });

    await user.type(within(dialog).getByLabelText(/isbn-10 or isbn-13/i), "9780441172719");
    await user.click(within(dialog).getByRole("button", { name: /^lookup$/i }));

    // Stays on ISBN tab with clear 503 reason instead of claiming "not found"
    const alert = await within(dialog).findByRole("alert");
    expect(alert).toHaveTextContent(/temporarily unavailable/i);
    expect(alert).toHaveTextContent(/Open Library returned HTTP 503/i);

    // User can opt into Manual mode with ISBN prefilled
    await user.click(within(alert).getByRole("button", { name: /enter details manually instead/i }));
    expect(within(dialog).getByRole("note")).toHaveTextContent(/external lookup was unavailable/i);
    expect(within(dialog).getByLabelText(/isbn \(optional\)/i)).toHaveValue("9780441172719");
  });
});
