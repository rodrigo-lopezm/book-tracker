import { useEffect, useRef, type ReactNode } from "react";

import { APP_NAME } from "../config";
import type { AuthUserResponse } from "../types/api";

export type NavSection =
  | "library"
  | "reading"
  | "to_read"
  | "completed"
  | "works"
  | "analytics"
  | "support";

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
  { id: "analytics", label: "Analytics", icon: "monitoring" },
  { id: "support", label: "Support", icon: "favorite" },
];

export interface AppShellProps {
  activeSection: NavSection;
  onSelectSection: (section: NavSection) => void;
  searchQuery: string;
  onSearchChange: (value: string) => void;
  onOpenAddBook: () => void;
  onOpenLogSession?: () => void;
  authUser?: AuthUserResponse | null;
  onOpenAccount?: () => void;
  onOpenUpdates?: () => void;
  hasUpdateAvailable?: boolean;
  latestUpdateVersion?: string | null;
  onOpenPrivacy?: () => void;
  canInstallApp?: boolean;
  onInstallApp?: () => Promise<void> | void;
  isDark: boolean;
  onToggleTheme: () => void;
  apiHealthy: boolean | null;
  totalBooks: number | null;
  children: ReactNode;
}

export function AppShell({
  activeSection,
  onSelectSection,
  searchQuery,
  onSearchChange,
  onOpenAddBook,
  onOpenLogSession,
  authUser = null,
  onOpenAccount,
  onOpenUpdates,
  hasUpdateAvailable = false,
  latestUpdateVersion = null,
  onOpenPrivacy,
  canInstallApp = false,
  onInstallApp,
  isDark,
  onToggleTheme,
  apiHealthy,
  totalBooks,
  children,
}: AppShellProps) {
  const searchInputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    const handleGlobalKeyDown = (event: KeyboardEvent) => {
      if (event.key !== "/" || event.ctrlKey || event.metaKey || event.altKey) {
        return;
      }
      const target = event.target as HTMLElement | null;
      if (
        target &&
        (target.tagName === "INPUT" ||
          target.tagName === "TEXTAREA" ||
          target.tagName === "SELECT" ||
          target.isContentEditable)
      ) {
        return;
      }
      event.preventDefault();
      searchInputRef.current?.focus();
    };
    window.addEventListener("keydown", handleGlobalKeyDown);
    return () => window.removeEventListener("keydown", handleGlobalKeyDown);
  }, []);

  return (
    <div className="min-h-screen flex flex-col bg-light-surface dark:bg-dark-surface text-light-on-surface dark:text-dark-on-surface">
      {/* Top App Bar */}
      <header className="sticky top-0 z-30 h-16 bg-light-surface/90 dark:bg-dark-surface/90 backdrop-blur-md border-b border-light-outline-variant dark:border-dark-outline-variant px-gutter-sm sm:px-gutter-md md:px-gutter-lg flex items-center justify-between gap-gutter-sm md:gap-gutter-md">
        <button
          type="button"
          onClick={() => onSelectSection("library")}
          aria-label={`${APP_NAME} home`}
          className="flex items-center gap-gutter-sm shrink-0 rounded-md focus:outline-none focus-visible:ring-2 focus-visible:ring-light-primary dark:focus-visible:ring-dark-primary group active:scale-[0.97] transition-transform duration-state-change"
        >
          <div
            aria-hidden="true"
            className="w-9 h-9 rounded-md bg-light-primary dark:bg-dark-primary text-light-on-primary dark:text-dark-on-primary flex items-center justify-center shadow-sm group-hover:opacity-95 transition-opacity duration-state-change"
          >
            <span className="material-symbols-outlined icon-filled text-[20px]">bookmark</span>
          </div>
          <span className="hidden sm:inline font-headline text-headline-md text-light-on-surface dark:text-dark-on-surface group-hover:text-light-primary dark:group-hover:text-dark-primary transition-colors duration-state-change">
            {APP_NAME}
          </span>
        </button>

        {/* Reactive Library Searchbar */}
        <div className="flex-1 max-w-xl min-w-0">
          <div
            role="search"
            aria-label="Library search"
            className="group flex items-center w-full rounded-full bg-light-surface-container-lowest dark:bg-dark-surface-container-low border border-light-outline-variant dark:border-dark-outline-variant focus-within:border-light-primary dark:focus-within:border-dark-primary focus-within:shadow-sm overflow-hidden transition-all duration-state-change"
          >
            <span
              aria-hidden="true"
              className="inline-flex items-center justify-center pl-gutter-md text-light-on-surface-variant dark:text-dark-on-surface-variant group-focus-within:text-light-primary dark:group-focus-within:text-dark-primary transition-colors duration-state-change"
            >
              <span className="material-symbols-outlined text-[20px]">search</span>
            </span>
            <input
              ref={searchInputRef}
              type="search"
              value={searchQuery}
              onChange={(event) => onSearchChange(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === "Escape") {
                  if (searchQuery.length > 0) {
                    onSearchChange("");
                  } else {
                    event.currentTarget.blur();
                  }
                }
              }}
              aria-label="Search books, authors, or ISBNs"
              placeholder="Search title, author, or ISBN..."
              className="w-full min-w-0 bg-transparent border-none px-gutter-sm py-gutter-sm font-body text-body-md text-light-on-surface dark:text-dark-on-surface placeholder:text-light-on-surface-variant dark:placeholder:text-dark-on-surface-variant focus:ring-0"
            />
            {searchQuery.length > 0 ? (
              <button
                type="button"
                onClick={() => onSearchChange("")}
                aria-label="Clear search"
                className="inline-flex items-center justify-center px-gutter-sm py-gutter-sm text-light-on-surface-variant dark:text-dark-on-surface-variant hover:text-light-on-surface dark:hover:text-dark-on-surface active:scale-90 transition-all duration-state-change"
              >
                <span aria-hidden="true" className="material-symbols-outlined text-[18px]">
                  close
                </span>
              </button>
            ) : (
              <kbd
                aria-hidden="true"
                className="hidden md:inline-flex items-center justify-center mr-gutter-sm px-1.5 py-0.5 rounded border border-light-outline-variant/80 dark:border-dark-outline-variant bg-light-surface-container-low dark:bg-dark-surface-container font-mono text-[11px] leading-none text-light-on-surface-variant dark:text-dark-on-surface-variant group-focus-within:opacity-0 transition-opacity duration-state-change select-none"
              >
                /
              </kbd>
            )}
          </div>
        </div>

        {/* Global Actions */}
        <div className="flex items-center gap-1.5 sm:gap-gutter-sm shrink-0">
          {onOpenLogSession && (
            <button
              type="button"
              onClick={onOpenLogSession}
              aria-label="Log reading session"
              className="inline-flex items-center justify-center gap-gutter-xs px-2.5 sm:px-gutter-md py-gutter-sm rounded-full bg-light-surface-variant dark:bg-dark-surface-variant text-light-primary dark:text-dark-primary border border-light-outline-variant dark:border-dark-outline-variant hover:bg-light-primary hover:text-light-on-primary dark:hover:bg-dark-primary dark:hover:text-dark-on-primary active:scale-[0.97] transition-all duration-state-change ease-state-change shrink-0"
            >
              <span aria-hidden="true" className="material-symbols-outlined text-[18px]">
                edit_calendar
              </span>
              <span className="hidden sm:inline font-label text-label-md">Log Session</span>
            </button>
          )}

          <button
            type="button"
            onClick={onOpenAddBook}
            aria-label="Add Book"
            className="inline-flex items-center justify-center gap-gutter-xs px-2.5 sm:px-gutter-md py-gutter-sm rounded-full bg-light-primary dark:bg-dark-primary text-light-on-primary dark:text-dark-on-primary hover:bg-light-primary-container dark:hover:bg-dark-primary-container dark:hover:text-dark-on-primary-container active:scale-[0.97] shadow-sm transition-all duration-state-change ease-state-change shrink-0"
          >
            <span aria-hidden="true" className="material-symbols-outlined text-[18px]">
              add
            </span>
            <span className="hidden sm:inline font-label text-label-md">Add Book</span>
          </button>

          <button
            type="button"
            onClick={onToggleTheme}
            aria-pressed={isDark}
            aria-label="Toggle Nightstand dark mode"
            className="inline-flex items-center justify-center gap-gutter-xs px-2.5 sm:px-gutter-md py-gutter-sm rounded-full bg-light-surface-container-low dark:bg-dark-surface-container-high text-light-on-surface dark:text-dark-on-surface border border-light-outline-variant dark:border-dark-outline-variant hover:bg-light-surface-container-high dark:hover:bg-dark-surface-container-highest active:scale-[0.97] transition-all duration-state-change ease-state-change shrink-0"
          >
            <span
              aria-hidden="true"
              className="material-symbols-outlined icon-filled text-[16px] text-light-primary dark:text-accent"
            >
              {isDark ? "light_mode" : "bedtime"}
            </span>
            <span className="hidden sm:inline font-label text-label-md">
              {isDark ? "Daylight" : "Nightstand"}
            </span>
          </button>

          {authUser && onOpenAccount && (
            <button
              type="button"
              onClick={onOpenAccount}
              aria-label="Manage account"
              className="md:hidden inline-flex items-center justify-center w-9 h-9 rounded-full bg-light-surface-container-low dark:bg-dark-surface-container-high text-light-on-surface dark:text-dark-on-surface border border-light-outline-variant dark:border-dark-outline-variant hover:border-light-primary dark:hover:border-dark-primary active:scale-[0.95] transition-all duration-state-change shrink-0"
            >
              <span aria-hidden="true" className="material-symbols-outlined text-[20px]">
                account_circle
              </span>
            </button>
          )}

          {apiHealthy === false && (
            <span
              role="status"
              aria-live="polite"
              className="hidden lg:inline-flex items-center gap-gutter-xs px-gutter-md py-gutter-sm rounded-full border font-label text-label-md bg-light-error-container dark:bg-dark-error-container text-light-on-error-container dark:text-dark-on-error-container border-light-error dark:border-dark-error"
            >
              <span
                aria-hidden="true"
                className="w-2 h-2 rounded-full bg-light-error dark:bg-dark-error"
              />
              <span>API offline</span>
            </span>
          )}
        </div>
      </header>

      {/* Shell Body */}
      <div className="flex flex-1">
        {/* Persistent Desktop Left Navigation Rail */}
        <aside className="hidden md:flex md:sticky md:top-16 md:h-[calc(100vh-4rem)] md:overflow-y-auto w-60 shrink-0 bg-light-surface-container-low dark:bg-dark-surface-container-low border-r border-light-outline-variant dark:border-dark-outline-variant p-gutter-md flex-col justify-between gap-gutter-xl">
          <nav aria-label="Primary navigation" className="flex flex-col gap-gutter-xs">
            {NAV_ITEMS.map((item) => {
              const isActive = item.id === activeSection;
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => onSelectSection(item.id)}
                  aria-current={isActive ? "page" : undefined}
                  className={`flex items-center gap-gutter-md px-gutter-md py-gutter-sm rounded-md text-left active:scale-[0.98] transition-all duration-state-change ease-state-change ${
                    isActive
                      ? "bg-light-surface-variant dark:bg-dark-surface-variant text-light-primary dark:text-dark-primary shadow-sm"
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

          {/* Compact Account & Footer Actions */}
          <div className="flex flex-col gap-gutter-xs">
            {authUser && onOpenAccount && (
              <button
                type="button"
                onClick={onOpenAccount}
                aria-label="Manage account"
                className="text-left rounded-md bg-light-surface-container-lowest dark:bg-dark-surface-container border border-light-outline-variant dark:border-dark-outline-variant hover:border-light-primary dark:hover:border-dark-primary p-gutter-md flex flex-col gap-gutter-xs transition-colors duration-state-change"
              >
                <div className="flex items-center justify-between gap-gutter-xs">
                  <span className="font-label text-label-md text-light-on-surface dark:text-dark-on-surface truncate">
                    {authUser.display_name ||
                      (authUser.username ? `@${authUser.username}` : null) ||
                      authUser.email ||
                      "Account"}
                  </span>
                  <span
                    aria-hidden="true"
                    className="material-symbols-outlined text-[18px] text-light-on-surface-variant dark:text-dark-on-surface-variant shrink-0"
                  >
                    manage_accounts
                  </span>
                </div>
                {totalBooks !== null && (
                  <span className="font-mono text-mono-sm text-light-primary dark:text-dark-primary tabular-nums">
                    {totalBooks} {totalBooks === 1 ? "book" : "books"} tracked
                  </span>
                )}
                <span className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                  Account settings
                </span>
              </button>
            )}

            {canInstallApp && onInstallApp && (
              <button
                type="button"
                onClick={() => void onInstallApp()}
                className="inline-flex items-center justify-center gap-1.5 px-gutter-md py-1.5 rounded-full bg-light-surface-variant dark:bg-dark-surface-variant text-light-primary dark:text-dark-primary border border-light-outline-variant dark:border-dark-outline-variant hover:bg-light-primary hover:text-light-on-primary dark:hover:bg-dark-primary dark:hover:text-dark-on-primary font-label text-label-sm transition-colors duration-state-change"
              >
                <span aria-hidden="true" className="material-symbols-outlined text-[16px]">
                  install_desktop
                </span>
                <span>Install app</span>
              </button>
            )}

            {onOpenUpdates && (
              <button
                type="button"
                onClick={onOpenUpdates}
                className="px-gutter-sm py-1 text-left font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant hover:text-light-primary dark:hover:text-dark-primary transition-colors duration-state-change inline-flex items-center justify-between gap-gutter-xs"
              >
                <span className="inline-flex items-center gap-1.5">
                  {hasUpdateAvailable && (
                    <span
                      aria-hidden="true"
                      className="w-2 h-2 rounded-full bg-light-primary dark:bg-dark-primary shrink-0"
                    />
                  )}
                  <span>Updates</span>
                </span>
                {hasUpdateAvailable && (
                  <span className="px-1.5 py-0.5 rounded-full bg-light-surface-variant dark:bg-dark-surface-variant text-light-primary dark:text-dark-primary font-mono text-[10px]">
                    {latestUpdateVersion ? `v${latestUpdateVersion}` : "Ready"}
                  </span>
                )}
              </button>
            )}

            {onOpenPrivacy && (
              <button
                type="button"
                onClick={onOpenPrivacy}
                className="px-gutter-sm py-1 text-left font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant hover:text-light-primary dark:hover:text-dark-primary transition-colors duration-state-change"
              >
                Privacy, Cookies &amp; Export
              </button>
            )}
          </div>
        </aside>

        {/* Main Canvas */}
        <main className="flex-1 min-w-0 p-gutter-md md:p-gutter-lg pb-24 md:pb-gutter-xl max-w-7xl">
          {children}
          {(onOpenPrivacy || onOpenUpdates || (canInstallApp && onInstallApp)) && (
            <footer className="md:hidden mt-gutter-xl pt-gutter-md border-t border-light-outline-variant/60 dark:border-dark-outline-variant/60 flex flex-wrap items-center justify-between gap-gutter-sm">
              <span className="font-label text-label-sm text-light-on-surface-variant dark:text-dark-on-surface-variant">
                {APP_NAME}
              </span>
              <div className="flex flex-wrap items-center gap-gutter-sm">
                {canInstallApp && onInstallApp && (
                  <button
                    type="button"
                    onClick={() => void onInstallApp()}
                    className="inline-flex items-center gap-1 px-gutter-sm py-1 rounded-full bg-light-surface-variant dark:bg-dark-surface-variant text-light-primary dark:text-dark-primary font-label text-label-sm"
                  >
                    <span aria-hidden="true" className="material-symbols-outlined text-[15px]">
                      install_mobile
                    </span>
                    <span>Install app</span>
                  </button>
                )}
                {onOpenUpdates && (
                  <button
                    type="button"
                    onClick={onOpenUpdates}
                    className="inline-flex items-center gap-1 font-label text-label-sm text-light-primary dark:text-dark-primary hover:underline"
                  >
                    {hasUpdateAvailable && (
                      <span
                        aria-hidden="true"
                        className="w-1.5 h-1.5 rounded-full bg-light-primary dark:bg-dark-primary"
                      />
                    )}
                    <span>{hasUpdateAvailable ? "Update available" : "Updates"}</span>
                  </button>
                )}
                {onOpenPrivacy && (
                  <button
                    type="button"
                    onClick={onOpenPrivacy}
                    className="font-label text-label-sm text-light-primary dark:text-dark-primary hover:underline"
                  >
                    Privacy, Cookies &amp; Export
                  </button>
                )}
              </div>
            </footer>
          )}
        </main>
      </div>

      {/* Mobile Bottom Navigation */}
      <nav
        aria-label="Mobile navigation"
        className="md:hidden fixed bottom-0 left-0 right-0 z-30 min-h-16 bg-light-surface/95 dark:bg-dark-surface/95 backdrop-blur-md border-t border-light-outline-variant dark:border-dark-outline-variant px-1.5 py-1.5 pb-[max(0.375rem,env(safe-area-inset-bottom))] flex items-center justify-between gap-0.5 overflow-x-auto"
      >
        {NAV_ITEMS.map((item) => {
          const isActive = item.id === activeSection;
          return (
            <button
              key={item.id}
              type="button"
              onClick={() => onSelectSection(item.id)}
              aria-current={isActive ? "page" : undefined}
              className={`shrink-0 min-w-[56px] flex flex-col items-center justify-center gap-0.5 px-2 py-1 rounded-md active:scale-95 transition-all duration-state-change ${
                isActive
                  ? "bg-light-surface-variant/80 dark:bg-dark-surface-variant/80 text-light-primary dark:text-dark-primary"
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
              <span className="font-label text-[11px] leading-tight whitespace-nowrap">
                {item.label}
              </span>
            </button>
          );
        })}
      </nav>
    </div>
  );
}
