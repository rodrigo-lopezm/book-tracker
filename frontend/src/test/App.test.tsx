import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import App from "../App";
import { BookTrackerApiClient } from "../api/client";
import type { PaginatedResponse, UserBookResponse } from "../types/api";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

const SAMPLE_BOOK: UserBookResponse = {
  id: 7,
  user_id: "local-user",
  book: {
    isbn: "9781635575637",
    title: "Piranesi",
    authors: ["Susanna Clarke"],
    genres: ["Fantasy"],
    publish_date: "2020-09-15",
    work_id: "openlibrary:/works/OL20949334W",
    cover_url: "https://covers.openlibrary.org/b/id/999-M.jpg",
    literary_form: "novel",
    format: "hardcover",
    page_count: 245,
    duration_minutes: null,
    language: "en",
    publisher: "Bloomsbury",
    source: "open_library",
    created_by_user_id: null,
  },
  status: "reading",
  rating: 5,
  rereads: 0,
  notes: null,
  read_date: null,
};

beforeEach(() => {
  window.localStorage.clear();
  document.documentElement.classList.remove("dark");
});

afterEach(() => {
  cleanup();
});

describe("App foundation shell", () => {
  it("renders connected status and Cover Grid from FastAPI", async () => {
    const booksPage: PaginatedResponse<UserBookResponse> = {
      items: [SAMPLE_BOOK],
      total: 1,
      limit: 12,
      offset: 0,
    };

    const fetchMock = vi.fn<typeof fetch>().mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/health")) {
        return jsonResponse({ status: "ok" });
      }
      if (url.includes("/api/books")) {
        return jsonResponse(booksPage);
      }
      return jsonResponse({ detail: "Not found" }, 404);
    });

    const client = new BookTrackerApiClient({
      baseUrl: "http://localhost:8000",
      fetchImpl: fetchMock,
    });

    render(<App client={client} />);

    expect(await screen.findByTestId("book-cover-grid")).toBeInTheDocument();
    expect(screen.getByText("Piranesi")).toBeInTheDocument();
    expect(screen.getByText("Susanna Clarke")).toBeInTheDocument();
    expect(screen.queryByText("API connected")).not.toBeInTheDocument();
    expect(screen.queryByText("API offline")).not.toBeInTheDocument();
    expect(screen.getByText("Hardcover · 245 pp.")).toBeInTheDocument();
    expect(screen.getByText("Showing 1–1 of 1")).toBeInTheDocument();
  });

  it("renders empty shelf state when backend is healthy with zero books", async () => {
    const emptyPage: PaginatedResponse<UserBookResponse> = {
      items: [],
      total: 0,
      limit: 12,
      offset: 0,
    };

    const fetchMock = vi.fn<typeof fetch>().mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/health")) {
        return jsonResponse({ status: "ok" });
      }
      return jsonResponse(emptyPage);
    });

    const client = new BookTrackerApiClient({
      baseUrl: "http://localhost:8000",
      fetchImpl: fetchMock,
    });

    render(<App client={client} />);

    expect(await screen.findByText("No books on this shelf yet")).toBeInTheDocument();
    expect(screen.queryByText(/self-hosted fastapi backend/i)).not.toBeInTheDocument();
  });

  it("shows clear error banner when backend is unreachable and recovers on retry without latching self-hosted mode", async () => {
    const user = userEvent.setup();
    let calls = 0;
    const fetchMock = vi.fn<typeof fetch>().mockImplementation(async (input) => {
      calls += 1;
      const url = String(input);
      if (calls === 1) {
        throw new TypeError("Failed to fetch");
      }
      if (url.endsWith("/api/auth/me")) {
        return jsonResponse({
          auth_enabled: true,
          authenticated: false,
          providers: ["github", "google"],
          user: null,
          cloud: {
            official_cloud_mode: true,
            advanced_analytics_enabled: false,
            max_tracked_books: 500,
            tracked_books_count: null,
            supporter_url: null,
          },
        });
      }
      return jsonResponse({ detail: "Not found" }, 404);
    });

    const client = new BookTrackerApiClient({
      baseUrl: "http://localhost:8000",
      fetchImpl: fetchMock,
    });

    render(<App client={client} />);

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Unable to connect to the backend");
    expect(alert).toHaveTextContent("Failed to fetch");
    expect(screen.getByText("API offline")).toBeInTheDocument();

    // Clicking Retry re-queries /api/auth/me and properly loads the Cloud Sign-In view.
    await user.click(screen.getByRole("button", { name: /retry connection/i }));
    expect(await screen.findByRole("link", { name: /continue with github/i })).toBeInTheDocument();
  });

  it("handles 401 session expiry centrally across API calls and returns to Sign-In", async () => {
    const user = userEvent.setup();
    let expireSession = false;

    const fetchMock = vi.fn<typeof fetch>().mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.endsWith("/api/auth/me")) {
        return jsonResponse({
          auth_enabled: true,
          authenticated: true,
          providers: ["github"],
          user: {
            id: "u-1",
            email: "reader@example.com",
            display_name: "Reader",
            role: "user",
            tier: "free",
            has_password: false,
            oauth_accounts: [{ provider: "github", provider_email: "reader@example.com", linked_at: null }],
          },
        });
      }
      if (url.endsWith("/health")) {
        return jsonResponse({ status: "ok" });
      }
      if (url.includes("/api/books") && init?.method === "PATCH" && expireSession) {
        return jsonResponse({ detail: "Authentication required." }, 401);
      }
      if (url.includes("/api/books")) {
        return jsonResponse({ items: [SAMPLE_BOOK], total: 1, limit: 12, offset: 0 });
      }
      return jsonResponse({ detail: "Not found" }, 404);
    });

    const client = new BookTrackerApiClient({
      baseUrl: "http://localhost:8000",
      fetchImpl: fetchMock,
    });

    render(<App client={client} />);
    expect(await screen.findByText("Piranesi")).toBeInTheDocument();

    expireSession = true;
    const statusSelect = screen.getByLabelText(/status for piranesi/i);
    await user.selectOptions(statusSelect, "completed");

    expect(await screen.findByRole("link", { name: /continue with github/i })).toBeInTheDocument();
  });

  it("toggles Nightstand dark mode and updates html.dark class", async () => {
    const user = userEvent.setup();
    const fetchMock = vi.fn<typeof fetch>().mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/health")) {
        return jsonResponse({ status: "ok" });
      }
      return jsonResponse({ items: [], total: 0, limit: 12, offset: 0 });
    });

    const client = new BookTrackerApiClient({
      baseUrl: "http://localhost:8000",
      fetchImpl: fetchMock,
    });

    render(<App client={client} />);
    await screen.findByText("No books on this shelf yet");

    const toggle = screen.getByRole("button", { name: /toggle nightstand dark mode/i });
    expect(toggle).toHaveAttribute("aria-pressed", "false");
    expect(document.documentElement.classList.contains("dark")).toBe(false);

    await user.click(toggle);
    await waitFor(() => {
      expect(document.documentElement.classList.contains("dark")).toBe(true);
    });
    expect(toggle).toHaveAttribute("aria-pressed", "true");
    expect(window.localStorage.getItem("book-tracker-theme")).toBe("dark");
  });
});
