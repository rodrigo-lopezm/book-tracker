import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import App from "../App";
import { BookTrackerApiClient } from "../api/client";
import { AnalyticsView } from "../components/AnalyticsView";
import { ImportExportModal } from "../components/ImportExportModal";
import type {
  AnalyticsAdvancedResponse,
  AnalyticsOverviewResponse,
  AnnualGoalProgressResponse,
} from "../types/api";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

const CURRENT_YEAR = new Date().getFullYear();

const SAMPLE_OVERVIEW: AnalyticsOverviewResponse = {
  available_years: [CURRENT_YEAR],
  selected_year: null,
  kpis: {
    total_tracked_editions: 3,
    distinct_works: 3,
    completed_editions: 2,
    completed_works: 2,
    currently_reading: 1,
    to_read: 0,
    abandoned: 0,
    total_rereads: 0,
    total_reads_including_rereads: 2,
    rated_count: 2,
    average_rating: 9.0,
    total_pages_read: 640,
    total_audio_minutes: 300,
  },
  status_breakdown: [
    { status: "completed", count: 2 },
    { status: "reading", count: 1 },
    { status: "to_read", count: 0 },
    { status: "abandoned", count: 0 },
  ],
  rating_distribution: Array.from({ length: 11 }, (_, rating) => ({
    rating,
    count: rating === 9 ? 2 : 0,
  })),
  unrated_count: 1,
  top_genres: [],
  top_authors: [],
};

const SAMPLE_ADVANCED: AnalyticsAdvancedResponse = {
  available_years: [CURRENT_YEAR],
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

const ACTIVE_GOAL: AnnualGoalProgressResponse = {
  year: CURRENT_YEAR,
  has_goal: true,
  goal: {
    year: CURRENT_YEAR,
    target_books: 12,
    target_pages: 3000,
    target_listening_minutes: 600,
    created_at: `${CURRENT_YEAR}-01-01T00:00:00Z`,
    updated_at: `${CURRENT_YEAR}-01-01T00:00:00Z`,
  },
  actual_books: 6,
  actual_pages: 1500,
  actual_listening_minutes: 660,
  days_elapsed: 180,
  days_in_year: 365,
  days_remaining: 185,
  books: {
    metric: "books",
    target: 12,
    actual: 6,
    remaining: 6,
    percent_complete: 50,
    bar_percent: 50,
    pace_status: "on_track",
    expected_to_date: 5.9,
    pace_delta: 0.1,
    needed_per_day: 0.03,
    needed_per_week: 0.23,
  },
  pages: {
    metric: "pages",
    target: 3000,
    actual: 1500,
    remaining: 1500,
    percent_complete: 50,
    bar_percent: 50,
    pace_status: "ahead",
    expected_to_date: 1479.5,
    pace_delta: 20.5,
    needed_per_day: 8.11,
    needed_per_week: 56.76,
  },
  listening_minutes: {
    metric: "listening_minutes",
    target: 600,
    actual: 660,
    remaining: 0,
    percent_complete: 110,
    bar_percent: 100,
    pace_status: "completed",
    expected_to_date: 295.9,
    pace_delta: 364.1,
    needed_per_day: 0,
    needed_per_week: 0,
  },
};

beforeEach(() => {
  window.localStorage.clear();
});

afterEach(() => {
  cleanup();
});

describe("Annual Reading Goals UI", () => {
  it("creates, displays, and deletes a reading goal in AnalyticsView", async () => {
    const user = userEvent.setup();
    let storedGoal: AnnualGoalProgressResponse = {
      year: CURRENT_YEAR,
      has_goal: false,
      goal: null,
      actual_books: 6,
      actual_pages: 1500,
      actual_listening_minutes: 660,
      days_elapsed: 180,
      days_in_year: 365,
      days_remaining: 185,
      books: null,
      pages: null,
      listening_minutes: null,
    };
    let lastPutBody: Record<string, unknown> | null = null;
    const onGoalChanged = vi.fn();

    const fetchMock = vi.fn<typeof fetch>().mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.includes("/api/analytics/overview")) {
        return jsonResponse(SAMPLE_OVERVIEW);
      }
      if (url.includes("/api/analytics/advanced")) {
        return jsonResponse(SAMPLE_ADVANCED);
      }
      if (url.includes(`/api/goals/${CURRENT_YEAR}`) && init?.method === "PUT") {
        lastPutBody = JSON.parse(String(init.body)) as Record<string, unknown>;
        storedGoal = ACTIVE_GOAL;
        return jsonResponse(storedGoal);
      }
      if (url.includes(`/api/goals/${CURRENT_YEAR}`) && init?.method === "DELETE") {
        storedGoal = {
          ...storedGoal,
          has_goal: false,
          goal: null,
          books: null,
          pages: null,
          listening_minutes: null,
        };
        return new Response(null, { status: 204 });
      }
      if (url.includes(`/api/goals/${CURRENT_YEAR}`)) {
        return jsonResponse(storedGoal);
      }
      if (url.includes("/api/goals")) {
        return jsonResponse({ items: storedGoal.has_goal ? [storedGoal] : [] });
      }
      return jsonResponse({ detail: "Not found" }, 404);
    });

    const client = new BookTrackerApiClient({
      baseUrl: "http://localhost:8000",
      fetchImpl: fetchMock,
    });

    const { container } = render(
      <AnalyticsView
        client={client}
        onOpenAddBook={vi.fn()}
        onGoalChanged={onGoalChanged}
      />,
    );

    expect(
      await screen.findByText(`Set your ${CURRENT_YEAR} reading goals`),
    ).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /set goal/i }));
    const dialog = await screen.findByRole("dialog");
    expect(container.contains(dialog)).toBe(false);
    expect(document.body.contains(dialog)).toBe(true);
    await user.type(within(dialog).getByLabelText(/books target/i), "12");
    await user.type(within(dialog).getByLabelText(/pages target/i), "3000");
    await user.type(within(dialog).getByLabelText(/listening target/i), "10");
    await user.click(within(dialog).getByRole("button", { name: /save goals/i }));

    await waitFor(() => {
      expect(lastPutBody).toEqual({
        target_books: 12,
        target_pages: 3000,
        target_listening_minutes: 600,
      });
    });
    expect(onGoalChanged).toHaveBeenCalledTimes(1);
    expect(await screen.findByText(`${CURRENT_YEAR} Reading Goals`)).toBeInTheDocument();
    expect(screen.getByText("On track")).toBeInTheDocument();
    expect(screen.getByText("Goal reached")).toBeInTheDocument();
    expect(screen.getByText("110%")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /edit goal/i }));
    const editDialog = await screen.findByRole("dialog");
    await user.click(within(editDialog).getByRole("button", { name: /remove goal/i }));

    expect(
      await screen.findByText(`Set your ${CURRENT_YEAR} reading goals`),
    ).toBeInTheDocument();
    expect(onGoalChanged).toHaveBeenCalledTimes(2);
  });

  it("shows LibraryGoalStrip only when current-year goal exists and navigates to Analytics", async () => {
    const user = userEvent.setup();
    let hasGoal = true;

    const fetchMock = vi.fn<typeof fetch>().mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/health")) {
        return jsonResponse({ status: "ok" });
      }
      if (url.includes("/api/auth/me")) {
        return jsonResponse({
          auth_enabled: false,
          authenticated: true,
          providers: [],
          user: null,
        });
      }
      if (url.includes(`/api/goals/${CURRENT_YEAR}`)) {
        return jsonResponse(
          hasGoal
            ? ACTIVE_GOAL
            : {
                ...ACTIVE_GOAL,
                has_goal: false,
                goal: null,
                books: null,
                pages: null,
                listening_minutes: null,
              },
        );
      }
      if (url.includes("/api/goals")) {
        return jsonResponse({ items: hasGoal ? [ACTIVE_GOAL] : [] });
      }
      if (url.includes("/api/analytics/overview")) {
        return jsonResponse(SAMPLE_OVERVIEW);
      }
      if (url.includes("/api/analytics/advanced")) {
        return jsonResponse(SAMPLE_ADVANCED);
      }
      if (url.includes("/api/books")) {
        return jsonResponse({ items: [], total: 0, limit: 12, offset: 0 });
      }
      return jsonResponse({ detail: "Not found" }, 404);
    });

    const client = new BookTrackerApiClient({
      baseUrl: "http://localhost:8000",
      fetchImpl: fetchMock,
    });

    render(<App client={client} />);

    const strip = await screen.findByRole("region", {
      name: new RegExp(`${CURRENT_YEAR} reading goal progress`, "i"),
    });
    expect(strip).toHaveTextContent(`${CURRENT_YEAR} Goal`);
    expect(strip).toHaveTextContent("6/12");

    await user.click(within(strip).getByRole("button", { name: /analytics/i }));
    expect(await screen.findByText(`${CURRENT_YEAR} Reading Goals`)).toBeInTheDocument();

    cleanup();
    hasGoal = false;
    render(<App client={client} />);
    await screen.findByText("No books on this shelf yet");
    expect(
      screen.queryByRole("region", {
        name: new RegExp(`${CURRENT_YEAR} reading goal progress`, "i"),
      }),
    ).not.toBeInTheDocument();
  });

  it("shows reading goals count in ImportExportModal JSON restore preview and result", async () => {
    const user = userEvent.setup();
    const fetchMock = vi.fn<typeof fetch>().mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/api/books/import/json/preview")) {
        return jsonResponse({
          schema_version: "1.0",
          exported_at: `${CURRENT_YEAR}-06-01T00:00:00Z`,
          total_books: 0,
          ready_to_import: 0,
          duplicate_count: 0,
          invalid_count: 0,
          total_sessions: 0,
          overrides_count: 0,
          total_goals: 2,
          existing_goals_count: 1,
          sample_entries: [],
          invalid_entries: [],
          cloud_max_books: null,
          cloud_remaining_slots: null,
        });
      }
      if (url.endsWith("/api/books/import/json")) {
        return jsonResponse({
          schema_version: "1.0",
          imported_books_count: 0,
          updated_books_count: 0,
          skipped_duplicates_count: 0,
          skipped_quota_count: 0,
          invalid_count: 0,
          sessions_restored_count: 0,
          sessions_skipped_count: 0,
          overrides_restored_count: 0,
          goals_restored_count: 1,
          goals_skipped_count: 1,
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

    const fileInput = screen.getByLabelText(/choose.*json/i);
    const jsonText = JSON.stringify({ schema_version: "1.0", books: [], reading_goals: [] });
    const jsonFile = new File([jsonText], "leafline-backup.json", { type: "application/json" });
    Object.defineProperty(jsonFile, "text", {
      value: vi.fn(async () => jsonText),
    });
    await user.upload(fileInput, jsonFile);

    expect(await screen.findByText(/includes/i)).toHaveTextContent("2 annual reading goals");
    const restoreBtn = screen.getByRole("button", { name: /restore backup/i });
    expect(restoreBtn).not.toBeDisabled();
    await user.click(restoreBtn);

    expect(await screen.findByText(/restored 1 annual reading goal/i)).toBeInTheDocument();
    expect(onImportCompleted).toHaveBeenCalledWith(
      expect.objectContaining({ goalsRestored: 1 }),
    );
  });
});
