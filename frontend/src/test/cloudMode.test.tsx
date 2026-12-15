import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { App } from "../App";
import { BookTrackerApiClient } from "../api/client";
import type {
  AnalyticsOverviewResponse,
  AuthMeResponse,
  CommunitySuggestionsResponse,
  UserBookResponse,
} from "../types/api";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("Milestone 9.2 — Cloud Quotas, Supporter Perks & Community Suggestions UI", () => {
  beforeEach(() => {
    window.localStorage.clear();
    window.history.replaceState({}, "", "/");
  });

  it("keeps Core Analytics visible, shows Voluntary Supporter Perk card, and applies community suggestions", async () => {
    const user = userEvent.setup();
    let duneRecord: UserBookResponse = {
      id: 10,
      user_id: "user-free",
      book: {
        isbn: "9780441172719",
        title: "Dune",
        authors: ["Frank Herbert"],
        genres: ["Fiction"],
        publish_date: "1965",
        work_id: "/works/OL1W",
        cover_url: null,
        literary_form: null,
        format: null,
        page_count: null,
        duration_minutes: null,
        language: null,
        publisher: "Ace Books",
        source: "open_library",
        created_by_user_id: null,
      },
      status: "reading",
      rating: 10,
      rereads: 0,
      notes: null,
      read_date: null,
      progress: null,
      has_user_override: false,
    };

    const overviewPayload: AnalyticsOverviewResponse = {
      available_years: [2026],
      selected_year: null,
      kpis: {
        total_tracked_editions: 1,
        distinct_works: 1,
        completed_editions: 0,
        completed_works: 0,
        currently_reading: 1,
        to_read: 0,
        abandoned: 0,
        total_rereads: 0,
        total_reads_including_rereads: 0,
        rated_count: 1,
        average_rating: 10,
        total_pages_read: 40,
        total_audio_minutes: 0,
      },
      status_breakdown: [
        { status: "reading", count: 1 },
        { status: "to_read", count: 0 },
        { status: "completed", count: 0 },
        { status: "abandoned", count: 0 },
      ],
      rating_distribution: [{ rating: 10, count: 1 }],
      unrated_count: 0,
      top_genres: [{ name: "Fiction", work_count: 1, completed_work_count: 0, average_rating: 10 }],
      top_authors: [
        { name: "Frank Herbert", work_count: 1, completed_work_count: 0, average_rating: 10 },
      ],
    };

    const patchPayloads: unknown[] = [];

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = typeof input === "string" ? input : input.toString();
      const method = (init?.method ?? "GET").toUpperCase();

      if (url.endsWith("/api/auth/me")) {
        const body: AuthMeResponse = {
          auth_enabled: true,
          authenticated: true,
          providers: ["github"],
          user: {
            id: "user-free",
            email: "reader@example.com",
            display_name: "Cloud Reader",
            role: "user",
            tier: "free",
            has_password: false,
            oauth_accounts: [
              { provider: "github", provider_email: "reader@example.com", linked_at: "2026-12-13" },
            ],
          },
          cloud: {
            official_cloud_mode: true,
            advanced_analytics_enabled: false,
            max_tracked_books: 500,
            tracked_books_count: 1,
            supporter_url: "https://ko-fi.example/leafline",
          },
        };
        return jsonResponse(body);
      }
      if (url.endsWith("/health")) {
        return jsonResponse({ status: "ok" });
      }
      if (url.includes("/api/books/records/10/sessions")) {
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
      if (url.endsWith("/api/books/records/10/community-suggestions")) {
        const body: CommunitySuggestionsResponse = {
          record_id: 10,
          quorum: 3,
          suggestions:
            duneRecord.book.page_count === 412
              ? []
              : [
                  {
                    field: "page_count",
                    suggested_value: 412,
                    support_count: 3,
                    total_votes: 3,
                  },
                ],
        };
        return jsonResponse(body);
      }
      if (url.endsWith("/api/books/records/10/edition") && method === "PATCH") {
        const parsed = JSON.parse(String(init?.body ?? "{}")) as { page_count?: number };
        patchPayloads.push(parsed);
        duneRecord = {
          ...duneRecord,
          has_user_override: true,
          book: { ...duneRecord.book, page_count: parsed.page_count ?? duneRecord.book.page_count },
        };
        return jsonResponse(duneRecord);
      }
      if (url.endsWith("/api/books/records/10/edition-override") && method === "DELETE") {
        duneRecord = {
          ...duneRecord,
          has_user_override: false,
          book: { ...duneRecord.book, page_count: null },
        };
        return jsonResponse(duneRecord);
      }
      if (url.includes("/api/books")) {
        return jsonResponse({ items: [duneRecord], total: 1, limit: 12, offset: 0 });
      }
      if (url.includes("/api/analytics/overview")) {
        return jsonResponse(overviewPayload);
      }
      if (url.includes("/api/analytics/advanced")) {
        return jsonResponse({ detail: "Supporter perk" }, 403);
      }
      return jsonResponse({ detail: "Not found" }, 404);
    });

    const client = new BookTrackerApiClient({
      baseUrl: "http://127.0.0.1:8000",
      fetchImpl: fetchMock as unknown as typeof fetch,
    });

    render(<App client={client} />);

    // Open Dune detail drawer and verify Community Suggestion appears and applies cleanly.
    const duneHeading = await screen.findByRole("heading", { name: "Dune" });
    await user.click(duneHeading);

    const suggestionsBox = await screen.findByText(/community suggestions/i);
    expect(suggestionsBox).toBeInTheDocument();
    expect(screen.getByText(/412 pages/i)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /^apply$/i }));
    expect(patchPayloads).toContainEqual({ page_count: 412 });
    expect(await screen.findByText(/personal override/i)).toBeInTheDocument();

    // Reset personal override.
    await user.click(screen.getByRole("button", { name: /^reset$/i }));
    await user.click(screen.getByRole("button", { name: /close details drawer/i }));

    // Open Account modal and verify cloud book quota summary.
    const accountButtons = screen.getAllByRole("button", { name: /manage account/i });
    await user.click(accountButtons[accountButtons.length - 1]);
    const accountDialog = await screen.findByRole("dialog", { name: /account & sign-in/i });
    expect(within(accountDialog).getByText(/1 \/ 500 books/i)).toBeInTheDocument();
    await user.click(within(accountDialog).getByRole("button", { name: /^done$/i }));

    // Switch to Analytics tab -> Core KPIs render + Voluntary Supporter Perk card renders.
    const analyticsNav = screen.getAllByRole("button", { name: /analytics/i })[0];
    await user.click(analyticsNav);

    expect(await screen.findByRole("heading", { name: /reading analytics/i })).toBeInTheDocument();
    expect(screen.getByText(/voluntary supporter perk/i)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /support leafline/i })).toHaveAttribute(
      "href",
      "https://ko-fi.example/leafline",
    );
  });
});
