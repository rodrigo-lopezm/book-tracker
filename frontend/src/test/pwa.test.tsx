import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { AppShell } from "../components/AppShell";
import { type BeforeInstallPromptEvent, useInstallPrompt } from "../hooks/useInstallPrompt";

function InstallHookHarness({ onOutcome }: { onOutcome: (outcome: string) => void }) {
  const { canInstall, isInstalled, promptInstall } = useInstallPrompt();
  return (
    <div>
      <span data-testid="can-install">{String(canInstall)}</span>
      <span data-testid="is-installed">{String(isInstalled)}</span>
      <button
        type="button"
        onClick={async () => {
          onOutcome(await promptInstall());
        }}
      >
        Trigger install
      </button>
    </div>
  );
}

describe("Milestone 10.4 — Installable PWA Support", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("captures beforeinstallprompt, prompts cleanly once, and marks installed on acceptance", async () => {
    const user = userEvent.setup();
    const onOutcome = vi.fn();

    render(<InstallHookHarness onOutcome={onOutcome} />);
    expect(screen.getByTestId("can-install")).toHaveTextContent("false");

    const promptSpy = vi.fn(async () => {});
    const fakeEvent = new Event("beforeinstallprompt", {
      cancelable: true,
    }) as BeforeInstallPromptEvent;
    Object.defineProperty(fakeEvent, "prompt", { value: promptSpy });
    Object.defineProperty(fakeEvent, "userChoice", {
      value: Promise.resolve({ outcome: "accepted" as const, platform: "web" }),
    });

    act(() => {
      window.dispatchEvent(fakeEvent);
    });

    expect(fakeEvent.defaultPrevented).toBe(true);
    expect(screen.getByTestId("can-install")).toHaveTextContent("true");

    await user.click(screen.getByRole("button", { name: /trigger install/i }));

    await waitFor(() => expect(onOutcome).toHaveBeenCalledWith("accepted"));
    expect(promptSpy).toHaveBeenCalledTimes(1);
    expect(screen.getByTestId("can-install")).toHaveTextContent("false");
    expect(screen.getByTestId("is-installed")).toHaveTextContent("true");
  });

  it("clears install prompt state on appinstalled event and returns unavailable when not installable", async () => {
    const user = userEvent.setup();
    const onOutcome = vi.fn();

    render(<InstallHookHarness onOutcome={onOutcome} />);
    await user.click(screen.getByRole("button", { name: /trigger install/i }));
    await waitFor(() => expect(onOutcome).toHaveBeenCalledWith("unavailable"));

    const fakeEvent = new Event("beforeinstallprompt", {
      cancelable: true,
    }) as BeforeInstallPromptEvent;
    Object.defineProperty(fakeEvent, "prompt", { value: vi.fn(async () => {}) });
    Object.defineProperty(fakeEvent, "userChoice", {
      value: Promise.resolve({ outcome: "dismissed" as const, platform: "web" }),
    });

    act(() => {
      window.dispatchEvent(fakeEvent);
    });
    expect(screen.getByTestId("can-install")).toHaveTextContent("true");

    act(() => {
      window.dispatchEvent(new Event("appinstalled"));
    });
    expect(screen.getByTestId("can-install")).toHaveTextContent("false");
    expect(screen.getByTestId("is-installed")).toHaveTextContent("true");
  });

  it("renders subtle Install app button in AppShell only when installable", async () => {
    const user = userEvent.setup();
    const onInstallApp = vi.fn();

    const { rerender } = render(
      <AppShell
        activeSection="library"
        onSelectSection={vi.fn()}
        searchQuery=""
        onSearchChange={vi.fn()}
        onOpenAddBook={vi.fn()}
        canInstallApp={false}
        onInstallApp={onInstallApp}
        isDark={false}
        onToggleTheme={vi.fn()}
        apiHealthy={true}
        totalBooks={3}
      >
        <div>Content</div>
      </AppShell>,
    );

    expect(screen.queryByRole("button", { name: /install app/i })).not.toBeInTheDocument();

    rerender(
      <AppShell
        activeSection="library"
        onSelectSection={vi.fn()}
        searchQuery=""
        onSearchChange={vi.fn()}
        onOpenAddBook={vi.fn()}
        canInstallApp={true}
        onInstallApp={onInstallApp}
        isDark={false}
        onToggleTheme={vi.fn()}
        apiHealthy={true}
        totalBooks={3}
      >
        <div>Content</div>
      </AppShell>,
    );

    const installButtons = screen.getAllByRole("button", { name: /install app/i });
    expect(installButtons.length).toBeGreaterThanOrEqual(1);
    await user.click(installButtons[0]);
    expect(onInstallApp).toHaveBeenCalledTimes(1);
  });
});
