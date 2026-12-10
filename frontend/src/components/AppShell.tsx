import type { ReactNode } from "react";

import { APP_NAME } from "../config";

export type NavSection = "library" | "reading" | "to_read" | "completed" | "works";

interface NavItem {
  id: NavSection;
  label: string;
  icon: string;
}

const NAV_ITEMS: NavItem[] = [
  { id: "library", label: "Library", icon: "shelves" },
  { id: "reading", label: "Reading", icon: "auto_stories" },
  { id: "to_read", label: "Up Next", icon: "schedule" },
  { id: "completed", label: "Completed", icon: "check_circle" },
  { id: "works", label: "Works", icon: "workspace_premium" },
];

export interface AppShellProps {
  activeSection: NavSection;
  onSelectSection: (section: NavSection) => void;
  isDark: boolean;
  onToggleTheme: () => void;
  apiHealthy: boolean | null;
  totalBooks: number | null;
  children: ReactNode;
}

export function AppShell({
  activeSection,
  onSelectSection,
  isDark,
  onToggleTheme,
  apiHealthy,
  totalBooks,
  children,
}: AppShellProps) {
  return (
    <div className="min-h-screen flex flex-col bg-light-surface dark:bg-dark-surface text-light-on-surface dark:text-dark-on-surface">
      {/* Top App Bar */}
      <header className="sticky top-0 z-30 h-16 bg-light-surface dark:bg-dark-surface border-b border-light-outline-variant dark:border-dark-outline-variant px-gutter-md md:px-gutter-lg flex items-center justify-between gap-gutter-md">
        <div className="flex items-center gap-gutter-sm shrink-0">
          <div
            aria-hidden="true"
            className="w-9 h-9 rounded-md bg-light-primary dark:bg-dark-primary text-light-on-primary dark:text-dark-on-primary flex items-center justify-center"
          >
            <span className="material-symbols-outlined icon-filled text-[20px]">bookmark</span>
          </div>
          <span className="font-headline text-headline-md text-light-on-surface dark:text-dark-on-surface">
            {APP_NAME}
          </span>
        </div>

        {/* Searchbar slot (wired reactively in Increment 6.3) */}
        <div className="hidden sm:block flex-1 max-w-xl">
          <div
            role="search"
            aria-label="Library search"
            className="flex items-center w-full rounded-full bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant overflow-hidden opacity-80"
          >
            <input
              type="search"
              disabled
              aria-label="Search books or authors"
              placeholder="Search books, authors, or ISBNs (coming in 6.3)..."
              className="w-full bg-transparent border-none px-gutter-lg py-gutter-sm font-body text-body-md text-light-on-surface dark:text-dark-on-surface placeholder:text-light-on-surface-variant dark:placeholder:text-dark-on-surface-variant focus:ring-0 cursor-not-allowed"
            />
            <span
              aria-hidden="true"
              className="inline-flex items-center justify-center px-gutter-md py-gutter-sm bg-light-surface-container-low dark:bg-dark-surface-container border-l border-light-outline-variant dark:border-dark-outline-variant text-light-on-surface-variant dark:text-dark-on-surface-variant"
            >
              <span className="material-symbols-outlined text-[20px]">search</span>
            </span>
          </div>
        </div>

        {/* Global Actions */}
        <div className="flex items-center gap-gutter-sm md:gap-gutter-md shrink-0">
          <button
            type="button"
            onClick={onToggleTheme}
            aria-pressed={isDark}
            aria-label="Toggle Nightstand dark mode"
            className="inline-flex items-center gap-gutter-xs px-gutter-md py-gutter-sm rounded-full bg-light-surface-container-low dark:bg-dark-surface-container-high text-light-on-surface dark:text-dark-on-surface border border-light-outline-variant dark:border-dark-outline-variant hover:bg-light-surface-container-high dark:hover:bg-dark-surface-container-highest transition-colors duration-state-change ease-state-change shrink-0"
          >
            <span
              aria-hidden="true"
              className="material-symbols-outlined icon-filled text-[16px] text-light-primary dark:text-accent"
            >
              {isDark ? "light_mode" : "bedtime"}
            </span>
            <span className="font-label text-label-md">
              {isDark ? "Daylight" : "Nightstand"}
            </span>
          </button>

          <span
            aria-live="polite"
            className={`hidden lg:inline-flex items-center gap-gutter-xs px-gutter-md py-gutter-sm rounded-full border font-label text-label-md ${
              apiHealthy === true
                ? "bg-light-surface-variant dark:bg-dark-surface-variant text-light-primary dark:text-dark-primary border-light-outline-variant dark:border-dark-outline-variant"
                : apiHealthy === false
                  ? "bg-light-error-container dark:bg-dark-error-container text-light-on-error-container dark:text-dark-on-error-container border-light-error dark:border-dark-error"
                  : "bg-light-surface-container-low dark:bg-dark-surface-container text-light-on-surface-variant dark:text-dark-on-surface-variant border-light-outline-variant dark:border-dark-outline-variant"
            }`}
          >
            <span
              aria-hidden="true"
              className={`w-2 h-2 rounded-full ${
                apiHealthy === true
                  ? "bg-light-primary dark:bg-dark-primary"
                  : apiHealthy === false
                    ? "bg-light-error dark:bg-dark-error"
                    : "bg-light-outline dark:bg-dark-outline"
              }`}
            />
            <span>
              {apiHealthy === true
                ? "API connected"
                : apiHealthy === false
                  ? "API offline"
                  : "Checking API..."}
            </span>
          </span>
        </div>
      </header>

      {/* Shell Body */}
      <div className="flex flex-1">
        {/* Persistent Desktop Left Navigation Rail */}
        <aside className="hidden md:flex w-60 shrink-0 bg-light-surface-container-low dark:bg-dark-surface-container-low border-r border-light-outline-variant dark:border-dark-outline-variant p-gutter-md flex-col justify-between gap-gutter-xl">
          <nav aria-label="Primary navigation" className="flex flex-col gap-gutter-xs">
            {NAV_ITEMS.map((item) => {
              const isActive = item.id === activeSection;
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => onSelectSection(item.id)}
                  aria-current={isActive ? "page" : undefined}
                  className={`flex items-center gap-gutter-md px-gutter-md py-gutter-sm rounded-md text-left transition-colors duration-state-change ease-state-change ${
                    isActive
                      ? "bg-light-surface-variant dark:bg-dark-surface-variant text-light-primary dark:text-dark-primary"
                      : "text-light-on-surface-variant dark:text-dark-on-surface-variant hover:bg-light-surface-container-high dark:hover:bg-dark-surface-container-high"
                  }`}
                >
                  <span
                    aria-hidden="true"
                    className={`material-symbols-outlined text-[20px] ${
                      isActive ? "icon-filled" : ""
                    }`}
                  >
                    {item.icon}
                  </span>
                  <span className="font-label text-label-lg">{item.label}</span>
                </button>
              );
            })}
          </nav>

          {/* Compact Library Snapshot Card */}
          <div className="rounded-md bg-light-surface-container-lowest dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant p-gutter-md flex flex-col gap-gutter-xs">
            <span className="font-label text-label-md text-light-on-surface dark:text-dark-on-surface">
              Local library
            </span>
            <span className="font-mono text-mono-sm text-light-primary dark:text-dark-primary tabular-nums">
              {totalBooks === null
                ? "—"
                : `${totalBooks} ${totalBooks === 1 ? "book" : "books"} tracked`}
            </span>
            <span className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
              Self-hosted FastAPI backend
            </span>
          </div>
        </aside>

        {/* Main Canvas */}
        <main className="flex-1 min-w-0 p-gutter-md md:p-gutter-lg pb-24 md:pb-gutter-xl max-w-7xl">
          {children}
        </main>
      </div>

      {/* Mobile Bottom Navigation */}
      <nav
        aria-label="Mobile navigation"
        className="md:hidden fixed bottom-0 left-0 right-0 z-30 h-16 bg-light-surface dark:bg-dark-surface border-t border-light-outline-variant dark:border-dark-outline-variant px-gutter-sm flex items-center justify-around"
      >
        {NAV_ITEMS.slice(0, 4).map((item) => {
          const isActive = item.id === activeSection;
          return (
            <button
              key={item.id}
              type="button"
              onClick={() => onSelectSection(item.id)}
              aria-current={isActive ? "page" : undefined}
              className={`flex flex-col items-center justify-center gap-0.5 px-gutter-sm py-1 rounded-md transition-colors duration-state-change ${
                isActive
                  ? "text-light-primary dark:text-dark-primary"
                  : "text-light-on-surface-variant dark:text-dark-on-surface-variant"
              }`}
            >
              <span
                aria-hidden="true"
                className={`material-symbols-outlined text-[20px] ${
                  isActive ? "icon-filled" : ""
                }`}
              >
                {item.icon}
              </span>
              <span className="font-label text-label-sm">{item.label}</span>
            </button>
          );
        })}
      </nav>
    </div>
  );
}
