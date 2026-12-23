import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { App } from "../App";
import { BookTrackerApiClient } from "../api/client";
import { ImportExportModal } from "../components/ImportExportModal";
import { ShelfManagerModal } from "../components/ShelfManagerModal";
import type {
  BookQuoteResponse,
  ShelfResponse,
  UserBookResponse,
} from "../types/api";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(status === 204 ? null : JSON.stringify(body), {
    status,
    headers: status === 204 ? {} : { "Content-Type": "application/json" },
  });
}

const SHELF_OWNED: ShelfResponse = {
  id: 1,
  name: "Owned",
  slug: "owned",
  color: "sage",
  book_count: 1,
  created_at: "2026-04-01T00:00:00Z",
};

const SHELF_BOOK_CLUB: ShelfResponse = {
  id: 2,
  name: "Book Club",
  slug: "book-club",
  color: "plum",
  book_count: 0,
  created_at: "2026-04-02T00:00:00Z",
};

const DUNE_BOOK: UserBookResponse = {
  id: 1,
  user_id: "local",
  status: "completed",
  rating: 10,
  rereads: 1,
  notes: "Masterpiece.",
  read_date: "2026-03-10",
  lent_to: "Alex",
  lent_date: "2026-04-01",
  shelves: [SHELF_OWNED],
  book: {
    isbn: "9780441172719",
    title: "Dune",
    authors: ["Frank Herbert"],
    genres: ["Science Fiction"],
    publish_date: "1965-08-01",
    work_id: "/works/OL893415W",
    cover_url: null,
    literary_form: "novel",
    format: "paperback",
    page_count: 412,
    duration_minutes: null,
    language: "en",
    publisher: "Ace Books",
    source: "open_library",
    created_by_user_id: null,
  },
};

const HOBBIT_BOOK: UserBookResponse = {
  id: 2,
  user_id: "local",
  status: "to_read",
  rating: null,
  rereads: 0,
  notes: null,
  read_date: null,
  lent_to: null,
  lent_date: null,
  shelves: [],
  book: {
    isbn: "9780547928227",
    title: "The Hobbit",
    authors: ["J.R.R. Tolkien"],
    genres: ["Fantasy"],
    publish_date: "1937",
    work_id: null,
    cover_url: null,
    literary_form: "novel",
    format: "hardcover",
    page_count: 310,
    duration_minutes: null,
    language: "en",
    publisher: "Houghton Mifflin",
    source: "open_library",
    created_by_user_id: null,
  },
};

describe("Milestone 11.2 — Custom Shelves, Physical Lending & Favorite Quotes", () => {
  it("manages custom shelves inside portaled ShelfManagerModal (create, rename, delete)", async () => {
    const user = userEvent.setup();
    let shelves: ShelfResponse[] = [SHELF_OWNED];

    const fetchMock = vi.fn<typeof fetch>().mockImplementation(async (input, init) => {
      const url = String(input);
      const method = init?.method ?? "GET";
      if (url.endsWith("/api/shelves") && method === "GET") {
        return jsonResponse({ items: shelves });
      }
      if (url.endsWith("/api/shelves") && method === "POST") {
        const body = JSON.parse(String(init?.body)) as { name: string; color?: ShelfResponse["color"] };
        const created: ShelfResponse = {
          id: 9,
          name: body.name,
          slug: body.name.toLowerCase().replace(/\s+/g, "-"),
          color: body.color ?? "sage",
          book_count: 0,
          created_at: "2026-04-03T00:00:00Z",
        };
        shelves = [...shelves, created];
        return jsonResponse(created, 201);
      }
      if (url.endsWith("/api/shelves/1") && method === "PATCH") {
        const body = JSON.parse(String(init?.body)) as { name?: string; color?: ShelfResponse["color"] };
        shelves = shelves.map((s) =>
          s.id === 1 ? { ...s, name: body.name ?? s.name, color: body.color ?? s.color } : s,
        );
        return jsonResponse(shelves[0]);
      }
      if (url.endsWith("/api/shelves/9") && method === "DELETE") {
        shelves = shelves.filter((s) => s.id !== 9);
        return jsonResponse(null, 204);
      }
      return jsonResponse({ detail: "Not found" }, 404);
    });

    const client = new BookTrackerApiClient({
      baseUrl: "http://localhost:8000",
      fetchImpl: fetchMock,
    });
    const onShelvesUpdated = vi.fn();

    const { rerender } = render(
      <ShelfManagerModal
        open={true}
        client={client}
        shelves={shelves}
        onShelvesUpdated={onShelvesUpdated}
        onClose={vi.fn()}
      />,
    );

    const dialog = screen.getByRole("dialog", { name: /custom shelves & tags/i });
    expect(dialog.parentElement?.parentElement).toBe(document.body);

    // Create a new shelf
    await user.type(within(dialog).getByLabelText(/create a shelf/i), "Wishlist");
    await user.click(within(dialog).getByRole("radio", { name: /ocean/i }));
    await user.click(within(dialog).getByRole("button", { name: /^add$/i }));

    await waitFor(() => {
      expect(onShelvesUpdated).toHaveBeenCalledWith(
        expect.arrayContaining([expect.objectContaining({ name: "Wishlist", color: "ocean" })]),
      );
    });

    // Re-render with updated shelves, rename Owned -> Physical, then delete Wishlist
    rerender(
      <ShelfManagerModal
        open={true}
        client={client}
        shelves={shelves}
        onShelvesUpdated={onShelvesUpdated}
        onClose={vi.fn()}
      />,
    );

    await user.click(within(dialog).getByRole("button", { name: /edit shelf owned/i }));
    const renameInput = within(dialog).getByLabelText(/rename shelf owned/i);
    await user.clear(renameInput);
    await user.type(renameInput, "Physical");
    await user.click(within(dialog).getByRole("button", { name: /^save$/i }));

    await waitFor(() => {
      expect(onShelvesUpdated).toHaveBeenCalledWith(
        expect.arrayContaining([expect.objectContaining({ id: 1, name: "Physical" })]),
      );
    });

    await user.click(within(dialog).getByRole("button", { name: /delete shelf wishlist/i }));
    await waitFor(() => {
      expect(shelves.some((s) => s.id === 9)).toBe(false);
    });
  });

  it("filters by custom shelf & lent-out toggle, and updates shelves, lending & quotes in BookDetailDrawer", async () => {
    const user = userEvent.setup();
    let shelves: ShelfResponse[] = [SHELF_OWNED, SHELF_BOOK_CLUB];
    let books: UserBookResponse[] = [DUNE_BOOK, HOBBIT_BOOK];
    let quotes: BookQuoteResponse[] = [
      {
        id: 101,
        user_book_id: 1,
        quote_text: "Fear is the mind-killer.",
        page_number: 19,
        chapter: "Chapter 1",
        note: "Litany against fear",
        created_at: "2026-04-01T00:00:00Z",
      },
    ];
    const bookListUrls: string[] = [];

    const fetchMock = vi.fn<typeof fetch>().mockImplementation(async (input, init) => {
      const url = String(input);
      const method = init?.method ?? "GET";
      if (url.endsWith("/api/auth/me")) {
        return jsonResponse({
          auth_enabled: false,
          authenticated: true,
          providers: [],
          user: null,
        });
      }
      if (url.endsWith("/health")) {
        return jsonResponse({ status: "ok" });
      }
      if (url.includes("/api/goals/")) {
        return jsonResponse({ year: 2026, has_goal: false, goal: null });
      }
      if (url.includes("/api/system/updates")) {
        return jsonResponse({
          current_version: "1.1.0",
          latest_version: null,
          update_available: false,
          check_enabled: false,
          status: "disabled",
          release_url: null,
          published_at: null,
          checked_at: null,
          can_trigger_update: false,
          error_message: null,
        });
      }
      if (url.endsWith("/api/shelves") && method === "GET") {
        return jsonResponse({ items: shelves });
      }
      if (url.endsWith("/api/shelves") && method === "POST") {
        const body = JSON.parse(String(init?.body)) as { name: string };
        const created: ShelfResponse = {
          id: 3,
          name: body.name,
          slug: body.name.toLowerCase().replace(/\s+/g, "-"),
          color: "sage",
          book_count: 0,
          created_at: "2026-04-03T00:00:00Z",
        };
        shelves = [...shelves, created];
        return jsonResponse(created, 201);
      }
      if (url.endsWith("/api/books/records/1/shelves") && method === "PUT") {
        const body = JSON.parse(String(init?.body)) as { shelf_ids: number[] };
        const matched = shelves.filter((s) => body.shelf_ids.includes(s.id));
        books = books.map((b) => (b.id === 1 ? { ...b, shelves: matched } : b));
        return jsonResponse(books[0]);
      }
      if (url.endsWith("/api/books/records/1") && method === "PATCH") {
        const body = JSON.parse(String(init?.body)) as Partial<UserBookResponse>;
        books = books.map((b) => (b.id === 1 ? { ...b, ...body } : b));
        return jsonResponse(books[0]);
      }
      if (url.endsWith("/api/books/records/1/sessions") && method === "GET") {
        return jsonResponse({
          items: [],
          progress: {
            session_count: 0,
            latest_page: null,
            latest_chapter: null,
            total_pages_logged: 0,
            total_minutes_logged: 0,
            last_session_date: null,
            progress_percent: null,
          },
        });
      }
      if (url.endsWith("/api/books/records/1/quotes") && method === "GET") {
        return jsonResponse({ items: quotes });
      }
      if (url.endsWith("/api/books/records/1/quotes") && method === "POST") {
        const body = JSON.parse(String(init?.body)) as {
          quote_text: string;
          page_number?: number | null;
          chapter?: string | null;
          note?: string | null;
        };
        const created: BookQuoteResponse = {
          id: 102,
          user_book_id: 1,
          quote_text: body.quote_text,
          page_number: body.page_number ?? null,
          chapter: body.chapter ?? null,
          note: body.note ?? null,
          created_at: "2026-04-03T00:00:00Z",
        };
        quotes = [created, ...quotes];
        return jsonResponse(created, 201);
      }
      if (url.endsWith("/api/books/records/1/quotes/101") && method === "DELETE") {
        quotes = quotes.filter((q) => q.id !== 101);
        return jsonResponse(null, 204);
      }
      if (url.includes("/api/books?")) {
        bookListUrls.push(url);
        const parsed = new URL(url);
        const shelfFilter = parsed.searchParams.get("shelf");
        const lentFilter = parsed.searchParams.get("lent");
        let filtered = books;
        if (shelfFilter) {
          filtered = filtered.filter((b) => (b.shelves ?? []).some((s) => s.slug === shelfFilter));
        }
        if (lentFilter === "true") {
          filtered = filtered.filter((b) => Boolean(b.lent_to));
        }
        return jsonResponse({
          items: filtered,
          total: filtered.length,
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
    await screen.findByRole("heading", { name: "Dune" });

    // Dune card shows Lent badge and Owned shelf chip
    expect(screen.getByText("Lent")).toBeInTheDocument();
    expect(screen.getByText("Owned")).toBeInTheDocument();

    // Expand filters and filter by Custom Shelf + Lent out only
    await user.click(screen.getByRole("button", { name: /filters/i }));
    await user.selectOptions(screen.getByLabelText(/filter by custom shelf/i), "owned");
    await user.click(screen.getByLabelText(/lent out only/i));

    await waitFor(() => {
      expect(
        bookListUrls.some((u) => u.includes("shelf=owned") && u.includes("lent=true")),
      ).toBe(true);
    });
    expect(screen.queryByRole("heading", { name: "The Hobbit" })).not.toBeInTheDocument();

    // Open BookDetailDrawer for Dune
    await user.click(screen.getByRole("button", { name: /view details for dune/i }));
    const dialog = await screen.findByRole("dialog");

    // Existing quote loads inside drawer
    expect(await within(dialog).findByText("Fear is the mind-killer.")).toBeInTheDocument();

    // Add a new quote and delete the old one
    await user.click(within(dialog).getByRole("button", { name: /add quote/i }));
    await user.type(within(dialog).getByLabelText(/passage \/ quote/i), "The spice must flow.");
    await user.type(within(dialog).getByLabelText(/page \(optional\)/i), "88");
    await user.click(within(dialog).getByRole("button", { name: /save quote/i }));
    expect(await within(dialog).findByText("The spice must flow.")).toBeInTheDocument();

    const deleteQuoteButtons = within(dialog).getAllByRole("button", { name: /delete quote/i });
    await user.click(deleteQuoteButtons[1]);
    await waitFor(() => {
      expect(within(dialog).queryByText("Fear is the mind-killer.")).not.toBeInTheDocument();
    });

    // Toggle Book Club custom shelf on Dune
    await user.click(within(dialog).getByRole("button", { name: /book club/i }));
    await waitFor(() => {
      expect(books[0].shelves?.some((s) => s.slug === "book-club")).toBe(true);
    });

    // One-click Mark returned clears lent_to/lent_date
    await user.click(within(dialog).getByRole("button", { name: /mark returned/i }));
    await waitFor(() => {
      expect(books[0].lent_to).toBeNull();
      expect(books[0].lent_date).toBeNull();
    });
  });

  it("shows custom shelves and favorite quotes counts in ImportExportModal JSON restore", async () => {
    const user = userEvent.setup();
    const fetchMock = vi.fn<typeof fetch>().mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/api/books/import/json/preview")) {
        return jsonResponse({
          schema_version: "1.0",
          exported_at: "2026-04-03T10:00:00Z",
          total_books: 1,
          ready_to_import: 1,
          duplicate_count: 0,
          invalid_count: 0,
          total_sessions: 0,
          overrides_count: 0,
          total_goals: 0,
          existing_goals_count: 0,
          total_shelves: 2,
          total_quotes: 3,
          sample_entries: [],
          invalid_entries: [],
          cloud_max_books: null,
          cloud_remaining_slots: null,
        });
      }
      if (url.endsWith("/api/books/import/json")) {
        return jsonResponse({
          schema_version: "1.0",
          imported_books_count: 1,
          updated_books_count: 0,
          skipped_duplicates_count: 0,
          skipped_quota_count: 0,
          invalid_count: 0,
          sessions_restored_count: 0,
          sessions_skipped_count: 0,
          overrides_restored_count: 0,
          goals_restored_count: 0,
          goals_skipped_count: 0,
          shelves_restored_count: 2,
          quotes_restored_count: 3,
          quotes_skipped_count: 1,
          warnings: [],
        });
      }
      return jsonResponse({ detail: "Not found" }, 404);
    });

    const client = new BookTrackerApiClient({
      baseUrl: "http://localhost:8000",
      fetchImpl: fetchMock,
    });
    const onImportCompleted = vi.fn();

    render(
      <ImportExportModal
        open={true}
        client={client}
        initialTab="restore"
        onClose={vi.fn()}
        onImportCompleted={onImportCompleted}
      />,
    );

    const fileInput = screen.getByLabelText(/choose json backup file/i);
    const jsonText = JSON.stringify({ schema_version: "1.0", books: [], shelves: [] });
    const jsonFile = new File([jsonText], "leafline-backup.json", { type: "application/json" });
    Object.defineProperty(jsonFile, "text", { value: vi.fn(async () => jsonText) });
    await user.upload(fileInput, jsonFile);

    expect(await screen.findByText(/2/i, { selector: "strong" })).toBeInTheDocument();
    expect(screen.getByText(/custom shelves/i)).toBeInTheDocument();
    expect(screen.getByText(/favorite quotes/i)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /restore backup/i }));

    expect(await screen.findByText(/restored 2 custom shelves/i)).toBeInTheDocument();
    expect(screen.getByText(/restored 3 favorite quotes/i)).toBeInTheDocument();
    expect(screen.getByText(/skipped 1 already-present quote/i)).toBeInTheDocument();
    expect(onImportCompleted).toHaveBeenCalledWith(
      expect.objectContaining({
        shelvesRestored: 2,
        quotesRestored: 3,
      }),
    );
  });
});
