import { act, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { useAnimatedPresence, usePreservedValue } from "../hooks/useAnimatedPresence";

function PresenceHarness({
  open,
  label,
  duration = 160,
}: {
  open: boolean;
  label: string | null;
  duration?: number;
}) {
  const { rendered, closing } = useAnimatedPresence(open, duration);
  const displayLabel = usePreservedValue(label, rendered);
  if (!rendered) {
    return null;
  }
  return (
    <div data-testid="surface" data-closing={closing ? "true" : "false"}>
      {displayLabel}
    </div>
  );
}

describe("useAnimatedPresence & usePreservedValue", () => {
  const originalMatchMedia = window.matchMedia;

  afterEach(() => {
    vi.useRealTimers();
    Object.defineProperty(window, "matchMedia", {
      writable: true,
      configurable: true,
      value: originalMatchMedia,
    });
  });

  it("keeps the surface mounted with preserved content during its exit animation, then unmounts", () => {
    vi.useFakeTimers();
    Object.defineProperty(window, "matchMedia", {
      writable: true,
      configurable: true,
      value: vi.fn().mockImplementation(() => ({
        matches: false,
        media: "(prefers-reduced-motion: reduce)",
        onchange: null,
        addListener: vi.fn(),
        removeListener: vi.fn(),
        addEventListener: vi.fn(),
        removeEventListener: vi.fn(),
        dispatchEvent: vi.fn(),
      })),
    });

    const { rerender } = render(<PresenceHarness open={true} label="Dune" duration={160} />);
    expect(screen.getByTestId("surface")).toHaveAttribute("data-closing", "false");
    expect(screen.getByTestId("surface")).toHaveTextContent("Dune");

    // Closing starts exit animation and preserves last non-null label until duration elapses.
    rerender(<PresenceHarness open={false} label={null} duration={160} />);
    expect(screen.getByTestId("surface")).toHaveAttribute("data-closing", "true");
    expect(screen.getByTestId("surface")).toHaveTextContent("Dune");

    act(() => {
      vi.advanceTimersByTime(159);
    });
    expect(screen.getByTestId("surface")).toBeInTheDocument();

    act(() => {
      vi.advanceTimersByTime(1);
    });
    expect(screen.queryByTestId("surface")).not.toBeInTheDocument();
  });

  it("cancels exit cleanly if reopened before the exit timer completes", () => {
    vi.useFakeTimers();
    Object.defineProperty(window, "matchMedia", {
      writable: true,
      configurable: true,
      value: vi.fn().mockImplementation(() => ({
        matches: false,
        media: "(prefers-reduced-motion: reduce)",
        onchange: null,
        addListener: vi.fn(),
        removeListener: vi.fn(),
        addEventListener: vi.fn(),
        removeEventListener: vi.fn(),
        dispatchEvent: vi.fn(),
      })),
    });

    const { rerender } = render(<PresenceHarness open={true} label="Dune" duration={160} />);
    rerender(<PresenceHarness open={false} label={null} duration={160} />);
    expect(screen.getByTestId("surface")).toHaveAttribute("data-closing", "true");

    act(() => {
      vi.advanceTimersByTime(80);
    });
    rerender(<PresenceHarness open={true} label="1984" duration={160} />);
    expect(screen.getByTestId("surface")).toHaveAttribute("data-closing", "false");
    expect(screen.getByTestId("surface")).toHaveTextContent("1984");

    act(() => {
      vi.advanceTimersByTime(200);
    });
    expect(screen.getByTestId("surface")).toBeInTheDocument();
  });

  it("unmounts immediately when prefers-reduced-motion is enabled", () => {
    Object.defineProperty(window, "matchMedia", {
      writable: true,
      configurable: true,
      value: vi.fn().mockImplementation(() => ({
        matches: true,
        media: "(prefers-reduced-motion: reduce)",
        onchange: null,
        addListener: vi.fn(),
        removeListener: vi.fn(),
        addEventListener: vi.fn(),
        removeEventListener: vi.fn(),
        dispatchEvent: vi.fn(),
      })),
    });

    const { rerender } = render(<PresenceHarness open={true} label="Dune" duration={160} />);
    rerender(<PresenceHarness open={false} label={null} duration={160} />);
    expect(screen.queryByTestId("surface")).not.toBeInTheDocument();
  });
});
