import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { App } from "../App";
import { BookTrackerApiClient } from "../api/client";
import type { AuthMeResponse, AuthUserResponse } from "../types/api";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("Milestone 9.1 — OAuth Authentication & Account Linking UI", () => {
  beforeEach(() => {
    window.localStorage.clear();
    window.history.replaceState({}, "", "/");
  });

  it("renders Sign In view with OAuth links and ?auth_error=email_exists guidance when unauthenticated", async () => {
    window.history.replaceState({}, "", "/?auth_error=email_exists");

    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/api/auth/me")) {
        const body: AuthMeResponse = {
          auth_enabled: true,
          authenticated: false,
          providers: ["github", "google"],
          user: null,
        };
        return jsonResponse(body);
      }
      return jsonResponse({ detail: "Should not fetch protected endpoints" }, 500);
    });

    const client = new BookTrackerApiClient({
      baseUrl: "http://127.0.0.1:8000",
      fetchImpl: fetchMock as unknown as typeof fetch,
    });

    render(<App client={client} />);

    expect(await screen.findByRole("heading", { name: /sign in to leafline/i })).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent(/already exists/i);
    expect(window.location.search).toBe("");

    const githubLink = screen.getByRole("link", { name: /continue with github/i });
    const googleLink = screen.getByRole("link", { name: /continue with google/i });
    expect(githubLink).toHaveAttribute(
      "href",
      "http://127.0.0.1:8000/api/auth/github/login?next=%2F",
    );
    expect(googleLink).toHaveAttribute(
      "href",
      "http://127.0.0.1:8000/api/auth/google/login?next=%2F",
    );
  });

  it("opens AccountModal, disables unlinking the last provider, unlinks when multiple exist, and signs out", async () => {
    const user = userEvent.setup();
    let currentUser: AuthUserResponse = {
      id: "user-123",
      email: "ada@example.com",
      display_name: "Ada Reader",
      role: "admin",
      tier: "free",
      has_password: false,
      oauth_accounts: [
        { provider: "github", provider_email: "ada@example.com", linked_at: "2026-12-13" },
        { provider: "google", provider_email: "ada@example.com", linked_at: "2026-12-13" },
      ],
    };

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = typeof input === "string" ? input : input.toString();
      const method = (init?.method ?? "GET").toUpperCase();

      if (url.endsWith("/api/auth/me")) {
        const body: AuthMeResponse = {
          auth_enabled: true,
          authenticated: true,
          providers: ["github", "google"],
          user: currentUser,
        };
        return jsonResponse(body);
      }
      if (url.endsWith("/health")) {
        return jsonResponse({ status: "ok" });
      }
      if (url.includes("/api/books")) {
        return jsonResponse({ items: [], total: 0, limit: 12, offset: 0 });
      }
      if (url.endsWith("/api/auth/providers/google") && method === "DELETE") {
        currentUser = {
          ...currentUser,
          oauth_accounts: currentUser.oauth_accounts.filter((a) => a.provider !== "google"),
        };
        return jsonResponse(currentUser);
      }
      if (url.endsWith("/api/auth/google/link?next=%2F") && method === "POST") {
        return jsonResponse({
          authorize_url: "https://accounts.google.com/o/oauth2/v2/auth?state=nonce-1",
        });
      }
      if (url.endsWith("/api/auth/logout") && method === "POST") {
        return new Response(null, { status: 204 });
      }
      if (url.endsWith("/api/auth/logout-all") && method === "POST") {
        return new Response(null, { status: 204 });
      }
      return jsonResponse({ detail: "Not found" }, 404);
    });

    const navigateMock = vi.fn();
    const client = new BookTrackerApiClient({
      baseUrl: "http://127.0.0.1:8000",
      fetchImpl: fetchMock as unknown as typeof fetch,
    });

    render(<App client={client} onNavigate={navigateMock} />);

    await screen.findByRole("heading", { name: /my library/i });
    const accountButtons = screen.getAllByRole("button", { name: /manage account/i });
    await user.click(accountButtons[accountButtons.length - 1]);

    const dialog = await screen.findByRole("dialog", { name: /account & sign-in/i });
    expect(dialog).toBeInTheDocument();
    expect(within(dialog).getByText("Ada Reader")).toBeInTheDocument();
    expect(within(dialog).getByText("Admin")).toBeInTheDocument();

    // Two providers linked -> both Unlink buttons enabled.
    const unlinkButtons = screen.getAllByRole("button", { name: /^unlink$/i });
    expect(unlinkButtons).toHaveLength(2);
    expect(unlinkButtons[0]).toBeEnabled();
    expect(unlinkButtons[1]).toBeEnabled();

    // Unlink Google -> leaves only GitHub, whose Unlink button must now be disabled.
    await user.click(unlinkButtons[1]);

    await waitFor(() => {
      const remainingUnlink = screen.getAllByRole("button", { name: /^unlink$/i });
      expect(remainingUnlink).toHaveLength(1);
      expect(remainingUnlink[0]).toBeDisabled();
    });
    const linkGoogleBtn = screen.getByRole("button", { name: /link google/i });
    await user.click(linkGoogleBtn);
    await waitFor(() => {
      expect(navigateMock).toHaveBeenCalledWith(
        "https://accounts.google.com/o/oauth2/v2/auth?state=nonce-1",
      );
    });
  });

  it("supports single-device sign out via POST /api/auth/logout", async () => {
    const user = userEvent.setup();
    let logoutCalls = 0;
    const currentUser: AuthUserResponse = {
      id: "user-123",
      email: "ada@example.com",
      display_name: "Ada Reader",
      role: "user",
      tier: "free",
      has_password: false,
      oauth_accounts: [
        { provider: "github", provider_email: "ada@example.com", linked_at: "2026-12-13" },
      ],
    };

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = typeof input === "string" ? input : input.toString();
      const method = (init?.method ?? "GET").toUpperCase();
      if (url.endsWith("/api/auth/me")) {
        return jsonResponse({
          auth_enabled: true,
          authenticated: true,
          providers: ["github", "google"],
          user: currentUser,
        } satisfies AuthMeResponse);
      }
      if (url.endsWith("/health")) {
        return jsonResponse({ status: "ok" });
      }
      if (url.includes("/api/books")) {
        return jsonResponse({ items: [], total: 0, limit: 12, offset: 0 });
      }
      if (url.endsWith("/api/auth/logout") && method === "POST") {
        logoutCalls += 1;
        return new Response(null, { status: 204 });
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
    await user.click(within(dialog).getByRole("button", { name: /^sign out$/i }));

    expect(await screen.findByRole("heading", { name: /sign in to leafline/i })).toBeInTheDocument();
    expect(logoutCalls).toBe(1);
  });

  it("supports signing out all devices via POST /api/auth/logout-all", async () => {
    const user = userEvent.setup();
    let logoutAllCalls = 0;
    const currentUser: AuthUserResponse = {
      id: "user-123",
      email: "ada@example.com",
      display_name: "Ada Reader",
      role: "user",
      tier: "free",
      has_password: false,
      oauth_accounts: [
        { provider: "github", provider_email: "ada@example.com", linked_at: "2026-12-13" },
      ],
    };

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = typeof input === "string" ? input : input.toString();
      const method = (init?.method ?? "GET").toUpperCase();
      if (url.endsWith("/api/auth/me")) {
        return jsonResponse({
          auth_enabled: true,
          authenticated: true,
          providers: ["github", "google"],
          user: currentUser,
        } satisfies AuthMeResponse);
      }
      if (url.endsWith("/health")) {
        return jsonResponse({ status: "ok" });
      }
      if (url.includes("/api/books")) {
        return jsonResponse({ items: [], total: 0, limit: 12, offset: 0 });
      }
      if (url.endsWith("/api/auth/logout-all") && method === "POST") {
        logoutAllCalls += 1;
        return new Response(null, { status: 204 });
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
    await user.click(within(dialog).getByRole("button", { name: /sign out all devices/i }));

    expect(await screen.findByRole("heading", { name: /sign in to leafline/i })).toBeInTheDocument();
    expect(logoutAllCalls).toBe(1);
  });

  it("bypasses Sign In completely when auth_enabled is false (self-hosted mode)", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/api/auth/me")) {
        const body: AuthMeResponse = {
          auth_enabled: false,
          authenticated: true,
          providers: [],
          user: null,
        };
        return jsonResponse(body);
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

    expect(await screen.findByRole("heading", { name: /my library/i })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /manage account/i })).not.toBeInTheDocument();
    expect(screen.getByText(/local library/i)).toBeInTheDocument();
  });
});
