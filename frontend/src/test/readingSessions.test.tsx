import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import App from "../App";
import { BookTrackerApiClient } from "../api/client";
import type {
  CreateReadingSessionRequest,
  ReadingProgressResponse,
  ReadingSessionResponse,
  UserBookResponse,
} from "../types/api";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function makeBook(overrides: Partial<UserBookResponse> = {}): UserBookResponse {
  return {
    id: 1,
    user_id: "local-user",
    book: {
      isbn: "9780441172719",
      title: "Dune",
      authors: ["Frank Herbert"],
      genres: ["Science Fiction"],
      publish_date: "1965",
      work_id: "openlibrary:/works/OL893415W",
      cover_url: null,
      literary_form: "novel",
      format: "paperback",
      page_count: 400,
      duration_minutes: null,
      language: "en",
      publisher: "Ace",
      source: "open_library",
      created_by_user_id: null,
    },
    status: "reading",
    rating: null,
    rereads: 0,
    notes: null,
    read_date: null,
    progress: {
      session_count: 1,
      latest_page: 120,
      latest_chapter: "Chapter 5",
      total_pages_logged: 120,
      total_minutes_logged: 90,
      last_session_date: "2026-05-10",
      progress_percent: 30,
    },
    ...overrides,
  };
}

function makeAudioBook(): UserBookResponse {
  return {
    id: 2,
    user_id: "local-user",
    book: {
      isbn: null,
      title: "Project Hail Mary",
      authors: ["Andy Weir"],
      genres: ["Science Fiction"],
      publish_date: "2021",
      work_id: null,
      cover_url: null,
      literary_form: "novel",
      format: "audiobook",
      page_count: null,
      duration_minutes: 960,
      language: "en",
      publisher: "Audible",
      source: "manual",
      created_by_user_id: "local-user",
    },
    status: "reading",
    rating: null,
    rereads: 0,
    notes: null,
    read_date: null,
    progress: null,
  };
}

beforeEach(() => {
  window.localStorage.clear();
  document.documentElement.classList.remove("dark");
});

afterEach(() => {
  cleanup();
});

describe("Milestone 8.1 — Reading Sessions Log UI", () => {
  it("supports top-bar + Log Session -> + New book -> AddBookModal -> return to LogSessionModal with new book pre-selected", async () => {
    const user = userEvent.setup();
    const books: UserBookResponse[] = [makeBook()];
    const loggedPayloads: CreateReadingSessionRequest[] = [];

    const fetchMock = vi.fn<typeof fetch>().mockImplementation(async (input, init) => {
      const url = new URL(String(input));
      const method = init?.method ?? "GET";

      if (url.pathname === "/health") {
        return jsonResponse({ status: "ok" });
      }
      if (url.pathname === "/api/books" && method === "GET") {
        return jsonResponse({ items: books, total: books.length, limit: 12, offset: 0 });
      }
      if (url.pathname === "/api/books" && method === "POST") {
        const body = JSON.parse(String(init?.body)) as { title: string; status: "reading" };
        const created: UserBookResponse = {
          ...makeBook({
            id: 99,
            status: body.status,
            progress: null,
          }),
          book: {
            ...makeBook().book,
            isbn: null,
            title: body.title,
            authors: ["Ursula K. Le Guin"],
            page_count: 300,
          },
        };
        books.push(created);
        return jsonResponse(created, 201);
      }
      if (url.pathname === "/api/books/records/99/sessions" && method === "POST") {
        const payload = JSON.parse(String(init?.body)) as CreateReadingSessionRequest;
        loggedPayloads.push(payload);
        const progress: ReadingProgressResponse = {
          session_count: 1,
          latest_page: payload.current_page ?? null,
          latest_chapter: payload.current_chapter ?? null,
          total_pages_logged: payload.pages_read ?? 0,
          total_minutes_logged: payload.duration_minutes ?? 0,
          last_session_date: payload.session_date,
          progress_percent: 15,
        };
        const updatedRecord: UserBookResponse = {
          ...books.find((b) => b.id === 99)!,
          status: "reading",
          progress,
        };
        const session: ReadingSessionResponse = {
          id: 501,
          user_book_id: 99,
          session_date: payload.session_date,
          pages_read: payload.pages_read ?? null,
          current_page: payload.current_page ?? null,
          duration_minutes: payload.duration_minutes ?? null,
          current_chapter: payload.current_chapter ?? null,
          notes: payload.notes ?? null,
          created_at: "2026-05-14T20:00:00Z",
        };
        return jsonResponse({ session, record: updatedRecord }, 201);
      }
      return jsonResponse({ detail: "Unexpected" }, 404);
    });

    const client = new BookTrackerApiClient({ baseUrl: "http://localhost:8000", fetchImpl: fetchMock });
    render(<App client={client} />);

    // Wait for initial library load
    await screen.findByRole("heading", { name: "Dune" });

    // Click top-bar Log Session button
    await user.click(screen.getByRole("button", { name: /log reading session/i }));
    const sessionDialog = await screen.findByRole("dialog", { name: /log reading session/i });
    await within(sessionDialog).findByText("Dune");

    // Click "+ New book" inside LogSessionModal
    await user.click(within(sessionDialog).getByRole("button", { name: /new book/i }));

    // AddBookModal opens with context notice and defaultStatus="reading"
    const addDialog = await screen.findByRole("dialog", { name: /add a book/i });
    expect(
      within(addDialog).getByText(/after adding this book, you'll return to log session/i),
    ).toBeInTheDocument();

    // Switch to Manual / No ISBN tab and create a new book
    await user.click(within(addDialog).getByRole("tab", { name: /manual \/ no isbn/i }));
    const statusSelect = within(addDialog).getByLabelText(/shelf status/i) as HTMLSelectElement;
    expect(statusSelect.value).toBe("reading");

    await user.type(within(addDialog).getByLabelText(/^title/i), "Earthsea");
    await user.click(within(addDialog).getByRole("button", { name: /add to library/i }));

    // Automatically returns to LogSessionModal with "Earthsea" pre-selected
    const returnedSessionDialog = await screen.findByRole("dialog", { name: /log reading session/i });
    expect(within(returnedSessionDialog).getAllByText("Earthsea").length).toBeGreaterThan(0);

    // Log a session on the newly added book
    await user.type(within(returnedSessionDialog).getByLabelText(/current page/i), "45");
    expect((within(returnedSessionDialog).getByLabelText(/pages read/i) as HTMLInputElement).value).toBe(
      "45",
    );
    await user.type(within(returnedSessionDialog).getByLabelText(/duration/i), "30");
    await user.click(within(returnedSessionDialog).getByRole("button", { name: /^log session$/i }));

    await waitFor(() => {
      expect(loggedPayloads).toHaveLength(1);
    });
    expect(loggedPayloads[0]).toMatchObject({
      current_page: 45,
      pages_read: 45,
      duration_minutes: 30,
    });
  });

  it("auto-calculates pages_read from previous latest_page, allows manual override, and offers completion prompt at 100%", async () => {
    const user = userEvent.setup();
    const dune = makeBook(); // page_count: 400, latest_page: 120
    const createdPayloads: CreateReadingSessionRequest[] = [];
    const patchPayloads: Array<{ status?: string; read_date?: string | null }> = [];

    const fetchMock = vi.fn<typeof fetch>().mockImplementation(async (input, init) => {
      const url = new URL(String(input));
      const method = init?.method ?? "GET";

      if (url.pathname === "/health") {
        return jsonResponse({ status: "ok" });
      }
      if (url.pathname === "/api/books" && method === "GET") {
        return jsonResponse({ items: [dune], total: 1, limit: 12, offset: 0 });
      }
      if (url.pathname === "/api/books/records/1/sessions" && method === "POST") {
        const payload = JSON.parse(String(init?.body)) as CreateReadingSessionRequest;
        createdPayloads.push(payload);
        const updatedRecord: UserBookResponse = {
          ...dune,
          progress: {
            session_count: 2,
            latest_page: payload.current_page ?? 400,
            latest_chapter: payload.current_chapter ?? "Chapter 5",
            total_pages_logged: 120 + (payload.pages_read ?? 0),
            total_minutes_logged: 90 + (payload.duration_minutes ?? 0),
            last_session_date: payload.session_date,
            progress_percent: 100,
          },
        };
        return jsonResponse(
          {
            session: {
              id: 22,
              user_book_id: 1,
              session_date: payload.session_date,
              pages_read: payload.pages_read ?? null,
              current_page: payload.current_page ?? null,
              duration_minutes: payload.duration_minutes ?? null,
              current_chapter: payload.current_chapter ?? null,
              notes: payload.notes ?? null,
              created_at: "2026-05-14T20:00:00Z",
            },
            record: updatedRecord,
          },
          201,
        );
      }
      if (url.pathname === "/api/books/records/1" && method === "PATCH") {
        const patch = JSON.parse(String(init?.body)) as { status?: string; read_date?: string | null };
        patchPayloads.push(patch);
        return jsonResponse({
          ...dune,
          status: "completed",
          read_date: patch.read_date ?? null,
        });
      }
      return jsonResponse({ detail: "Not found" }, 404);
    });

    const client = new BookTrackerApiClient({ baseUrl: "http://localhost:8000", fetchImpl: fetchMock });
    render(<App client={client} />);

    // Progress bar & quick "+ Session" shortcut visible on Currently Reading card
    await screen.findByRole("heading", { name: "Dune" });
    expect(screen.getByRole("progressbar", { name: /reading progress for dune/i })).toHaveAttribute(
      "aria-valuenow",
      "30",
    );

    await user.click(screen.getByRole("button", { name: /log session for dune/i }));
    const dialog = await screen.findByRole("dialog", { name: /log reading session/i });

    // Typing current_page = 400 auto-fills pages_read = 280 (400 - 120)
    const currentPageInput = within(dialog).getByLabelText(/current page/i) as HTMLInputElement;
    const pagesReadInput = within(dialog).getByLabelText(/pages read/i) as HTMLInputElement;
    await user.type(currentPageInput, "400");
    expect(pagesReadInput.value).toBe("280");

    // User manually overrides pages_read to 250
    await user.clear(pagesReadInput);
    await user.type(pagesReadInput, "250");
    expect(pagesReadInput.value).toBe("250");

    // Duration is also available for print books
    await user.type(within(dialog).getByLabelText(/duration/i), "110");
    await user.click(within(dialog).getByRole("button", { name: /^log session$/i }));

    // Completion prompt appears (never silent!)
    expect(await within(dialog).findByText(/reached the end — mark completed/i)).toBeInTheDocument();
    expect(createdPayloads[0]).toMatchObject({
      current_page: 400,
      pages_read: 250,
      duration_minutes: 110,
    });

    // Click "Mark completed" -> sends PATCH with status="completed" and read_date=session_date
    await user.click(within(dialog).getByRole("button", { name: /mark completed/i }));
    await waitFor(() => {
      expect(patchPayloads).toHaveLength(1);
    });
    expect(patchPayloads[0].status).toBe("completed");
    expect(patchPayloads[0].read_date).toMatch(/^\d{4}-\d{2}-\d{2}$/);
  });

  it("hides page inputs for audiobooks while keeping duration_minutes, and shows + deletes sessions in BookDetailDrawer", async () => {
    const user = userEvent.setup();
    const audioBook = makeAudioBook();
    let sessions: ReadingSessionResponse[] = [
      {
        id: 77,
        user_book_id: 2,
        session_date: "2026-05-12",
        pages_read: null,
        current_page: null,
        duration_minutes: 60,
        current_chapter: "Chapter 3",
        notes: "Listened during commute",
        created_at: "2026-05-12T18:00:00Z",
      },
    ];

    const fetchMock = vi.fn<typeof fetch>().mockImplementation(async (input, init) => {
      const url = new URL(String(input));
      const method = init?.method ?? "GET";

      if (url.pathname === "/health") {
        return jsonResponse({ status: "ok" });
      }
      if (url.pathname === "/api/books" && method === "GET") {
        return jsonResponse({ items: [audioBook], total: 1, limit: 12, offset: 0 });
      }
      if (url.pathname === "/api/books/records/2/sessions" && method === "GET") {
        return jsonResponse({
          items: sessions,
          progress: {
            session_count: sessions.length,
            latest_page: null,
            latest_chapter: sessions[0]?.current_chapter ?? null,
            total_pages_logged: 0,
            total_minutes_logged: sessions.reduce((acc, s) => acc + (s.duration_minutes ?? 0), 0),
            last_session_date: sessions[0]?.session_date ?? null,
            progress_percent: sessions.length > 0 ? 6.2 : null,
          },
        });
      }
      if (url.pathname === "/api/books/records/2/sessions/77" && method === "DELETE") {
        sessions = [];
        return new Response(null, { status: 204 });
      }
      if (url.pathname === "/api/books/records/2" && method === "GET") {
        return jsonResponse({ ...audioBook, progress: null });
      }
      return jsonResponse({ detail: "Not found" }, 404);
    });

    const client = new BookTrackerApiClient({ baseUrl: "http://localhost:8000", fetchImpl: fetchMock });
    render(<App client={client} />);

    await screen.findByRole("heading", { name: "Project Hail Mary" });

    // Quick "+ Session" on audiobook hides page inputs and keeps duration_minutes
    await user.click(screen.getByRole("button", { name: /log session for project hail mary/i }));
    const sessionDialog = await screen.findByRole("dialog", { name: /log reading session/i });
    expect(within(sessionDialog).queryByLabelText(/current page/i)).not.toBeInTheDocument();
    expect(within(sessionDialog).queryByLabelText(/pages read/i)).not.toBeInTheDocument();
    expect(within(sessionDialog).getByLabelText(/duration/i)).toBeInTheDocument();
    await user.click(within(sessionDialog).getByRole("button", { name: /close log session modal/i }));

    // Open BookDetailDrawer and inspect + delete logged session
    await user.click(screen.getByRole("button", { name: /view details for project hail mary/i }));
    const drawer = await screen.findByRole("dialog", { name: /project hail mary/i });
    expect(await within(drawer).findByText("Listened during commute")).toBeInTheDocument();

    await user.click(within(drawer).getByRole("button", { name: /delete session on 2026-05-12/i }));
    expect(await within(drawer).findByText(/no reading sessions logged yet/i)).toBeInTheDocument();
  });

  it("queries backend search (q) from the LogSessionModal book picker so libraries over 100 books stay searchable", async () => {
    const user = userEvent.setup();
    const initialBook = makeBook();
    const beyondHundredBook: UserBookResponse = {
      ...makeBook({ id: 150, status: "reading", progress: null }),
      book: {
        ...makeBook().book,
        isbn: "9780765326355",
        title: "Way of Kings",
        authors: ["Brandon Sanderson"],
      },
    };
    const pickerQueries: string[] = [];

    const fetchMock = vi.fn<typeof fetch>().mockImplementation(async (input, init) => {
      const url = new URL(String(input));
      const method = init?.method ?? "GET";

      if (url.pathname === "/health") {
        return jsonResponse({ status: "ok" });
      }
      if (url.pathname === "/api/books" && method === "GET") {
        const q = url.searchParams.get("q");
        if (q) {
          pickerQueries.push(q);
          return jsonResponse({
            items: [beyondHundredBook],
            total: 1,
            limit: 100,
            offset: 0,
          });
        }
        return jsonResponse({ items: [initialBook], total: 150, limit: 100, offset: 0 });
      }
      return jsonResponse({ detail: "Not found" }, 404);
    });

    const client = new BookTrackerApiClient({
      baseUrl: "http://localhost:8000",
      fetchImpl: fetchMock,
    });
    render(<App client={client} />);

    await screen.findByRole("heading", { name: "Dune" });

    // Open top-bar "+ Log Session" picker
    await user.click(screen.getByRole("button", { name: /log reading session/i }));
    const dialog = await screen.findByRole("dialog", { name: /log reading session/i });

    // Type a book title that wasn't in the initial 100-item batch
    const searchInput = within(dialog).getByLabelText(/choose a book/i);
    await user.type(searchInput, "Way of Kings");

    await waitFor(() => {
      expect(pickerQueries).toContain("Way of Kings");
    });
    expect(await within(dialog).findByText("Way of Kings")).toBeInTheDocument();
  });
});
