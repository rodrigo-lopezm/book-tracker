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
    expect(screen.queryByText(/self-hosted fastapi backend/i)).not.toBeInTheDocument();
  });

  it("supports local LAN registration, password change in AccountModal, and Support tab", async () => {
    const user = userEvent.setup();
    let signedInUser: AuthUserResponse | null = null;
    let passwordChanged = false;

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = typeof input === "string" ? input : input.toString();
      const method = (init?.method ?? "GET").toUpperCase();

      if (url.endsWith("/api/auth/me")) {
        return jsonResponse({
          auth_enabled: true,
          authenticated: signedInUser !== null,
          local_auth_enabled: true,
          allow_registration: true,
          providers: [],
          user: signedInUser,
        } satisfies AuthMeResponse);
      }
      if (url.endsWith("/api/auth/register") && method === "POST") {
        const body = JSON.parse(String(init?.body ?? "{}")) as {
          username: string;
          display_name?: string | null;
        };
        signedInUser = {
          id: "u-lan-1",
          username: body.username.toLowerCase(),
          email: null,
          display_name: body.display_name || body.username,
          role: "admin",
          tier: "self_hosted",
          has_password: true,
          oauth_accounts: [],
        };
        return jsonResponse(signedInUser, 201);
      }
      if (url.endsWith("/api/auth/me/password") && method === "POST") {
        passwordChanged = true;
        return jsonResponse(signedInUser);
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

    // Local sign-in screen shows Sign in / Create account tabs and no OAuth buttons.
    expect(await screen.findByRole("heading", { name: /sign in to leafline/i })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /continue with/i })).not.toBeInTheDocument();

    await user.click(screen.getByRole("tab", { name: /create account/i }));
    await user.type(screen.getByLabelText(/^username \*/i), "reader");
    await user.type(screen.getByLabelText(/display name/i), "Alex Reader");
    await user.type(screen.getByLabelText(/^password \*/i), "secret-pass-123");
    await user.type(screen.getByLabelText(/confirm password/i), "secret-pass-123");
    await user.click(screen.getByRole("button", { name: /^create account$/i }));

    expect(await screen.findByRole("heading", { name: /my library/i })).toBeInTheDocument();

    // Open AccountModal -> @reader shown, OAuth list hidden, Change password works.
    const accountButtons = screen.getAllByRole("button", { name: /manage account/i });
    await user.click(accountButtons[accountButtons.length - 1]);
    const dialog = await screen.findByRole("dialog", { name: /account & sign-in/i });
    expect(within(dialog).getByText("@reader")).toBeInTheDocument();
    expect(within(dialog).queryByText(/connected sign-in providers/i)).not.toBeInTheDocument();

    await user.click(within(dialog).getByRole("button", { name: /change password/i }));
    await user.type(within(dialog).getByLabelText(/^current password$/i), "secret-pass-123");
    await user.type(within(dialog).getByLabelText(/new password \(min 8/i), "new-secret-pass-456");
    await user.type(within(dialog).getByLabelText(/confirm new password/i), "new-secret-pass-456");
    await user.click(within(dialog).getByRole("button", { name: /save password/i }));

    await waitFor(() => {
      expect(passwordChanged).toBe(true);
    });
    await user.click(within(dialog).getByRole("button", { name: /^done$/i }));

    // Open Support the Creator tab -> renders voluntary links with zero external images.
    const supportButtons = screen.getAllByRole("button", { name: /support/i });
    await user.click(supportButtons[0]);
    expect(
      await screen.findByRole("heading", { name: /support the creator/i }),
    ).toBeInTheDocument();
    const sponsorsLink = screen.getByRole("link", { name: /sponsor on github/i });
    expect(sponsorsLink).toHaveAttribute("href", "https://github.com/sponsors/rodrigo-lopezm");
    const coffeeLink = screen.getByRole("link", { name: /buy me a coffee/i });
    expect(coffeeLink).toHaveAttribute("href", "https://www.buymeacoffee.com/rlopez");
    const sourceLink = screen.getByRole("link", { name: /view source/i });
    expect(sourceLink).toHaveAttribute("href", "https://github.com/rodrigo-lopezm/book-tracker");
    expect(document.querySelectorAll("img")).toHaveLength(0);
  });

  it("hides the Create account tab when allow_registration is false", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/api/auth/me")) {
        return jsonResponse({
          auth_enabled: true,
          authenticated: false,
          local_auth_enabled: true,
          allow_registration: false,
          providers: [],
          user: null,
        } satisfies AuthMeResponse);
      }
      return jsonResponse({ detail: "Not found" }, 404);
    });

    const client = new BookTrackerApiClient({
      baseUrl: "http://127.0.0.1:8000",
      fetchImpl: fetchMock as unknown as typeof fetch,
    });

    render(<App client={client} />);

    expect(await screen.findByRole("heading", { name: /sign in to leafline/i })).toBeInTheDocument();
    expect(screen.getByLabelText(/username or email/i)).toBeInTheDocument();
    expect(screen.queryByRole("tab", { name: /create account/i })).not.toBeInTheDocument();
  });

  it("explains when login or registration succeeds but the browser drops the session cookie", async () => {
    const user = userEvent.setup();
    const createdUser: AuthUserResponse = {
      id: "u-cookie-drop",
      username: "reader",
      email: null,
      display_name: "Alex Reader",
      role: "admin",
      tier: "self_hosted",
      has_password: true,
      oauth_accounts: [],
    };

    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = typeof input === "string" ? input : input.toString();
      const method = (init?.method ?? "GET").toUpperCase();
      if (url.endsWith("/api/auth/me")) {
        // Simulates a browser dropping a Secure cookie on plain HTTP.
        return jsonResponse({
          auth_enabled: true,
          authenticated: false,
          local_auth_enabled: true,
          allow_registration: true,
          providers: [],
          user: null,
        } satisfies AuthMeResponse);
      }
      if (url.endsWith("/api/auth/login") && method === "POST") {
        return jsonResponse(createdUser, 200);
      }
      if (url.endsWith("/api/auth/register") && method === "POST") {
        return jsonResponse(createdUser, 201);
      }
      return jsonResponse({ detail: "Not found" }, 404);
    });

    const client = new BookTrackerApiClient({
      baseUrl: "http://127.0.0.1:8000",
      fetchImpl: fetchMock as unknown as typeof fetch,
    });

    render(<App client={client} />);

    // 1. Login succeeds on server, but /api/auth/me stays unauthenticated -> actionable alert shown.
    expect(await screen.findByRole("heading", { name: /sign in to leafline/i })).toBeInTheDocument();
    await user.type(screen.getByLabelText(/username or email/i), "reader");
    await user.type(screen.getByLabelText(/^password$/i), "secret-pass-123");
    await user.click(screen.getByRole("button", { name: /^sign in$/i }));

    const loginAlert = await screen.findByRole("alert");
    expect(loginAlert).toHaveTextContent(/did not keep the session cookie/i);
    expect(loginAlert).toHaveTextContent(/COOKIE_SECURE="false"/i);

    // 2. Registration succeeds on server, but /api/auth/me stays unauthenticated -> explains account was created.
    await user.click(screen.getByRole("tab", { name: /create account/i }));
    await user.type(screen.getByLabelText(/^username \*/i), "reader");
    await user.type(screen.getByLabelText(/^password \*/i), "secret-pass-123");
    await user.type(screen.getByLabelText(/confirm password/i), "secret-pass-123");
    await user.click(screen.getByRole("button", { name: /^create account$/i }));

    const regAlert = await screen.findByRole("alert");
    expect(regAlert).toHaveTextContent(/account was created/i);
    expect(regAlert).toHaveTextContent(/COOKIE_SECURE="false"/i);
  });
});
