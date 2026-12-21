import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { App } from "../App";
import { BookTrackerApiClient } from "../api/client";
import {
  UPDATE_NOTIFICATIONS_STORAGE_KEY,
  useUpdateChecker,
} from "../hooks/useUpdateChecker";
import type { AuthMeResponse, UpdateStatusResponse } from "../types/api";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function SwHarness({
  client,
  onReload,
}: {
  client: BookTrackerApiClient;
  onReload: () => void;
}) {
  const checker = useUpdateChecker({
    client,
    enabled: true,
    reloadPage: onReload,
  });
  return (
    <div>
      <span data-testid="sw-ready">{String(checker.swUpdateReady)}</span>
      <button type="button" onClick={checker.applySwUpdate}>
        Apply SW update
      </button>
    </div>
  );
}

describe("Toggleable Update Notifications & Button-Press Updates", () => {
  beforeEach(() => {
    window.localStorage.clear();
    window.history.replaceState({}, "", "/");
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("shows update banner & sidebar badge, lets user toggle notifications off/on, and opens instructions modal", async () => {
    const user = userEvent.setup();
    let updateStatusCalls = 0;
    let checkNowCalls = 0;

    const availableStatus: UpdateStatusResponse = {
      current_version: "1.1.0",
      latest_version: "1.2.0",
      update_available: true,
      check_enabled: true,
      status: "update_available",
      release_url: "https://github.com/rodrigo-lopezm/book-tracker/releases/tag/v1.2.0",
      published_at: "2026-12-25T10:00:00Z",
      checked_at: "2026-12-25T11:00:00Z",
      can_trigger_update: false,
      error_message: null,
    };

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
      if (url.endsWith("/api/system/updates") && method === "GET") {
        updateStatusCalls += 1;
        return jsonResponse(availableStatus);
      }
      if (url.endsWith("/api/system/updates/check") && method === "POST") {
        checkNowCalls += 1;
        return jsonResponse(availableStatus);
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

    // Banner appears automatically with release details.
    const banner = await screen.findByRole("region", { name: /update available/i });
    expect(banner).toHaveTextContent(/v1\.2\.0/i);
    expect(banner).toHaveTextContent(/running v1\.1\.0/i);
    expect(updateStatusCalls).toBe(1);

    // Clicking "How to update" opens UpdateModal with release link, copyable command, and toggle switch.
    await user.click(within(banner).getByRole("button", { name: /how to update/i }));
    const dialog = await screen.findByRole("dialog", { name: /app & server updates/i });
    expect(within(dialog).getByRole("link", { name: /view release notes/i })).toHaveAttribute(
      "href",
      "https://github.com/rodrigo-lopezm/book-tracker/releases/tag/v1.2.0",
    );
    expect(within(dialog).getByText(/docker-compose\.ghcr\.yml pull/i)).toBeInTheDocument();

    // Check now triggers POST /api/system/updates/check.
    await user.click(within(dialog).getByRole("button", { name: /check now/i }));
    await waitFor(() => expect(checkNowCalls).toBe(1));

    // Toggling notifications OFF hides banner & persists preference in localStorage.
    const toggle = within(dialog).getByRole("switch", { name: /toggle update notifications/i });
    expect(toggle).toHaveAttribute("aria-checked", "true");
    await user.click(toggle);
    expect(toggle).toHaveAttribute("aria-checked", "false");
    expect(window.localStorage.getItem(UPDATE_NOTIFICATIONS_STORAGE_KEY)).toBe("false");

    await user.click(within(dialog).getByRole("button", { name: /^close$/i }));
    await waitFor(() =>
      expect(screen.queryByRole("dialog", { name: /app & server updates/i })).not.toBeInTheDocument(),
    );
    expect(screen.queryByRole("region", { name: /update available/i })).not.toBeInTheDocument();

    // Re-open Updates from footer and toggle back ON -> banner returns.
    const updatesButtons = screen.getAllByRole("button", { name: /^updates$/i });
    await user.click(updatesButtons[0]);
    const reopened = await screen.findByRole("dialog", { name: /app & server updates/i });
    await user.click(within(reopened).getByRole("switch", { name: /toggle update notifications/i }));
    expect(window.localStorage.getItem(UPDATE_NOTIFICATIONS_STORAGE_KEY)).toBe("true");
    expect(await screen.findByRole("region", { name: /update available/i })).toBeInTheDocument();
  });

  it("supports one-click Update now button when server update webhook is configured", async () => {
    const user = userEvent.setup();
    let applyCalls = 0;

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
      if (url.endsWith("/api/system/updates") && method === "GET") {
        return jsonResponse({
          current_version: "1.1.0",
          latest_version: "1.2.0",
          update_available: true,
          check_enabled: true,
          status: "update_available",
          release_url: "https://github.com/rodrigo-lopezm/book-tracker/releases/tag/v1.2.0",
          published_at: null,
          checked_at: null,
          can_trigger_update: true,
          error_message: null,
        } satisfies UpdateStatusResponse);
      }
      if (url.endsWith("/api/system/updates/apply") && method === "POST") {
        applyCalls += 1;
        return jsonResponse(
          {
            triggered: true,
            message: "Update triggered. Reload once containers restart.",
          },
          202,
        );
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
    const banner = await screen.findByRole("region", { name: /update available/i });
    await user.click(within(banner).getByRole("button", { name: /update now/i }));

    await waitFor(() => expect(applyCalls).toBe(1));
    expect(await screen.findByText(/server update triggered/i)).toBeInTheDocument();
  });

  it("skips automatic update checks when notifications are disabled in localStorage and hides Updates for non-admin cloud users", async () => {
    window.localStorage.setItem(UPDATE_NOTIFICATIONS_STORAGE_KEY, "false");
    let updateCalls = 0;

    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/api/auth/me")) {
        return jsonResponse({
          auth_enabled: true,
          authenticated: true,
          providers: ["github"],
          user: {
            id: "u-cloud",
            email: "reader@example.com",
            display_name: "Cloud Reader",
            role: "user",
            tier: "free",
            has_password: false,
            oauth_accounts: [],
          },
          cloud: {
            official_cloud_mode: true,
            advanced_analytics_enabled: false,
            max_tracked_books: 500,
            tracked_books_count: 0,
            supporter_url: null,
          },
        } satisfies AuthMeResponse);
      }
      if (url.endsWith("/health")) {
        return jsonResponse({ status: "ok" });
      }
      if (url.includes("/api/system/updates")) {
        updateCalls += 1;
        return jsonResponse({ detail: "Should not be called" }, 500);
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
    expect(updateCalls).toBe(0);
    expect(screen.queryByRole("button", { name: /^updates$/i })).not.toBeInTheDocument();
  });

  it("activates a waiting PWA Service Worker with SKIP_WAITING and reloads on controllerchange", async () => {
    const user = userEvent.setup();
    const postMessage = vi.fn();
    const reloadSpy = vi.fn();
    let controllerChangeListener: (() => void) | null = null;

    const originalSw = navigator.serviceWorker;
    Object.defineProperty(navigator, "serviceWorker", {
      configurable: true,
      value: {
        controller: {} as ServiceWorker,
        getRegistration: vi.fn(async () => ({
          waiting: { postMessage } as unknown as ServiceWorker,
          addEventListener: vi.fn(),
          removeEventListener: vi.fn(),
          update: vi.fn(async () => undefined),
        })),
        addEventListener: vi.fn((event: string, listener: () => void) => {
          if (event === "controllerchange") {
            controllerChangeListener = listener;
          }
        }),
        removeEventListener: vi.fn(),
      },
    });

    const client = new BookTrackerApiClient({
      baseUrl: "http://127.0.0.1:8000",
      fetchImpl: vi.fn(async () => jsonResponse({ detail: "Not found" }, 404)) as unknown as typeof fetch,
    });

    try {
      render(<SwHarness client={client} onReload={reloadSpy} />);
      await waitFor(() => expect(screen.getByTestId("sw-ready")).toHaveTextContent("true"));

      await user.click(screen.getByRole("button", { name: /apply sw update/i }));
      expect(postMessage).toHaveBeenCalledWith({ type: "SKIP_WAITING" });

      act(() => {
        controllerChangeListener?.();
      });
      expect(reloadSpy).toHaveBeenCalledTimes(1);
    } finally {
      Object.defineProperty(navigator, "serviceWorker", {
        configurable: true,
        value: originalSw,
      });
    }
  });
});
