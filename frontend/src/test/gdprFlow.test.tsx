import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { App } from "../App";
import { BookTrackerApiClient } from "../api/client";
import type { AuthMeResponse, AuthUserResponse, UserDataExportResponse } from "../types/api";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("Milestone 9.3 — GDPR Rights (Rectification, Export, Erasure) & Privacy UI", () => {
  beforeEach(() => {
    window.localStorage.clear();
    window.history.replaceState({}, "", "/");
  });

  it("opens Privacy & Cookies transparency notice from Sign-In view", async () => {
    const user = userEvent.setup();
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/api/auth/me")) {
        const body: AuthMeResponse = {
          auth_enabled: true,
          authenticated: false,
          providers: ["github"],
          user: null,
        };
        return jsonResponse(body);
      }
      return jsonResponse({ detail: "Not found" }, 404);
    });

    const client = new BookTrackerApiClient({
      baseUrl: "http://127.0.0.1:8000",
      fetchImpl: fetchMock as unknown as typeof fetch,
    });

    render(<App client={client} />);

    const privacyLink = await screen.findByRole("button", {
      name: /privacy, cookies & gdpr rights/i,
    });
    await user.click(privacyLink);

    const dialog = await screen.findByRole("dialog", { name: /privacy, cookies & your data/i });
    expect(within(dialog).getByText(/strictly necessary storage only/i)).toBeInTheDocument();
    expect(within(dialog).getByText(/access & portability/i)).toBeInTheDocument();
  });

  it("supports display name rectification, JSON export, and confirmed account erasure in AccountModal", async () => {
    const user = userEvent.setup();
    let currentUser: AuthUserResponse = {
      id: "user-gdpr",
      email: "reader@example.com",
      display_name: "Initial Name",
      role: "user",
      tier: "free",
      has_password: false,
      oauth_accounts: [
        { provider: "github", provider_email: "reader@example.com", linked_at: "2026-12-15" },
      ],
    };

    let exportCalls = 0;
    let deletePayload: unknown = null;

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = typeof input === "string" ? input : input.toString();
      const method = (init?.method ?? "GET").toUpperCase();

      if (url.endsWith("/api/auth/me") && method === "GET") {
        const body: AuthMeResponse = {
          auth_enabled: true,
          authenticated: true,
          providers: ["github"],
          user: currentUser,
        };
        return jsonResponse(body);
      }
      if (url.endsWith("/api/auth/me") && method === "PATCH") {
        const body = JSON.parse(String(init?.body ?? "{}")) as { display_name: string | null };
        currentUser = { ...currentUser, display_name: body.display_name };
        return jsonResponse(currentUser);
      }
      if (url.endsWith("/api/auth/me/export") && method === "GET") {
        exportCalls += 1;
        const payload: UserDataExportResponse = {
          exported_at: "2026-12-15T19:00:00+00:00",
          schema_version: "1.0",
          profile: currentUser,
          books: [],
          edition_overrides: [],
        };
        return jsonResponse(payload);
      }
      if (url.endsWith("/api/auth/me") && method === "DELETE") {
        deletePayload = JSON.parse(String(init?.body ?? "{}"));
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
    const accountButtons = screen.getAllByRole("button", { name: /manage account/i });
    await user.click(accountButtons[accountButtons.length - 1]);

    const dialog = await screen.findByRole("dialog", { name: /account & sign-in/i });

    // 1. Rectify display name.
    await user.click(within(dialog).getByRole("button", { name: /edit display name/i }));
    const nameInput = within(dialog).getByLabelText(/display name/i);
    await user.clear(nameInput);
    await user.type(nameInput, "Rectified Reader");
    await user.click(within(dialog).getByRole("button", { name: /^save$/i }));
    expect(await within(dialog).findByText("Rectified Reader")).toBeInTheDocument();

    // 2. Download JSON data export.
    await user.click(within(dialog).getByRole("button", { name: /download my data \(json\)/i }));
    expect(exportCalls).toBe(1);

    // 3. Delete account with explicit DELETE confirmation.
    await user.click(within(dialog).getByRole("button", { name: /^delete account$/i }));
    const confirmButton = within(dialog).getByRole("button", {
      name: /confirm permanent deletion/i,
    });
    expect(confirmButton).toBeDisabled();

    const confirmInput = within(dialog).getByLabelText(/type delete to confirm/i);
    await user.type(confirmInput, "DELETE");
    expect(confirmButton).toBeEnabled();
    await user.click(confirmButton);

    expect(deletePayload).toEqual({ confirm: "DELETE" });
    expect(await screen.findByRole("heading", { name: /sign in to leafline/i })).toBeInTheDocument();
  });

  it("shows pure local-first messaging and AGPLv3 source link in self-hosted mode", async () => {
    const user = userEvent.setup();
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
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

    const privacyButtons = screen.getAllByRole("button", { name: /privacy, cookies & export/i });
    await user.click(privacyButtons[0]);

    const dialog = await screen.findByRole("dialog", { name: /privacy, cookies & your data/i });
    expect(within(dialog).getByText(/your local data & portability/i)).toBeInTheDocument();
    expect(within(dialog).getByText(/private isbn lookups/i)).toBeInTheDocument();
    expect(within(dialog).queryByText(/oauth 2\.0/i)).not.toBeInTheDocument();
    const sourceLink = within(dialog).getByRole("link", { name: /source code \(agplv3\)/i });
    expect(sourceLink).toHaveAttribute("href", "https://github.com/rodrigo-lopezm/book-tracker");
  });
});
