import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { App } from "../App";
import { BookTrackerApiClient } from "../api/client";
import { IsbnScannerPanel } from "../components/IsbnScannerPanel";
import type { AuthMeResponse, BookLookupResponse, UserBookResponse } from "../types/api";
import { extractValidBookIsbn, isLiveCameraSupported } from "../utils/barcode";
import {
  MAX_SCAN_QUEUE_SIZE,
  SCAN_QUEUE_DISMISSED_KEY,
  SCAN_QUEUE_STORAGE_KEY,
  enqueueScannedIsbn,
  readScanQueue,
  readScanQueueBannerDismissed,
  removeScannedIsbn,
  writeScanQueue,
  writeScanQueueBannerDismissed,
} from "../utils/scanQueue";

const DUNE_ISBN13 = "9780441172719";
const HOBBIT_ISBN13 = "9780044403371";
const NINETEEN_EIGHTY_FOUR_ISBN13 = "9780451524935";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("Milestone 10.3 — Barcode & Scan Queue Utils", () => {
  beforeEach(() => {
    window.localStorage.clear();
  });

  it("extracts only valid 978/979 ISBN-13 barcodes and handles EAN+5 price add-ons", () => {
    expect(extractValidBookIsbn(DUNE_ISBN13)).toBe(DUNE_ISBN13);
    expect(extractValidBookIsbn("978-0-441-17271-9")).toBe(DUNE_ISBN13);
    expect(extractValidBookIsbn(`${DUNE_ISBN13}50999`)).toBe(DUNE_ISBN13);
    // Invalid checksum
    expect(extractValidBookIsbn("9780441172710")).toBeNull();
    // Non-book EAN-13 (not 978/979 prefix)
    expect(extractValidBookIsbn("4006381333931")).toBeNull();
    // UPC-A / EAN-8 / ISBN-10 rejected
    expect(extractValidBookIsbn("036000291452")).toBeNull();
    expect(extractValidBookIsbn("0441172717")).toBeNull();
  });

  it("detects insecure HTTP LAN context cleanly in isLiveCameraSupported", () => {
    const descriptor = Object.getOwnPropertyDescriptor(window, "isSecureContext");
    try {
      Object.defineProperty(window, "isSecureContext", {
        value: false,
        configurable: true,
      });
      expect(isLiveCameraSupported()).toEqual({
        supported: false,
        reason: "insecure_context",
      });
    } finally {
      if (descriptor) {
        Object.defineProperty(window, "isSecureContext", descriptor);
      }
    }
  });

  it("persists, deduplicates, caps, and removes queued ISBNs in localStorage", () => {
    let items = readScanQueue();
    expect(items).toEqual([]);

    const first = enqueueScannedIsbn(items, "0441172717", "2026-12-21T10:00:00Z");
    expect(first.added).toBe(true);
    expect(first.isbn).toBe(DUNE_ISBN13);
    items = first.items;

    const dup = enqueueScannedIsbn(items, DUNE_ISBN13);
    expect(dup.added).toBe(false);
    expect(dup.items).toHaveLength(1);

    const invalid = enqueueScannedIsbn(items, "not-an-isbn");
    expect(invalid.added).toBe(false);
    expect(invalid.isbn).toBeNull();

    const second = enqueueScannedIsbn(items, HOBBIT_ISBN13, "2026-12-21T10:01:00Z");
    expect(second.added).toBe(true);
    writeScanQueue(second.items);

    const reloaded = readScanQueue();
    expect(reloaded.map((item) => item.isbn)).toEqual([DUNE_ISBN13, HOBBIT_ISBN13]);

    const afterRemove = removeScannedIsbn(reloaded, DUNE_ISBN13);
    expect(afterRemove.map((item) => item.isbn)).toEqual([HOBBIT_ISBN13]);
    writeScanQueue([]);
    expect(window.localStorage.getItem(SCAN_QUEUE_STORAGE_KEY)).toBeNull();

    writeScanQueueBannerDismissed(true);
    expect(readScanQueueBannerDismissed()).toBe(true);
    expect(window.localStorage.getItem(SCAN_QUEUE_DISMISSED_KEY)).toBe("true");
    writeScanQueueBannerDismissed(false);
    expect(readScanQueueBannerDismissed()).toBe(false);
    expect(MAX_SCAN_QUEUE_SIZE).toBe(100);
  });
});

describe("Milestone 10.3 — IsbnScannerPanel", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("runs single-scan detection and releases camera tracks on unmount/close", async () => {
    const stopSpy = vi.fn();
    let emitDetected: ((isbn: string) => void) | null = null;
    const onSingleScan = vi.fn();

    const scannerImpl = vi.fn(
      async (_video: HTMLVideoElement, callbacks: { onDetected: (isbn: string) => void; onEngineReady?: (engine: "native" | "zxing") => void }) => {
        emitDetected = callbacks.onDetected;
        callbacks.onEngineReady?.("native");
        return stopSpy;
      },
    );

    const { unmount } = render(
      <IsbnScannerPanel
        open={true}
        queueCount={0}
        queuedIsbns={new Set()}
        onSingleScan={onSingleScan}
        onBulkScan={vi.fn(() => ({ added: true, queueCount: 1 }))}
        onClose={vi.fn()}
        scannerImpl={scannerImpl}
        cameraSupportCheck={() => ({ supported: true, reason: null })}
      />,
    );

    expect(await screen.findByText(/native scanner/i)).toBeInTheDocument();
    expect(emitDetected).not.toBeNull();
    emitDetected!(DUNE_ISBN13);
    emitDetected!(HOBBIT_ISBN13); // ignored after first single scan
    expect(onSingleScan).toHaveBeenCalledTimes(1);
    expect(onSingleScan).toHaveBeenCalledWith(DUNE_ISBN13);

    unmount();
    expect(stopSpy).toHaveBeenCalledTimes(1);
  });

  it("supports bulk-scan queuing with duplicate feedback and cooldown", async () => {
    const user = userEvent.setup();
    let emitDetected: ((isbn: string) => void) | null = null;
    const queued = new Set<string>();

    const scannerImpl = vi.fn(
      async (_video: HTMLVideoElement, callbacks: { onDetected: (isbn: string) => void }) => {
        emitDetected = callbacks.onDetected;
        return vi.fn();
      },
    );
    const onBulkScan = vi.fn((isbn: string) => {
      if (queued.has(isbn)) {
        return { added: false, queueCount: queued.size };
      }
      queued.add(isbn);
      return { added: true, queueCount: queued.size };
    });

    render(
      <IsbnScannerPanel
        open={true}
        queueCount={0}
        queuedIsbns={queued}
        onSingleScan={vi.fn()}
        onBulkScan={onBulkScan}
        onClose={vi.fn()}
        scannerImpl={scannerImpl}
        cameraSupportCheck={() => ({ supported: true, reason: null })}
      />,
    );

    await user.click(screen.getByRole("button", { name: /bulk scan queue/i }));
    await waitFor(() => expect(emitDetected).not.toBeNull());

    emitDetected!(DUNE_ISBN13);
    expect(await screen.findByRole("status")).toHaveTextContent(`Added ${DUNE_ISBN13} (1 in queue)`);

    // Immediate duplicate of same ISBN is suppressed by cooldown.
    emitDetected!(DUNE_ISBN13);
    expect(onBulkScan).toHaveBeenCalledTimes(1);

    // Different ISBN queues immediately.
    emitDetected!(HOBBIT_ISBN13);
    expect(await screen.findByRole("status")).toHaveTextContent(`Added ${HOBBIT_ISBN13} (2 in queue)`);
  });

  it("shows HTTPS/localhost guidance on plain HTTP LAN and supports barcode photo fallback", async () => {
    const user = userEvent.setup();
    const onSingleScan = vi.fn();
    const scannerImpl = vi.fn();
    const imageDecoderImpl = vi
      .fn<(file: File) => Promise<string | null>>()
      .mockResolvedValueOnce(null)
      .mockResolvedValueOnce(NINETEEN_EIGHTY_FOUR_ISBN13);

    render(
      <IsbnScannerPanel
        open={true}
        queueCount={0}
        queuedIsbns={new Set()}
        onSingleScan={onSingleScan}
        onBulkScan={vi.fn(() => ({ added: true, queueCount: 1 }))}
        onClose={vi.fn()}
        scannerImpl={scannerImpl}
        imageDecoderImpl={imageDecoderImpl}
        cameraSupportCheck={() => ({ supported: false, reason: "insecure_context" })}
      />,
    );

    expect(screen.getByText(/live camera requires https or localhost/i)).toBeInTheDocument();
    expect(scannerImpl).not.toHaveBeenCalled();

    const photoInput = screen.getByLabelText(/scan barcode from photo/i);
    await user.upload(photoInput, new File(["img1"], "blurry.jpg", { type: "image/jpeg" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/no valid isbn-13 barcode/i);
    expect(onSingleScan).not.toHaveBeenCalled();

    await user.upload(photoInput, new File(["img2"], "clear.jpg", { type: "image/jpeg" }));
    await waitFor(() => expect(onSingleScan).toHaveBeenCalledWith(NINETEEN_EIGHTY_FOUR_ISBN13));
  });

  it("shows explicit queue-full feedback when the scan queue reaches capacity", async () => {
    const user = userEvent.setup();
    let emitDetected: ((isbn: string) => void) | null = null;
    const scannerImpl = vi.fn(
      async (_video: HTMLVideoElement, callbacks: { onDetected: (isbn: string) => void }) => {
        emitDetected = callbacks.onDetected;
        return vi.fn();
      },
    );

    render(
      <IsbnScannerPanel
        open={true}
        queueCount={MAX_SCAN_QUEUE_SIZE}
        queuedIsbns={new Set()}
        onSingleScan={vi.fn()}
        onBulkScan={vi.fn(() => ({ added: false, reason: "full" as const, queueCount: MAX_SCAN_QUEUE_SIZE }))}
        onClose={vi.fn()}
        scannerImpl={scannerImpl}
        cameraSupportCheck={() => ({ supported: true, reason: null })}
      />,
    );

    await user.click(screen.getByRole("button", { name: /bulk scan queue/i }));
    await waitFor(() => expect(emitDetected).not.toBeNull());
    emitDetected!(DUNE_ISBN13);
    expect(await screen.findByRole("status")).toHaveTextContent(/scan queue is full/i);
  });
});

describe("Milestone 10.3 — App Bulk Scan Queue & Dismissible Reminder", () => {
  beforeEach(() => {
    window.localStorage.clear();
    window.history.replaceState({}, "", "/");
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("shows dismissible queue reminder, lets user pick queued books out of order, and removes only saved ISBN", async () => {
    const user = userEvent.setup();
    writeScanQueue([
      { isbn: DUNE_ISBN13, scannedAt: "2026-12-21T10:00:00Z" },
      { isbn: HOBBIT_ISBN13, scannedAt: "2026-12-21T10:01:00Z" },
    ]);

    const hobbitLookup: BookLookupResponse = {
      book: {
        isbn: HOBBIT_ISBN13,
        title: "The Hobbit",
        authors: ["J.R.R. Tolkien"],
        genres: ["Fantasy"],
        publish_date: "1937",
        work_id: null,
        cover_url: null,
        literary_form: "novel",
        format: "paperback",
        page_count: 310,
        duration_minutes: null,
        language: "en",
        publisher: "Allen & Unwin",
        source: "open_library",
        created_by_user_id: null,
      },
      in_local_catalog: false,
      already_tracked: false,
      existing_record: null,
    };

    const savedHobbit: UserBookResponse = {
      id: 42,
      user_id: "local",
      book: hobbitLookup.book,
      status: "to_read",
      rating: null,
      rereads: 0,
      notes: null,
      read_date: null,
    };

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = typeof input === "string" ? input : input.toString();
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
      if (url.includes(`/api/books/lookup/${HOBBIT_ISBN13}`)) {
        return jsonResponse(hobbitLookup);
      }
      if (url.endsWith("/api/books") && init?.method === "POST") {
        return jsonResponse(savedHobbit, 201);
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

    // Reminder banner appears automatically for the 2 queued books.
    expect(
      await screen.findByText(/waiting in your review queue\./i),
    ).toBeInTheDocument();
    expect(screen.getByText("2")).toBeInTheDocument();

    // Dismissing hides the reminder without clearing localStorage queue.
    await user.click(screen.getByRole("button", { name: /dismiss scanned queue reminder/i }));
    await waitFor(() =>
      expect(screen.queryByText(/waiting in your review queue\./i)).not.toBeInTheDocument(),
    );
    expect(readScanQueue().map((item) => item.isbn)).toEqual([DUNE_ISBN13, HOBBIT_ISBN13]);

    // Open Add Book modal, pick the 2nd ISBN out of order, look up, and save.
    await user.click(screen.getByRole("button", { name: /^add book$/i }));
    expect(await screen.findByText(/scanned queue \(2\)/i)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: HOBBIT_ISBN13 }));
    expect(await screen.findByRole("heading", { name: "The Hobbit" })).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /add to library/i }));
    await waitFor(() =>
      expect(readScanQueue().map((item) => item.isbn)).toEqual([DUNE_ISBN13]),
    );
  });

  it("reports accurate Added status on live bulk enqueue and clears scan queue on sign-out", async () => {
    const user = userEvent.setup();
    vi.spyOn(await import("../utils/barcode"), "decodeIsbnFromImageFile")
      .mockResolvedValueOnce(DUNE_ISBN13)
      .mockResolvedValueOnce(HOBBIT_ISBN13);

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = typeof input === "string" ? input : input.toString();
      const method = (init?.method ?? "GET").toUpperCase();
      if (url.endsWith("/api/auth/me")) {
        return jsonResponse({
          auth_enabled: true,
          authenticated: true,
          local_auth_enabled: true,
          providers: [],
          user: {
            id: "u-scanner",
            username: "scanner",
            email: null,
            display_name: "Scanner Reader",
            role: "user",
            tier: "self_hosted",
            has_password: true,
            oauth_accounts: [],
          },
        } satisfies AuthMeResponse);
      }
      if (url.endsWith("/api/auth/logout") && method === "POST") {
        return new Response(null, { status: 204 });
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

    // Open Add Book -> Scan ISBN -> Bulk scan queue -> upload photo for Dune.
    await user.click(screen.getByRole("button", { name: /^add book$/i }));
    const firstDialog = await screen.findByRole("dialog", { name: /add a book/i });
    await user.click(within(firstDialog).getByRole("button", { name: /scan isbn/i }));
    await user.click(within(firstDialog).getByRole("button", { name: /bulk scan queue/i }));

    const photoInput = within(firstDialog).getByLabelText(/scan barcode from photo/i);
    await user.upload(photoInput, new File(["img1"], "dune.jpg", { type: "image/jpeg" }));

    // Regression: React 19 must NOT misreport newly queued ISBN as "Already in queue".
    expect(await within(firstDialog).findByRole("status")).toHaveTextContent(
      `Added ${DUNE_ISBN13} (1 in queue)`,
    );
    expect(readScanQueue().map((item) => item.isbn)).toEqual([DUNE_ISBN13]);

    // Close modal, dismiss reminder banner, then scan a second book -> banner reappears.
    await user.click(within(firstDialog).getByRole("button", { name: /close add book modal/i }));
    await waitFor(() =>
      expect(screen.queryByRole("dialog", { name: /add a book/i })).not.toBeInTheDocument(),
    );
    await user.click(await screen.findByRole("button", { name: /dismiss scanned queue reminder/i }));
    expect(readScanQueueBannerDismissed()).toBe(true);

    await user.click(screen.getByRole("button", { name: /^add book$/i }));
    const secondDialog = await screen.findByRole("dialog", { name: /add a book/i });
    await user.click(within(secondDialog).getByRole("button", { name: /scan isbn/i }));
    await user.click(within(secondDialog).getByRole("button", { name: /bulk scan queue/i }));
    await user.upload(
      within(secondDialog).getByLabelText(/scan barcode from photo/i),
      new File(["img2"], "hobbit.jpg", { type: "image/jpeg" }),
    );
    expect(await within(secondDialog).findByRole("status")).toHaveTextContent(
      `Added ${HOBBIT_ISBN13} (2 in queue)`,
    );
    expect(readScanQueueBannerDismissed()).toBe(false);

    await user.click(within(secondDialog).getByRole("button", { name: /close add book modal/i }));
    await waitFor(() =>
      expect(screen.queryByRole("dialog", { name: /add a book/i })).not.toBeInTheDocument(),
    );
    expect(await screen.findByText(/waiting in your review queue\./i)).toBeInTheDocument();

    // Signing out clears localStorage scan queue for shared-browser privacy.
    const accountButtons = screen.getAllByRole("button", { name: /manage account/i });
    await user.click(accountButtons[accountButtons.length - 1]);
    await user.click(await screen.findByRole("button", { name: /^sign out$/i }));
    expect(await screen.findByRole("heading", { name: /sign in to leafline/i })).toBeInTheDocument();
    expect(readScanQueue()).toEqual([]);
  });
});
