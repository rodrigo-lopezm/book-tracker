import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import App from "../App";
import { BookTrackerApiClient } from "../api/client";
import type {
  BookResponse,
  PaginatedResponse,
  UserBookResponse,
  WorkRankingResponse,
} from "../types/api";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

const DUNE_BOOK: UserBookResponse = {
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
  status: "reading",
  rating: 8,
  rereads: 1,
  notes: "Arrakis atmosphere is unmatched.",
  read_date: "2026-02-01",
};

const MANUAL_ZINE: UserBookResponse = {
  id: 2,
  user_id: "local-user",
  book: {
    isbn: null,
    title: "Indie Poetry Zine",
    authors: ["Elena Vance"],
    genres: ["Poetry"],
    publish_date: "2025",
    work_id: null,
    cover_url: null,
    literary_form: "poetry",
    format: "audiobook",
    page_count: null,
    duration_minutes: 95,
    language: "en",
    publisher: null,
    source: "manual",
    created_by_user_id: "local-user",
  },
  status: "to_read",
  rating: null,
  rereads: 0,
  notes: null,
  read_date: null,
};

const DUNE_WORK_RANKING: WorkRankingResponse = {
  work: {
    id: 42,
    canonical_title: "Dune",
    authors: ["Frank Herbert"],
    genres: ["Science Fiction"],
    first_publish_date: "1965",
    external_key: "openlibrary:/works/OL893415W",
    match_key: "dune|frank herbert",
    literary_form: "novel",
  },
  edition_count: 3,
  tracked_editions: 2,
  best_rating: 9,
  average_rating: 9.5,
  total_rereads: 2,
  isbns: ["9780441172719"],
};

const DUNE_EDITIONS: BookResponse[] = [
  DUNE_BOOK.book,
  {
    ...DUNE_BOOK.book,
    isbn: "9788466353779",
    title: "Dune (Edición en español)",
    language: "es",
    publisher: "Debolsillo",
    format: "hardcover",
    page_count: 784,
  },
];

beforeEach(() => {
  window.localStorage.clear();
  document.documentElement.classList.remove("dark");
});

afterEach(() => {
  cleanup();
});

describe("Increment 6.2 — Library Views, Drawer, Inline Edits & Works Rankings", () => {
  it("toggles between Cover Grid and Sortable Table, persists mode, and triggers server-side sort & pagination", async () => {
    const user = userEvent.setup();
    const requestedUrls: string[] = [];

    const fetchMock = vi.fn<typeof fetch>().mockImplementation(async (input) => {
      const url = String(input);
      requestedUrls.push(url);
      if (url.endsWith("/health")) {
        return jsonResponse({ status: "ok" });
      }
      const parsed = new URL(url);
      const offset = Number(parsed.searchParams.get("offset") ?? "0");
      const page: PaginatedResponse<UserBookResponse> = {
        items: offset === 0 ? [DUNE_BOOK, MANUAL_ZINE] : [MANUAL_ZINE],
        total: 13,
        limit: 12,
        offset,
      };
      return jsonResponse(page);
    });

    const client = new BookTrackerApiClient({
      baseUrl: "http://localhost:8000",
      fetchImpl: fetchMock,
    });

    render(<App client={client} />);
    expect(await screen.findByTestId("book-cover-grid")).toBeInTheDocument();
    expect(screen.getByText("Audiobook · 1h 35m")).toBeInTheDocument();

    // Switch to Sortable Table
    await user.click(screen.getByRole("button", { name: /^table$/i }));
    expect(screen.getByTestId("book-sortable-table")).toBeInTheDocument();
    expect(window.localStorage.getItem("book-tracker-view-mode")).toBe("table");

    // Click Rating column header -> triggers sort_by=rating&sort_dir=desc
    await user.click(screen.getByRole("button", { name: /^rating$/i }));
    await waitFor(() => {
      expect(
        requestedUrls.some(
          (u) => u.includes("sort_by=rating") && u.includes("sort_dir=desc"),
        ),
      ).toBe(true);
    });

    // Click Rating column header again -> flips direction cleanly to asc
    await user.click(screen.getByRole("button", { name: /^rating$/i }));
    await waitFor(() => {
      expect(
        requestedUrls.some(
          (u) => u.includes("sort_by=rating") && u.includes("sort_dir=asc"),
        ),
      ).toBe(true);
    });

    // Click Next pagination button -> triggers offset=12
    await user.click(screen.getByRole("button", { name: /^next$/i }));
    await waitFor(() => {
      expect(requestedUrls.some((u) => u.includes("offset=12"))).toBe(true);
    });
  });

  it("performs optimistic inline half-star rating PATCH and rolls back with error toast on failure", async () => {
    const user = userEvent.setup();
    let patchCalls = 0;
    const patchPayloads: Array<Record<string, unknown>> = [];

    const fetchMock = vi.fn<typeof fetch>().mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.endsWith("/health")) {
        return jsonResponse({ status: "ok" });
      }
      if (init?.method === "PATCH") {
        patchCalls += 1;
        patchPayloads.push(JSON.parse(String(init.body)) as Record<string, unknown>);
        if (patchCalls === 1) {
          return jsonResponse({ ...DUNE_BOOK, rating: 9 });
        }
        return jsonResponse({ detail: "Rate limit exceeded." }, 429);
      }
      return jsonResponse({
        items: [DUNE_BOOK],
        total: 1,
        limit: 12,
        offset: 0,
      });
    });

    const client = new BookTrackerApiClient({
      baseUrl: "http://localhost:8000",
      fetchImpl: fetchMock,
    });

    render(<App client={client} />);
    await screen.findByText("Dune");

    // Happy path: set 4.5 stars (integer 9 on 0-10 scale)
    const fourHalfBtn = screen.getByRole("button", {
      name: /rating for dune: set 4\.5 stars/i,
    });
    await user.click(fourHalfBtn);
    expect(await screen.findByText('Rated "Dune" 4.5/5.')).toBeInTheDocument();
    expect(patchPayloads[0]).toEqual({ rating: 9 });
    expect(
      screen.getByRole("button", { name: /rating for dune: clear 4\.5 star rating/i }),
    ).toHaveAttribute("aria-pressed", "true");

    // Failure path: click 2.5 stars (5) -> 429 triggers rollback back to 4.5 stars + error alert
    const twoHalfBtn = screen.getByRole("button", {
      name: /rating for dune: set 2\.5 stars/i,
    });
    await user.click(twoHalfBtn);
    expect(patchPayloads[1]).toEqual({ rating: 5 });

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(/update failed — reverted/i);
    expect(alert).toHaveTextContent(/429/i);
    expect(
      screen.getByRole("button", { name: /rating for dune: clear 4\.5 star rating/i }),
    ).toHaveAttribute("aria-pressed", "true");
  });

  it("opens detail drawer to edit and delete both ISBN-less and ISBN-backed books via record-ID endpoints", async () => {
    const user = userEvent.setup();
    let booksState: UserBookResponse[] = [DUNE_BOOK, MANUAL_ZINE];
    const patchCalls: Array<{ url: string; body: Record<string, unknown> }> = [];
    const deleteUrls: string[] = [];

    const fetchMock = vi.fn<typeof fetch>().mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.endsWith("/health")) {
        return jsonResponse({ status: "ok" });
      }
      if (init?.method === "PATCH") {
        const match = url.match(/\/api\/books\/records\/(\d+)$/);
        const recordId = match ? Number(match[1]) : -1;
        const body = JSON.parse(String(init.body)) as Partial<UserBookResponse>;
        patchCalls.push({ url, body: body as Record<string, unknown> });
        const existing = booksState.find((b) => b.id === recordId);
        if (!existing) {
          return jsonResponse({ detail: "Not found" }, 404);
        }
        const updated: UserBookResponse = { ...existing, ...body };
        booksState = booksState.map((b) => (b.id === updated.id ? updated : b));
        return jsonResponse(updated);
      }
      if (init?.method === "DELETE") {
        const match = url.match(/\/api\/books\/records\/(\d+)$/);
        const recordId = match ? Number(match[1]) : -1;
        deleteUrls.push(url);
        booksState = booksState.filter((b) => b.id !== recordId);
        return new Response(null, { status: 204 });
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
    await screen.findByText("Dune");

    // Open ISBN-less book drawer -> fully editable and removable via /api/books/records/2
    await user.click(screen.getByRole("button", { name: /view details for indie poetry zine/i }));
    const zineDialog = await screen.findByRole("dialog");
    expect(within(zineDialog).queryByRole("note")).not.toBeInTheDocument();
    const zineNotes = within(zineDialog).getByLabelText(/personal notes/i);
    expect(zineNotes).toBeEnabled();
    await user.type(zineNotes, "Bought at local book fair.");
    await user.click(within(zineDialog).getByRole("button", { name: /save changes/i }));
    expect(
      await screen.findByText('Saved changes to "Indie Poetry Zine".'),
    ).toBeInTheDocument();
    expect(patchCalls[0].url).toBe("http://localhost:8000/api/books/records/2");
    expect(patchCalls[0].body).toMatchObject({ notes: "Bought at local book fair." });

    await user.keyboard("{Escape}");
    await waitFor(() => {
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    });

    // Open Dune drawer -> select 0★, update notes -> Save via /api/books/records/1
    await user.click(screen.getByRole("button", { name: /view details for dune/i }));
    const duneDialog = await screen.findByRole("dialog");
    await user.click(
      within(duneDialog).getByRole("button", { name: /drawer rating: set 0 stars/i }),
    );
    const notesBox = within(duneDialog).getByLabelText(/personal notes/i);
    await user.clear(notesBox);
    await user.type(notesBox, "Reread before watching Part Two.");
    await user.click(within(duneDialog).getByRole("button", { name: /save changes/i }));
    expect(await screen.findByText('Saved changes to "Dune".')).toBeInTheDocument();
    expect(patchCalls[1].url).toBe("http://localhost:8000/api/books/records/1");
    expect(patchCalls[1].body).toMatchObject({
      rating: 0,
      notes: "Reread before watching Part Two.",
    });

    // Two-step confirmed delete via /api/books/records/1
    await user.click(within(duneDialog).getByRole("button", { name: /^remove$/i }));
    await user.click(within(duneDialog).getByRole("button", { name: /confirm remove/i }));
    expect(await screen.findByText('Removed "Dune" from your library.')).toBeInTheDocument();
    expect(deleteUrls).toEqual(["http://localhost:8000/api/books/records/1"]);
    await waitFor(() => {
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    });
    expect(screen.queryByText("Dune")).not.toBeInTheDocument();
  });

  it("loads Works & Rankings tab and lazily fetches + caches editions on expand", async () => {
    const user = userEvent.setup();
    let editionsFetchCount = 0;

    const fetchMock = vi.fn<typeof fetch>().mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/health")) {
        return jsonResponse({ status: "ok" });
      }
      if (url.includes("/api/works/42/editions?tracked_only=true")) {
        editionsFetchCount += 1;
        return jsonResponse(DUNE_EDITIONS);
      }
      if (url.includes("/api/works/rankings")) {
        return jsonResponse({
          items: [DUNE_WORK_RANKING],
          total: 1,
          limit: 10,
          offset: 0,
        });
      }
      return jsonResponse({ items: [DUNE_BOOK], total: 1, limit: 12, offset: 0 });
    });

    const client = new BookTrackerApiClient({
      baseUrl: "http://localhost:8000",
      fetchImpl: fetchMock,
    });

    render(<App client={client} />);
    await screen.findByText("Dune");

    // Click Works nav button (first match is desktop rail)
    const worksNavButtons = screen.getAllByRole("button", { name: /^works$/i });
    await user.click(worksNavButtons[0]);

    expect(await screen.findByText("Works & Rankings")).toBeInTheDocument();
    expect(screen.getByText("#1")).toBeInTheDocument();
    expect(screen.getByText("4.5/5 ★")).toBeInTheDocument();
    expect(screen.getByText("4.75")).toBeInTheDocument();

    const expandBtn = screen.getByRole("button", { name: /2 editions/i });
    await user.click(expandBtn);

    expect(await screen.findByText("Dune (Edición en español)")).toBeInTheDocument();
    expect(editionsFetchCount).toBe(1);

    // Collapse and re-expand -> uses cached editions without another network call
    await user.click(expandBtn);
    await user.click(expandBtn);
    expect(screen.getByText("Dune (Edición en español)")).toBeInTheDocument();
    expect(editionsFetchCount).toBe(1);
  });

  it("renders editorial clothbound placeholders for missing, broken, and 1x1 cover images", async () => {
    const user = userEvent.setup();
    const booksWithCovers: UserBookResponse[] = [
      DUNE_BOOK,
      MANUAL_ZINE,
      {
        ...DUNE_BOOK,
        id: 3,
        book: {
          ...DUNE_BOOK.book,
          isbn: "9780261103573",
          title: "Tiny Pixel Edition",
          cover_url: "https://covers.openlibrary.org/b/id/999999-M.jpg",
        },
      },
    ];

    const fetchMock = vi.fn<typeof fetch>().mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/health")) {
        return jsonResponse({ status: "ok" });
      }
      return jsonResponse({ items: booksWithCovers, total: 3, limit: 12, offset: 0 });
    });

    const client = new BookTrackerApiClient({
      baseUrl: "http://localhost:8000",
      fetchImpl: fetchMock,
    });

    render(<App client={client} />);

    // Null cover_url immediately renders editorial placeholder
    expect(
      await screen.findByRole("img", { name: /placeholder cover for indie poetry zine/i }),
    ).toBeInTheDocument();

    // Simulate network 404/error on Dune cover -> swaps to placeholder
    const duneImg = screen.getByRole("img", { name: /^cover of dune$/i });
    fireEvent.error(duneImg);
    expect(
      screen.getByRole("img", { name: /placeholder cover for dune/i }),
    ).toBeInTheDocument();

    // Simulate Open Library 1x1 blank GIF on Tiny Pixel Edition -> swaps to placeholder
    const tinyImg = screen.getByRole("img", { name: /^cover of tiny pixel edition$/i });
    Object.defineProperty(tinyImg, "naturalWidth", { value: 1, configurable: true });
    Object.defineProperty(tinyImg, "naturalHeight", { value: 1, configurable: true });
    fireEvent.load(tinyImg);
    expect(
      screen.getByRole("img", { name: /placeholder cover for tiny pixel edition/i }),
    ).toBeInTheDocument();

    // Table view renders compact monogram placeholder cleanly too
    await user.click(screen.getByRole("button", { name: /^table$/i }));
    expect(
      screen.getByRole("img", { name: /placeholder cover for indie poetry zine/i }),
    ).toHaveTextContent("I");
  });

  it("keeps detail drawer interactive and closable when opening another book after a delete", async () => {
    const user = userEvent.setup();
    const secondBook: UserBookResponse = {
      ...DUNE_BOOK,
      id: 3,
      book: {
        ...DUNE_BOOK.book,
        isbn: "9780451524935",
        title: "1984",
        authors: ["George Orwell"],
      },
    };
    let booksState: UserBookResponse[] = [DUNE_BOOK, secondBook];

    const fetchMock = vi.fn<typeof fetch>().mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.endsWith("/health")) {
        return jsonResponse({ status: "ok" });
      }
      if (init?.method === "DELETE") {
        booksState = booksState.filter((b) => b.book.isbn !== "9780441172719");
        return new Response(null, { status: 204 });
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
    await screen.findByText("Dune");

    // Delete Dune from the drawer
    await user.click(screen.getByRole("button", { name: /view details for dune/i }));
    const duneDialog = await screen.findByRole("dialog");
    await user.click(within(duneDialog).getByRole("button", { name: /^remove$/i }));
    await user.click(within(duneDialog).getByRole("button", { name: /confirm remove/i }));
    await waitFor(() => {
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    });

    // Open the second book: controls and close button must NOT be stuck disabled
    await user.click(screen.getByRole("button", { name: /view details for 1984/i }));
    const secondDialog = await screen.findByRole("dialog");
    expect(within(secondDialog).getByRole("button", { name: /save changes/i })).toBeEnabled();
    expect(within(secondDialog).getByRole("button", { name: /^remove$/i })).toBeEnabled();

    // 0★ button shows keyboard focus preview
    const zeroBtn = within(secondDialog).getByRole("button", {
      name: /drawer rating: set 0 stars/i,
    });
    fireEvent.focus(zeroBtn);
    expect(zeroBtn.parentElement).toHaveTextContent("0");
    fireEvent.blur(zeroBtn);

    const closeBtn = within(secondDialog).getByRole("button", {
      name: /close details drawer/i,
    });
    expect(closeBtn).toBeEnabled();
    await user.click(closeBtn);
    await waitFor(() => {
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    });
  });

  it("steps back to previous page when moving the last book off page 2 of a filtered shelf and avoids redundant /health calls", async () => {
    const user = userEvent.setup();
    let healthCalls = 0;
    const listRequests: Array<{ status: string | null; offset: number }> = [];

    const page1Book: UserBookResponse = {
      ...DUNE_BOOK,
      id: 10,
      book: { ...DUNE_BOOK.book, isbn: "9780451524935", title: "Page One Book" },
      status: "reading",
    };
    const page2Book: UserBookResponse = {
      ...DUNE_BOOK,
      id: 20,
      book: { ...DUNE_BOOK.book, isbn: "9780441172719", title: "Page Two Solo Book" },
      status: "reading",
    };
    let page2Moved = false;

    const fetchMock = vi.fn<typeof fetch>().mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.endsWith("/health")) {
        healthCalls += 1;
        return jsonResponse({ status: "ok" });
      }
      if (init?.method === "PATCH") {
        page2Moved = true;
        return jsonResponse({ ...page2Book, status: "completed" });
      }
      const parsed = new URL(url);
      const status = parsed.searchParams.get("status");
      const offset = Number(parsed.searchParams.get("offset") ?? "0");
      listRequests.push({ status, offset });

      if (status === "reading") {
        if (!page2Moved) {
          return jsonResponse({
            items: offset === 0 ? [page1Book] : [page2Book],
            total: 13,
            limit: 12,
            offset,
          });
        }
        return jsonResponse({
          items: offset === 0 ? [page1Book] : [],
          total: 12,
          limit: 12,
          offset,
        });
      }
      return jsonResponse({ items: [page1Book], total: 1, limit: 12, offset: 0 });
    });

    const client = new BookTrackerApiClient({
      baseUrl: "http://localhost:8000",
      fetchImpl: fetchMock,
    });

    render(<App client={client} />);
    await screen.findByText("Page One Book");

    // Navigate to Reading shelf, then page 2 (offset=12)
    const readingButtons = screen.getAllByRole("button", { name: /^reading$/i });
    await user.click(readingButtons[0]);
    await screen.findByText("Page One Book");

    await user.click(screen.getByRole("button", { name: /^next$/i }));
    await screen.findByText("Page Two Solo Book");

    // Move the only book on page 2 to "completed" -> should step back to offset=0
    const statusSelect = screen.getByLabelText(/reading status for page two solo book/i);
    await user.selectOptions(statusSelect, "completed");

    expect(await screen.findByText("Page One Book")).toBeInTheDocument();
    expect(listRequests[listRequests.length - 1]).toEqual({ status: "reading", offset: 0 });
    // /health should only have been called once on initial mount
    expect(healthCalls).toBe(1);
  });

  it("edits edition attributes and cover URL inline inside BookDetailDrawer with client-side URL guardrail", async () => {
    const user = userEvent.setup();
    let currentBook: UserBookResponse = DUNE_BOOK;
    const editionPatches: Array<{ url: string; body: Record<string, unknown> }> = [];

    const fetchMock = vi.fn<typeof fetch>().mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.endsWith("/health")) {
        return jsonResponse({ status: "ok" });
      }
      if (init?.method === "PATCH" && url.endsWith("/api/books/records/1/edition")) {
        const body = JSON.parse(String(init.body)) as Record<string, unknown>;
        editionPatches.push({ url, body });
        currentBook = {
          ...currentBook,
          book: {
            ...currentBook.book,
            format: (body.format as UserBookResponse["book"]["format"]) ?? null,
            language: body.language === "Spanish" ? "es" : ((body.language as string | null) ?? null),
            page_count: (body.page_count as number | null) ?? null,
            duration_minutes: (body.duration_minutes as number | null) ?? null,
            publisher: (body.publisher as string | null) ?? null,
            publish_date: (body.publish_date as string | null) ?? null,
            literary_form:
              (body.literary_form as UserBookResponse["book"]["literary_form"]) ?? null,
            genres: (body.genres as string[] | null) ?? null,
            cover_url: (body.cover_url as string | null) ?? null,
          },
        };
        return jsonResponse(currentBook);
      }
      return jsonResponse({
        items: [currentBook],
        total: 1,
        limit: 12,
        offset: 0,
      });
    });

    const client = new BookTrackerApiClient({
      baseUrl: "http://localhost:8000",
      fetchImpl: fetchMock,
    });

    render(<App client={client} />);
    await screen.findByText("Dune");

    // Open drawer and switch edition card into inline edit mode
    await user.click(screen.getByRole("button", { name: /view details for dune/i }));
    const dialog = await screen.findByRole("dialog");
    await user.click(within(dialog).getByRole("button", { name: /edit edition/i }));

    const editionForm = within(dialog).getByRole("form", {
      name: /edit edition attributes/i,
    });

    // Paperback (initial Dune format) shows Pages only, hiding Audio duration
    expect(within(editionForm).getByLabelText(/^pages$/i)).toBeInTheDocument();
    expect(within(editionForm).queryByLabelText(/audio duration/i)).not.toBeInTheDocument();

    // Switching to Audiobook shows Audio duration only, hiding Pages
    const formatSelect = within(editionForm).getByLabelText(/^format$/i);
    await user.selectOptions(formatSelect, "audiobook");
    expect(within(editionForm).queryByLabelText(/^pages$/i)).not.toBeInTheDocument();
    expect(within(editionForm).getByLabelText(/audio duration/i)).toBeInTheDocument();

    // Switching to Unspecified keeps both Pages and Audio duration visible
    await user.selectOptions(formatSelect, "");
    expect(within(editionForm).getByLabelText(/^pages$/i)).toBeInTheDocument();
    expect(within(editionForm).getByLabelText(/audio duration/i)).toBeInTheDocument();

    // Reject javascript: cover URL on the client without hitting the API
    const coverInput = within(editionForm).getByLabelText(/cover url/i);
    await user.clear(coverInput);
    await user.type(coverInput, "javascript:alert(1)");
    await user.click(within(editionForm).getByRole("button", { name: /save edition/i }));
    expect(await within(editionForm).findByRole("alert")).toHaveTextContent(
      /cover url must start with http:\/\/ or https:\/\//i,
    );
    expect(editionPatches).toHaveLength(0);

    // Fill valid Spanish hardcover edition attributes & cover URL
    await user.selectOptions(formatSelect, "hardcover");
    expect(within(editionForm).queryByLabelText(/audio duration/i)).not.toBeInTheDocument();
    const langInput = within(editionForm).getByLabelText(/^language$/i);
    await user.clear(langInput);
    await user.type(langInput, "Spanish");
    const pagesInput = within(editionForm).getByLabelText(/^pages$/i);
    await user.clear(pagesInput);
    await user.type(pagesInput, "512");
    const publisherInput = within(editionForm).getByLabelText(/^publisher$/i);
    await user.clear(publisherInput);
    await user.type(publisherInput, "Debolsillo");
    const publishedInput = within(editionForm).getByLabelText(/^published$/i);
    await user.clear(publishedInput);
    await user.type(publishedInput, "2020");
    await user.click(within(editionForm).getByRole("button", { name: /^fantasy$/i }));
    await user.clear(coverInput);
    await user.type(coverInput, "https://example.com/dune-es.jpg");

    await user.click(within(editionForm).getByRole("button", { name: /save edition/i }));

    expect(
      await screen.findByText('Updated edition details for "Dune".'),
    ).toBeInTheDocument();

    expect(editionPatches).toHaveLength(1);
    expect(editionPatches[0].url).toBe("http://localhost:8000/api/books/records/1/edition");
    expect(editionPatches[0].body).toEqual({
      format: "hardcover",
      language: "Spanish",
      page_count: 512,
      publisher: "Debolsillo",
      publish_date: "2020",
      genres: ["Science Fiction", "Fantasy"],
      cover_url: "https://example.com/dune-es.jpg",
    });
    expect(editionPatches[0].body).not.toHaveProperty("duration_minutes");
    expect(editionPatches[0].body).not.toHaveProperty("literary_form");
    expect(editionPatches[0].body).not.toHaveProperty("title");
    expect(editionPatches[0].body).not.toHaveProperty("authors");
    expect(editionPatches[0].body).not.toHaveProperty("isbn");

    // Edit form closes back to read-only view showing updated edition values
    expect(
      within(dialog).queryByRole("form", { name: /edit edition attributes/i }),
    ).not.toBeInTheDocument();
    expect(within(dialog).getByText("Hardcover")).toBeInTheDocument();
    expect(within(dialog).getByText("512 pages")).toBeInTheDocument();
    expect(within(dialog).getByText("Debolsillo")).toBeInTheDocument();
    expect(within(dialog).getByText("2020")).toBeInTheDocument();
    expect(within(dialog).getByText("ES · Open Library")).toBeInTheDocument();
    expect(within(dialog).getByText("Fantasy")).toBeInTheDocument();
  });
});
