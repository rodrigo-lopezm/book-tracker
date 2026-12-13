import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import App from "../App";
import { BookTrackerApiClient } from "../api/client";
import type { AnalyticsAdvancedResponse, AnalyticsOverviewResponse } from "../types/api";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

const OVERVIEW_ALL_TIME: AnalyticsOverviewResponse = {
  available_years: [2025, 2024],
  selected_year: null,
  kpis: {
    total_tracked_editions: 4,
    distinct_works: 3,
    completed_editions: 3,
    completed_works: 2,
    currently_reading: 1,
    to_read: 0,
    abandoned: 0,
    total_rereads: 2,
    total_reads_including_rereads: 5,
    rated_count: 3,
    average_rating: 9.0,
    total_pages_read: 716,
    total_audio_minutes: 1260,
  },
  status_breakdown: [
    { status: "completed", count: 3 },
    { status: "reading", count: 1 },
    { status: "to_read", count: 0 },
    { status: "abandoned", count: 0 },
  ],
  rating_distribution: [
    { rating: 0, count: 0 },
    { rating: 1, count: 0 },
    { rating: 2, count: 0 },
    { rating: 3, count: 0 },
    { rating: 4, count: 0 },
    { rating: 5, count: 0 },
    { rating: 6, count: 0 },
    { rating: 7, count: 0 },
    { rating: 8, count: 1 },
    { rating: 9, count: 1 },
    { rating: 10, count: 1 },
  ],
  unrated_count: 1,
  top_genres: [
    { name: "Science Fiction", work_count: 2, completed_work_count: 2, average_rating: 9.0 },
    { name: "Classics", work_count: 1, completed_work_count: 1, average_rating: 8.5 },
  ],
  top_authors: [
    { name: "Frank Herbert", work_count: 2, completed_work_count: 1, average_rating: 9.0 },
    { name: "Ursula K. Le Guin", work_count: 1, completed_work_count: 1, average_rating: 9.0 },
  ],
};

const ADVANCED_ALL_TIME: AnalyticsAdvancedResponse = {
  available_years: [2025, 2024],
  selected_year: null,
  monthly_pace: [
    { month: "2024-11", completed_editions: 1, pages_read: 304, audio_minutes: 0 },
    { month: "2025-03", completed_editions: 1, pages_read: 412, audio_minutes: 1260 },
  ],
  undated_completed_count: 1,
  year_only_completed_count: 1,
  yearly_pace: [
    {
      year: 2024,
      completed_editions: 1,
      completed_works: 1,
      pages_read: 304,
      audio_minutes: 0,
      average_rating: 9.0,
    },
    {
      year: 2025,
      completed_editions: 2,
      completed_works: 1,
      pages_read: 412,
      audio_minutes: 1260,
      average_rating: 9.0,
    },
  ],
  format_breakdown: [
    {
      format: "paperback",
      edition_count: 3,
      completed_count: 2,
      average_rating: 9.5,
      pages_read: 716,
      audio_minutes: 0,
    },
    {
      format: "audiobook",
      edition_count: 1,
      completed_count: 1,
      average_rating: 8.0,
      pages_read: 0,
      audio_minutes: 1260,
    },
  ],
  literary_form_breakdown: [
    { literary_form: "novel", work_count: 3, completed_work_count: 2, average_rating: 9.0 },
  ],
  language_breakdown: [{ language: "en", edition_count: 4, completed_count: 3 }],
  reread_highlights: [
    {
      work_id: 1,
      title: "Dune",
      authors: ["Frank Herbert"],
      total_rereads: 2,
      best_rating: 10,
    },
  ],
  genre_rating_insights: [
    { genre: "Science Fiction", work_count: 2, rated_work_count: 2, average_rating: 9.0 },
  ],
  session_activity: {
    current_streak_days: 4,
    read_today: false,
    longest_streak_days: 9,
    active_reading_days: 12,
    total_sessions: 16,
    total_pages_logged: 340,
    total_minutes_logged: 210,
    average_pages_per_active_day: 28.3,
    last_session_date: "2025-03-14",
  },
  weekly_session_pace: [
    {
      period: "2025-W10",
      period_start: "2025-03-03",
      sessions_count: 3,
      pages_read: 120,
      duration_minutes: 75,
      audio_minutes: 0,
    },
    {
      period: "2025-W11",
      period_start: "2025-03-10",
      sessions_count: 4,
      pages_read: 220,
      duration_minutes: 135,
      audio_minutes: 0,
    },
  ],
  monthly_session_pace: [
    {
      period: "2025-02",
      period_start: "2025-02-01",
      sessions_count: 6,
      pages_read: 140,
      duration_minutes: 90,
      audio_minutes: 0,
    },
    {
      period: "2025-03",
      period_start: "2025-03-01",
      sessions_count: 10,
      pages_read: 200,
      duration_minutes: 120,
      audio_minutes: 0,
    },
  ],
  active_books: [
    {
      record_id: 7,
      title: "Dune Messiah",
      authors: ["Frank Herbert"],
      format: "paperback",
      page_count: 320,
      duration_minutes: null,
      progress: {
        session_count: 3,
        latest_page: 160,
        latest_chapter: "Chapter 9",
        total_pages_logged: 160,
        total_minutes_logged: 95,
        last_session_date: "2025-03-14",
        progress_percent: 50.0,
      },
    },
  ],
};

const EMPTY_OVERVIEW: AnalyticsOverviewResponse = {
  available_years: [],
  selected_year: null,
  kpis: {
    total_tracked_editions: 0,
    distinct_works: 0,
    completed_editions: 0,
    completed_works: 0,
    currently_reading: 0,
    to_read: 0,
    abandoned: 0,
    total_rereads: 0,
    total_reads_including_rereads: 0,
    rated_count: 0,
    average_rating: null,
    total_pages_read: 0,
    total_audio_minutes: 0,
  },
  status_breakdown: [
    { status: "completed", count: 0 },
    { status: "reading", count: 0 },
    { status: "to_read", count: 0 },
    { status: "abandoned", count: 0 },
  ],
  rating_distribution: Array.from({ length: 11 }, (_, i) => ({ rating: i, count: 0 })),
  unrated_count: 0,
  top_genres: [],
  top_authors: [],
};

const EMPTY_ADVANCED: AnalyticsAdvancedResponse = {
  available_years: [],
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
  session_activity: {
    current_streak_days: 0,
    read_today: false,
    longest_streak_days: 0,
    active_reading_days: 0,
    total_sessions: 0,
    total_pages_logged: 0,
    total_minutes_logged: 0,
    average_pages_per_active_day: null,
    last_session_date: null,
  },
  weekly_session_pace: [],
  monthly_session_pace: [],
  active_books: [],
};

beforeEach(() => {
  window.localStorage.clear();
  document.documentElement.classList.remove("dark");
});

afterEach(() => {
  cleanup();
});

describe("Increment 7.2 — Reading Analytics Dashboard UI", () => {
  it("renders Core & Advanced analytics, partial-date callout, metric toggles, and year filtering", async () => {
    const user = userEvent.setup();
    const overviewUrls: URL[] = [];
    const advancedUrls: URL[] = [];

    const fetchMock = vi.fn<typeof fetch>().mockImplementation(async (input) => {
      const url = new URL(String(input));
      if (url.pathname === "/health") {
        return jsonResponse({ status: "ok" });
      }
      if (url.pathname === "/api/books") {
        return jsonResponse({ items: [], total: 0, limit: 12, offset: 0 });
      }
      if (url.pathname === "/api/analytics/overview") {
        overviewUrls.push(url);
        const yearParam = url.searchParams.get("year");
        return jsonResponse(
          yearParam === "2025"
            ? { ...OVERVIEW_ALL_TIME, selected_year: 2025 }
            : OVERVIEW_ALL_TIME,
        );
      }
      if (url.pathname === "/api/analytics/advanced") {
        advancedUrls.push(url);
        const yearParam = url.searchParams.get("year");
        if (yearParam === "2025") {
          return jsonResponse({
            ...ADVANCED_ALL_TIME,
            selected_year: 2025,
            undated_completed_count: 0,
            year_only_completed_count: 1,
            monthly_pace: Array.from({ length: 12 }, (_, idx) => ({
              month: `2025-${String(idx + 1).padStart(2, "0")}`,
              completed_editions: idx === 2 ? 1 : 0,
              pages_read: idx === 2 ? 412 : 0,
              audio_minutes: idx === 2 ? 1260 : 0,
            })),
          });
        }
        return jsonResponse(ADVANCED_ALL_TIME);
      }
      return jsonResponse({ detail: "Not found" }, 404);
    });

    const client = new BookTrackerApiClient({
      baseUrl: "http://localhost:8000",
      fetchImpl: fetchMock,
    });

    render(<App client={client} />);
    await screen.findByText("My Library");

    // Navigate to Analytics tab
    await user.click(screen.getAllByRole("button", { name: /^analytics$/i })[0]);
    expect(await screen.findByRole("heading", { name: "Reading Analytics" })).toBeInTheDocument();

    // Core KPIs & breakdowns rendered
    const kpiSection = screen.getByLabelText("Library overview metrics");
    expect(within(kpiSection).getByText("716")).toBeInTheDocument();
    expect(within(kpiSection).getByText("21h")).toBeInTheDocument();
    expect(screen.getAllByText("Science Fiction").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Frank Herbert").length).toBeGreaterThan(0);

    // Advanced insights, session streaks, active books & partial-date callout rendered
    expect(screen.getByRole("heading", { name: "Advanced Reading Insights" })).toBeInTheDocument();
    const activitySection = screen.getByLabelText("Reading activity and streaks");
    expect(within(activitySection).getByText("4 days")).toBeInTheDocument();
    expect(within(activitySection).getByText("Read today to keep it going")).toBeInTheDocument();
    expect(within(activitySection).getByText("9 days")).toBeInTheDocument();
    expect(within(activitySection).getByText("12")).toBeInTheDocument();
    expect(within(activitySection).getByText("28.3 pp/day")).toBeInTheDocument();
    expect(within(activitySection).getByText("Dune Messiah")).toBeInTheDocument();
    expect(
      within(activitySection).getByRole("progressbar", { name: /progress for dune messiah/i }),
    ).toHaveAttribute("aria-valuenow", "50");

    // Toggle session pace granularity (Weekly -> Monthly) and metric (Pages -> Time)
    const sessionGranularityGroup = screen.getByRole("group", {
      name: /session pace granularity/i,
    });
    const monthlySessionButton = within(sessionGranularityGroup).getByRole("button", {
      name: /^monthly$/i,
    });
    await user.click(monthlySessionButton);
    expect(monthlySessionButton).toHaveAttribute("aria-pressed", "true");

    const sessionMetricGroup = screen.getByRole("group", { name: /session pace metric/i });
    const timeSessionButton = within(sessionMetricGroup).getByRole("button", {
      name: /^time$/i,
    });
    await user.click(timeSessionButton);
    expect(timeSessionButton).toHaveAttribute("aria-pressed", "true");

    expect(screen.getByRole("note")).toHaveTextContent(
      /1 undated completed book and 1 year-only date/i,
    );
    expect(screen.getByText("Dune")).toBeInTheDocument();
    expect(screen.getByText("2×")).toBeInTheDocument();

    // Toggle monthly pace metric: Books -> Pages -> Audio
    const monthlyMetricGroup = screen.getByRole("group", { name: /monthly pace metric/i });
    const monthlyPagesButton = within(monthlyMetricGroup).getByRole("button", {
      name: /^pages$/i,
    });
    await user.click(monthlyPagesButton);
    expect(monthlyPagesButton).toHaveAttribute("aria-pressed", "true");
    const monthlyAudioButton = within(monthlyMetricGroup).getByRole("button", {
      name: /^audio$/i,
    });
    await user.click(monthlyAudioButton);
    expect(monthlyAudioButton).toHaveAttribute("aria-pressed", "true");

    // Filter by year 2025
    await user.selectOptions(screen.getByLabelText(/filter analytics by year/i), "2025");
    await waitFor(() => {
      expect(overviewUrls.some((u) => u.searchParams.get("year") === "2025")).toBe(true);
      expect(advancedUrls.some((u) => u.searchParams.get("year") === "2025")).toBe(true);
    });
    expect(await screen.findByText(/Jan–Dec completions in 2025/i)).toBeInTheDocument();
    expect(screen.getByRole("note")).toHaveTextContent(/1 year-only date/i);
  });

  it("shows empty analytics state with Add a book CTA and recovers from API error via Retry", async () => {
    const user = userEvent.setup();
    let shouldFail = true;

    const fetchMock = vi.fn<typeof fetch>().mockImplementation(async (input) => {
      const url = new URL(String(input));
      if (url.pathname === "/health") {
        return jsonResponse({ status: "ok" });
      }
      if (url.pathname === "/api/books") {
        return jsonResponse({ items: [], total: 0, limit: 12, offset: 0 });
      }
      if (url.pathname === "/api/analytics/overview") {
        if (shouldFail) {
          return jsonResponse({ detail: "Analytics unavailable" }, 503);
        }
        return jsonResponse(EMPTY_OVERVIEW);
      }
      if (url.pathname === "/api/analytics/advanced") {
        if (shouldFail) {
          return jsonResponse({ detail: "Analytics unavailable" }, 503);
        }
        return jsonResponse(EMPTY_ADVANCED);
      }
      return jsonResponse({ detail: "Not found" }, 404);
    });

    const client = new BookTrackerApiClient({
      baseUrl: "http://localhost:8000",
      fetchImpl: fetchMock,
    });

    render(<App client={client} />);
    await screen.findByText("My Library");

    await user.click(screen.getAllByRole("button", { name: /^analytics$/i })[0]);
    expect(await screen.findByRole("alert")).toHaveTextContent(/Analytics unavailable/i);

    // Retry succeeds and renders empty-library CTA
    shouldFail = false;
    await user.click(screen.getByRole("button", { name: /^retry$/i }));
    expect(await screen.findByText("No reading analytics yet")).toBeInTheDocument();

    // Clicking "Add a book" opens the AddBookModal
    await user.click(screen.getByRole("button", { name: /add a book/i }));
    expect(await screen.findByRole("dialog", { name: /add a book/i })).toBeInTheDocument();
  });
});
