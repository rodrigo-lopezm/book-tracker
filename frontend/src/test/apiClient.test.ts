import { describe, expect, it, vi } from "vitest";

import { ApiError, BookTrackerApiClient } from "../api/client";
import { resolveApiBaseUrl, safeCoverUrl } from "../config";
import type { PaginatedResponse, UserBookResponse, WorkResponse } from "../types/api";

function jsonResponse(body: unknown, status = 200, statusText = "OK"): Response {
  return new Response(JSON.stringify(body), {
    status,
    statusText,
    headers: { "Content-Type": "application/json" },
  });
}

const SAMPLE_USER_BOOK: UserBookResponse = {
  id: 1,
  user_id: "local-user",
  book: {
    isbn: "9780441172719",
    title: "Dune",
    authors: ["Frank Herbert"],
    genres: ["Science Fiction"],
    publish_date: "1965",
    work_id: "openlibrary:/works/OL893415W",
    cover_url: "https://covers.openlibrary.org/b/id/123-M.jpg",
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
  rating: 5,
  rereads: 2,
  notes: "Timeless classic.",
  read_date: "2026-01-15",
};

describe("config helpers", () => {
  it("normalizes trailing slashes and supports same-origin relative API URLs", () => {
    expect(resolveApiBaseUrl("http://localhost:8000///")).toBe("http://localhost:8000");
    expect(resolveApiBaseUrl("  https://api.example.com/ ")).toBe("https://api.example.com");
    expect(resolveApiBaseUrl("   ")).toBe("http://localhost:8000");
    expect(resolveApiBaseUrl("/")).toBe("");
    expect(resolveApiBaseUrl("  same-origin ")).toBe("");
  });

  it("allows only http and https cover URLs", () => {
    expect(safeCoverUrl("https://covers.openlibrary.org/b/id/1-M.jpg")).toBe(
      "https://covers.openlibrary.org/b/id/1-M.jpg",
    );
    expect(safeCoverUrl("http://example.com/cover.png")).toBe("http://example.com/cover.png");
    expect(safeCoverUrl("javascript:alert(1)")).toBeNull();
    expect(safeCoverUrl("data:image/png;base64,AAAA")).toBeNull();
    expect(safeCoverUrl("   ")).toBeNull();
    expect(safeCoverUrl(null)).toBeNull();
  });
});

describe("BookTrackerApiClient", () => {
  it("fetches /health and returns status ok", async () => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(jsonResponse({ status: "ok" }));
    const client = new BookTrackerApiClient({
      baseUrl: "http://localhost:8000/",
      fetchImpl: fetchMock,
    });

    const health = await client.getHealth();
    expect(health).toEqual({ status: "ok" });
    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("http://localhost:8000/health");
    expect(init?.method).toBe("GET");
    expect(new Headers(init?.headers).get("Accept")).toBe("application/json");
  });

  it("uses relative paths when configured for same-origin proxying", async () => {
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(jsonResponse({ status: "ok" }))
      .mockResolvedValueOnce(jsonResponse({ items: [], total: 0, limit: 20, offset: 0 }));
    const client = new BookTrackerApiClient({
      baseUrl: "/",
      fetchImpl: fetchMock,
    });

    expect(client.baseUrl).toBe("");
    await client.getHealth();
    await client.listBooks({ limit: 20, offset: 0 });

    expect(fetchMock.mock.calls[0][0]).toBe("/health");
    expect(fetchMock.mock.calls[1][0]).toBe("/api/books?limit=20&offset=0");
  });

  it("serializes combined filters, sorting, and pagination on listBooks", async () => {
    const page: PaginatedResponse<UserBookResponse> = {
      items: [SAMPLE_USER_BOOK],
      total: 1,
      limit: 20,
      offset: 0,
    };
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(jsonResponse(page));
    const client = new BookTrackerApiClient({
      baseUrl: "http://localhost:8000",
      fetchImpl: fetchMock,
    });

    const result = await client.listBooks({
      q: "  dune  ",
      status: "completed",
      min_rating: 4,
      literary_form: "novel",
      format: "paperback",
      sort_by: "rating",
      sort_dir: "desc",
      limit: 20,
      offset: 0,
      author: "   ",
    });

    expect(result.total).toBe(1);
    const [url] = fetchMock.mock.calls[0];
    const parsed = new URL(String(url));
    expect(parsed.pathname).toBe("/api/books");
    expect(parsed.searchParams.get("q")).toBe("dune");
    expect(parsed.searchParams.get("status")).toBe("completed");
    expect(parsed.searchParams.get("min_rating")).toBe("4");
    expect(parsed.searchParams.get("literary_form")).toBe("novel");
    expect(parsed.searchParams.get("format")).toBe("paperback");
    expect(parsed.searchParams.get("sort_by")).toBe("rating");
    expect(parsed.searchParams.get("sort_dir")).toBe("desc");
    expect(parsed.searchParams.get("limit")).toBe("20");
    expect(parsed.searchParams.get("offset")).toBe("0");
    expect(parsed.searchParams.has("author")).toBe(false);
  });

  it("sends JSON payloads for trackBook, patchBook, and handles 204 on deleteBook", async () => {
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(jsonResponse(SAMPLE_USER_BOOK, 201, "Created"))
      .mockResolvedValueOnce(jsonResponse({ ...SAMPLE_USER_BOOK, rating: 4 }))
      .mockResolvedValueOnce(new Response(null, { status: 204, statusText: "No Content" }));

    const client = new BookTrackerApiClient({
      baseUrl: "http://localhost:8000",
      fetchImpl: fetchMock,
    });

    const created = await client.trackBook({
      isbn: "9780441172719",
      status: "completed",
      rating: 5,
    });
    expect(created.book.title).toBe("Dune");

    const patched = await client.patchBook("9780441172719", { rating: 4 });
    expect(patched.rating).toBe(4);
    expect(fetchMock.mock.calls[1][0]).toBe("http://localhost:8000/api/books/9780441172719");
    expect(fetchMock.mock.calls[1][1]?.method).toBe("PATCH");
    expect(new Headers(fetchMock.mock.calls[1][1]?.headers).get("Content-Type")).toBe(
      "application/json",
    );

    await expect(client.deleteBook("9780441172719")).resolves.toBeUndefined();
    expect(fetchMock.mock.calls[2][1]?.method).toBe("DELETE");
  });

  it("supports works listing, rankings, editions, and merge", async () => {
    const sampleWork: WorkResponse = {
      id: 10,
      canonical_title: "Dune",
      authors: ["Frank Herbert"],
      genres: ["Science Fiction"],
      first_publish_date: "1965",
      external_key: "openlibrary:/works/OL893415W",
      match_key: "dune|frank herbert",
      literary_form: "novel",
    };

    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(
        jsonResponse({ items: [sampleWork], total: 1, limit: 10, offset: 0 }),
      )
      .mockResolvedValueOnce(jsonResponse([SAMPLE_USER_BOOK.book]))
      .mockResolvedValueOnce(jsonResponse([SAMPLE_USER_BOOK.book]))
      .mockResolvedValueOnce(jsonResponse(sampleWork));

    const client = new BookTrackerApiClient({
      baseUrl: "http://localhost:8000",
      fetchImpl: fetchMock,
    });

    const works = await client.listWorks({ q: "dune", limit: 10 });
    expect(works.items[0].canonical_title).toBe("Dune");
    expect(fetchMock.mock.calls[0][0]).toBe("http://localhost:8000/api/works?q=dune&limit=10");

    const editions = await client.listWorkEditions(10);
    expect(editions).toHaveLength(1);
    expect(fetchMock.mock.calls[1][0]).toBe("http://localhost:8000/api/works/10/editions");

    const trackedEditions = await client.listWorkEditions(10, undefined, { trackedOnly: true });
    expect(trackedEditions).toHaveLength(1);
    expect(fetchMock.mock.calls[2][0]).toBe(
      "http://localhost:8000/api/works/10/editions?tracked_only=true",
    );

    const merged = await client.mergeWorks({ source_work_id: 11, target_work_id: 10 });
    expect(merged.id).toBe(10);
    expect(fetchMock.mock.calls[3][0]).toBe("http://localhost:8000/api/works/merge");
  });

  it("parses FastAPI string detail and Pydantic 422 error arrays into ApiError", async () => {
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(jsonResponse({ detail: "Tracked book not found." }, 404, "Not Found"))
      .mockResolvedValueOnce(
        jsonResponse(
          {
            detail: [
              { loc: ["body", "isbn"], msg: "ISBN must be a valid ISBN-10 or ISBN-13." },
              { loc: ["body", "rating"], msg: "Rating must be between 0 and 10." },
            ],
          },
          422,
          "Unprocessable Content",
        ),
      )
      .mockResolvedValueOnce(
        new Response("Too Many Requests", {
          status: 429,
          statusText: "Too Many Requests",
          headers: { "Content-Type": "text/plain" },
        }),
      );

    const client = new BookTrackerApiClient({
      baseUrl: "http://localhost:8000",
      fetchImpl: fetchMock,
    });

    await expect(client.getBook("9780441172719")).rejects.toMatchObject({
      name: "ApiError",
      status: 404,
      detail: "Tracked book not found.",
    } satisfies Partial<ApiError>);

    await expect(client.trackBook({ isbn: "bad" })).rejects.toMatchObject({
      name: "ApiError",
      status: 422,
      detail: "ISBN must be a valid ISBN-10 or ISBN-13.; Rating must be between 0 and 10.",
    } satisfies Partial<ApiError>);

    await expect(client.getHealth()).rejects.toMatchObject({
      name: "ApiError",
      status: 429,
      detail: "Too Many Requests",
    } satisfies Partial<ApiError>);
  });

  it("supports lookupBook and record-ID CRUD endpoints", async () => {
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(
        jsonResponse({
          book: SAMPLE_USER_BOOK.book,
          in_local_catalog: false,
          already_tracked: false,
          existing_record: null,
        }),
      )
      .mockResolvedValueOnce(jsonResponse(SAMPLE_USER_BOOK))
      .mockResolvedValueOnce(jsonResponse({ ...SAMPLE_USER_BOOK, status: "reading" }))
      .mockResolvedValueOnce(jsonResponse({ ...SAMPLE_USER_BOOK, rating: 9 }))
      .mockResolvedValueOnce(new Response(null, { status: 204 }));

    const client = new BookTrackerApiClient({
      baseUrl: "http://localhost:8000",
      fetchImpl: fetchMock,
    });

    const lookup = await client.lookupBook("9780441172719");
    expect(lookup.book.title).toBe("Dune");
    expect(lookup.in_local_catalog).toBe(false);
    expect(fetchMock.mock.calls[0][0]).toBe(
      "http://localhost:8000/api/books/lookup/9780441172719",
    );

    const record = await client.getBookRecord(1);
    expect(record.id).toBe(1);
    expect(fetchMock.mock.calls[1][0]).toBe("http://localhost:8000/api/books/records/1");

    const updated = await client.updateBookRecord(1, { status: "reading" });
    expect(updated.status).toBe("reading");
    expect(fetchMock.mock.calls[2][0]).toBe("http://localhost:8000/api/books/records/1");
    expect(fetchMock.mock.calls[2][1]?.method).toBe("PUT");

    const patched = await client.patchBookRecord(1, { rating: 9 });
    expect(patched.rating).toBe(9);
    expect(fetchMock.mock.calls[3][0]).toBe("http://localhost:8000/api/books/records/1");
    expect(fetchMock.mock.calls[3][1]?.method).toBe("PATCH");

    await expect(client.deleteBookRecord(1)).resolves.toBeUndefined();
    expect(fetchMock.mock.calls[4][0]).toBe("http://localhost:8000/api/books/records/1");
    expect(fetchMock.mock.calls[4][1]?.method).toBe("DELETE");
  });

  it("sends JSON payloads to PATCH /api/books/records/{id}/edition via patchBookEditionRecord", async () => {
    const updatedRecord: UserBookResponse = {
      ...SAMPLE_USER_BOOK,
      book: {
        ...SAMPLE_USER_BOOK.book,
        format: "paperback",
        language: "es",
        page_count: 176,
        publisher: "Debolsillo",
        cover_url: "https://example.com/dune-es.jpg",
      },
    };
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(jsonResponse(updatedRecord));

    const client = new BookTrackerApiClient({
      baseUrl: "http://localhost:8000",
      fetchImpl: fetchMock,
    });

    const result = await client.patchBookEditionRecord(1, {
      format: "paperback",
      language: "Spanish",
      page_count: 176,
      publisher: "Debolsillo",
      cover_url: "https://example.com/dune-es.jpg",
    });

    expect(result.book.language).toBe("es");
    expect(result.book.page_count).toBe(176);
    expect(fetchMock.mock.calls[0][0]).toBe(
      "http://localhost:8000/api/books/records/1/edition",
    );
    expect(fetchMock.mock.calls[0][1]?.method).toBe("PATCH");
    expect(new Headers(fetchMock.mock.calls[0][1]?.headers).get("Content-Type")).toBe(
      "application/json",
    );
    expect(JSON.parse(String(fetchMock.mock.calls[0][1]?.body))).toEqual({
      format: "paperback",
      language: "Spanish",
      page_count: 176,
      publisher: "Debolsillo",
      cover_url: "https://example.com/dune-es.jpg",
    });
  });

  it("distinguishes 201 Created and 200 OK via trackBookWithMeta", async () => {
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(jsonResponse(SAMPLE_USER_BOOK, 201, "Created"))
      .mockResolvedValueOnce(jsonResponse({ ...SAMPLE_USER_BOOK, rating: 8 }, 200, "OK"));

    const client = new BookTrackerApiClient({
      baseUrl: "http://localhost:8000",
      fetchImpl: fetchMock,
    });

    const first = await client.trackBookWithMeta({ isbn: "9780441172719", status: "completed" });
    expect(first.created).toBe(true);
    expect(first.record.id).toBe(1);

    const second = await client.trackBookWithMeta({ isbn: "9780441172719", rating: 8 });
    expect(second.created).toBe(false);
    expect(second.record.rating).toBe(8);
  });

  it("serializes optional year and top_n params for analytics overview and advanced endpoints", async () => {
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(
        jsonResponse({
          available_years: [2025],
          selected_year: 2025,
          kpis: {
            total_tracked_editions: 1,
            distinct_works: 1,
            completed_editions: 1,
            completed_works: 1,
            currently_reading: 0,
            to_read: 0,
            abandoned: 0,
            total_rereads: 0,
            total_reads_including_rereads: 1,
            rated_count: 1,
            average_rating: 9,
            total_pages_read: 412,
            total_audio_minutes: 0,
          },
          status_breakdown: [],
          rating_distribution: [],
          unrated_count: 0,
          top_genres: [],
          top_authors: [],
        }),
      )
      .mockResolvedValueOnce(
        jsonResponse({
          available_years: [2025],
          selected_year: null,
          monthly_pace: [],
          undated_completed_count: 0,
          year_only_completed_count: 0,
          yearly_pace: [],
          format_breakdown: [],
          literary_form_breakdown: [],
          language_breakdown: [],
          reread_highlights: [],
          genre_rating_insights: [],
        }),
      );

    const client = new BookTrackerApiClient({
      baseUrl: "http://localhost:8000",
      fetchImpl: fetchMock,
    });

    const overview = await client.getAnalyticsOverview({ year: 2025, top_n: 5 });
    expect(overview.selected_year).toBe(2025);
    expect(fetchMock.mock.calls[0][0]).toBe(
      "http://localhost:8000/api/analytics/overview?year=2025&top_n=5",
    );

    const advanced = await client.getAnalyticsAdvanced();
    expect(advanced.available_years).toEqual([2025]);
    expect(fetchMock.mock.calls[1][0]).toBe("http://localhost:8000/api/analytics/advanced");
  });

  it("supports listing, creating, and deleting reading sessions for a tracked record", async () => {
    const sampleSession = {
      id: 10,
      user_book_id: 1,
      session_date: "2026-05-14",
      pages_read: 40,
      current_page: 120,
      duration_minutes: 35,
      current_chapter: "Chapter 5",
      notes: "Great chapter",
      created_at: "2026-05-14T20:00:00Z",
    };
    const sampleProgress = {
      session_count: 1,
      latest_page: 120,
      latest_chapter: "Chapter 5",
      total_pages_logged: 40,
      total_minutes_logged: 35,
      last_session_date: "2026-05-14",
      progress_percent: 29.1,
    };

    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(jsonResponse({ items: [sampleSession], progress: sampleProgress }))
      .mockResolvedValueOnce(
        jsonResponse(
          {
            session: sampleSession,
            record: { ...SAMPLE_USER_BOOK, status: "reading", progress: sampleProgress },
          },
          201,
          "Created",
        ),
      )
      .mockResolvedValueOnce(new Response(null, { status: 204, statusText: "No Content" }));

    const client = new BookTrackerApiClient({
      baseUrl: "http://localhost:8000",
      fetchImpl: fetchMock,
    });

    const listed = await client.listReadingSessions(1);
    expect(listed.items).toHaveLength(1);
    expect(listed.progress.latest_page).toBe(120);
    expect(fetchMock.mock.calls[0][0]).toBe("http://localhost:8000/api/books/records/1/sessions");

    const created = await client.createReadingSession(1, {
      session_date: "2026-05-14",
      pages_read: 40,
      current_page: 120,
      duration_minutes: 35,
      current_chapter: "Chapter 5",
      notes: "Great chapter",
    });
    expect(created.session.id).toBe(10);
    expect(created.record.progress?.progress_percent).toBe(29.1);
    expect(fetchMock.mock.calls[1][1]?.method).toBe("POST");

    await expect(client.deleteReadingSession(1, 10)).resolves.toBeUndefined();
    expect(fetchMock.mock.calls[2][0]).toBe(
      "http://localhost:8000/api/books/records/1/sessions/10",
    );
    expect(fetchMock.mock.calls[2][1]?.method).toBe("DELETE");
  });
});
