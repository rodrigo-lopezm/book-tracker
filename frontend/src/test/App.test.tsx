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
    expect(screen.getByText("API connected")).toBeInTheDocument();
    expect(screen.getByText("Hardcover · 245 pp.")).toBeInTheDocument();
    expect(screen.getByText("1 book tracked")).toBeInTheDocument();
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
    expect(screen.getByText("0 books tracked")).toBeInTheDocument();
  });

  it("shows clear error banner when backend is unreachable", async () => {
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockRejectedValue(new TypeError("Failed to fetch"));

    const client = new BookTrackerApiClient({
      baseUrl: "http://localhost:8000",
      fetchImpl: fetchMock,
    });

    render(<App client={client} />);

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Unable to connect to the FastAPI backend");
    expect(alert).toHaveTextContent("Failed to fetch");
    expect(screen.getByText("API offline")).toBeInTheDocument();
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
