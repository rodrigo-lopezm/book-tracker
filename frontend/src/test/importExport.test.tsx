import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { App } from "../App";
import { ApiError, BookTrackerApiClient } from "../api/client";
import { ImportExportModal } from "../components/ImportExportModal";
import type {
  AuthMeResponse,
  CsvEnrichRequest,
  CsvEnrichResponse,
  CsvImportPreviewResponse,
  CsvImportRequest,
  CsvImportResponse,
  JsonBackupPreviewResponse,
  JsonBackupRestoreRequest,
  JsonBackupRestoreResponse,
  UserDataExportResponse,
} from "../types/api";

function jsonResponse(body: unknown, status = 200, statusText = "OK"): Response {
  return new Response(JSON.stringify(body), {
    status,
    statusText,
    headers: { "Content-Type": "application/json" },
  });
}

function makePreviewResponse(
  overrides: Partial<CsvImportPreviewResponse> = {},
): CsvImportPreviewResponse {
  return {
    detected_format: "goodreads",
    total_rows: 4,
    ready_to_import: 2,
    duplicate_count: 1,
    invalid_count: 1,
    missing_isbn_count: 1,
    ignored_custom_shelves_count: 3,
    sample_rows: [
      {
        row_number: 2,
        title: "Dune",
        authors: ["Frank Herbert"],
        isbn: "9780441172719",
        status: "completed",
        rating: 10,
        read_date: "2025-01-10",
        is_duplicate: false,
        warnings: [],
      },
      {
        row_number: 3,
        title: "Local Zine",
        authors: ["Alex Reader"],
        isbn: null,
        status: "to_read",
        rating: null,
        read_date: null,
        is_duplicate: true,
        warnings: ["Missing ISBN; matched by title/author."],
      },
    ],
    invalid_rows: [
      {
        row_number: 5,
        title: null,
        reason: "Missing required Title value.",
      },
    ],
    cloud_max_books: 50,
    cloud_remaining_slots: 1,
    ...overrides,
  };
}

function makeCsvFile(content: string, name = "goodreads_library_export.csv"): File {
  const file = new File([content], name, { type: "text/csv" });
  if (typeof file.text !== "function") {
    Object.defineProperty(file, "text", {
      value: async () => content,
    });
  }
  return file;
}

function makeJsonFile(content: string, name = "leafline-data-export.json"): File {
  const file = new File([content], name, { type: "application/json" });
  if (typeof file.text !== "function") {
    Object.defineProperty(file, "text", {
      value: async () => content,
    });
  }
  return file;
}

describe("Milestone 10.1 — CSV Import & Export", () => {
  beforeEach(() => {
    window.localStorage.clear();
    window.history.replaceState({}, "", "/");
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("handles CSV client methods including Accept header, error detail, and 401 notification", async () => {
    const unauthorizedListener = vi.fn();
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(jsonResponse(makePreviewResponse()))
      .mockResolvedValueOnce(
        jsonResponse({
          detected_format: "goodreads",
          imported_count: 1,
          updated_count: 0,
          skipped_duplicates_count: 0,
          skipped_quota_count: 0,
          invalid_count: 0,
          enrichable_record_ids: [10],
          warnings: [],
        } satisfies CsvImportResponse),
      )
      .mockResolvedValueOnce(
        jsonResponse({
          processed_count: 1,
          enriched_count: 1,
          not_found_count: 0,
          provider_unavailable: false,
          provider_error: null,
        } satisfies CsvEnrichResponse),
      )
      .mockResolvedValueOnce(
        new Response("Title,Author\nDune,Frank Herbert\n", {
          status: 200,
          headers: { "Content-Type": "text/csv; charset=utf-8" },
        }),
      )
      .mockResolvedValueOnce(jsonResponse({ detail: "Unauthorized session" }, 401, "Unauthorized"));

    const client = new BookTrackerApiClient({
      baseUrl: "http://127.0.0.1:8000",
      fetchImpl: fetchMock,
    });
    client.subscribeUnauthorized(unauthorizedListener);

    const preview = await client.previewCsvImport("Title\nDune\n");
    expect(preview.detected_format).toBe("goodreads");
    expect(fetchMock.mock.calls[0][0]).toBe("http://127.0.0.1:8000/api/books/import/csv/preview");

    const imported = await client.importCsv({ csv_text: "Title\nDune\n", update_existing: true });
    expect(imported.enrichable_record_ids).toEqual([10]);
    expect(JSON.parse(String(fetchMock.mock.calls[1][1]?.body))).toEqual({
      csv_text: "Title\nDune\n",
      update_existing: true,
    });

    const enriched = await client.enrichCsvRecords({ record_ids: [10] });
    expect(enriched.enriched_count).toBe(1);
    expect(fetchMock.mock.calls[2][0]).toBe("http://127.0.0.1:8000/api/books/import/csv/enrich");

    const csv = await client.exportBooksCsv();
    expect(csv).toBe("Title,Author\nDune,Frank Herbert\n");
    const exportInit = fetchMock.mock.calls[3][1];
    expect(new Headers(exportInit?.headers).get("Accept")).toBe("text/csv, application/json");
    expect(exportInit?.credentials).toBe("include");

    await expect(client.exportBooksCsv()).rejects.toMatchObject<Partial<ApiError>>({
      name: "ApiError",
      status: 401,
      detail: "Unauthorized session",
    });
    expect(unauthorizedListener).toHaveBeenCalledTimes(1);
  });

  it("opens from Library header, previews CSV, imports with batched enrichment, refreshes library, and closes", async () => {
    const user = userEvent.setup();
    let listBooksCalls = 0;
    const enrichBatches: number[][] = [];
    const recordIds = Array.from({ length: 30 }, (_, index) => index + 1);

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = typeof input === "string" ? input : input.toString();
      const method = (init?.method ?? "GET").toUpperCase();

      if (url.endsWith("/api/auth/me")) {
        return jsonResponse({
          auth_enabled: false,
          authenticated: true,
          providers: [],
          user: null,
        } satisfies AuthMeResponse);
      }
      if (url.endsWith("/health")) {
        return jsonResponse({ status: "ok" });
      }
      if (url.endsWith("/api/books/import/csv/preview") && method === "POST") {
        return jsonResponse(makePreviewResponse());
      }
      if (url.endsWith("/api/books/import/csv") && method === "POST") {
        const body = JSON.parse(String(init?.body ?? "{}")) as CsvImportRequest;
        expect(body.update_existing).toBe(false);
        return jsonResponse({
          detected_format: "goodreads",
          imported_count: 30,
          updated_count: 0,
          skipped_duplicates_count: 1,
          skipped_quota_count: 0,
          invalid_count: 1,
          enrichable_record_ids: recordIds,
          warnings: ["Row 3 matched an existing book."],
        } satisfies CsvImportResponse);
      }
      if (url.endsWith("/api/books/import/csv/enrich") && method === "POST") {
        const body = JSON.parse(String(init?.body ?? "{}")) as CsvEnrichRequest;
        enrichBatches.push(body.record_ids);
        return jsonResponse({
          processed_count: body.record_ids.length,
          enriched_count: body.record_ids.length - 1,
          not_found_count: 1,
          provider_unavailable: false,
          provider_error: null,
        } satisfies CsvEnrichResponse);
      }
      if (url.includes("/api/books?")) {
        listBooksCalls += 1;
        return jsonResponse({ items: [], total: 0, limit: 12, offset: 0 });
      }
      return jsonResponse({ detail: "Not found" }, 404);
    });

    const client = new BookTrackerApiClient({
      baseUrl: "http://127.0.0.1:8000",
      fetchImpl: fetchMock as unknown as typeof fetch,
    });

    render(<App client={client} />);
    await screen.findByRole("heading", { name: /my library/i });
    const initialListCalls = listBooksCalls;

    await user.click(screen.getByRole("button", { name: /^import \/ export$/i }));
    const dialog = await screen.findByRole("dialog", { name: /import & export library/i });

    const fileInput = dialog.querySelector<HTMLInputElement>('input[type="file"]');
    expect(fileInput).not.toBeNull();
    await user.upload(fileInput!, makeCsvFile("Title,Author\nDune,Frank Herbert\n"));

    expect(await within(dialog).findByText("Goodreads")).toBeInTheDocument();
    expect(within(dialog).getByText("Ready")).toBeInTheDocument();
    expect(within(dialog).getByText(/3 custom shelf or tag entries were ignored/i)).toBeInTheDocument();
    expect(within(dialog).getByText(/cloud quota:/i)).toBeInTheDocument();
    expect(within(dialog).getByText("Dune")).toBeInTheDocument();
    expect(within(dialog).getByText(/missing required title value/i)).toBeInTheDocument();

    await user.click(within(dialog).getByRole("button", { name: /import 2 books/i }));

    expect(await within(dialog).findByText(/import complete/i)).toBeInTheDocument();
    expect(enrichBatches).toHaveLength(2);
    expect(enrichBatches[0]).toHaveLength(25);
    expect(enrichBatches[1]).toHaveLength(5);
    expect(within(dialog).getByText(/30 of 30 processed, 28 enriched, 2 not found/i)).toBeInTheDocument();
    expect(within(dialog).getByText("Row 3 matched an existing book.")).toBeInTheDocument();
    expect(listBooksCalls).toBeGreaterThan(initialListCalls);
    expect(await screen.findByText(/csv import complete: imported 30, enriched 28\./i)).toBeInTheDocument();

    await user.click(within(dialog).getByRole("button", { name: /^done$/i }));
    await waitFor(() => {
      expect(screen.queryByRole("dialog", { name: /import & export library/i })).not.toBeInTheDocument();
    });
  });

  it("opens ImportExportModal from AccountModal and closes AccountModal", async () => {
    const user = userEvent.setup();
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/api/auth/me")) {
        return jsonResponse({
          auth_enabled: true,
          authenticated: true,
          providers: ["github"],
          user: {
            id: "user-1",
            email: "reader@example.com",
            display_name: "Alex Reader",
            role: "user",
            tier: "free",
            has_password: false,
            oauth_accounts: [
              { provider: "github", provider_email: "reader@example.com", linked_at: "2026-01-01" },
            ],
          },
        } satisfies AuthMeResponse);
      }
      if (url.endsWith("/health")) {
        return jsonResponse({ status: "ok" });
      }
      if (url.includes("/api/books")) {
        return jsonResponse({ items: [], total: 0, limit: 12, offset: 0 });
      }
      return jsonResponse({ detail: "Not found" }, 404);
    });

    const client = new BookTrackerApiClient({
      baseUrl: "http://127.0.0.1:8000",
      fetchImpl: fetchMock as unknown as typeof fetch,
    });

    render(<App client={client} />);
    await screen.findByRole("heading", { name: /my library/i });

    const accountButtons = screen.getAllByRole("button", { name: /manage account/i });
    await user.click(accountButtons[accountButtons.length - 1]);

    const accountDialog = await screen.findByRole("dialog", { name: /account & sign-in/i });
    await user.click(within(accountDialog).getByRole("button", { name: /import \/ export csv/i }));

    expect(await screen.findByRole("dialog", { name: /import & export library/i })).toBeInTheDocument();
    await waitFor(() => {
      expect(screen.queryByRole("dialog", { name: /account & sign-in/i })).not.toBeInTheDocument();
    });
  });

  it("supports toggling update_existing and skipping enrichment", async () => {
    const user = userEvent.setup();
    const onImportCompleted = vi.fn();
    let capturedImportPayload: CsvImportRequest | null = null;
    let enrichCalls = 0;

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/api/books/import/csv/preview")) {
        return jsonResponse(
          makePreviewResponse({
            detected_format: "storygraph",
            ready_to_import: 0,
            duplicate_count: 2,
            invalid_count: 0,
            invalid_rows: [],
            cloud_max_books: null,
            cloud_remaining_slots: null,
          }),
        );
      }
      if (url.endsWith("/api/books/import/csv")) {
        capturedImportPayload = JSON.parse(String(init?.body ?? "{}")) as CsvImportRequest;
        return jsonResponse({
          detected_format: "storygraph",
          imported_count: 0,
          updated_count: 2,
          skipped_duplicates_count: 0,
          skipped_quota_count: 0,
          invalid_count: 0,
          enrichable_record_ids: [101, 102],
          warnings: [],
        } satisfies CsvImportResponse);
      }
      if (url.endsWith("/api/books/import/csv/enrich")) {
        enrichCalls += 1;
        return jsonResponse({
          processed_count: 2,
          enriched_count: 2,
          not_found_count: 0,
          provider_unavailable: false,
          provider_error: null,
        } satisfies CsvEnrichResponse);
      }
      return jsonResponse({ detail: "Not found" }, 404);
    });

    const client = new BookTrackerApiClient({
      baseUrl: "http://127.0.0.1:8000",
      fetchImpl: fetchMock as unknown as typeof fetch,
    });

    render(
      <ImportExportModal
        open={true}
        client={client}
        onClose={vi.fn()}
        onImportCompleted={onImportCompleted}
      />,
    );

    const fileInput = screen.getByLabelText(/choose csv file/i);
    await user.upload(fileInput, makeCsvFile("Title\nDune\n", "storygraph.csv"));

    await screen.findByText("StoryGraph");
    const importBtn = screen.getByRole("button", { name: /update duplicates/i });
    expect(importBtn).toBeDisabled();

    await user.click(screen.getByLabelText(/update existing duplicates/i));
    expect(importBtn).toBeEnabled();

    await user.click(screen.getByLabelText(/enrich missing covers & genres after import/i));
    await user.click(importBtn);

    expect(await screen.findByText(/import complete/i)).toBeInTheDocument();
    expect(capturedImportPayload).toEqual({
      csv_text: "Title\nDune\n",
      update_existing: true,
    });
    expect(enrichCalls).toBe(0);
    expect(onImportCompleted).toHaveBeenCalledWith({ imported: 0, updated: 2, enriched: 0 });
  });

  it("lets the user cancel enrichment with Stop enriching and handles Escape blocking while busy", async () => {
    const user = userEvent.setup();
    const onClose = vi.fn();
    const onImportCompleted = vi.fn();
    let enrichCallCount = 0;
    const recordIds = Array.from({ length: 30 }, (_, index) => index + 1);

    let resolveFirstBatch: ((res: Response) => void) | null = null;
    const fetchMock = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/api/books/import/csv/preview")) {
        return Promise.resolve(jsonResponse(makePreviewResponse({ invalid_rows: [], invalid_count: 0 })));
      }
      if (url.endsWith("/api/books/import/csv")) {
        return Promise.resolve(
          jsonResponse({
            detected_format: "leafline",
            imported_count: 30,
            updated_count: 0,
            skipped_duplicates_count: 0,
            skipped_quota_count: 0,
            invalid_count: 0,
            enrichable_record_ids: recordIds,
            warnings: [],
          } satisfies CsvImportResponse),
        );
      }
      if (url.endsWith("/api/books/import/csv/enrich")) {
        enrichCallCount += 1;
        return new Promise<Response>((resolve, reject) => {
          resolveFirstBatch = resolve;
          init?.signal?.addEventListener("abort", () => {
            reject(new DOMException("Aborted", "AbortError"));
          });
        });
      }
      return Promise.resolve(jsonResponse({ detail: "Not found" }, 404));
    });

    const client = new BookTrackerApiClient({
      baseUrl: "http://127.0.0.1:8000",
      fetchImpl: fetchMock as unknown as typeof fetch,
    });

    render(
      <ImportExportModal
        open={true}
        client={client}
        onClose={onClose}
        onImportCompleted={onImportCompleted}
      />,
    );

    const fileInput = screen.getByLabelText(/choose csv file/i);
    await user.upload(fileInput, makeCsvFile("Title\nDune\n"));
    await screen.findByText("Goodreads");

    await user.click(screen.getByRole("button", { name: /import 2 books/i }));
    await screen.findByRole("progressbar", { name: /metadata enrichment progress/i });

    // Escape must not close while enriching
    await user.keyboard("{Escape}");
    expect(onClose).not.toHaveBeenCalled();

    await user.click(screen.getByRole("button", { name: /stop enriching/i }));
    expect(await screen.findByText(/enrichment was stopped early/i)).toBeInTheDocument();
    expect(enrichCallCount).toBe(1);
    expect(resolveFirstBatch).not.toBeNull();
    expect(onImportCompleted).toHaveBeenCalledWith({ imported: 30, updated: 0, enriched: 0 });
  });

  it("shows a graceful notice when the metadata provider is unavailable during enrichment", async () => {
    const user = userEvent.setup();
    const onImportCompleted = vi.fn();
    let enrichCalls = 0;
    const recordIds = Array.from({ length: 30 }, (_, index) => index + 1);

    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/api/books/import/csv/preview")) {
        return jsonResponse(makePreviewResponse({ invalid_rows: [], invalid_count: 0 }));
      }
      if (url.endsWith("/api/books/import/csv")) {
        return jsonResponse({
          detected_format: "goodreads",
          imported_count: 30,
          updated_count: 0,
          skipped_duplicates_count: 0,
          skipped_quota_count: 0,
          invalid_count: 0,
          enrichable_record_ids: recordIds,
          warnings: [],
        } satisfies CsvImportResponse);
      }
      if (url.endsWith("/api/books/import/csv/enrich")) {
        enrichCalls += 1;
        return jsonResponse({
          processed_count: 5,
          enriched_count: 3,
          not_found_count: 2,
          provider_unavailable: true,
          provider_error: "Open Library timed out.",
        } satisfies CsvEnrichResponse);
      }
      return jsonResponse({ detail: "Not found" }, 404);
    });

    const client = new BookTrackerApiClient({
      baseUrl: "http://127.0.0.1:8000",
      fetchImpl: fetchMock as unknown as typeof fetch,
    });

    render(
      <ImportExportModal
        open={true}
        client={client}
        onClose={vi.fn()}
        onImportCompleted={onImportCompleted}
      />,
    );

    await user.upload(screen.getByLabelText(/choose csv file/i), makeCsvFile("Title\nDune\n"));
    await screen.findByText("Goodreads");
    await user.click(screen.getByRole("button", { name: /import 2 books/i }));

    expect(await screen.findByText(/metadata provider unavailable:/i)).toBeInTheDocument();
    expect(screen.getByText(/open library timed out\./i)).toBeInTheDocument();
    expect(enrichCalls).toBe(1);
    expect(onImportCompleted).toHaveBeenCalledWith({ imported: 30, updated: 0, enriched: 3 });
  });

  it("rejects files over 5 MiB and empty CSV files client-side without calling the API", async () => {
    const user = userEvent.setup();
    const fetchMock = vi.fn<typeof fetch>();
    const client = new BookTrackerApiClient({
      baseUrl: "http://127.0.0.1:8000",
      fetchImpl: fetchMock,
    });

    render(
      <ImportExportModal
        open={true}
        client={client}
        onClose={vi.fn()}
        onImportCompleted={vi.fn()}
      />,
    );

    const fileInput = screen.getByLabelText(/choose csv file/i);
    const hugeFile = makeCsvFile("a", "huge.csv");
    Object.defineProperty(hugeFile, "size", { value: 5 * 1024 * 1024 + 1 });
    await user.upload(fileInput, hugeFile);

    expect(await screen.findByRole("alert")).toHaveTextContent(/exceeds the 5 mib limit/i);
    expect(fetchMock).not.toHaveBeenCalled();

    await user.upload(fileInput, makeCsvFile("   \n  ", "empty.csv"));
    expect(await screen.findByRole("alert")).toHaveTextContent(/selected csv file is empty/i);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("exports library CSV as dated Blob download, supports optional JSON backup, and displays export errors", async () => {
    const user = userEvent.setup();
    const onExportJson = vi.fn(async () => {
      const dummy: UserDataExportResponse = {
        exported_at: "2026-12-21T00:00:00Z",
        schema_version: "1.0",
        profile: {
          id: "u1",
          email: "reader@example.com",
          display_name: "Alex Reader",
          role: "user",
          tier: "self_hosted",
          has_password: false,
          oauth_accounts: [],
        },
        books: [],
        edition_overrides: [],
      };
      void dummy;
    });

    const originalCreateObjectURL = URL.createObjectURL;
    const originalRevokeObjectURL = URL.revokeObjectURL;
    const createObjectURLMock = vi.fn(() => "blob:mock-csv");
    const revokeObjectURLMock = vi.fn();
    Object.defineProperty(URL, "createObjectURL", {
      value: createObjectURLMock,
      configurable: true,
      writable: true,
    });
    Object.defineProperty(URL, "revokeObjectURL", {
      value: revokeObjectURLMock,
      configurable: true,
      writable: true,
    });

    let clickedDownloadName = "";
    const clickSpy = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (
      this: HTMLAnchorElement,
    ) {
      clickedDownloadName = this.download;
    });

    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(
        new Response("Title,Author\nDune,Frank Herbert\n", {
          status: 200,
          headers: { "Content-Type": "text/csv; charset=utf-8" },
        }),
      )
      .mockResolvedValueOnce(jsonResponse({ detail: "Rate limit exceeded" }, 429, "Too Many Requests"));

    const client = new BookTrackerApiClient({
      baseUrl: "http://127.0.0.1:8000",
      fetchImpl: fetchMock,
    });

    try {
      render(
        <ImportExportModal
          open={true}
          client={client}
          onClose={vi.fn()}
          onImportCompleted={vi.fn()}
          onExportJson={onExportJson}
        />,
      );

      await user.click(screen.getByRole("tab", { name: /export csv/i }));
      expect(screen.getByText(/goodreads-superset csv export/i)).toBeInTheDocument();

      await user.click(screen.getByRole("button", { name: /download library csv/i }));
      expect(await screen.findByText(/downloaded leafline-library-\d{4}-\d{2}-\d{2}\.csv\./i)).toBeInTheDocument();
      expect(createObjectURLMock).toHaveBeenCalledTimes(1);
      expect(clickSpy).toHaveBeenCalledTimes(1);
      expect(clickedDownloadName).toMatch(/^leafline-library-\d{4}-\d{2}-\d{2}\.csv$/);

      await user.click(screen.getByRole("button", { name: /download full json backup/i }));
      expect(onExportJson).toHaveBeenCalledTimes(1);

      await user.click(screen.getByRole("button", { name: /download library csv/i }));
      expect(await screen.findByRole("alert")).toHaveTextContent(/rate limit exceeded/i);
    } finally {
      Object.defineProperty(URL, "createObjectURL", {
        value: originalCreateObjectURL,
        configurable: true,
        writable: true,
      });
      Object.defineProperty(URL, "revokeObjectURL", {
        value: originalRevokeObjectURL,
        configurable: true,
        writable: true,
      });
    }
  });

  it("supports Restore JSON preview, update toggle, restore summary, and switching from Export CSV", async () => {
    const user = userEvent.setup();
    const onImportCompleted = vi.fn();
    let restoreBody: JsonBackupRestoreRequest | null = null;

    const previewPayload: JsonBackupPreviewResponse = {
      schema_version: "1.0",
      exported_at: "2026-12-21T09:00:00Z",
      total_books: 2,
      ready_to_import: 1,
      duplicate_count: 1,
      invalid_count: 0,
      total_sessions: 3,
      overrides_count: 1,
      sample_entries: [
        {
          entry_index: 1,
          title: "Dune",
          authors: ["Frank Herbert"],
          isbn: "9780441172719",
          status: "completed",
          rating: 10,
          read_date: "2026-03-10",
          session_count: 2,
          has_user_override: true,
          is_duplicate: false,
          warnings: [],
        },
        {
          entry_index: 2,
          title: "1984",
          authors: ["George Orwell"],
          isbn: "9780451524935",
          status: "reading",
          rating: null,
          read_date: null,
          session_count: 1,
          has_user_override: false,
          is_duplicate: true,
          warnings: [],
        },
      ],
      invalid_entries: [],
      cloud_max_books: 50,
      cloud_remaining_slots: 40,
    };

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/api/books/import/json/preview")) {
        return jsonResponse(previewPayload);
      }
      if (url.endsWith("/api/books/import/json")) {
        restoreBody = JSON.parse(String(init?.body)) as JsonBackupRestoreRequest;
        return jsonResponse({
          schema_version: "1.0",
          imported_books_count: 1,
          updated_books_count: 1,
          skipped_duplicates_count: 0,
          skipped_quota_count: 0,
          invalid_count: 0,
          sessions_restored_count: 2,
          sessions_skipped_count: 1,
          overrides_restored_count: 1,
          warnings: [],
        } satisfies JsonBackupRestoreResponse);
      }
      return jsonResponse({ detail: "Not found" }, 404);
    });

    const client = new BookTrackerApiClient({
      baseUrl: "http://127.0.0.1:8000",
      fetchImpl: fetchMock as unknown as typeof fetch,
    });

    render(
      <ImportExportModal
        open={true}
        client={client}
        onClose={vi.fn()}
        onImportCompleted={onImportCompleted}
      />,
    );

    // Jump from Export CSV to Restore JSON using the inline link.
    await user.click(screen.getByRole("tab", { name: /export csv/i }));
    await user.click(screen.getByRole("button", { name: /restore from a json backup/i }));

    const fileInput = screen.getByLabelText(/choose json backup file/i);
    const backupFile = makeJsonFile(
      JSON.stringify({ schema_version: "1.0", books: [] }),
      "backup.json",
    );
    await user.upload(fileInput, backupFile);

    expect(await screen.findByText(/schema v1\.0/i)).toBeInTheDocument();
    expect(screen.getByText(/cloud library quota: 40 of 50 slots remaining\./i)).toBeInTheDocument();
    expect(screen.getByText("Dune")).toBeInTheDocument();

    await user.click(screen.getByLabelText(/update existing duplicates/i));
    await user.click(screen.getByRole("button", { name: /restore backup/i }));

    expect(await screen.findByText(/backup restore complete/i)).toBeInTheDocument();
    expect(screen.getByText(/skipped 1 already-present session\./i)).toBeInTheDocument();
    expect(restoreBody).toMatchObject({ update_existing: true });
    expect(onImportCompleted).toHaveBeenCalledWith({
      imported: 1,
      updated: 1,
      enriched: 0,
      sessionsRestored: 2,
      overridesRestored: 1,
    });
  });

  it("rejects empty and oversized JSON backup files client-side and surfaces preview API errors", async () => {
    const user = userEvent.setup();
    const fetchMock = vi.fn(async () =>
      jsonResponse({ detail: "Unsupported backup schema_version '9.9'." }, 422),
    );
    const client = new BookTrackerApiClient({
      baseUrl: "http://127.0.0.1:8000",
      fetchImpl: fetchMock as unknown as typeof fetch,
    });

    render(
      <ImportExportModal
        open={true}
        client={client}
        onClose={vi.fn()}
        onImportCompleted={vi.fn()}
      />,
    );

    await user.click(screen.getByRole("tab", { name: /restore json/i }));
    const fileInput = screen.getByLabelText(/choose json backup file/i);

    const hugeFile = makeJsonFile("a", "huge.json");
    Object.defineProperty(hugeFile, "size", { value: 10 * 1024 * 1024 + 1 });
    await user.upload(fileInput, hugeFile);
    expect(await screen.findByRole("alert")).toHaveTextContent(/exceeds the 10 mib limit/i);
    expect(fetchMock).not.toHaveBeenCalled();

    const emptyFile = makeJsonFile("   ", "empty.json");
    await user.upload(fileInput, emptyFile);
    expect(await screen.findByRole("alert")).toHaveTextContent(/selected json backup file is empty/i);
    expect(fetchMock).not.toHaveBeenCalled();

    const badSchemaFile = makeJsonFile('{"schema_version":"9.9","books":[]}', "old.json");
    await user.upload(fileInput, badSchemaFile);
    expect(await screen.findByRole("alert")).toHaveTextContent(/unsupported backup schema_version/i);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("sends typed requests for previewJsonBackup and restoreJsonBackup client methods", async () => {
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(
        jsonResponse({
          schema_version: "1.0",
          exported_at: null,
          total_books: 0,
          ready_to_import: 0,
          duplicate_count: 0,
          invalid_count: 0,
          total_sessions: 0,
          overrides_count: 0,
          sample_entries: [],
          invalid_entries: [],
          cloud_max_books: null,
          cloud_remaining_slots: null,
        } satisfies JsonBackupPreviewResponse),
      )
      .mockResolvedValueOnce(
        jsonResponse({
          schema_version: "1.0",
          imported_books_count: 0,
          updated_books_count: 0,
          skipped_duplicates_count: 0,
          skipped_quota_count: 0,
          invalid_count: 0,
          sessions_restored_count: 0,
          sessions_skipped_count: 0,
          overrides_restored_count: 0,
          warnings: [],
        } satisfies JsonBackupRestoreResponse),
      );

    const client = new BookTrackerApiClient({
      baseUrl: "http://127.0.0.1:8000",
      fetchImpl: fetchMock,
    });

    await client.previewJsonBackup('{"schema_version":"1.0","books":[]}');
    await client.restoreJsonBackup({
      json_text: '{"schema_version":"1.0","books":[]}',
      update_existing: true,
    });

    expect(fetchMock).toHaveBeenNthCalledWith(
      1,
      "http://127.0.0.1:8000/api/books/import/json/preview",
      expect.objectContaining({ method: "POST" }),
    );
    expect(fetchMock).toHaveBeenNthCalledWith(
      2,
      "http://127.0.0.1:8000/api/books/import/json",
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify({
          json_text: '{"schema_version":"1.0","books":[]}',
          update_existing: true,
        }),
      }),
    );
  });
});
